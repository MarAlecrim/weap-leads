import uuid
from datetime import date, datetime, timezone
from typing import Any

from pydantic import EmailStr, field_validator
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel


def get_datetime_utc() -> datetime:
    return datetime.now(timezone.utc)


def celular_whatsapp(v: str | None) -> str | None:
    """Celular para avisos: só dígitos com 55 na frente; vazio = sem celular."""
    d = "".join(c for c in (v or "") if c.isdigit())
    if not d:
        return None
    if len(d) in (10, 11):
        d = "55" + d
    if not (d.startswith("55") and len(d) in (12, 13)):
        raise ValueError("Celular inválido: use DDD + número, ex.: 41 99999-9999.")
    return d


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)
    # admin (vê e configura tudo), gestor (os seus e os da equipe dele) ou vendedor (só os seus)
    perfil: str = Field(default="vendedor", max_length=20)
    # instâncias da Evolution (números de WhatsApp) deste usuário, ex. "Weap-Fabiano-7187"
    numeros: list[str] = Field(
        default_factory=list,
        sa_column=Column(ARRAY(String), nullable=False, server_default="{}"),
    )
    # planilha da busca inteira, sem o limite de 3.000 e com quem não tem celular.
    # Só o administrador da WEAP liga.
    exporta_tudo: bool = False
    # celular que recebe no WhatsApp os lembretes de follow-up (só dígitos, com DDD)
    celular_aviso: str | None = Field(default=None, max_length=20)
    # gestor que gerencia este vendedor: o gestor vê os leads e os números da equipe dele
    gestor_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            Uuid, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )

    @field_validator("celular_aviso")
    @classmethod
    def _celular(cls, v: str | None) -> str | None:
        return celular_whatsapp(v)


# Conta 1 = a WEAP (dona do sistema). Cada cliente do Clientto tem a sua conta.
CONTA_WEAP = 1


PERFIS = {"admin": "Administrador", "gestor": "Gestor", "vendedor": "Vendedor"}


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)
    # só o administrador da WEAP escolhe a conta; os outros criam usuários na conta deles
    conta_id: int | None = None


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(UserBase):
    email: EmailStr | None = Field(default=None, max_length=255)  # type: ignore[assignment]
    password: str | None = Field(default=None, min_length=8, max_length=128)
    perfil: str | None = Field(default=None, max_length=20)  # type: ignore[assignment]
    numeros: list[str] | None = None  # type: ignore[assignment]
    exporta_tudo: bool | None = None  # type: ignore[assignment]
    conta_id: int | None = None


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)
    celular_aviso: str | None = Field(default=None, max_length=20)

    @field_validator("celular_aviso")
    @classmethod
    def _celular(cls, v: str | None) -> str | None:
        return celular_whatsapp(v)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# Database model, database table inferred from class name
class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    conta_id: int = Field(
        default=CONTA_WEAP,
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id"),
            nullable=False,
            server_default=str(CONTA_WEAP),
            index=True,
        ),
    )
    created_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True)),
    )


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    conta_id: int = CONTA_WEAP
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    sub: str | None = None


class NewPassword(SQLModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


def _quando() -> Any:
    return Field(default=None, sa_column=Column(DateTime(timezone=True)))


# ---------- Contas (cada cliente do Clientto; a WEAP é a conta 1) ----------
class Conta(SQLModel, table=True):
    __tablename__ = "crm_conta"

    id: int | None = Field(default=None, primary_key=True)
    nome: str = Field(max_length=120)
    ativo: bool = True
    # roteiro do agente de IA nos números da conta (a WEAP usa o roteiro do n8n)
    ramo: str = Field(default="", max_length=200)
    descricao: str = Field(default="", max_length=1000)
    assunto: str = Field(default="", max_length=200)
    oferta: str = Field(default="", max_length=1000)
    regras: str = Field(default="", max_length=3000)
    # leads por mês (exportar planilha e mandar ao disparo gastam 1 por lead); 0 = sem limite
    leads_mes: int = 0
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    # ---- assinatura (ver app/planos.py e app/assinatura.py) ----
    # "" = conta antiga/manual: vale leads_mes e todos os recursos (como antes)
    plano: str = Field(default="", max_length=20)
    # teste, teste_encerrado, aguardando (assinou, 1ª fatura em aberto), ativa, atrasada,
    # restrita, suspensa, cancelada
    situacao: str = Field(default="ativa", max_length=20)
    periodicidade: str = Field(default="mensal", max_length=10)  # mensal ou anual
    # dia em que o 1º pagamento entrou: a cota renova todo mês nesse dia (vazio = dia 1)
    ciclo_inicio: date | None = Field(default=None, sa_column=Column(Date))
    teste_ate: datetime | None = _quando()
    atraso_desde: date | None = Field(default=None, sa_column=Column(Date))
    numeros_extras: int = 0
    # plano escolhido que só vale quando o pagamento entrar (assinatura nova) ou no próximo
    # ciclo (downgrade)
    plano_pendente: str = Field(default="", max_length=20)
    periodicidade_pendente: str = Field(default="", max_length=10)
    plano_proximo: str = Field(default="", max_length=20)
    plano_proximo_em: date | None = Field(default=None, sa_column=Column(Date))
    cancelar_em: date | None = Field(default=None, sa_column=Column(Date))
    cancelada_em: datetime | None = _quando()
    preco_centavos: int = 0  # valor da assinatura (plano + números extras) contratado
    cnpj: str = Field(default="", max_length=14)
    razao_social: str = Field(default="", max_length=200)
    email_cobranca: str = Field(default="", max_length=255)
    celular: str = Field(default="", max_length=20)
    asaas_cliente: str = Field(default="", max_length=40)
    asaas_assinatura: str = Field(default="", max_length=40)


class ContaNumero(SQLModel, table=True):
    """De qual conta é cada número de WhatsApp (instância da Evolution).
    Número que não está aqui é da WEAP (conta 1)."""

    __tablename__ = "crm_conta_numero"

    instancia: str = Field(max_length=120, primary_key=True)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )


