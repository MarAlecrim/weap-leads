"""Funil (kanban): os cards dos leads do disparo, por etapa."""

import re
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, text
from sqlmodel import col, select
from sqlmodel.sql.expression import SelectOfScalar

from app import contas, planos
from app.api.deps import CurrentUser, SessionDep, requer
from app.funil import etapas, followup, sincronia
from app.leads import repo, whatsapp
from app.models import Negocio, NegocioHistorico, NegocioNota, User

router = APIRouter(prefix="/funil", tags=["funil"], dependencies=[requer(planos.FUNIL)])

POR_COLUNA = 20  # cards por coluna na 1ª carga; "Carregar mais" pede mais por etapa
MAX_COLUNA = 1000


class Card(BaseModel):
    id: int
    nome: str
    cnpj: str | None
    cidade: str | None
    origem: str
    nota: int | None
    instancia: str | None
    numero: str | None
    responsavel_id: uuid.UUID | None
    responsavel: str | None
    etapa: str
    valor_cents: int | None
    servico: str | None
    dias_na_etapa: int
    dias_sem_resposta: int | None
    ia_pausada: bool
    proxima_acao: str | None
    proxima_acao_em: datetime | None
    proxima_acao_origem: str | None = None
    perdido_motivo: str | None
    ultimo_contato_em: datetime | None = None
    ultima_resposta_em: datetime | None = None


class Coluna(BaseModel):
    etapa: str
    nome: str
    total: int
    valor_cents: int
    cards: list[Card]


class Funil(BaseModel):
    colunas: list[Coluna]
    ligado_ao_agente: bool


class Item(BaseModel):
    id: str
    nome: str


class Servico(Item):
    valor_cents: int


class FunilOpcoes(BaseModel):
    etapas: list[Item]
    servicos: list[Servico]
    motivos: list[str]
    responsaveis: list[Item]
    numeros: list[Item]
    ordens: list[Item]


class Mensagem(BaseModel):
    id: int
    direcao: str
    autor: str
    texto: str | None
    instancia: str | None
    criado_em: datetime
    usuario: str | None = None


class Evento(BaseModel):
    de: str | None
    para: str
    autor: str
    criado_em: datetime


class Nota(BaseModel):
    id: int
    autor: str
    texto: str
    criado_em: datetime


class NovaNota(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)


class CardFicha(Card):
    telefone: str | None
    resumo: str | None
    mensagens: list[Mensagem]
    conversa_disponivel: bool
    pode_responder: bool = False
    opt_out: bool = False
    historico: list[Evento]
    notas: list[Nota]


class NovaMensagem(BaseModel):
    texto: str = Field(min_length=1, max_length=whatsapp.MAX_TEXTO)


class LigaIA(BaseModel):
    ligada: bool


class NegocioAtualiza(BaseModel):
    etapa: str | None = None
    valor_cents: int | None = None
    servico: str | None = None
    responsavel_id: uuid.UUID | None = None
    perdido_motivo: str | None = None
    proxima_acao: str | None = None
    proxima_acao_em: datetime | None = None


def ve_tudo(u: User) -> bool:
    """Só o administrador vê tudo; gestor vê os dele e os da equipe, vendedor só os dele."""
    return contas.permitidos(u) is None


def _visiveis(stmt: SelectOfScalar[Negocio], u: User) -> SelectOfScalar[Negocio]:
    """Cards da conta do usuário; vendedor só vê os dele (responsável ou número dele) e o gestor
    também os dos vendedores que ele gerencia."""
    stmt = stmt.where(Negocio.conta_id == u.conta_id)
    if ve_tudo(u):
        return stmt
    return stmt.where(
        or_(
            col(Negocio.responsavel_id).in_(contas.pessoas(u) or [u.id]),
            col(Negocio.instancia).in_(contas.permitidos(u) or [""]),
        )
    )


def _numero(instancia: str | None) -> str | None:
    if not instancia:
        return None
    m = re.search(r"(\d{4})\D*$", instancia)
    return m.group(1) if m else instancia


def _dias(desde: datetime | None, agora: datetime) -> int | None:
    if not desde:
        return None
    return max(0, (agora - desde).days)


