"""Equipe do gestor: o vendedor tem um gestor, que vê os leads e os números da equipe

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user", sa.Column("gestor_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "user_gestor_id_fkey", "user", "user", ["gestor_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_user_gestor_id", "user", ["gestor_id"])


def downgrade() -> None:
    op.drop_index("ix_user_gestor_id", table_name="user")
    op.drop_constraint("user_gestor_id_fkey", "user", type_="foreignkey")
    op.drop_column("user", "gestor_id")
