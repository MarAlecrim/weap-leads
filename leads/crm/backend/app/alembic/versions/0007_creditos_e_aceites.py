"""Créditos de leads por conta e aceites (termos e aviso do WhatsApp)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "crm_conta",
        sa.Column("leads_mes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "crm_consumo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("usuario", sa.String(length=255), nullable=False),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("quantidade", sa.Integer(), nullable=False),
        sa.Column("filtros", postgresql.JSONB(), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_crm_consumo_conta_id", "crm_consumo", ["conta_id"])
    op.create_index("ix_crm_consumo_criado_em", "crm_consumo", ["criado_em"])
    op.create_table(
        "crm_aceite",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("conta_id", sa.Integer(), nullable=False),
        sa.Column("documento", sa.String(length=40), nullable=False),
        sa.Column("versao", sa.String(length=20), nullable=False),
        sa.Column("detalhe", sa.String(length=200), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_crm_aceite_user_id", "crm_aceite", ["user_id"])


def downgrade() -> None:
    op.drop_table("crm_aceite")
    op.drop_table("crm_consumo")
    op.drop_column("crm_conta", "leads_mes")
