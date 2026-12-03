"""Créditos de leads da conta: exportar planilha e mandar ao disparo gastam 1 por lead.
O mesmo lead (CNPJ) só gasta uma vez no mês: baixar de novo, ou baixar e depois mandar ao
disparo, não cobra outra vez. Ver na tela não gasta (telefone e e-mail aparecem borrados
para as contas de clientes). Conta com leads_mes = 0 não tem limite (a WEAP)."""

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlmodel import Session, col, func, select

from app.models import CONTA_WEAP, Consumo, ConsumoLead, Conta, User

FUSO = ZoneInfo("America/Sao_Paulo")


def inicio_do_mes(agora: datetime | None = None) -> datetime:
    a = (agora or datetime.now(FUSO)).astimezone(FUSO)
    return a.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usados(session: Session, conta_id: int, agora: datetime | None = None) -> int:
    return int(
        session.exec(
            select(func.coalesce(func.sum(Consumo.quantidade), 0)).where(
                Consumo.conta_id == conta_id,
                col(Consumo.criado_em) >= inicio_do_mes(agora),
            )
        ).one()
    )


def saldo(session: Session, conta_id: int) -> int | None:
    """Quantos leads a conta ainda pode tirar neste mês (None = sem limite)."""
    c = session.get(Conta, conta_id)
    if not c or not c.leads_mes:
        return None
    return max(c.leads_mes - usados(session, conta_id), 0)


def limitada(session: Session, conta_id: int) -> bool:
    c = session.get(Conta, conta_id)
    return bool(c and c.leads_mes)


def a_cobrar(session: Session, conta_id: int, cnpjs: Iterable[str]) -> list[str]:
    """Os leads da lista que ainda não foram cobrados da conta neste mês (sem repetir)."""
    unicos = list(dict.fromkeys(c for c in cnpjs if c))
    if not unicos or not limitada(session, conta_id):
        return unicos
    ja = set(
        session.exec(
            select(ConsumoLead.cnpj).where(
                ConsumoLead.conta_id == conta_id,
                col(ConsumoLead.cnpj).in_(unicos),
                col(ConsumoLead.criado_em) >= inicio_do_mes(),
            )
        ).all()
    )
    return [c for c in unicos if c not in ja]


def confere(session: Session, conta_id: int, quantidade: int) -> None:
    s = saldo(session, conta_id)
    if s is not None and quantidade > s:
        raise HTTPException(
            status_code=402,
            detail=f"Esta lista tem {quantidade} leads e a conta tem {s} créditos neste mês. "
            "Diminua a lista ou fale com a WEAP para aumentar o plano.",
        )


def gasta(
    session: Session,
    u: User,
    tipo: str,
    quantidade: int,
    filtros: dict[str, Any],
    cnpjs: list[str] | None = None,
) -> None:
    """Registra o gasto. `cnpjs` (os de `a_cobrar`) ficam guardados para não cobrar de novo
    no mês; conta sem limite só registra a quantidade."""
    if quantidade <= 0:
        return
    if cnpjs and limitada(session, u.conta_id):
        session.add_all(ConsumoLead(conta_id=u.conta_id, cnpj=c) for c in cnpjs)
    session.add(
        Consumo(
            conta_id=u.conta_id,
            usuario=u.email,
            tipo=tipo,
            quantidade=quantidade,
            filtros=filtros,
        )
    )
    session.commit()


def _de_mentira(fone: str, so_digitos: bool) -> str:
    """Telefone de mentira com o mesmo DDD: a tela mostra borrado e o número de verdade nunca
    sai do servidor (borrar só no navegador deixaria o número no código da página)."""
    d = "".join(ch for ch in fone if ch.isdigit())
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    ddd = d[:2] if len(d) >= 10 else "00"
    celular = len(d) in (9, 11)
    if so_digitos:
        return ddd + ("900000000" if celular else "30000000")
    return f"({ddd}) " + ("90000-0000" if celular else "3000-0000")


def esconde_contatos(conta_id: int, lead: dict[str, Any]) -> dict[str, Any]:
    """Conta de cliente vê telefone e e-mail borrados até gastar o crédito (planilha ou disparo).
    `oculto` avisa a tela para borrar."""
    if conta_id == CONTA_WEAP:
        return lead
    out = lead | {
        k: _de_mentira(lead[k], so_digitos=k == "whatsapp")
        for k in ("telefone1", "telefone2", "whatsapp")
        if lead.get(k)
    }
    if lead.get("email"):
        out["email"] = "contato@empresa.com.br"
    return out | {"oculto": True}
