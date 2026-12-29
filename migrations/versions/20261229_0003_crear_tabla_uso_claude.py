"""Crear la tabla uso_claude (versión 2.3).

Cuenta los mensajes que cada persona le manda a Claude por día. Solo la usa el bot de demo
para su tope diario; en el bot personal queda vacía. No toca los gastos ni las categorías.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29 15:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "uso_claude",
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("mensajes", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("fecha", "telegram_user_id", name=op.f("pk_uso_claude")),
    )


def downgrade() -> None:
    op.drop_table("uso_claude")