def _card(n: Negocio, nomes: dict[Any, str], agora: datetime) -> Card:
    sem_resposta = None
    if n.etapa not in etapas.FECHADAS and n.etapa != "fila" and n.ultimo_contato_em:
        if not n.ultima_resposta_em or n.ultima_resposta_em < n.ultimo_contato_em:
            sem_resposta = _dias(n.ultimo_contato_em, agora)
    return Card(
        id=n.id or 0,
        nome=n.nome,
        cnpj=n.cnpj,
        cidade=n.cidade,
        origem=n.origem,
        nota=n.nota,
        instancia=n.instancia,
        numero=_numero(n.instancia),
        responsavel_id=n.responsavel_id,
        responsavel=nomes.get(n.responsavel_id),
        etapa=n.etapa,
        valor_cents=n.valor_cents,
        servico=n.servico,
        dias_na_etapa=_dias(n.etapa_desde, agora) or 0,
        dias_sem_resposta=sem_resposta,
        ia_pausada=n.ia_pausada,
        proxima_acao=n.proxima_acao,
        proxima_acao_em=n.proxima_acao_em,
        proxima_acao_origem=n.proxima_acao_origem,
        perdido_motivo=n.perdido_motivo,
        ultimo_contato_em=n.ultimo_contato_em,
        ultima_resposta_em=n.ultima_resposta_em,
    )


# Ordem dos cards dentro de cada coluna. "recente" (padrão): último contato do disparo primeiro.
ORDENS: dict[str, str] = {
    "recente": "Contato mais recente",
    "antigo": "Contato mais antigo",
    "resposta": "Resposta mais recente",
    "nota": "Maior nota",
    "parado": "Mais tempo na etapa",
    "nome": "Nome (A-Z)",
}

_NUNCA = datetime.min.replace(tzinfo=timezone.utc)


def _ts(d: datetime | None) -> float:
    return (d or _NUNCA).timestamp()


def _chave_ordem(ordem: str) -> Callable[[Card], Any]:
    def contato(c: Card) -> tuple[Any, ...]:
        return (c.ultimo_contato_em is None, -_ts(c.ultimo_contato_em), -(c.nota or 0))

    def antigo(c: Card) -> tuple[Any, ...]:
        return (c.ultimo_contato_em is None, _ts(c.ultimo_contato_em), -(c.nota or 0))

    def resposta(c: Card) -> tuple[Any, ...]:
        return (
            c.ultima_resposta_em is None,
            -_ts(c.ultima_resposta_em),
            -_ts(c.ultimo_contato_em),
        )

    def nota(c: Card) -> tuple[Any, ...]:
        return (-(c.nota or 0), -c.dias_na_etapa)

    def parado(c: Card) -> tuple[Any, ...]:
        return (-c.dias_na_etapa, -(c.nota or 0))

    def nome(c: Card) -> tuple[Any, ...]:
        return (c.nome.casefold(),)

    return {
        "antigo": antigo,
        "resposta": resposta,
        "nota": nota,
        "parado": parado,
        "nome": nome,
    }.get(ordem, contato)


def ordenar(cards: list[Card], ordem: str) -> list[Card]:
    """Ordena os cards de uma coluna. Quem não tem a data (ex.: "Na fila") vai para o fim, por nota."""
    return sorted(cards, key=_chave_ordem(ordem))


def _nomes(session: SessionDep) -> dict[Any, str]:
    return {
        u.id: (u.full_name or u.email.split("@")[0])
        for u in session.exec(select(User)).all()
    }


def _rotulos_numeros(session: SessionDep, conta_id: int) -> dict[str, str]:
    """Instância -> "7187 · Fabiano" (sdr_instancias do agente, mais as que já aparecem no funil),
    só os números da conta."""
    numeros: dict[str, str] = {}
    eng = repo._engine_agente()
    if eng:
        try:
            with eng.connect() as c:
                for r in c.execute(
                    text(
                        "SELECT instancia, responsavel_nome FROM sdr_instancias ORDER BY instancia"
                    )
                ):
                    numeros[r.instancia] = (
                        f"{_numero(r.instancia)} · {r.responsavel_nome}"
                        if r.responsavel_nome
                        else (_numero(r.instancia) or r.instancia)
                    )
        except Exception:
            pass
    for (inst,) in session.execute(
        select(Negocio.instancia).where(Negocio.conta_id == conta_id).distinct()
    ).all():
        if inst and inst not in numeros:
            numeros[inst] = _numero(inst) or inst
    m = contas.mapa(session)
    return {k: v for k, v in numeros.items() if contas.do_numero(m, k) == conta_id}


