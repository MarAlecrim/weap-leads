"""Chamadas à API do Asaas (v3). A chave fica só no .env (ASAAS_API_KEY) e nunca vai ao navegador.

Valores do Asaas são em reais (float); aqui dentro o Clientto trabalha em centavos.
Documentação: https://docs.asaas.com/reference
"""

import logging
from datetime import date
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import settings

log = logging.getLogger(__name__)


class AsaasErro(Exception):
    pass


def ligado() -> bool:
    return bool(settings.ASAAS_API_KEY)


def _chama(metodo: str, caminho: str, **kw: Any) -> dict[str, Any]:
    if not ligado():
        raise HTTPException(
            status_code=503,
            detail="Cobrança indisponível no momento (Asaas não configurado).",
        )
    try:
        r = httpx.request(
            metodo,
            settings.ASAAS_URL.rstrip("/") + caminho,
            headers={
                "access_token": settings.ASAAS_API_KEY,
                "User-Agent": "Clientto/1.0",
                "Content-Type": "application/json",
            },
            timeout=20,
            **kw,
        )
    except httpx.HTTPError as e:
        raise AsaasErro(f"Asaas fora do ar: {e}") from e
    if r.status_code >= 400:
        try:
            erros = "; ".join(
                e.get("description", "") for e in r.json().get("errors", [])
            )
        except ValueError:
            erros = r.text[:300]
        raise AsaasErro(f"Asaas recusou ({r.status_code}): {erros}")
    return r.json() if r.content else {}


def reais(centavos: int) -> float:
    return round(centavos / 100, 2)


def centavos(valor: Any) -> int:
    return round(float(valor or 0) * 100)


# ---------- clientes ----------
def cria_cliente(
    nome: str, cpf_cnpj: str, email: str, celular: str, referencia: str
) -> str:
    r = _chama(
        "POST",
        "/customers",
        json={
            "name": nome,
            "cpfCnpj": cpf_cnpj,
            "email": email,
            "mobilePhone": celular[-11:] if celular else None,
            "externalReference": referencia,
            "notificationDisabled": False,
        },
    )
    return str(r["id"])


def altera_cliente(cliente: str, **campos: Any) -> None:
    _chama("PUT", f"/customers/{cliente}", json=campos)


# ---------- assinaturas ----------
def cria_assinatura(
    cliente: str,
    valor_centavos: int,
    ciclo: str,  # MONTHLY ou YEARLY
    descricao: str,
    referencia: str,
    vencimento: date,
    forma: str = "UNDEFINED",
    volta: str = "",
) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "customer": cliente,
        "billingType": forma,
        "value": reais(valor_centavos),
        "nextDueDate": vencimento.isoformat(),
        "cycle": ciclo,
        "description": descricao,
        "externalReference": referencia,
    }
    return _cria_com_volta("/subscriptions", corpo, volta)


def _cria_com_volta(caminho: str, corpo: dict[str, Any], volta: str) -> dict[str, Any]:
    """Cria com o botão de voltar ao app depois de pagar. O Asaas só aceita esse
    endereço se o site estiver cadastrado em Minha Conta; se não estiver, cria sem
    ele (o cliente só não volta sozinho para o app)."""
    if volta:
        try:
            return _chama(
                "POST",
                caminho,
                json={**corpo, "callback": {"successUrl": volta, "autoRedirect": True}},
            )
        except AsaasErro as e:
            if "dom" not in str(e).lower():
                raise
            log.warning("Asaas sem domínio cadastrado; criando sem callback")
    return _chama("POST", caminho, json=corpo)


def altera_assinatura(assinatura: str, **campos: Any) -> dict[str, Any]:
    return _chama("PUT", f"/subscriptions/{assinatura}", json=campos)


def cancela_assinatura(assinatura: str) -> None:
    _chama("DELETE", f"/subscriptions/{assinatura}")


def cobrancas_da_assinatura(assinatura: str) -> list[dict[str, Any]]:
    r = _chama("GET", f"/subscriptions/{assinatura}/payments", params={"limit": 100})
    return list(r.get("data", []))


def configura_nota(assinatura: str) -> None:
    """Nota fiscal de serviço automática a cada pagamento (só se o contador já definiu o
    código do serviço no .env)."""
    if not settings.ASAAS_NFSE_SERVICO:
        return
    _chama(
        "POST",
        f"/subscriptions/{assinatura}/invoiceSettings",
        json={
            "municipalServiceCode": settings.ASAAS_NFSE_SERVICO,
            "municipalServiceName": settings.ASAAS_NFSE_DESCRICAO,
            "effectiveDatePeriod": "ON_PAYMENT_CONFIRMATION",
            "receivedOnly": True,
            "observations": settings.ASAAS_NFSE_DESCRICAO,
            "taxes": {
                "retainIss": False,
                "iss": settings.ASAAS_NFSE_ISS,
                "cofins": 0,
                "csll": 0,
                "inss": 0,
                "ir": 0,
                "pis": 0,
            },
        },
    )


# ---------- cobranças avulsas ----------
def cria_cobranca(
    cliente: str,
    valor_centavos: int,
    descricao: str,
    referencia: str,
    vencimento: date,
    forma: str = "UNDEFINED",
    volta: str = "",
) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "customer": cliente,
        "billingType": forma,
        "value": reais(valor_centavos),
        "dueDate": vencimento.isoformat(),
        "description": descricao,
        "externalReference": referencia,
    }
    return _cria_com_volta("/payments", corpo, volta)


def cobranca(pagamento: str) -> dict[str, Any]:
    return _chama("GET", f"/payments/{pagamento}")


def estorna(
    pagamento: str, valor_centavos: int | None = None, motivo: str = ""
) -> None:
    corpo: dict[str, Any] = {"description": motivo}
    if valor_centavos is not None:
        corpo["value"] = reais(valor_centavos)
    _chama("POST", f"/payments/{pagamento}/refund", json=corpo)


def apaga_cobranca(pagamento: str) -> None:
    _chama("DELETE", f"/payments/{pagamento}")
