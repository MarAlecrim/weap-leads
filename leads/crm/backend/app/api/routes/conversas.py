"""Caixa de conversas: os leads que responderam no WhatsApp, com a última mensagem.

A conversa em si (ler, responder, assumir/devolver para a IA) usa as rotas do card em /funil.
"""

import re
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.routes.funil import _nomes, _numero, _visiveis, ve_tudo
from app.funil import etapas, sincronia
from app.leads import whatsapp
from app.models import CONTA_WEAP, Negocio

router = APIRouter(prefix="/conversas", tags=["conversas"])


class ConversaItem(BaseModel):
    negocio_id: int
    nome: str
    numero: str | None
    instancia: str | None
    etapa: str
    etapa_nome: str
    responsavel: str | None
    ia_pausada: bool
    esperando: bool
    ultima_autor: str
    ultima_texto: str | None
    ultima_em: datetime


class Conversas(BaseModel):
    disponivel: bool
    esperando: int
    itens: list[ConversaItem]


@router.get("/", response_model=Conversas)
def conversas(
    session: SessionDep,
    u: CurrentUser,
    so_esperando: bool = False,
    instancia: str = Query(default="", max_length=100),
    busca: str = Query(default="", max_length=100),
    etapa: str = Query(default="", max_length=20),
) -> Any:
    """Quem respondeu, da conversa mais recente para a mais antiga. "Esperando" = o lead escreveu por
    último e a IA não vai responder (pausada ou parada há 15 min). O vendedor só vê os números dele.
    etapa: "" = todas, "sem_perdidos" = tira os perdidos, ou o id de uma etapa do funil."""
    sincronia.sincronizar(session)
    stmt = _visiveis(select(Negocio), u)
    # conta de cliente sempre filtra pelos cards dela: sem isso o limite de conversas pegaria as
    # mais recentes de todas as contas e as do cliente podiam sumir da lista
    filtrar = not ve_tudo(u) or u.conta_id != CONTA_WEAP
    if busca.strip():
        b = busca.strip()
        digitos = re.sub(r"\D", "", b)
        conds = [col(Negocio.nome).ilike(f"%{b}%")]
        if len(digitos) >= 4:
            conds += [
                col(Negocio.cnpj).like(f"%{digitos}%"),
                col(Negocio.chave).like(f"%{digitos}%"),
            ]
        stmt = stmt.where(or_(*conds))
        filtrar = True
    if etapa == "sem_perdidos":
        stmt = stmt.where(Negocio.etapa != "perdido")
        filtrar = True
    elif etapa:
        if etapa not in etapas.NOMES:
            raise HTTPException(status_code=422, detail="Etapa inválida.")
        stmt = stmt.where(Negocio.etapa == etapa)
        filtrar = True
    negocios = {n.chave: n for n in session.exec(stmt).all()}
    try:
        linhas = whatsapp.conversas(
            list(negocios) if filtrar else None, instancia=instancia
        )
    except whatsapp.ErroConversa:
        return Conversas(disponivel=False, esperando=0, itens=[])
    except Exception as e:
        raise HTTPException(
            status_code=502, detail="Não consegui ler o banco do agente."
        ) from e
    nomes = _nomes(session)
    itens = []
    for r in linhas:
        n = negocios.get(r["chave"])
        if not n or n.id is None:
            continue
        itens.append(
            ConversaItem(
                negocio_id=n.id,
                nome=n.nome,
                numero=_numero(n.instancia),
                instancia=n.instancia,
                etapa=n.etapa,
                etapa_nome=etapas.NOMES.get(n.etapa, n.etapa),
                responsavel=nomes.get(n.responsavel_id),
                ia_pausada=bool(r["ia_pausada"]),
                esperando=bool(r["esperando"]),
                ultima_autor=r["autor"],
                ultima_texto=r["texto"],
                ultima_em=r["criado_em"],
            )
        )
    esperando = sum(1 for i in itens if i.esperando)
    if so_esperando:
        itens = [i for i in itens if i.esperando]
    return Conversas(disponivel=True, esperando=esperando, itens=itens)
