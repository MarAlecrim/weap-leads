"""Conectar o WhatsApp pela tela: o administrador da conta (WEAP ou cliente) cria a instância na
Evolution, lê o QR code com o celular e o número entra sozinho na conta e no banco do agente."""

import logging
import secrets
from collections.abc import Callable
from typing import Annotated, Any, TypeVar

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import select

from app import contas, planos
from app.api.deps import SessionDep, e_admin_weap, get_current_active_superuser
from app.api.routes.contas import _grava_no_agente
from app.api.routes.leads import _fone, _salva
from app.leads import evolution, repo
from app.models import (
    CONTA_WEAP,
    Aceite,
    Conta,
    ContaNumero,
    User,
    WhatsappPendente,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])
Admin = Annotated[User, Depends(get_current_active_superuser)]
T = TypeVar("T")


class MeuNumero(BaseModel):
    instancia: str
    numero: str
    responsavel: str
    aviso: str
    # conectado, conectando, desconectado, não achado, aguardando (QR ainda não lido) ou "" (sem Evolution)
    estado: str
    pendente: bool = False
    # travas do disparo (só números de clientes): enviados hoje, limite de hoje e pausa automática
    enviados_hoje: int | None = None
    limite_hoje: int | None = None
    pausado: str = ""


class NovoNumero(BaseModel):
    responsavel: str = Field(min_length=2, max_length=120)
    aviso: str = Field(min_length=8, max_length=20)
    # aceite do aviso da tela: o número é da conta e o risco de bloqueio do WhatsApp é dela
    aceite: bool = False


class Conexao(BaseModel):
    instancia: str
    estado: str
    qr: str | None = None
    numero: str = ""


def _evolution(f: Callable[[], T]) -> T:
    """Chama a Evolution e traduz as falhas para uma mensagem que o usuário entende."""
    try:
        return f()
    except evolution.SemEvolution:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado à Evolution."
        )
    except httpx.HTTPError:
        log.exception("Falha na Evolution")
        raise HTTPException(
            status_code=502,
            detail="A Evolution não respondeu. Tente de novo em alguns segundos.",
        )


def _da_conta(session: SessionDep, u: User, instancia: str) -> WhatsappPendente | None:
    """Confere se o número é da conta de quem está logado. Devolve o pendente, se for um."""
    p = session.get(WhatsappPendente, instancia)
    if p:
        if p.conta_id != u.conta_id:
            raise HTTPException(status_code=404, detail="Número não encontrado.")
        return p
    if contas.do_numero(contas.mapa(session), instancia) != u.conta_id or not any(
        n["instancia"] == instancia for n in repo.numeros() or []
    ):
        raise HTTPException(status_code=404, detail="Número não encontrado.")
    return None


def _nome_novo(conta_id: int) -> str:
    sufixo = secrets.token_hex(3)
    return (
        f"Weap-{sufixo}" if conta_id == CONTA_WEAP else f"Clientto-{conta_id}-{sufixo}"
    )


def _conclui(session: SessionDep, p: WhatsappPendente) -> str:
    """QR code lido: grava o número no banco do agente e na conta, e tira dos pendentes."""
    numero = _evolution(lambda: evolution.numero_de(p.instancia))
    dados = {
        "instancia": p.instancia,
        "numero": numero,
        "responsavel": p.responsavel,
        "aviso": p.aviso,
        "cidade": "",
        "ativo": True,
        "ufs": [],
    }
    try:
        _salva(dados, novo=True)
    except HTTPException as e:
        # duas consultas ao mesmo tempo: a outra já gravou o número
        if e.status_code != 409 or "Já existe" not in str(e.detail):
            raise
    if p.conta_id != CONTA_WEAP:
        session.add(ContaNumero(instancia=p.instancia, conta_id=p.conta_id))
    session.delete(p)
    session.commit()
    c = session.get(Conta, p.conta_id)
    if c and c.id != CONTA_WEAP:
        _grava_no_agente(session, c)
    return numero


@router.get("/", response_model=list[MeuNumero])
def meus_numeros(session: SessionDep, u: Admin) -> Any:
    """Números de WhatsApp da conta, com a situação de cada um na Evolution."""
    m = contas.mapa(session)
    cx = evolution.conexoes()
    estados: dict[str, str] = cx["estados"] if cx["configurado"] else {}

    def situacao(i: str) -> str:
        return estados.get(i, "não achado") if cx["configurado"] else ""

    travas = repo.disparo_dos_clientes() if u.conta_id != CONTA_WEAP else {}
    out = []
    for n in repo.numeros() or []:
        if contas.do_numero(m, n["instancia"]) != u.conta_id:
            continue
        st = situacao(n["instancia"])
        t = travas.get(n["instancia"])
        out.append(
            MeuNumero(
                instancia=n["instancia"],
                numero=n["numero"],
                responsavel=n["responsavel"],
                aviso=n["aviso"],
                estado=st,
                enviados_hoje=t["enviados_hoje"] if t else None,
                limite_hoje=t["limite_hoje"] if t else None,
                pausado=t["pausado"] if t else "",
            )
        )
    for p in session.exec(
        select(WhatsappPendente).where(WhatsappPendente.conta_id == u.conta_id)
    ).all():
        out.append(
            MeuNumero(
                instancia=p.instancia,
                numero="",
                responsavel=p.responsavel,
                aviso=p.aviso,
                estado="aguardando",
                pendente=True,
            )
        )
    return out