def _responsaveis_possiveis(u: User) -> set[uuid.UUID] | None:
    """Quem aparece no campo Responsável (filtro e card). None = todos da conta (administrador).
    Gestor: ele e a equipe. Vendedor: ele e o gestor dele (para passar o lead para cima)."""
    pessoas = contas.pessoas(u)
    if pessoas is None:
        return None
    if u.gestor_id:
        pessoas.append(u.gestor_id)
    return set(pessoas)


@router.get("/opcoes", response_model=FunilOpcoes)
def opcoes(session: SessionDep, u: CurrentUser) -> Any:
    numeros = _rotulos_numeros(session, u.conta_id)
    users = session.exec(
        select(User).where(User.is_active, User.conta_id == u.conta_id)
    ).all()
    quem = _responsaveis_possiveis(u)
    if quem is not None:
        users = [x for x in users if x.id in quem]
    return FunilOpcoes(
        etapas=[Item(id=e, nome=n) for e, n in etapas.ETAPAS],
        servicos=[Servico(id=s, nome=n, valor_cents=v) for s, n, v in etapas.SERVICOS],
        motivos=etapas.MOTIVOS_PERDA,
        responsaveis=sorted(
            [
                Item(id=str(u.id), nome=u.full_name or u.email.split("@")[0])
                for u in users
            ],
            key=lambda i: i.nome,
        ),
        numeros=[Item(id=k, nome=numeros[k]) for k in contas.so_permitidos(u, numeros)],
        ordens=[Item(id=k, nome=v) for k, v in ORDENS.items()],
    )


# ---------- Desempenho por número (banco do agente, sdr_mensagens) ----------
SP = ZoneInfo("America/Sao_Paulo")
MSGS_POR_ABORDAGEM = 2

# Uma linha por (número, dia), por número, por dia e o total, num passo só.
# Empresas = leads distintos que receberam o disparo; abordagens = registros do disparo (o n8n grava
# um por abordagem, e cada abordagem manda MSGS_POR_ABORDAGEM mensagens no WhatsApp);
# respostas = leads distintos que escreveram. A instância da resposta cai para a do lead se faltar.
_SQL_DESEMPENHO = """
WITH m AS (
  SELECT coalesce(m.instancia, l.instancia, '') AS instancia,
         (m.criado_em AT TIME ZONE 'America/Sao_Paulo')::date AS dia,
         m.lead_id, m.autor, m.criado_em
    FROM sdr_mensagens m
    LEFT JOIN sdr_leads l ON l.id = m.lead_id
   WHERE m.criado_em >= (CAST(:inicio AS date) AT TIME ZONE 'America/Sao_Paulo')
     AND m.autor IN ('disparo', 'lead')
)
SELECT instancia, dia, GROUPING(instancia) AS sem_inst, GROUPING(dia) AS sem_dia,
       count(DISTINCT lead_id) FILTER (WHERE autor = 'disparo') AS empresas,
       count(*) FILTER (WHERE autor = 'disparo') AS abordagens,
       count(DISTINCT lead_id) FILTER (WHERE autor = 'lead') AS respostas,
       max(criado_em) FILTER (WHERE autor = 'disparo') AS ultimo_envio
  FROM m
 WHERE (CAST(:todas AS boolean) OR instancia = ANY(:inst))
   AND NOT instancia = ANY(:fora)
 GROUP BY GROUPING SETS ((instancia, dia), (instancia), (dia), ())
"""


class Contagem(BaseModel):
    empresas: int
    mensagens: int
    respostas: int


class DiaDesempenho(Contagem):
    dia: date


class NumeroDesempenho(Contagem):
    instancia: str
    nome: str
    hoje: Contagem
    ultimo_envio: datetime | None


class Desempenho(BaseModel):
    disponivel: bool
    dias: int
    total: Contagem
    hoje: Contagem
    numeros: list[NumeroDesempenho]
    por_dia: list[DiaDesempenho]


def desempenho_do_agente(
    instancias: list[str] | None,
    dias: int,
    hoje: date,
    excluir: list[str] | None = None,
) -> list[dict[str, Any]] | None:
    """Linhas cruas do agente (ver _SQL_DESEMPENHO). None se o CRM não estiver ligado ao agente.
    `instancias` None = todas, menos as de `excluir` (números de outras contas)."""
    eng = repo._engine_agente()
    if not eng:
        return None
    inicio = hoje - timedelta(days=dias - 1)
    with eng.connect() as c:
        return [
            dict(r._mapping)
            for r in c.execute(
                text(_SQL_DESEMPENHO),
                {
                    "inicio": inicio,
                    "todas": instancias is None,
                    "inst": instancias or [],
                    "fora": excluir or [],
                },
            )
        ]