class WhatsappPendente(SQLModel, table=True):
    """Número que a conta começou a conectar pela tela (instância criada na Evolution, esperando
    o QR code ser lido). Quando conecta, vira linha em sdr_instancias e sai daqui."""

    __tablename__ = "crm_whatsapp_pendente"

    instancia: str = Field(max_length=120, primary_key=True)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    responsavel: str = Field(max_length=120)
    aviso: str = Field(max_length=20)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class Consumo(SQLModel, table=True):
    """Créditos gastos: quem tirou quantos leads da base, quando, como e com quais filtros."""

    __tablename__ = "crm_consumo"

    id: int | None = Field(default=None, primary_key=True)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    usuario: str = Field(max_length=255)
    tipo: str = Field(max_length=20)  # planilha ou disparo
    quantidade: int
    # quantos destes saíram dos créditos avulsos (o resto saiu da cota do ciclo)
    de_avulso: int = 0
    filtros: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONB))
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )


class Liberado(SQLModel, table=True):
    """Lead que a conta já pagou neste mês: baixar de novo ou mandar ao disparo não gasta outro
    crédito, e a tela mostra o contato sem borrar."""

    __tablename__ = "crm_liberado"

    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            primary_key=True,
        )
    )
    mes: date = Field(
        sa_column=Column(Date, primary_key=True)
    )  # 1º dia do mês (Brasília)
    cnpj: str = Field(sa_column=Column(String(14), primary_key=True))
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(
            DateTime(timezone=True), nullable=False, server_default=func.now()
        ),
    )


class Credito(SQLModel, table=True):
    """Créditos de leads que não vencem no fim do ciclo: pacotes avulsos e cortesias.
    `restante` cai a cada lead gasto (depois que a cota do ciclo acaba); vencido não vale."""

    __tablename__ = "crm_credito"

    id: int | None = Field(default=None, primary_key=True)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    origem: str = Field(max_length=20)  # avulso ou cortesia
    quantidade: int
    restante: int
    valido_ate: date = Field(sa_column=Column(Date, nullable=False))
    cobranca_id: str = Field(default="", max_length=40)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class Cobranca(SQLModel, table=True):
    """Espelho de cada cobrança do Asaas (mensalidade, implantação, avulso, diferença)."""

    __tablename__ = "crm_cobranca"

    id: str = Field(
        max_length=40, primary_key=True
    )  # id do pagamento no Asaas (pay_...)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    # mensalidade, implantacao, avulso, upgrade, extra
    tipo: str = Field(max_length=20)
    # o que liberar quando pagar, ex. {"pacote": 1000} ou {"plano": "completo"}
    referencia: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONB))
    valor_centavos: int
    situacao: str = Field(default="PENDING", max_length=40)  # status do Asaas
    vencimento: date | None = Field(default=None, sa_column=Column(Date))
    pago_em: datetime | None = _quando()
    liberado_em: datetime | None = _quando()  # quando o Clientto aplicou o pagamento
    link: str = Field(default="", max_length=300)
    nota_link: str = Field(default="", max_length=300)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class AsaasEvento(SQLModel, table=True):
    """Todo aviso (webhook) recebido do Asaas. O id do evento é único: repetido é ignorado."""

    __tablename__ = "crm_asaas_evento"

    id: str = Field(max_length=120, primary_key=True)
    tipo: str = Field(max_length=60)
    conteudo: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONB))
    recebido_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    processado_em: datetime | None = _quando()
    erro: str = Field(default="", max_length=1000)


