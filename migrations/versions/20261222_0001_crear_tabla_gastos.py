"""Crear la tabla de gastos (entrega 2).

Revision ID: 0001
Revises: 
Create Date: 2026-12-22 20:45:10.293794

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Identificadores que usa Alembic para ordenar las migraciones.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Tabla de gastos e índice para buscar por usuario y fecha.
    op.create_table('gastos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('telegram_user_id', sa.BigInteger(), nullable=False),
    sa.Column('monto', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('moneda', sa.String(length=3), server_default='COP', nullable=False),
    sa.Column('categoria', sa.String(length=50), nullable=False),
    sa.Column('descripcion', sa.String(length=200), nullable=True),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('creado_en', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.CheckConstraint('monto > 0', name=op.f('ck_gastos_monto_positivo')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_gastos'))
    )
    op.create_index('ix_gastos_usuario_fecha', 'gastos', ['telegram_user_id', 'fecha'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_gastos_usuario_fecha', table_name='gastos')
    op.drop_table('gastos')
