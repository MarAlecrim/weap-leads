"""Assinatura do Clientto: catálogo de planos, cadastro com teste grátis, aba Assinatura do
cliente, aviso (webhook) do Asaas e painel de cobrança da WEAP. A regra fica em app/assinatura.py."""

from datetime import timedelta
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlmodel import col, select

from app import asaas, assinatura, contas, creditos, planos
from app.api.deps import (
    SessionDep,
    get_current_active_superuser,
    get_current_weap_admin,
)
from app.core import security
from app.core.config import settings
from app.models import (
    CONTA_WEAP,
    Cobranca,
    Conta,
    ContaEvento,
    Token,
    User,
    WhatsappPendente,
)

router = APIRouter(prefix="/assinatura", tags=["assinatura"])
Admin = Annotated[User, Depends(get_current_active_superuser)]
AdminWeap = Annotated[User, Depends(get_current_weap_admin)]


# ---------- catálogo ----------
class PlanoPublico(BaseModel):
    codigo: str
    nome: str
    mensal_centavos: int
    anual_centavos: int
    leads: int
    usuarios: int
    numeros: int
    recursos: list[str]


class Catalogo(BaseModel):
    planos: list[PlanoPublico]
    pacotes: dict[int, int]
    implantacao_centavos: int
    numero_extra_centavos: int
    teste_dias: int
    teste_leads: int


@router.get("/planos", response_model=Catalogo)
def catalogo() -> Any:
    """Planos e preços (público: o site e a tela de cadastro usam)."""
    return Catalogo(
        planos=[
            PlanoPublico(
                codigo=p.codigo,
                nome=p.nome,
                mensal_centavos=p.mensal_centavos,
                anual_centavos=p.anual_centavos,
                leads=p.leads,
                usuarios=p.usuarios,
                numeros=p.numeros,
                recursos=sorted(p.recursos),
            )
            for p in (planos.PLANOS[k] for k in planos.ORDEM)
        ],
        pacotes=planos.PACOTES,
        implantacao_centavos=planos.IMPLANTACAO_CENTAVOS,
        numero_extra_centavos=planos.NUMERO_EXTRA_CENTAVOS,
        teste_dias=planos.TESTE_DIAS,
        teste_leads=planos.PLANOS["teste"].leads,
    )


# ---------- cadastro com teste grátis ----------
class Cadastro(BaseModel):
    nome: str = Field(min_length=2, max_length=255)
    empresa: str = Field(min_length=2, max_length=200)
    cnpj: str = Field(min_length=14, max_length=20)
    email: EmailStr
    celular: str = Field(min_length=10, max_length=20)
    senha: str = Field(min_length=8, max_length=128)
    aceite: bool = False
    captcha: str = ""


def _captcha_ok(token: str, ip: str | None) -> bool:
    if not settings.TURNSTILE_SECRET:
        return True
    try:
        r = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={
                "secret": settings.TURNSTILE_SECRET,
                "response": token,
                "remoteip": ip or "",
            },
            timeout=10,
        )
        return bool(r.json().get("success"))
    except (httpx.HTTPError, ValueError):
        return False


@router.post("/teste", response_model=Token, status_code=201)
def cadastro(session: SessionDep, dados: Cadastro, request: Request) -> Any:
    """Cria a conta com 7 dias de teste grátis (50 leads) e já devolve o acesso."""
    if not settings.TESTE_ABERTO:
        raise HTTPException(status_code=403, detail="Cadastro fechado no momento.")
    if not dados.aceite:
        raise HTTPException(status_code=422, detail="Aceite os termos de uso.")
    if not _captcha_ok(dados.captcha, request.client.host if request.client else None):
        raise HTTPException(status_code=422, detail="Confirme que você não é um robô.")
    c, u = assinatura.comeca_teste(
        session,
        nome=dados.nome,
        empresa=dados.empresa,
        cnpj=dados.cnpj,
        email=str(dados.email),
        celular=dados.celular,
        senha=dados.senha,
    )
    return Token(
        access_token=security.create_access_token(
            u.id, expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        )
    )


# ---------- aba Assinatura (administrador da conta) ----------
class Fatura(BaseModel):
    id: str
    tipo: str
    valor_centavos: int
    situacao: str
    vencimento: str | None
    pago_em: str | None
    link: str
    nota_link: str


class Estado(BaseModel):
    plano: str
    plano_nome: str
    situacao: str
    periodicidade: str
    preco_centavos: int
    teste_ate: str | None
    ciclo_inicio: str | None
    ciclo_fim: str
    cota: int
    usados: int
    avulsos: int
    usuarios: int
    usuarios_max: int | None
    numeros: int
    numeros_max: int | None
    numeros_extras: int
    plano_pendente: str
    plano_proximo: str
    plano_proximo_em: str | None
    cancelar_em: str | None
    atraso_desde: str | None
    cnpj: str
    razao_social: str
    email_cobranca: str
    celular: str
    faturas: list[Fatura]
    cobranca_ligada: bool