def montar_desempenho(
    linhas: list[dict[str, Any]], rotulos: dict[str, str], dias: int, hoje: date
) -> Desempenho:
    def cont(r: dict[str, Any] | None) -> Contagem:
        if not r:
            return Contagem(empresas=0, mensagens=0, respostas=0)
        return Contagem(
            empresas=r["empresas"],
            mensagens=r["abordagens"] * MSGS_POR_ABORDAGEM,
            respostas=r["respostas"],
        )

    por_inst_dia: dict[tuple[str, date], dict[str, Any]] = {}
    por_inst: dict[str, dict[str, Any]] = {}
    por_dia: dict[date, dict[str, Any]] = {}
    total: dict[str, Any] | None = None
    for r in linhas:
        if r["sem_inst"] and r["sem_dia"]:
            total = r
        elif r["sem_inst"]:
            por_dia[r["dia"]] = r
        elif r["sem_dia"]:
            por_inst[r["instancia"]] = r
        else:
            por_inst_dia[(r["instancia"], r["dia"])] = r
    numeros = [
        NumeroDesempenho(
            instancia=inst,
            nome=rotulos.get(inst) or _numero(inst) or "Sem número",
            hoje=cont(por_inst_dia.get((inst, hoje))),
            ultimo_envio=r["ultimo_envio"],
            **cont(r).model_dump(),
        )
        for inst, r in por_inst.items()
    ]
    numeros.sort(key=lambda n: (-n.hoje.empresas, -n.empresas, n.nome))
    return Desempenho(
        disponivel=True,
        dias=dias,
        total=cont(total),
        hoje=cont(por_dia.get(hoje)),
        numeros=numeros,
        por_dia=[
            DiaDesempenho(dia=d, **cont(por_dia.get(d)).model_dump())
            for d in (hoje - timedelta(days=i) for i in range(dias))
        ],
    )


@router.get("/desempenho", response_model=Desempenho)
def desempenho(
    session: SessionDep,
    u: CurrentUser,
    instancia: str | None = None,
    dias: int = Query(default=14, ge=1, le=90),
) -> Any:
    """Por número de WhatsApp: empresas abordadas, mensagens do disparo e respostas, por dia (Brasília).
    O vendedor só vê os números dele."""
    hoje = datetime.now(SP).date()
    instancias, excluir = contas.visiveis(session, u, ve_tudo(u))
    if instancia is not None:
        if (instancias is not None and instancia not in instancias) or (
            excluir and instancia in excluir
        ):
            instancias = []
        else:
            instancias = [instancia]
    vazio = montar_desempenho([], {}, dias, hoje)
    try:
        linhas = desempenho_do_agente(instancias, dias, hoje, excluir)
    except Exception:
        linhas = None
    if linhas is None:
        vazio.disponivel = False
        return vazio
    return montar_desempenho(linhas, _rotulos_numeros(session, u.conta_id), dias, hoje)


@router.get("/", response_model=Funil)
def funil(
    session: SessionDep,
    u: CurrentUser,
    responsavel_id: uuid.UUID | None = None,
    instancia: str | None = None,
    origem: str | None = None,
    parados: bool = False,
    busca: str = Query(default="", max_length=100),
    ordem: str = Query(default="recente", max_length=20),
    limites: str = Query(
        default="", max_length=300, description='ex.: "contatado:60,respondeu:40"'
    ),
) -> Any:
    sincronia.sincronizar(session)
    limite: dict[str, int] = {}
    for parte in limites.split(","):
        e, _, n = parte.partition(":")
        if e in etapas.NOMES and n.isdigit():
            limite[e] = min(int(n), MAX_COLUNA)
    stmt = _visiveis(select(Negocio), u)
    if responsavel_id:
        stmt = stmt.where(Negocio.responsavel_id == responsavel_id)
    if instancia:
        stmt = stmt.where(Negocio.instancia == instancia)
    if origem:
        stmt = stmt.where(Negocio.origem == origem)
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
    agora = datetime.now(timezone.utc)
    nomes = _nomes(session)
    cards = [_card(n, nomes, agora) for n in session.exec(stmt).all()]
    if parados:
        cards = [
            c
            for c in cards
            if c.etapa not in etapas.FECHADAS
            and (
                c.dias_na_etapa >= etapas.DIAS_ALERTA
                or (c.dias_sem_resposta or 0) >= etapas.DIAS_ALERTA
            )
        ]
    colunas = []
    for e, nome in etapas.ETAPAS:
        da = ordenar([c for c in cards if c.etapa == e], ordem)
        colunas.append(
            Coluna(
                etapa=e,
                nome=nome,
                total=len(da),
                valor_cents=sum(c.valor_cents or 0 for c in da),
                cards=da[: limite.get(e, POR_COLUNA)],
            )
        )
    return Funil(colunas=colunas, ligado_ao_agente=repo._engine_agente() is not None)


