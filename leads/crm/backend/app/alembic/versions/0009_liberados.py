"""Leads que a conta já pagou no mês (não gastam crédito de novo)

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
        "crm_liberado",
        sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mes", sa.Date(), nullable=False),
        sa.Column("cnpj", sa.String(length=14), nullable=False),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("conta_id", "mes", "cnpj"),
    )


def downgrade() -> None:
    op.drop_table("crm_liberado")
