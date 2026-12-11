"""Assinatura pelo Asaas: plano e situação da conta, créditos avulsos, cobranças e avisos

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    novas = [
        sa.Column("plano", sa.String(20), nullable=False, server_default=""),
        sa.Column("situacao", sa.String(20), nullable=False, server_default="ativa"),
        sa.Column("periodicidade", sa.String(10), nullable=False, server_default="mensal"),
        sa.Column("ciclo_inicio", sa.Date(), nullable=True),
        sa.Column("teste_ate", TS, nullable=True),
        sa.Column("atraso_desde", sa.Date(), nullable=True),
        sa.Column("numeros_extras", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("plano_pendente", sa.String(20), nullable=False, server_default=""),
        sa.Column(
            "periodicidade_pendente", sa.String(10), nullable=False, server_default=""
        ),
        sa.Column("plano_proximo", sa.String(20), nullable=False, server_default=""),
        sa.Column("plano_proximo_em", sa.Date(), nullable=True),
        sa.Column("cancelar_em", sa.Date(), nullable=True),
        sa.Column("cancelada_em", TS, nullable=True),
        sa.Column("preco_centavos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cnpj", sa.String(14), nullable=False, server_default=""),
        sa.Column("razao_social", sa.String(200), nullable=False, server_default=""),
        sa.Column("email_cobranca", sa.String(255), nullable=False, server_default=""),
        sa.Column("celular", sa.String(20), nullable=False, server_default=""),
        sa.Column("asaas_cliente", sa.String(40), nullable=False, server_default=""),
        sa.Column("asaas_assinatura", sa.String(40), nullable=False, server_default=""),
    ]
    for c in novas:
        op.add_column("crm_conta", c)
    op.create_index("ix_crm_conta_asaas_assinatura", "crm_conta", ["asaas_assinatura"])
    op.create_index("ix_crm_conta_asaas_cliente", "crm_conta", ["asaas_cliente"])
    op.add_column(
        "crm_consumo",
        sa.Column("de_avulso", sa.Integer(), nullable=False, server_default="0"),
    )

    def conta_fk() -> sa.Column:  # type: ignore[type-arg]
        return sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )

    op.create_table(
        "crm_credito",
        sa.Column("id", sa.Integer(), primary_key=True),
        conta_fk(),
        sa.Column("origem", sa.String(20), nullable=False),
        sa.Column("quantidade", sa.Integer(), nullable=False),
        sa.Column("restante", sa.Integer(), nullable=False),
        sa.Column("valido_ate", sa.Date(), nullable=False),
        sa.Column("cobranca_id", sa.String(40), nullable=False, server_default=""),
        sa.Column("criado_em", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "crm_cobranca",
        sa.Column("id", sa.String(40), primary_key=True),
        conta_fk(),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("referencia", JSONB(), nullable=True),
        sa.Column("valor_centavos", sa.Integer(), nullable=False),
        sa.Column("situacao", sa.String(40), nullable=False, server_default="PENDING"),
        sa.Column("vencimento", sa.Date(), nullable=True),
        sa.Column("pago_em", TS, nullable=True),
        sa.Column("liberado_em", TS, nullable=True),
        sa.Column("link", sa.String(300), nullable=False, server_default=""),
        sa.Column("nota_link", sa.String(300), nullable=False, server_default=""),
        sa.Column("criado_em", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "crm_asaas_evento",
        sa.Column("id", sa.String(120), primary_key=True),
        sa.Column("tipo", sa.String(60), nullable=False),
        sa.Column("conteudo", JSONB(), nullable=True),
        sa.Column("recebido_em", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("processado_em", TS, nullable=True),
        sa.Column("erro", sa.String(1000), nullable=False, server_default=""),
    )
    op.create_table(
        "crm_conta_evento",
        sa.Column("id", sa.Integer(), primary_key=True),
        conta_fk(),
        sa.Column("origem", sa.String(20), nullable=False),
        sa.Column("quem", sa.String(255), nullable=False, server_default=""),
        sa.Column("texto", sa.String(1000), nullable=False),
        sa.Column("criado_em", TS, nullable=False, server_default=sa.func.now(), index=True),
    )


def downgrade() -> None:
    op.drop_table("crm_conta_evento")
    op.drop_table("crm_asaas_evento")
    op.drop_table("crm_cobranca")
    op.drop_table("crm_credito")
    op.drop_column("crm_consumo", "de_avulso")
    op.drop_index("ix_crm_conta_asaas_cliente", table_name="crm_conta")
    op.drop_index("ix_crm_conta_asaas_assinatura", table_name="crm_conta")
    for c in (
        "asaas_assinatura asaas_cliente celular email_cobranca razao_social cnpj "
        "preco_centavos cancelada_em cancelar_em plano_proximo_em plano_proximo "
        "periodicidade_pendente "
        "plano_pendente numeros_extras atraso_desde teste_ate ciclo_inicio periodicidade "
        "situacao plano"
    ).split():
        op.drop_column("crm_conta", c)