def _meu(session: SessionDep, u: User, negocio_id: int) -> Negocio:
    n = session.exec(
        _visiveis(select(Negocio).where(Negocio.id == negocio_id), u)
    ).first()
    if not n:
        raise HTTPException(status_code=404, detail="Card não encontrado.")
    return n


def _ficha(session: SessionDep, n: Negocio) -> CardFicha:
    agora = datetime.now(timezone.utc)
    try:
        conv = sincronia.conversa(n.chave)
    except Exception:
        conv = None
    hist = session.exec(
        select(NegocioHistorico)
        .where(NegocioHistorico.negocio_id == n.id)
        .order_by(col(NegocioHistorico.id))
    ).all()
    notas = session.exec(
        select(NegocioNota)
        .where(NegocioNota.negocio_id == n.id)
        .order_by(col(NegocioNota.id).desc())
    ).all()
    c = _card(n, _nomes(session), agora)
    if conv and conv.get("no_agente"):
        c.ia_pausada = bool(conv.get("ia_pausada"))
    return CardFicha(
        **c.model_dump(),
        telefone=n.telefone,
        resumo=(conv or {}).get("resumo"),
        mensagens=[Mensagem(**m) for m in (conv or {}).get("mensagens", [])],
        conversa_disponivel=conv is not None,
        pode_responder=bool(conv and conv.get("no_agente") and not conv.get("opt_out")),
        opt_out=bool(conv and conv.get("opt_out")),
        historico=[
            Evento(de=h.de, para=h.para, autor=h.autor, criado_em=h.criado_em)
            for h in hist
        ],
        notas=[
            Nota(id=x.id or 0, autor=x.autor, texto=x.texto, criado_em=x.criado_em)
            for x in notas
        ],
    )


@router.get("/{negocio_id}", response_model=CardFicha)
def ficha(session: SessionDep, u: CurrentUser, negocio_id: int) -> Any:
    """O card com a conversa do WhatsApp (banco do agente), o resumo da IA, o histórico e as notas."""
    return _ficha(session, _meu(session, u, negocio_id))


@router.post("/{negocio_id}/notas", response_model=CardFicha)
def nova_nota(
    session: SessionDep, u: CurrentUser, negocio_id: int, nota: NovaNota
) -> Any:
    n = _meu(session, u, negocio_id)
    session.add(
        NegocioNota(
            negocio_id=n.id or 0, autor=u.full_name or u.email, texto=nota.texto.strip()
        )
    )
    session.commit()
    return _ficha(session, n)


def _erro(e: whatsapp.ErroConversa) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.post("/{negocio_id}/mensagens", response_model=CardFicha)
def responder(
    session: SessionDep, u: CurrentUser, negocio_id: int, msg: NovaMensagem
) -> Any:
    """O vendedor responde o lead pelo número do card (Evolution). A IA fica pausada."""
    n = _meu(session, u, negocio_id)
    try:
        whatsapp.responder(n.chave, msg.texto, u.full_name or u.email.split("@")[0])
    except whatsapp.ErroConversa as e:
        raise _erro(e) from e
    n.ia_pausada = True
    if n.responsavel_id is None:
        n.responsavel_id = u.id
    n.atualizado_em = datetime.now(timezone.utc)
    session.add(n)
    session.commit()
    return _ficha(session, n)


@router.post("/{negocio_id}/ia", response_model=CardFicha)
def ligar_ia(
    session: SessionDep, u: CurrentUser, negocio_id: int, dados: LigaIA
) -> Any:
    """Assumir a conversa (ligada=false, pausa a IA) ou devolver para a IA (ligada=true)."""
    n = _meu(session, u, negocio_id)
    try:
        whatsapp.ligar_ia(n.chave, dados.ligada)
    except whatsapp.ErroConversa as e:
        raise _erro(e) from e
    n.ia_pausada = not dados.ligada
    if not dados.ligada and n.responsavel_id is None:
        n.responsavel_id = u.id
    n.atualizado_em = datetime.now(timezone.utc)
    session.add(n)
    session.commit()
    return _ficha(session, n)


