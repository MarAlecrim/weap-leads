"""Follow-up com lembretes: origem e aviso da próxima ação, celular para avisos, resumo diário

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user", sa.Column("celular_aviso", sa.String(length=20), nullable=True)
    )
    op.add_column(
        "crm_negocio",
        sa.Column("proxima_acao_origem", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "crm_negocio",
        sa.Column("proxima_acao_avisado_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "crm_negocio",
        sa.Column("retorno_agente_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_crm_negocio_proxima_acao_em", "crm_negocio", ["proxima_acao_em"]
    )
    # o que já venceu antes desta versão não dispara lembrete atrasado em massa
    op.execute(
        "UPDATE crm_negocio SET proxima_acao_avisado_em = now() "
        "WHERE proxima_acao_em IS NOT NULL AND proxima_acao_em <= now()"
    )
    op.create_table(
        "crm_resumo_enviado",
        sa.Column("fone", sa.String(length=20), nullable=False),
        sa.Column("dia", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("fone", "dia"),
    )


def downgrade() -> None:
    op.drop_table("crm_resumo_enviado")
    op.drop_index("ix_crm_negocio_proxima_acao_em", table_name="crm_negocio")
    op.drop_column("crm_negocio", "retorno_agente_em")
    op.drop_column("crm_negocio", "proxima_acao_avisado_em")
    op.drop_column("crm_negocio", "proxima_acao_origem")
    op.drop_column("user", "celular_aviso")
