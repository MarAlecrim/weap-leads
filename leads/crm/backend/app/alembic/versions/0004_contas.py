"""Contas: cada cliente do Clientto vê só o que é dele (a WEAP é a conta 1)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_conta",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nome", sa.String(length=120), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.execute("INSERT INTO crm_conta (id, nome) VALUES (1, 'WEAP')")
    op.execute("SELECT setval(pg_get_serial_sequence('crm_conta', 'id'), 1)")

    op.create_table(
        "crm_conta_numero",
        sa.Column("instancia", sa.String(length=120), primary_key=True),
        sa.Column(
            "conta_id",
            sa.Integer(),
            sa.ForeignKey("crm_conta.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_index("ix_crm_conta_numero_conta_id", "crm_conta_numero", ["conta_id"])

    # tudo o que já existe é da WEAP
    for tabela in ("user", "crm_negocio"):
        op.add_column(
            tabela,
            sa.Column(
                "conta_id",
                sa.Integer(),
                sa.ForeignKey("crm_conta.id"),
                nullable=False,
                server_default="1",
            ),
        )
        op.create_index(f"ix_{tabela}_conta_id", tabela, ["conta_id"])


def downgrade() -> None:
    for tabela in ("crm_negocio", "user"):
        op.drop_index(f"ix_{tabela}_conta_id", table_name=tabela)
        op.drop_column(tabela, "conta_id")
    op.drop_table("crm_conta_numero")
    op.drop_table("crm_conta")
