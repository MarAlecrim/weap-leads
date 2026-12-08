"""Agenda de follow-ups: os cards com próxima ação marcada, separados por quando."""

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.routes.funil import Card, _card, _nomes, _visiveis
from app.funil import etapas, followup, sincronia
from app.models import Negocio

router = APIRouter(prefix="/agenda", tags=["agenda"])

GRUPOS = [
    ("atrasados", "Atrasados"),
    ("hoje", "Hoje"),
    ("semana", "Próximos 7 dias"),
    ("depois", "Mais tarde"),
]


class ItemAgenda(Card):
    etapa_nome: str


class GrupoAgenda(BaseModel):
    id: str
    nome: str
    itens: list[ItemAgenda]


class Agenda(BaseModel):
    grupos: list[GrupoAgenda]
    atrasados: int
    hoje: int


def grupo_de(em: datetime, agora: datetime) -> str:
    hoje = agora.astimezone(followup.BRT).date()
    dia = em.astimezone(followup.BRT).date()
    if dia < hoje:
        return "atrasados"
    if dia == hoje:
        return "hoje"
    if dia <= hoje + timedelta(days=7):
        return "semana"
    return "depois"


@router.get("/", response_model=Agenda)
def agenda(session: SessionDep, u: CurrentUser, so_meus: bool = False) -> Any:
    """Follow-ups que a pessoa pode ver (o vendedor só os dele), do mais antigo para o mais novo."""
    try:
        sincronia.sincronizar(session)
    except Exception:
        session.rollback()
    agora = datetime.now(timezone.utc)
    stmt = _visiveis(
        select(Negocio).where(col(Negocio.proxima_acao_em).is_not(None)), u
    ).order_by(col(Negocio.proxima_acao_em))
    if so_meus:
        stmt = stmt.where(Negocio.responsavel_id == u.id)
    nomes = _nomes(session)
    por: dict[str, list[ItemAgenda]] = {g: [] for g, _ in GRUPOS}
    for n in session.exec(stmt).all():
        if n.proxima_acao_em is None:
            continue
        if n.proxima_acao_em.tzinfo is None:
            n.proxima_acao_em = n.proxima_acao_em.replace(tzinfo=timezone.utc)
        c = _card(n, nomes, agora)
        por[grupo_de(n.proxima_acao_em, agora)].append(
            ItemAgenda(**c.model_dump(), etapa_nome=etapas.NOMES.get(n.etapa, n.etapa))
        )
    return Agenda(
        grupos=[GrupoAgenda(id=g, nome=nome, itens=por[g]) for g, nome in GRUPOS],
        atrasados=len(por["atrasados"]),
        hoje=len(por["hoje"]),
    )
