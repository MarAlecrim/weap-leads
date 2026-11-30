"""Números sendo conectados pela tela (QR code)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_whatsapp_pendente",
        sa.Column("instancia", sa.String(length=120), primary_key=True),
        sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("responsavel", sa.String(length=120), nullable=False),
        sa.Column("aviso", sa.String(length=20), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_crm_whatsapp_pendente_conta_id", "crm_whatsapp_pendente", ["conta_id"]
    )


def downgrade() -> None:
    op.drop_table("crm_whatsapp_pendente")
