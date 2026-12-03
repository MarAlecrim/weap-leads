"""Leads já cobrados por conta: o mesmo lead não gasta crédito duas vezes no mês

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_consumo_lead",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cnpj", sa.String(length=14), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_crm_consumo_lead_conta_cnpj",
        "crm_consumo_lead",
        ["conta_id", "cnpj", "criado_em"],
    )


def downgrade() -> None:
    op.drop_table("crm_consumo_lead")