def _muda_follow_up(n: Negocio, d: dict[str, Any]) -> None:
    """Próxima ação (follow-up) mudada à mão: data nova volta a lembrar; sem data, sai da agenda."""
    antes = (n.proxima_acao, n.proxima_acao_em)
    for campo in ("proxima_acao", "proxima_acao_em"):
        if campo in d:
            setattr(n, campo, d[campo])
    if (n.proxima_acao, n.proxima_acao_em) == antes:
        return
    n.proxima_acao_origem = "manual" if (n.proxima_acao or n.proxima_acao_em) else None
    if n.proxima_acao_em != antes[1]:
        n.proxima_acao_avisado_em = None


class FollowUpFeito(BaseModel):
    """Concluir o follow-up e, se quiser, já marcar o próximo."""

    proxima_acao: str | None = Field(default=None, max_length=255)
    proxima_acao_em: datetime | None = None


@router.post("/{negocio_id}/follow-up/feito", response_model=Card)
def follow_up_feito(
    session: SessionDep, u: CurrentUser, negocio_id: int, dados: FollowUpFeito
) -> Any:
    """Follow-up feito: vira nota no card; com data, o próximo já entra na agenda."""
    n = _meu(session, u, negocio_id)
    agora = datetime.now(timezone.utc)
    followup.concluir(session, n, u.full_name or u.email)
    if dados.proxima_acao_em or (dados.proxima_acao or "").strip():
        _muda_follow_up(
            n,
            {
                "proxima_acao": (dados.proxima_acao or "").strip() or None,
                "proxima_acao_em": dados.proxima_acao_em,
            },
        )
    n.atualizado_em = agora
    session.add(n)
    session.commit()
    session.refresh(n)
    return _card(n, _nomes(session), agora)


@router.patch("/{negocio_id}", response_model=Card)
def atualizar(
    session: SessionDep, u: CurrentUser, negocio_id: int, dados: NegocioAtualiza
) -> Any:
    n = session.exec(
        _visiveis(select(Negocio).where(Negocio.id == negocio_id), u)
    ).first()
    if not n:
        raise HTTPException(status_code=404, detail="Card não encontrado.")
    d = dados.model_dump(exclude_unset=True)
    agora = datetime.now(timezone.utc)
    if "etapa" in d and d["etapa"] is not None and d["etapa"] != n.etapa:
        nova = d["etapa"]
        if nova not in etapas.NOMES:
            raise HTTPException(status_code=422, detail="Etapa inválida.")
        if nova == "perdido" and not (d.get("perdido_motivo") or n.perdido_motivo):
            raise HTTPException(status_code=422, detail="Escolha o motivo da perda.")
        session.add(
            NegocioHistorico(
                negocio_id=n.id, de=n.etapa, para=nova, autor=u.full_name or u.email
            )
        )
        n.etapa, n.etapa_desde, n.movido_manual = nova, agora, True
        if nova != "perdido":
            n.perdido_motivo = None
    if "servico" in d:
        if d["servico"] and d["servico"] not in etapas.VALOR_SERVICO:
            raise HTTPException(status_code=422, detail="Serviço inválido.")
        n.servico = d["servico"]
        if d["servico"] and "valor_cents" not in d and not n.valor_cents:
            n.valor_cents = etapas.VALOR_SERVICO[d["servico"]] or None
    if "valor_cents" in d:
        if d["valor_cents"] is not None and d["valor_cents"] < 0:
            raise HTTPException(status_code=422, detail="Valor inválido.")
        n.valor_cents = d["valor_cents"]
    if "responsavel_id" in d:
        resp = session.get(User, d["responsavel_id"]) if d["responsavel_id"] else None
        if d["responsavel_id"] and (not resp or resp.conta_id != n.conta_id):
            raise HTTPException(status_code=422, detail="Responsável não encontrado.")
        quem = _responsaveis_possiveis(u)
        if (
            resp
            and quem is not None
            and resp.id not in quem
            and resp.id != n.responsavel_id
        ):
            raise HTTPException(
                status_code=403, detail="Você não pode passar o lead para essa pessoa."
            )
        n.responsavel_id = d["responsavel_id"]
    if "perdido_motivo" in d and n.etapa == "perdido":
        n.perdido_motivo = d["perdido_motivo"] or n.perdido_motivo
    _muda_follow_up(n, d)
    n.atualizado_em = agora
    session.add(n)
    session.commit()
    session.refresh(n)
    return _card(n, _nomes(session), agora)
