"""Créditos de leads da conta: exportar planilha e mandar ao disparo gastam 1 por lead.
Ver na tela não gasta (telefone e e-mail aparecem borrados para as contas de clientes).
Lead pago fica liberado no ciclo: baixar de novo ou mandar ao disparo não gasta outro crédito.

Saldo = cota do ciclo (do plano, ou `leads_mes` nas contas sem plano) que ainda sobra + créditos
avulsos válidos (pacotes comprados e cortesias, `crm_credito`). Gasta a cota primeiro, porque
ela vence no fim do ciclo; os avulsos duram 12 meses. Conta com cota 0 não tem limite (a WEAP).
O ciclo começa no dia do 1º pagamento (app/planos.py); conta sem pagamento usa o dia 1."""

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, func, select

from app import planos
from app.models import CONTA_WEAP, Consumo, Conta, Credito, Liberado, User

FUSO = ZoneInfo("America/Sao_Paulo")


def inicio_do_mes(agora: datetime | None = None) -> datetime:
    a = (agora or datetime.now(FUSO)).astimezone(FUSO)
    return a.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def inicio_do_ciclo(
    session: Session, conta_id: int, agora: datetime | None = None
) -> datetime:
    c = session.get(Conta, conta_id)
    return datetime.combine(planos.inicio_do_ciclo(c, agora), time(0), FUSO)


def usados(session: Session, conta_id: int, agora: datetime | None = None) -> int:
    """Leads gastos no ciclo atual (planilha + disparo), contando os que saíram dos avulsos."""
    return int(
        session.exec(
            select(func.coalesce(func.sum(Consumo.quantidade), 0)).where(
                Consumo.conta_id == conta_id,
                col(Consumo.criado_em) >= inicio_do_ciclo(session, conta_id, agora),
            )
        ).one()
    )


def usados_da_cota(session: Session, conta_id: int) -> int:
    return int(
        session.exec(
            select(
                func.coalesce(func.sum(Consumo.quantidade - Consumo.de_avulso), 0)
            ).where(
                Consumo.conta_id == conta_id,
                col(Consumo.criado_em) >= inicio_do_ciclo(session, conta_id),
            )
        ).one()
    )


def _avulsos(session: Session, conta_id: int) -> list[Credito]:
    return list(
        session.exec(
            select(Credito)
            .where(
                Credito.conta_id == conta_id,
                Credito.restante > 0,
                col(Credito.valido_ate) >= planos.hoje(),
            )
            .order_by(col(Credito.valido_ate), col(Credito.id))
        ).all()
    )


def saldo_avulso(session: Session, conta_id: int) -> int:
    return sum(c.restante for c in _avulsos(session, conta_id))


def saldo_da_cota(session: Session, conta_id: int) -> int | None:
    """O que sobra da cota do ciclo (None = sem limite)."""
    cota = planos.leads_do_ciclo(session.get(Conta, conta_id))
    if not cota:
        return None
    return max(cota - usados_da_cota(session, conta_id), 0)


def saldo(session: Session, conta_id: int) -> int | None:
    """Quantos leads a conta ainda pode tirar (None = sem limite)."""
    s = saldo_da_cota(session, conta_id)
    if s is None:
        return None
    return s + saldo_avulso(session, conta_id)


def confere(session: Session, conta_id: int, quantidade: int) -> None:
    c = session.get(Conta, conta_id)
    if c and c.id != CONTA_WEAP and c.situacao in planos.SEM_GASTO:
        raise HTTPException(
            status_code=402,
            detail="A conta está com fatura em atraso ou sem assinatura. "
            "Regularize em Assinatura para exportar e disparar.",
        )
    s = saldo(session, conta_id)
    if s is not None and quantidade > s:
        raise HTTPException(
            status_code=402,
            detail=f"Esta lista tem {quantidade} leads e a conta tem {s} créditos. "
            "Diminua a lista ou compre um pacote de leads em Assinatura.",
        )


def _tira_dos_avulsos(session: Session, conta_id: int, n: int) -> int:
    """Desconta `n` leads dos avulsos que vencem antes. Devolve quanto descontou."""
    tirado = 0
    for cr in _avulsos(session, conta_id):
        if tirado >= n:
            break
        t = min(cr.restante, n - tirado)
        cr.restante -= t
        tirado += t
        session.add(cr)
    return tirado


def gasta(
    session: Session, u: User, tipo: str, quantidade: int, filtros: dict[str, Any]
) -> None:
    if quantidade <= 0:
        return
    de_avulso = 0
    cota = saldo_da_cota(session, u.conta_id)
    if cota is not None and quantidade > cota:
        de_avulso = _tira_dos_avulsos(session, u.conta_id, quantidade - cota)
    session.add(
        Consumo(
            conta_id=u.conta_id,
            usuario=u.email,
            tipo=tipo,
            quantidade=quantidade,
            de_avulso=de_avulso,
            filtros=filtros,
        )
    )
    session.commit()


def _mes_liberado(session: Session, conta_id: int) -> Any:
    """Chave de `crm_liberado`: o 1º dia do ciclo da conta."""
    return inicio_do_ciclo(session, conta_id).date()


def liberados(session: Session, conta_id: int, cnpjs: list[str]) -> set[str]:
    """Quais destes leads a conta já pagou neste ciclo."""
    if conta_id == CONTA_WEAP or not cnpjs:
        return set()
    return set(
        session.exec(
            select(Liberado.cnpj).where(
                Liberado.conta_id == conta_id,
                Liberado.mes == _mes_liberado(session, conta_id),
                col(Liberado.cnpj).in_(cnpjs),
            )
        ).all()
    )


def a_pagar(session: Session, conta_id: int, cnpjs: list[str]) -> list[str]:
    """Os leads (sem repetir) que ainda gastam crédito: os que a conta não pagou no ciclo."""
    unicos = list(dict.fromkeys(cnpjs))
    ja = liberados(session, conta_id, unicos)
    return [c for c in unicos if c not in ja]


def cobra(
    session: Session, u: User, tipo: str, cnpjs: list[str], filtros: dict[str, Any]
) -> None:
    """Confere o saldo e gasta 1 crédito por lead ainda não pago no ciclo; os pagos ficam
    liberados. Conta sem limite (a WEAP) só registra o uso."""
    if saldo(session, u.conta_id) is None:
        confere(session, u.conta_id, 0)
        gasta(session, u, tipo, len(cnpjs), filtros)
        return
    novos = a_pagar(session, u.conta_id, cnpjs)
    confere(session, u.conta_id, len(novos))
    if novos:
        mes = _mes_liberado(session, u.conta_id)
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