def _conta(session: SessionDep, u: User) -> Conta:
    c = session.get(Conta, u.conta_id)
    if not c or c.id == CONTA_WEAP:
        raise HTTPException(status_code=404, detail="A WEAP não tem assinatura.")
    return c


def _estado(session: SessionDep, c: Conta) -> Estado:
    faturas = session.exec(
        select(Cobranca)
        .where(Cobranca.conta_id == c.id)
        .order_by(
            col(Cobranca.vencimento).desc().nulls_last(), col(Cobranca.criado_em).desc()
        )
        .limit(60)
    ).all()
    pendentes = session.exec(
        select(WhatsappPendente.instancia).where(WhatsappPendente.conta_id == c.id)
    ).all()
    p = planos.plano(c)
    return Estado(
        plano=c.plano,
        plano_nome=p.nome if p else "",
        situacao=c.situacao,
        periodicidade=c.periodicidade,
        preco_centavos=c.preco_centavos,
        teste_ate=c.teste_ate.isoformat() if c.teste_ate else None,
        ciclo_inicio=c.ciclo_inicio.isoformat() if c.ciclo_inicio else None,
        ciclo_fim=planos.fim_do_ciclo(c).isoformat(),
        cota=planos.leads_do_ciclo(c),
        usados=creditos.usados(session, c.id or 0),
        avulsos=creditos.saldo_avulso(session, c.id or 0),
        usuarios=assinatura.usuarios_ativos(session, c.id or 0),
        usuarios_max=planos.max_usuarios(c),
        numeros=len(contas.numeros(session, c.id or 0)) + len(pendentes),
        numeros_max=planos.max_numeros(c),
        numeros_extras=c.numeros_extras,
        plano_pendente=c.plano_pendente,
        plano_proximo=c.plano_proximo,
        plano_proximo_em=c.plano_proximo_em.isoformat() if c.plano_proximo_em else None,
        cancelar_em=c.cancelar_em.isoformat() if c.cancelar_em else None,
        atraso_desde=c.atraso_desde.isoformat() if c.atraso_desde else None,
        cnpj=c.cnpj,
        razao_social=c.razao_social,
        email_cobranca=c.email_cobranca,
        celular=c.celular,
        faturas=[
            Fatura(
                id=f.id,
                tipo=f.tipo,
                valor_centavos=f.valor_centavos,
                situacao=f.situacao,
                vencimento=f.vencimento.isoformat() if f.vencimento else None,
                pago_em=f.pago_em.isoformat() if f.pago_em else None,
                link=f.link,
                nota_link=f.nota_link,
            )
            for f in faturas
        ],
        cobranca_ligada=asaas.ligado(),
    )


@router.get("/", response_model=Estado)
def estado(session: SessionDep, u: Admin) -> Any:
    """Plano, consumo, limites e faturas da conta."""
    return _estado(session, _conta(session, u))


class DadosCobranca(BaseModel):
    cnpj: str = Field(min_length=14, max_length=20)
    razao_social: str = Field(min_length=2, max_length=200)
    email_cobranca: EmailStr
    celular: str = Field(default="", max_length=20)


@router.put("/dados", response_model=Estado)
def salvar_dados(session: SessionDep, u: Admin, dados: DadosCobranca) -> Any:
    c = _conta(session, u)
    cnpj = assinatura.so_digitos(dados.cnpj)
    if len(cnpj) != 14:
        raise HTTPException(status_code=422, detail="CNPJ inválido.")
    outra = session.exec(
        select(Conta.id).where(Conta.cnpj == cnpj, Conta.id != c.id)
    ).first()
    if outra:
        raise HTTPException(status_code=409, detail="Este CNPJ já está em outra conta.")
    c.cnpj, c.razao_social = cnpj, dados.razao_social.strip()
    c.email_cobranca, c.celular = (
        str(dados.email_cobranca),
        assinatura.so_digitos(dados.celular),
    )
    if c.asaas_cliente:
        try:
            asaas.altera_cliente(
                c.asaas_cliente,
                name=c.razao_social,
                cpfCnpj=c.cnpj,
                email=c.email_cobranca,
                mobilePhone=c.celular[-11:] or None,
            )
        except asaas.AsaasErro as e:
            raise HTTPException(status_code=502, detail=str(e))
    assinatura.registra(session, c, "cliente", "Mudou os dados de cobrança.", u.email)
    session.add(c)
    session.commit()
    return _estado(session, c)


class Pedido(BaseModel):
    plano: str
    periodicidade: str = "mensal"
    numeros_extras: int = Field(default=0, ge=0, le=10)
    implantacao: bool = False
    forma: str = (
        "UNDEFINED"  # UNDEFINED (o cliente escolhe na fatura), PIX, BOLETO, CREDIT_CARD
    )


