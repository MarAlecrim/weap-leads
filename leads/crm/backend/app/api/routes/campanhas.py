"""Campanhas do disparo: público e região (filtros da busca), números, oferta, pausar e resultado.
Cada conta só vê e só mexe nas campanhas dela (ver app.leads.campanhas). Gestor com números e
vendedor só veem as campanhas que usam algum número deles (ou que eles criaram sem número) e só
marcam os números deles."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import contas, creditos, planos
from app.api.deps import CurrentUser, SessionDep, requer
from app.api.routes.leads import (
    PlanilhaPedido,
    _filtros_do_pedido,
    _instancias_da_conta,
    _registro,
)
from app.leads import campanhas, repo
from app.models import Conta

router = APIRouter(
    prefix="/campanhas", tags=["campanhas"], dependencies=[requer(planos.CAMPANHAS)]
)

# por vez, como o "Mandar para o disparo"
MAXIMO_POR_VEZ = repo.LIMITE_PLANILHA


class CampanhaDados(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    filtros: dict[str, Any] = {}
    instancias: list[str] = []
    oferta: str = Field(default="", max_length=2000)


class Campanha(CampanhaDados):
    id: int
    total: int
    situacao: str
    criado_por: str | None
    criado_em: datetime
    atualizado_em: datetime
    na_fila: int
    pausados: int
    enviados: int
    pulados: int
    responderam: int
    interessados: int
    descadastros: int


class Campanhas(BaseModel):
    disponivel: bool
    campanhas: list[Campanha]


class Quantidade(BaseModel):
    quantidade: int = Field(ge=1, le=MAXIMO_POR_VEZ)


class Enchimento(BaseModel):
    adicionados: int
    ja_no_disparo: int
    sem_whatsapp: int
    pedidos: int
    campanha: Campanha


def _erro(e: Exception) -> HTTPException:
    if isinstance(e, repo.SemBancoDoAgente):
        return HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    if isinstance(e, campanhas.SemCampanhas | campanhas.SemPermissao):
        return HTTPException(
            status_code=409,
            detail="O banco do disparo ainda não tem as campanhas (falta o SQL das campanhas).",
        )
    if isinstance(e, campanhas.SituacaoInvalida):
        return HTTPException(status_code=409, detail=str(e))
    raise e


def _limpa(session: SessionDep, u: CurrentUser, dados: CampanhaDados) -> dict[str, Any]:
    d = dados.model_dump()
    d["nome"] = d["nome"].strip()
    d["oferta"] = d["oferta"].strip()
    d["filtros"] = {k: v for k, v in d["filtros"].items() if v not in (None, "", [])}
    d["filtros"].pop("pagina", None)
    d["instancias"] = list(dict.fromkeys(i for i in d["instancias"] if i))
    _instancias_da_conta(
        session, u, d["instancias"]
    )  # só números da conta / do usuário
    _filtros_do_pedido(
        session, u, PlanilhaPedido(filtros=d["filtros"])
    )  # filtro válido
    return d


def ve_campanha(u: CurrentUser, c: dict[str, Any]) -> bool:
    """A campanha usa algum número do usuário (ou ele a criou ainda sem número)."""
    p = contas.permitidos(u)
    if p is None:
        return True
    if not c["instancias"]:
        return bool(c.get("criado_por")) and c["criado_por"] == u.email
    return any(i in p for i in c["instancias"])


def _da_conta(u: CurrentUser, campanha_id: int) -> dict[str, Any]:
    try:
        c = campanhas.obter(u.conta_id, campanha_id)
    except Exception as e:
        raise _erro(e)
    if not c or not ve_campanha(u, c):
        raise HTTPException(status_code=404, detail="Campanha não encontrada")
    return c


@router.get("/", response_model=Campanhas)
def listar(u: CurrentUser) -> Any:
    if not campanhas.disponivel():
        return Campanhas(disponivel=False, campanhas=[])
    try:
        return Campanhas(
            disponivel=True,
            campanhas=[
                Campanha(**c) for c in campanhas.listar(u.conta_id) if ve_campanha(u, c)
            ],
        )
    except Exception as e:
        raise _erro(e)


@router.get("/{campanha_id}", response_model=Campanha)
def obter(u: CurrentUser, campanha_id: int) -> Any:
    return _da_conta(u, campanha_id)


@router.post("/", response_model=Campanha)
def criar(session: SessionDep, u: CurrentUser, dados: CampanhaDados) -> Any:
    """Cria a campanha como rascunho. Os leads só entram na fila ao iniciar."""
    d = _limpa(session, u, dados)
    try:
        novo = campanhas.criar(u.conta_id, d, u.email)
    except Exception as e:
        raise _erro(e)
    return _da_conta(u, novo)


@router.put("/{campanha_id}", response_model=Campanha)
def alterar(
    session: SessionDep, u: CurrentUser, campanha_id: int, dados: CampanhaDados
) -> Any:
    p = contas.permitidos(u)
    antes: list[str] = []
    if p is not None:
        # a tela devolve também os números de outros vendedores que já estavam na campanha:
        # quem tem números atribuídos só mexe nos dele, os outros continuam como estavam
        antes = _da_conta(u, campanha_id)["instancias"]
        dados.instancias = contas.so_permitidos(u, dados.instancias)
        if not dados.instancias and any(i not in p for i in antes):
            raise HTTPException(
                status_code=422, detail="Deixe pelo menos um número seu na campanha."
            )
    d = _limpa(session, u, dados)
    if p is not None:
        d["instancias"] += [i for i in antes if i not in p and i not in d["instancias"]]
    try:
        if not campanhas.alterar(u.conta_id, campanha_id, d):
            raise HTTPException(status_code=404, detail="Campanha não encontrada")
    except HTTPException:
        raise
    except Exception as e:
        raise _erro(e)
    return _da_conta(u, campanha_id)


def por_na_fila(
    session: SessionDep,
    u: CurrentUser,
    c: dict[str, Any],
    linhas: list[dict[str, Any]],
    registro: dict[str, Any],
) -> dict[str, Any]:
    """Põe as linhas na fila com a campanha e os números dela, cobrando os créditos.
    Também é usado pelo "Mandar para o disparo" quando a pessoa escolhe uma campanha."""
    planos.exige(session.get(Conta, u.conta_id), planos.DISPARO)
    if c["situacao"] == "encerrada":
        raise HTTPException(status_code=409, detail="A campanha está encerrada.")
    if not c["instancias"]:
        raise HTTPException(
            status_code=422, detail="Escolha pelo menos um número para a campanha."
        )
    # quem tem números atribuídos põe os leads só nos números dele que estão na campanha
    minhas = contas.so_permitidos(u, c["instancias"])
    if not minhas:
        raise HTTPException(
            status_code=403, detail="Nenhum número desta campanha é seu."
        )
    instancias = _instancias_da_conta(session, u, minhas)
    candidatos = [r["cnpj"] for r in linhas if r["whatsapp"] and not r["no_disparo"]]
    creditos.confere(
        session, u.conta_id, len(creditos.a_pagar(session, u.conta_id, candidatos))
    )
    try:
        res = repo.mandar_para_fila(
            linhas,
            u.email,
            instancias,
            campanha_id=c["id"],
            pausado=c["situacao"] == "pausada",
        )
    except repo.SemEscolhaDeNumeros:
        raise HTTPException(
            status_code=409,
            detail="O banco do disparo ainda não aceita escolher os números.",
        )
    except repo.NumeroDesconhecido as e:
        raise HTTPException(status_code=422, detail=f"Número desconhecido: {e}")
    except Exception as e:
        raise _erro(e)
    cnpjs = res.pop("cnpjs")
    creditos.cobra(session, u, "disparo", cnpjs, registro | {"campanha": c["nome"]})
    campanhas.somar(c["id"], res["adicionados"])
    return res


def _leads_do_filtro(
    session: SessionDep, u: CurrentUser, c: dict[str, Any], quantidade: int
) -> list[dict[str, Any]]:
    """Os `quantidade` melhores leads do filtro da campanha que ainda não estão no disparo."""
    f = _filtros_do_pedido(session, u, PlanilhaPedido(filtros=c["filtros"]))
    linhas: list[dict[str, Any]] = []
    # sobra para quem já está no disparo (pulado depois de ler)
    limite = min(quantidade * 3 + 200, 20_000)
    for lote in repo.planilha_em_lotes(session, f, limite=limite, so_celular=True):
        linhas += [r for r in lote if r["whatsapp"] and not r["no_disparo"]]
        if len(linhas) >= quantidade:
            break
    return linhas[:quantidade]


def _encher(
    session: SessionDep, u: CurrentUser, campanha_id: int, quantidade: int
) -> Enchimento:
    c = _da_conta(u, campanha_id)
    linhas = _leads_do_filtro(session, u, c, quantidade)
    if not linhas:
        raise HTTPException(
            status_code=409,
            detail="O filtro da campanha não tem mais leads com WhatsApp fora do disparo.",
        )
    res = por_na_fila(
        session, u, c, linhas, _registro(PlanilhaPedido(filtros=c["filtros"]))
    )
    return Enchimento(
        **res, pedidos=quantidade, campanha=Campanha(**_da_conta(u, campanha_id))
    )


@router.post("/{campanha_id}/iniciar", response_model=Enchimento)
def iniciar(
    session: SessionDep, u: CurrentUser, campanha_id: int, q: Quantidade
) -> Any:
    """Põe na fila os melhores leads do filtro (até a quantidade) e a campanha começa a rodar.
    Gasta 1 crédito por lead, como o "Mandar para o disparo"."""
    c = _da_conta(u, campanha_id)
    if c["situacao"] != "rascunho":
        raise HTTPException(
            status_code=409, detail="A campanha já começou. Use Completar."
        )
    return _encher(session, u, campanha_id, q.quantidade)


@router.post("/{campanha_id}/completar", response_model=Enchimento)
def completar(
    session: SessionDep, u: CurrentUser, campanha_id: int, q: Quantidade
) -> Any:
    """Põe mais leads do mesmo filtro na campanha."""
    c = _da_conta(u, campanha_id)
    if c["situacao"] not in ("rodando", "pausada"):
        raise HTTPException(
            status_code=409,
            detail="Só dá para completar uma campanha rodando ou pausada.",
        )
    return _encher(session, u, campanha_id, q.quantidade)


def _muda(u: CurrentUser, campanha_id: int, acao: str) -> Campanha:
    _da_conta(u, campanha_id)  # existe e o usuário pode vê-la
    try:
        n = campanhas.mudar(u.conta_id, campanha_id, acao)
    except Exception as e:
        raise _erro(e)
    if n is None:
        raise HTTPException(status_code=404, detail="Campanha não encontrada")
    return Campanha(**_da_conta(u, campanha_id))


@router.post("/{campanha_id}/pausar", response_model=Campanha)
def pausar(u: CurrentUser, campanha_id: int) -> Any:
    """Os leads que esperam param de sair; os que já estão saindo terminam."""
    return _muda(u, campanha_id, "pausar")


@router.post("/{campanha_id}/retomar", response_model=Campanha)
def retomar(u: CurrentUser, campanha_id: int) -> Any:
    return _muda(u, campanha_id, "retomar")


@router.post("/{campanha_id}/encerrar", response_model=Campanha)
def encerrar(u: CurrentUser, campanha_id: int) -> Any:
    """Tira da fila os leads que ainda não saíram (voltam para a base). Não devolve créditos."""
    return _muda(u, campanha_id, "encerrar")
