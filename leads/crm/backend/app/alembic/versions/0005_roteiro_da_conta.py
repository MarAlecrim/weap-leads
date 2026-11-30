"""Roteiro do agente de IA por conta

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

CAMPOS = {
    "ramo": 200,
    "descricao": 1000,
    "assunto": 200,
    "oferta": 1000,
    "regras": 3000,
}


def upgrade() -> None:
    for campo, tamanho in CAMPOS.items():
        op.add_column(
            "crm_conta",
            sa.Column(
                campo, sa.String(length=tamanho), nullable=False, server_default=""
            ),
        )


def downgrade() -> None:
    for campo in CAMPOS:
        op.drop_column("crm_conta", campo)
