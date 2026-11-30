"""Créditos de leads da conta: exportar planilha e mandar ao disparo gastam 1 por lead.
Ver na tela não gasta (o telefone aparece mascarado para as contas de clientes).
Conta com leads_mes = 0 não tem limite (a WEAP)."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlmodel import Session, col, func, select

from app.models import CONTA_WEAP, Consumo, Conta, User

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


def confere(session: Session, conta_id: int, quantidade: int) -> None:
    s = saldo(session, conta_id)
    if s is not None and quantidade > s:
        raise HTTPException(
            status_code=402,
            detail=f"Esta lista tem {quantidade} leads e a conta tem {s} créditos neste mês. "
            "Diminua a lista ou fale com a WEAP para aumentar o plano.",
        )


def gasta(
    session: Session, u: User, tipo: str, quantidade: int, filtros: dict[str, Any]
) -> None:
    if quantidade <= 0:
        return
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


def mascara(fone: str) -> str:
    """(41) 99134-8881 -> (41) 9****-**81: dá para ver que tem celular sem levar o número."""
    d = "".join(ch for ch in fone if ch.isdigit())
    if len(d) < 8:
        return fone
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    ddd, resto = (d[:2], d[2:]) if len(d) >= 10 else ("", d)
    return (
        f"({ddd}) " if ddd else ""
    ) + f"{resto[0]}{'*' * (len(resto) - 5)}-**{resto[-2:]}"


def esconde_telefones(conta_id: int, lead: dict[str, Any]) -> dict[str, Any]:
    if conta_id == CONTA_WEAP:
        return lead
    return lead | {
        k: mascara(lead[k])
        for k in ("telefone1", "telefone2", "whatsapp")
        if lead.get(k)
    }
