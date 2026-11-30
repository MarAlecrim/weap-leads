"""Situação da conexão de cada número na Evolution API (zap7 e as outras).

Os servidores e as chaves ficam só no .env do servidor, em EVOLUTION_APIS:
    EVOLUTION_APIS=https://zap7.exemplo.com.br|CHAVE;https://outra.exemplo.com.br|CHAVE2
Para cada servidor o CRM chama /instance/fetchInstances uma vez e junta pelo nome da instância.
"""

import logging
import time
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)

GUARDA_SEGUNDOS = 30  # não pergunta à Evolution mais de uma vez a cada 30 s
_cache: dict[str, Any] = {
    "em": 0.0,
    "estados": None,
}  # estados: resultado de conexoes()
_onde: dict[
    str, tuple[str, str]
] = {}  # instância -> (servidor, chave), da última consulta

# estado da Evolution -> estado mostrado na tela
ESTADOS = {"open": "conectado", "connecting": "conectando", "close": "desconectado"}


def servidores() -> list[tuple[str, str]]:
    out = []
    for parte in settings.EVOLUTION_APIS.split(";"):
        url, _, chave = parte.strip().partition("|")
        if url.strip() and chave.strip():
            out.append((url.strip().rstrip("/"), chave.strip()))
    return out


def _le(item: dict[str, Any]) -> tuple[str | None, str | None]:
    """Aceita o formato da Evolution v2 ({name, connectionStatus}) e da v1 ({instance: {instanceName, status}})."""
    if "name" in item:
        return item.get("name"), item.get("connectionStatus")
    inst = item.get("instance") or {}
    return inst.get("instanceName"), inst.get("status") or inst.get("state")


def servidor_de(instancia: str) -> tuple[str, str] | None:
    """Em qual Evolution está a instância (consulta os servidores se ainda não souber)."""
    if instancia not in _onde:
        _cache.update(em=0.0, estados=None)
        conexoes()
    return _onde.get(instancia)


def _busca(url: str, chave: str) -> dict[str, str]:
    r = httpx.get(
        f"{url}/instance/fetchInstances", headers={"apikey": chave}, timeout=8
    )
    r.raise_for_status()
    estados: dict[str, str] = {}
    for item in r.json() or []:
        nome, st = _le(item if isinstance(item, dict) else {})
        if nome:
            estados[nome] = ESTADOS.get(
                str(st or "").lower(), str(st or "desconhecido")
            )
    return estados


def conexoes() -> dict[str, Any]:
    """{"configurado": bool, "estados": {instancia: estado}, "falhas": [servidor]}.
    Instância que não aparece em nenhum servidor fica de fora (a tela mostra "não achado")."""
    srv = servidores()
    if not srv:
        return {"configurado": False, "estados": {}, "falhas": []}
    agora = time.monotonic()
    guardado: dict[str, Any] | None = _cache["estados"]
    if guardado is not None and agora - _cache["em"] < GUARDA_SEGUNDOS:
        return guardado
    estados: dict[str, str] = {}
    falhas: list[str] = []
    for url, chave in srv:
        try:
            achou = _busca(url, chave)
            estados |= achou
            _onde.update(dict.fromkeys(achou, (url, chave)))
        except Exception:
            log.exception("Falha ao consultar a Evolution em %s", url)
            falhas.append(httpx.URL(url).host)
    res: dict[str, Any] = {"configurado": True, "estados": estados, "falhas": falhas}
    _cache.update(em=agora, estados=res)
    return res


# ---------- Conectar número pela tela (QR code) ----------


class SemEvolution(RuntimeError):
    """EVOLUTION_APIS vazio: o CRM não sabe onde criar a instância."""


def _servidor(instancia: str | None = None) -> tuple[str, str]:
    """Onde está a instância; para uma nova, o primeiro servidor (zap7)."""
    if instancia and (s := servidor_de(instancia)):
        return s
    srv = servidores()
    if not srv:
        raise SemEvolution()
    return srv[0]


def _qr(dados: dict[str, Any] | None) -> str | None:
    """Imagem do QR code (data:image/png;base64,...) na resposta da Evolution v2 (ou v1)."""
    d = dados or {}
    b64 = d.get("base64") or (d.get("qrcode") or {}).get("base64")
    if not b64:
        return None
    return b64 if str(b64).startswith("data:") else f"data:image/png;base64,{b64}"


def criar_instancia(instancia: str) -> str | None:
    """Cria a instância já com o webhook do agente e devolve o QR code."""
    url, chave = _servidor()
    r = httpx.post(
        f"{url}/instance/create",
        headers={"apikey": chave},
        json={
            "instanceName": instancia,
            "integration": "WHATSAPP-BAILEYS",
            "qrcode": True,
            "webhook": {
                "url": settings.EVOLUTION_WEBHOOK,
                "byEvents": False,
                "base64": False,
                "events": ["MESSAGES_UPSERT"],
            },
        },
        timeout=20,
    )
    r.raise_for_status()
    _onde[instancia] = (url, chave)
    _cache.update(em=0.0, estados=None)
    return _qr(r.json())


def estado(instancia: str) -> str:
    """conectado, conectando, desconectado ou não achado."""
    url, chave = _servidor(instancia)
    r = httpx.get(
        f"{url}/instance/connectionState/{instancia}",
        headers={"apikey": chave},
        timeout=8,
    )
    if r.status_code == 404:
        return "não achado"
    r.raise_for_status()
    st = (r.json().get("instance") or {}).get("state") or r.json().get("state")
    res = ESTADOS.get(str(st or "").lower(), str(st or "desconhecido"))
    guardado = _cache["estados"]
    if guardado and guardado["estados"].get(instancia) != res:
        _cache.update(
            em=0.0, estados=None
        )  # a lista da tela não pode mostrar o estado velho
    return res


def qr_code(instancia: str) -> str | None:
    """Pede um QR code novo para a instância (o da Evolution vale uns 40 segundos)."""
    url, chave = _servidor(instancia)
    r = httpx.get(
        f"{url}/instance/connect/{instancia}", headers={"apikey": chave}, timeout=15
    )
    r.raise_for_status()
    return _qr(r.json())


def numero_de(instancia: str) -> str:
    """Número de WhatsApp que leu o QR code (55 + DDD + número), ou "" se não souber."""
    url, chave = _servidor(instancia)
    r = httpx.get(
        f"{url}/instance/fetchInstances",
        params={"instanceName": instancia},
        headers={"apikey": chave},
        timeout=8,
    )
    r.raise_for_status()
    itens = r.json() or []
    for item in itens if isinstance(itens, list) else [itens]:
        if not isinstance(item, dict):
            continue
        inst = item.get("instance") or {}
        jid = item.get("ownerJid") or item.get("owner") or inst.get("owner") or ""
        digitos = "".join(ch for ch in str(jid).split("@")[0] if ch.isdigit())
        if digitos:
            return digitos
    return ""


def desconectar(instancia: str) -> None:
    url, chave = _servidor(instancia)
    httpx.delete(
        f"{url}/instance/logout/{instancia}", headers={"apikey": chave}, timeout=15
    ).raise_for_status()
    _cache.update(em=0.0, estados=None)


def apagar(instancia: str) -> None:
    url, chave = _servidor(instancia)
    r = httpx.delete(
        f"{url}/instance/delete/{instancia}", headers={"apikey": chave}, timeout=15
    )
    if r.status_code != 404:
        r.raise_for_status()
    _onde.pop(instancia, None)
    _cache.update(em=0.0, estados=None)
