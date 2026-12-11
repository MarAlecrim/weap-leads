"""Contas do Clientto (cada cliente) e os números de WhatsApp de cada uma. Só o administrador da WEAP
mexe aqui; qualquer usuário vê o nome da própria conta."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import col, func, select

from app import creditos, planos, termos
from app.api.deps import (
    CurrentUser,
    SessionDep,
    get_current_active_superuser,
    get_current_weap_admin,
)
from app.leads import repo
from app.models import CONTA_WEAP, Aceite, Conta, ContaNumero, User

router = APIRouter(prefix="/contas", tags=["contas"])


class Roteiro(BaseModel):
    """O que o agente de IA diz sobre a empresa nos números da conta."""

    ramo: str = Field(default="", max_length=200)
    descricao: str = Field(default="", max_length=1000)
    assunto: str = Field(default="", max_length=200)
    oferta: str = Field(default="", max_length=1000)
    regras: str = Field(default="", max_length=3000)


class ContaPublica(Roteiro):
    id: int
    nome: str
    ativo: bool
    numeros: list[str]
    usuarios: int
    leads_mes: int = 0
    usados_mes: int = 0
    plano: str = ""
    situacao: str = "ativa"
    # situação do roteiro no banco do agente: "gravado", "falta_sql", "sem_agente" ou "" (WEAP)
    agente: str = ""


class ContaDados(Roteiro):
    nome: str = Field(min_length=2, max_length=120)
    ativo: bool = True
    numeros: list[str] = []
    leads_mes: int = Field(default=0, ge=0)
    # plano dado à mão pela WEAP (sem Asaas); None = não mexe
    plano: str | None = None


class RoteiroDaConta(Roteiro):
    empresa: str
    agente: str = ""


class MinhaConta(BaseModel):
    id: int
    nome: str
    # créditos: leads_mes 0 = sem limite (cota do ciclo, do plano ou dada à mão)
    leads_mes: int = 0
    usados_mes: int = 0
    avulsos: int = 0  # créditos de pacotes avulsos e cortesias ainda válidos
    ciclo_fim: str = ""
    # o usuário ainda precisa aceitar a versão atual dos termos de uso
    termos_pendente: bool = False
    plano: str = ""
    plano_nome: str = ""
    situacao: str = "ativa"
    teste_ate: str = ""
    # recursos que o plano libera (funil, campanhas, disparo, agente, roteiro_proprio...)
    recursos: list[str] = []


class Termos(BaseModel):
    versao: str
    texto: str


CAMPOS_ROTEIRO = ("ramo", "descricao", "assunto", "oferta", "regras")


def _roteiro(c: Conta) -> dict[str, str]:
    return {k: getattr(c, k) for k in CAMPOS_ROTEIRO}


def _numeros(session: SessionDep, conta_id: int | None) -> list[str]:
    return list(
        session.exec(
            select(ContaNumero.instancia)
            .where(ContaNumero.conta_id == conta_id)
            .order_by(ContaNumero.instancia)
        ).all()
    )


def _grava_no_agente(session: SessionDep, c: Conta) -> str:
    """Leva o roteiro e os números da conta para o banco do agente (o n8n lê de lá)."""
    if c.id == CONTA_WEAP:
        return ""
    try:
        ok = repo.gravar_conta_no_agente(
            {"id": c.id, "nome": c.nome, **_roteiro(c)}, _numeros(session, c.id)
        )
    except repo.SemRoteiroNoAgente:
        return "falta_sql"
    return "gravado" if ok else "sem_agente"


def _publica(session: SessionDep, c: Conta, agente: str = "") -> ContaPublica:
    numeros = _numeros(session, c.id)
    usuarios = session.exec(
        select(func.count()).select_from(User).where(User.conta_id == c.id)
    ).one()
    return ContaPublica(
        id=c.id or 0,
        nome=c.nome,
        ativo=c.ativo,
        numeros=numeros,
        usuarios=usuarios,
        agente=agente,
        leads_mes=planos.leads_do_ciclo(c),
        usados_mes=creditos.usados(session, c.id or 0),
        plano=c.plano,
        situacao=c.situacao,
        **_roteiro(c),
    )


def _salva(session: SessionDep, c: Conta, dados: ContaDados) -> ContaPublica:
    if c.id == CONTA_WEAP and not dados.ativo:
        raise HTTPException(
            status_code=422, detail="A conta da WEAP não pode ser desligada."
        )
    numeros = list(dict.fromkeys(n.strip() for n in dados.numeros if n.strip()))
    if c.id == CONTA_WEAP and numeros:
        raise HTTPException(
            status_code=422,
            detail="Os números da WEAP são todos os que não estão em outra conta.",
        )
    if numeros:
        outras = session.exec(
            select(ContaNumero).where(
                col(ContaNumero.instancia).in_(numeros), ContaNumero.conta_id != c.id
            )
        ).all()
        if outras:
            raise HTTPException(
                status_code=409,
                detail="Número já está em outra conta: "
                + ", ".join(o.instancia for o in outras),
            )
    c.nome, c.ativo = dados.nome.strip(), dados.ativo
    c.leads_mes = 0 if c.id == CONTA_WEAP else dados.leads_mes
    if dados.plano is not None and c.id != CONTA_WEAP and dados.plano != c.plano:
        if dados.plano and dados.plano not in planos.PLANOS:
            raise HTTPException(status_code=422, detail="Plano inválido.")
        c.plano = dados.plano
        if dados.plano and dados.plano != "teste" and not c.ciclo_inicio:
            c.ciclo_inicio = planos.hoje()
    for k in CAMPOS_ROTEIRO:
        setattr(c, k, getattr(dados, k).strip())
    session.add(c)
    session.flush()
    for velho in session.exec(
        select(ContaNumero).where(ContaNumero.conta_id == c.id)
    ).all():
        if velho.instancia not in numeros:
            session.delete(velho)
    ja = set(
        session.exec(
            select(ContaNumero.instancia).where(ContaNumero.conta_id == c.id)
        ).all()
    )
    for n in numeros:
        if n not in ja:
            session.add(ContaNumero(instancia=n, conta_id=c.id or 0))
    session.commit()
    session.refresh(c)
    return _publica(session, c, _grava_no_agente(session, c))


@router.get("/minha", response_model=MinhaConta)
def minha(session: SessionDep, u: CurrentUser) -> Any:
    """Conta de quem está logado, com os créditos do mês e se falta aceitar os termos."""
    c = session.get(Conta, u.conta_id)
    p = planos.plano(c)
    return MinhaConta(
        id=u.conta_id,
        nome=c.nome if c else "",
        leads_mes=planos.leads_do_ciclo(c),
        usados_mes=creditos.usados(session, u.conta_id),
        avulsos=creditos.saldo_avulso(session, u.conta_id),
        ciclo_fim=planos.fim_do_ciclo(c).isoformat() if c else "",
        termos_pendente=_termos_pendente(session, u),
        plano=c.plano if c else "",
        plano_nome=p.nome if p else "",
        situacao=c.situacao if c else "ativa",
        teste_ate=c.teste_ate.isoformat() if c and c.teste_ate else "",
        recursos=sorted(r for r in planos.TODOS if planos.tem(c, r)),
    )


def _termos_pendente(session: SessionDep, u: User) -> bool:
    if u.conta_id == CONTA_WEAP:
        return False
    return not session.exec(
        select(Aceite.id).where(
            Aceite.user_id == u.id,
            Aceite.documento == "termos",
            Aceite.versao == termos.VERSAO,
        )
    ).first()


@router.get("/termos", response_model=Termos)
def ler_termos() -> Any:
    """Texto dos termos de uso (versão atual). Público: a página /termos abre sem login."""
    return Termos(versao=termos.VERSAO, texto=termos.TEXTO)


@router.get("/privacidade", response_model=Termos)
def ler_privacidade() -> Any:
    """Texto da Política de Privacidade (versão atual). Público: /privacidade abre sem login."""
    return Termos(versao=termos.VERSAO, texto=termos.PRIVACIDADE)


@router.post("/termos/aceitar", response_model=MinhaConta)
def aceitar_termos(session: SessionDep, u: CurrentUser, versao: str) -> Any:
    """Registra o aceite dos termos pelo usuário logado."""
    if versao != termos.VERSAO:
        raise HTTPException(
            status_code=409, detail="Os termos mudaram. Recarregue a página."
        )
    if _termos_pendente(session, u):
        session.add(
            Aceite(
                user_id=u.id,
                conta_id=u.conta_id,
                documento="termos",
                versao=termos.VERSAO,
            )
        )
        session.commit()
    return minha(session, u)


@router.get("/minha/roteiro", response_model=RoteiroDaConta)
def meu_roteiro(
    session: SessionDep, u: Annotated[User, Depends(get_current_active_superuser)]
) -> Any:
    """Roteiro do agente da conta (administrador da conta)."""
    c = session.get(Conta, u.conta_id)
    if not c or c.id == CONTA_WEAP:
        raise HTTPException(status_code=404, detail="O roteiro da WEAP fica no n8n.")
    return RoteiroDaConta(empresa=c.nome, **_roteiro(c))


@router.put("/minha/roteiro", response_model=RoteiroDaConta)
def salvar_meu_roteiro(
    session: SessionDep,
    u: Annotated[User, Depends(get_current_active_superuser)],
    dados: Roteiro,
) -> Any:
    """Muda o que o agente de IA fala da empresa (administrador da conta)."""
    c = session.get(Conta, u.conta_id)
    if not c or c.id == CONTA_WEAP:
        raise HTTPException(status_code=404, detail="O roteiro da WEAP fica no n8n.")
    planos.exige(c, planos.ROTEIRO_PROPRIO)
    for k in CAMPOS_ROTEIRO:
        setattr(c, k, getattr(dados, k).strip())
    session.add(c)
    session.commit()
    session.refresh(c)
    return RoteiroDaConta(
        empresa=c.nome, agente=_grava_no_agente(session, c), **_roteiro(c)
    )


@router.get(
    "/",
    response_model=list[ContaPublica],
    dependencies=[Depends(get_current_weap_admin)],
)
def listar(session: SessionDep) -> Any:
    """Todas as contas, com números e quantos usuários (só administrador da WEAP)."""
    return [
        _publica(session, c)
        for c in session.exec(select(Conta).order_by(col(Conta.id))).all()
    ]


@router.post(
    "/",
    status_code=201,
    response_model=ContaPublica,
    dependencies=[Depends(get_current_weap_admin)],
)
def criar(session: SessionDep, dados: ContaDados) -> Any:
    """Cria a conta de um cliente (só administrador da WEAP)."""
    return _salva(session, Conta(nome=dados.nome), dados)


@router.put(
    "/{conta_id}",
    response_model=ContaPublica,
    dependencies=[Depends(get_current_weap_admin)],
)
def alterar(session: SessionDep, conta_id: int, dados: ContaDados) -> Any:
    """Muda nome, ligada/desligada e os números da conta (só administrador da WEAP)."""
    c = session.get(Conta, conta_id)
    if not c:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    return _salva(session, c, dados)