class Link(BaseModel):
    link: str = ""
    valor_centavos: int = 0
    vale_em: str | None = None
    mensagem: str = ""


def _asaas(f: Any) -> Any:
    try:
        return f()
    except asaas.AsaasErro as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/assinar", response_model=Link)
def assinar(session: SessionDep, u: Admin, pedido: Pedido) -> Any:
    """Cria a assinatura no Asaas. O plano vale quando a 1ª fatura for paga."""
    c = _conta(session, u)
    if pedido.forma not in ("UNDEFINED", "PIX", "BOLETO", "CREDIT_CARD"):
        raise HTTPException(status_code=422, detail="Forma de pagamento inválida.")
    link = _asaas(
        lambda: assinatura.assinar(
            session,
            c,
            u,
            plano=pedido.plano,
            periodicidade=pedido.periodicidade,
            extras=pedido.numeros_extras,
            implantacao=pedido.implantacao,
            forma=pedido.forma,
        )
    )
    return Link(link=link, mensagem="Pague a fatura para liberar o plano.")


class Troca(BaseModel):
    plano: str


@router.post("/plano", response_model=Link)
def trocar_plano(session: SessionDep, u: Admin, troca: Troca) -> Any:
    """Upgrade (diferença proporcional, libera ao pagar) ou downgrade (próximo ciclo)."""
    c = _conta(session, u)
    return Link(**_asaas(lambda: assinatura.trocar_plano(session, c, u, troca.plano)))


class Pacote(BaseModel):
    quantidade: int


@router.post("/pacote", response_model=Link)
def comprar_pacote(session: SessionDep, u: Admin, pacote: Pacote) -> Any:
    c = _conta(session, u)
    return Link(
        link=_asaas(lambda: assinatura.comprar_pacote(session, c, u, pacote.quantidade))
    )


class Numeros(BaseModel):
    quantidade: int = Field(default=1, ge=1, le=10)


@router.post("/numero", response_model=Link)
def comprar_numero(session: SessionDep, u: Admin, n: Numeros) -> Any:
    c = _conta(session, u)
    return Link(
        **_asaas(lambda: assinatura.comprar_numero(session, c, u, n.quantidade))
    )


class Cancelamento(BaseModel):
    motivo: str = Field(default="", max_length=500)


class Cancelado(BaseModel):
    funciona_ate: str
    reembolso_centavos: int


@router.post("/cancelar", response_model=Cancelado)
def cancelar(session: SessionDep, u: Admin, pedido: Cancelamento) -> Any:
    c = _conta(session, u)
    return Cancelado(
        **_asaas(lambda: assinatura.cancelar(session, c, u, pedido.motivo))
    )


