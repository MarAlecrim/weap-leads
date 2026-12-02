"""Usuário que pode baixar a planilha da busca inteira (sem o limite de 3.000)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column(
            "exporta_tudo", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    # quem já administra a WEAP começa liberado
    op.execute(
        'UPDATE "user" SET exporta_tudo = true WHERE is_superuser AND conta_id = 1'
    )


def downgrade() -> None:
    op.drop_column("user", "exporta_tudo")