@router.post("/", response_model=Conexao, status_code=201)
def conectar_numero(session: SessionDep, u: Admin, dados: NovoNumero) -> Any:
    """Cria a instância na Evolution (já com o webhook do agente) e devolve o QR code."""
    if not dados.aceite:
        raise HTTPException(
            status_code=422, detail="Leia e aceite o aviso sobre bloqueio do WhatsApp."
        )
    aviso = _fone(dados.aviso, "Celular de aviso")
    conta = session.get(Conta, u.conta_id)
    planos.exige(conta, planos.DISPARO)
    limite = planos.max_numeros(conta)
    if limite is not None:
        em_uso = len(contas.numeros(session, u.conta_id)) + len(
            session.exec(
                select(WhatsappPendente.instancia).where(
                    WhatsappPendente.conta_id == u.conta_id
                )
            ).all()
        )
        if em_uso >= limite:
            raise HTTPException(
                status_code=402,
                detail=f"Seu plano permite {limite} número(s) de WhatsApp. "
                "Compre um número extra em Assinatura ou desconecte um.",
            )
    if repo.numeros() is None:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    instancia = _nome_novo(u.conta_id)
    qr = _evolution(lambda: evolution.criar_instancia(instancia))
    session.add(
        WhatsappPendente(
            instancia=instancia,
            conta_id=u.conta_id,
            responsavel=dados.responsavel.strip(),
            aviso=aviso,
        )
    )
    session.add(
        Aceite(
            user_id=u.id,
            conta_id=u.conta_id,
            documento="aviso-whatsapp",
            versao="2026-11-30",
            detalhe=instancia,
        )
    )
    session.commit()
    return Conexao(instancia=instancia, estado="aguardando", qr=qr)


@router.get("/{instancia}/qr", response_model=Conexao)
def situacao_do_numero(session: SessionDep, u: Admin, instancia: str) -> Any:
    """Situação do número; se ainda não conectou, um QR code novo. A tela chama a cada poucos
    segundos: quando o celular lê o QR code, o número entra na conta."""
    p = _da_conta(session, u, instancia)
    st = _evolution(lambda: evolution.estado(instancia))
    if st == "conectado":
        numero = _conclui(session, p) if p else ""
        return Conexao(instancia=instancia, estado=st, numero=numero)
    qr = _evolution(lambda: evolution.qr_code(instancia))
    return Conexao(instancia=instancia, estado="aguardando" if p else st, qr=qr)


@router.post("/{instancia}/desconectar", response_model=Conexao)
def desconectar_numero(session: SessionDep, u: Admin, instancia: str) -> Any:
    """Desliga o WhatsApp do número na Evolution (o cadastro fica; dá para reconectar)."""
    if _da_conta(session, u, instancia):
        raise HTTPException(
            status_code=422, detail="Esse número ainda não foi conectado."
        )
    _evolution(lambda: evolution.desconectar(instancia))
    return Conexao(instancia=instancia, estado="desconectado")


@router.delete("/{instancia}", status_code=204)
def excluir_numero(session: SessionDep, u: Admin, instancia: str) -> None:
    """Número que ainda não leu o QR code: desiste dele. Número já cadastrado: apaga do disparo e do
    agente (sdr_instancias), da conta e da Evolution. O administrador da WEAP apaga o de qualquer
    conta; o histórico das conversas continua no banco do agente."""
    weap = e_admin_weap(u)
    if not (weap and session.get(WhatsappPendente, instancia) is None):
        p = _da_conta(session, u, instancia)
        if p:
            _evolution(lambda: evolution.apagar(instancia))
            session.delete(p)
            session.commit()
            return

    def apaga_na_evolution() -> None:
        try:
            evolution.apagar(instancia)
        except evolution.SemEvolution:
            pass  # sem Evolution ligada: apaga só o cadastro

    try:
        ok = _evolution(lambda: repo.apagar_numero(instancia, apaga_na_evolution))
    except repo.SemBancoDoAgente:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    except repo.SemPermissaoNosNumeros:
        raise HTTPException(
            status_code=409,
            detail="O banco do disparo ainda não deixa o CRM apagar números (falta o SQL de excluir número).",
        )
    if not ok:
        raise HTTPException(status_code=404, detail="Número não encontrado.")
    conta_id = contas.do_numero(contas.mapa(session), instancia)
    cn = session.get(ContaNumero, instancia)
    if cn:
        session.delete(cn)
        session.commit()
    c = session.get(Conta, conta_id)
    if c and c.id != CONTA_WEAP:
        _grava_no_agente(session, c)