class ContaEvento(SQLModel, table=True):
    """Histórico comercial da conta: o que mudou, de onde veio e quem fez."""

    __tablename__ = "crm_conta_evento"

    id: int | None = Field(default=None, primary_key=True)
    conta_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    origem: str = Field(max_length=20)  # asaas, cliente, weap, sistema
    quem: str = Field(default="", max_length=255)
    texto: str = Field(max_length=1000)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )


class Aceite(SQLModel, table=True):
    """Prova de que o usuário aceitou um documento (termos de uso, aviso do WhatsApp)."""

    __tablename__ = "crm_aceite"

    id: int | None = Field(default=None, primary_key=True)
    user_id: uuid.UUID = Field(
        sa_column=Column(
            Uuid, ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    conta_id: int
    documento: str = Field(max_length=40)
    versao: str = Field(max_length=20)
    detalhe: str = Field(default="", max_length=200)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


# ---------- Funil (kanban) ----------
class Negocio(SQLModel, table=True):
    """Um card do funil: um lead do disparo (chave = 55 + DDD + 8 últimos dígitos, como no banco do agente)."""

    __tablename__ = "crm_negocio"

    id: int | None = Field(default=None, primary_key=True)
    chave: str = Field(max_length=20, unique=True, index=True)
    conta_id: int = Field(
        default=CONTA_WEAP,
        sa_column=Column(
            Integer,
            ForeignKey("crm_conta.id"),
            nullable=False,
            server_default=str(CONTA_WEAP),
            index=True,
        ),
    )
    telefone: str | None = Field(default=None, max_length=40)
    nome: str = Field(default="", max_length=255)
    cnpj: str | None = Field(default=None, max_length=14)
    cidade: str | None = Field(default=None, max_length=120)
    origem: str = Field(default="google_maps", max_length=20)
    nota: int | None = None
    instancia: str | None = Field(default=None, max_length=120, index=True)
    etapa: str = Field(default="fila", max_length=20, index=True)
    etapa_desde: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    movido_manual: bool = False
    status_agente: str | None = Field(default=None, max_length=40)
    ia_pausada: bool = False
    valor_cents: int | None = None
    servico: str | None = Field(default=None, max_length=40)
    responsavel_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )
    perdido_motivo: str | None = Field(default=None, max_length=120)
    proxima_acao: str | None = Field(default=None, max_length=255)
    proxima_acao_em: datetime | None = _quando()
    # follow-up: "manual" ou "agente" (o lead pediu contato mais tarde), quando o lembrete saiu
    # e a data de retorno que o agente gravou e já foi trazida (para não sobrescrever a mão)
    proxima_acao_origem: str | None = Field(default=None, max_length=20)
    proxima_acao_avisado_em: datetime | None = _quando()
    retorno_agente_em: datetime | None = _quando()
    ultimo_contato_em: datetime | None = _quando()
    ultima_resposta_em: datetime | None = _quando()
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    atualizado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class NegocioHistorico(SQLModel, table=True):
    """Cada mudança de etapa: de onde, para onde, quem (nome da pessoa ou "agente") e quando."""

    __tablename__ = "crm_negocio_historico"

    id: int | None = Field(default=None, primary_key=True)
    negocio_id: int = Field(
        sa_column=Column(
            ForeignKey("crm_negocio.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    de: str | None = Field(default=None, max_length=20)
    para: str = Field(max_length=20)
    autor: str = Field(max_length=255)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class NegocioNota(SQLModel, table=True):
    """Nota livre num card, com o nome de quem escreveu."""

    __tablename__ = "crm_negocio_nota"

    id: int | None = Field(default=None, primary_key=True)
    negocio_id: int = Field(
        sa_column=Column(
            ForeignKey("crm_negocio.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    autor: str = Field(max_length=255)
    texto: str = Field(max_length=4000)
    criado_em: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class ResumoEnviado(SQLModel, table=True):
    """Resumo diário de follow-ups já mandado para um celular naquele dia (não repete)."""

    __tablename__ = "crm_resumo_enviado"

    fone: str = Field(max_length=20, primary_key=True)
    dia: date = Field(sa_column=Column(Date, primary_key=True))
