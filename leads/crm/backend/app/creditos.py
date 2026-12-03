"""Créditos de leads da conta: exportar planilha e mandar ao disparo gastam 1 por lead.
Ver na tela não gasta (telefone e e-mail aparecem borrados para as contas de clientes).
Lead pago fica liberado no mês: baixar de novo ou mandar ao disparo não gasta outro crédito.
Conta com leads_mes = 0 não tem limite (a WEAP)."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, func, select

from app.models import CONTA_WEAP, Consumo, Conta, Liberado, User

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


def liberados(session: Session, conta_id: int, cnpjs: list[str]) -> set[str]:
    """Quais destes leads a conta já pagou neste mês."""
    if conta_id == CONTA_WEAP or not cnpjs:
        return set()
    return set(
        session.exec(
            select(Liberado.cnpj).where(
                Liberado.conta_id == conta_id,
                Liberado.mes == inicio_do_mes().date(),
                col(Liberado.cnpj).in_(cnpjs),
            )
        ).all()
    )


def a_pagar(session: Session, conta_id: int, cnpjs: list[str]) -> list[str]:
    """Os leads (sem repetir) que ainda gastam crédito: os que a conta não pagou neste mês."""
    unicos = list(dict.fromkeys(cnpjs))
    ja = liberados(session, conta_id, unicos)
    return [c for c in unicos if c not in ja]


def cobra(
    session: Session, u: User, tipo: str, cnpjs: list[str], filtros: dict[str, Any]
) -> None:
    """Confere o saldo e gasta 1 crédito por lead ainda não pago no mês; os pagos ficam liberados.
    Conta sem limite (a WEAP) só registra o uso."""
    if saldo(session, u.conta_id) is None:
        gasta(session, u, tipo, len(cnpjs), filtros)
        return
    novos = a_pagar(session, u.conta_id, cnpjs)
    confere(session, u.conta_id, len(novos))
    if novos:
        mes = inicio_do_mes().date()
        session.execute(
            insert(Liberado)
            .values([{"conta_id": u.conta_id, "mes": mes, "cnpj": c} for c in novos])
            .on_conflict_do_nothing()
        )
    gasta(
        session,
        u,
        tipo,
        len(novos),
        filtros | {"leads": len(set(cnpjs)), "ja_pagos": len(set(cnpjs)) - len(novos)},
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


def esconde_contatos(
    conta_id: int, lead: dict[str, Any], liberado: bool = False
) -> dict[str, Any]:
    """Conta de cliente vê telefone e e-mail borrados até gastar o crédito (planilha ou disparo).
    `oculto` avisa a tela para borrar."""
    if conta_id == CONTA_WEAP or liberado:
        return lead
    out = lead | {
        k: _de_mentira(lead[k], so_digitos=k == "whatsapp")
        for k in ("telefone1", "telefone2", "whatsapp")
        if lead.get(k)
    }
    if lead.get("email"):
        out["email"] = "contato@empresa.com.br"
    return out | {"oculto": True}