# ---------- aviso do Asaas ----------
@router.post("/asaas/webhook")
async def webhook(
    request: Request,
    session: SessionDep,
    asaas_access_token: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    """Recebe os avisos do Asaas. Confere o token, grava (id único) e responde 200 logo;
    o que falhar fica para a rotina tentar de novo."""
    if not assinatura.token_ok(asaas_access_token):
        raise HTTPException(status_code=401, detail="Token inválido.")
    try:
        corpo = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Corpo inválido.")
    if not isinstance(corpo, dict):
        raise HTTPException(status_code=400, detail="Corpo inválido.")
    novo = assinatura.recebe(session, corpo)
    return {"recebido": True, "novo": novo}


# ---------- painel de cobrança da WEAP ----------
class ContaCobranca(BaseModel):
    id: int
    nome: str
    plano: str
    situacao: str
    periodicidade: str
    mrr_centavos: int
    preco_centavos: int
    ciclo_fim: str
    cota: int
    usados: int
    teste_ate: str | None
    cancelar_em: str | None
    atraso_desde: str | None
    cnpj: str
    implantacao_pendente: bool


class PainelCobranca(BaseModel):
    contas: list[ContaCobranca]
    mrr_centavos: int
    em_teste: int
    ativas: int
    atrasadas: int
    canceladas: int
    eventos_com_erro: int


@router.get("/admin", response_model=PainelCobranca)
def painel(session: SessionDep, _: AdminWeap) -> Any:
    from app.models import AsaasEvento

    lista = []
    for c in session.exec(
        select(Conta).where(Conta.id != CONTA_WEAP).order_by(col(Conta.id))
    ).all():
        imp = session.exec(
            select(Cobranca.id).where(
                Cobranca.conta_id == c.id,
                Cobranca.tipo == "implantacao",
                col(Cobranca.liberado_em).is_not(None),
            )
        ).first()
        lista.append(
            ContaCobranca(
                id=c.id or 0,
                nome=c.nome,
                plano=c.plano,
                situacao=c.situacao,
                periodicidade=c.periodicidade,
                mrr_centavos=assinatura.mrr_centavos(c),
                preco_centavos=c.preco_centavos,
                ciclo_fim=planos.fim_do_ciclo(c).isoformat(),
                cota=planos.leads_do_ciclo(c),
                usados=creditos.usados(session, c.id or 0),
                teste_ate=c.teste_ate.isoformat() if c.teste_ate else None,
                cancelar_em=c.cancelar_em.isoformat() if c.cancelar_em else None,
                atraso_desde=c.atraso_desde.isoformat() if c.atraso_desde else None,
                cnpj=c.cnpj,
                implantacao_pendente=bool(imp),
            )
        )
    erros = session.exec(
        select(AsaasEvento.id).where(
            col(AsaasEvento.processado_em).is_(None), AsaasEvento.erro != ""
        )
    ).all()
    return PainelCobranca(
        contas=lista,
        mrr_centavos=sum(x.mrr_centavos for x in lista),
        em_teste=sum(x.situacao == "teste" for x in lista),
        ativas=sum(x.situacao == "ativa" for x in lista),
        atrasadas=sum(
            x.situacao in ("atrasada", "restrita", "suspensa") for x in lista
        ),
        canceladas=sum(x.situacao == "cancelada" for x in lista),
        eventos_com_erro=len(erros),
    )


class Historico(BaseModel):
    quando: str
    origem: str
    quem: str
    texto: str


class FichaCobranca(BaseModel):
    estado: Estado
    historico: list[Historico]


@router.get("/admin/{conta_id}", response_model=FichaCobranca)
def ficha(session: SessionDep, _: AdminWeap, conta_id: int) -> Any:
    c = session.get(Conta, conta_id)
    if not c or c.id == CONTA_WEAP:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    hist = session.exec(
        select(ContaEvento)
        .where(ContaEvento.conta_id == c.id)
        .order_by(col(ContaEvento.criado_em).desc())
        .limit(200)
    ).all()
    return FichaCobranca(
        estado=_estado(session, c),
        historico=[
            Historico(
                quando=h.criado_em.isoformat(),
                origem=h.origem,
                quem=h.quem,
                texto=h.texto,
            )
            for h in hist
        ],
    )


class Acao(BaseModel):
    # cortesia (valor = leads), estender_teste (valor = dias), liberar (valor = dias de prazo
    # extra para uma conta atrasada), plano (plano = código, sem cobrar), reativar, cancelar
    acao: str
    valor: int = Field(default=0, ge=0, le=100_000)
    plano: str = ""


@router.post("/admin/{conta_id}", response_model=FichaCobranca)
def agir(session: SessionDep, u: AdminWeap, conta_id: int, a: Acao) -> Any:
    c = session.get(Conta, conta_id)
    if not c or c.id == CONTA_WEAP:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    if a.acao == "cortesia" and a.valor:
        assinatura.da_cortesia(session, c, u, a.valor)
    elif a.acao == "estender_teste" and a.valor:
        base = max(c.teste_ate or assinatura.agora(), assinatura.agora())
        c.teste_ate = base + timedelta(days=a.valor)
        if c.situacao == "teste_encerrado":
            c.situacao = "teste"
        assinatura.registra(
            session, c, "weap", f"Teste estendido em {a.valor} dias.", u.email
        )
    elif a.acao == "liberar" and a.valor and c.atraso_desde:
        c.atraso_desde = c.atraso_desde + timedelta(days=a.valor)
        c.situacao = "atrasada"
        assinatura.registra(
            session, c, "weap", f"Prazo do atraso estendido em {a.valor} dias.", u.email
        )
    elif a.acao == "plano" and a.plano in planos.PLANOS:
        c.plano = a.plano
        c.situacao = "teste" if a.plano == "teste" else "ativa"
        if a.plano != "teste" and not c.ciclo_inicio:
            c.ciclo_inicio = planos.hoje()
        c.atraso_desde = None
        assinatura.registra(
            session,
            c,
            "weap",
            f"Plano mudado à mão para {planos.PLANOS[a.plano].nome}.",
            u.email,
        )
    elif a.acao == "reativar":
        c.situacao, c.atraso_desde, c.cancelar_em = "ativa", None, None
        assinatura.registra(session, c, "weap", "Conta reativada à mão.", u.email)
    elif a.acao == "cancelar":
        if c.asaas_assinatura:
            _asaas(lambda: asaas.cancela_assinatura(c.asaas_assinatura))
        assinatura._encerra(session, c, f"Cancelada pela WEAP ({u.email}).")
    else:
        raise HTTPException(status_code=422, detail="Ação inválida.")
    session.add(c)
    session.commit()
    assinatura.trava_disparo(c)
    return ficha(session, u, conta_id)
