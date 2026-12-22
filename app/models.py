"""Modelos de la base de datos (tablas) con SQLAlchemy 2."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, Index, MetaData, Numeric, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Nombres predecibles para índices y restricciones: así Alembic genera
# migraciones iguales en cualquier base de datos.
CONVENCION_DE_NOMBRES = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

MONEDA_POR_DEFECTO = "COP"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENCION_DE_NOMBRES)


class Gasto(Base):
    __tablename__ = "gastos"
    __table_args__ = (
        CheckConstraint("monto > 0", name="monto_positivo"),
        # La consulta más común: los gastos de una persona ordenados por fecha.
        Index("ix_gastos_usuario_fecha", "telegram_user_id", "fecha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Los IDs de Telegram no caben en un INTEGER normal, por eso BIGINT.
    telegram_user_id: Mapped[int] = mapped_column(BigInteger)
    # Numeric (decimal exacto), nunca float: el dinero no debe tener errores de redondeo.
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    moneda: Mapped[str] = mapped_column(String(3), default=MONEDA_POR_DEFECTO, server_default=MONEDA_POR_DEFECTO)
    categoria: Mapped[str] = mapped_column(String(50))
    descripcion: Mapped[str | None] = mapped_column(String(200))
    # Día en que se hizo el gasto (según la zona horaria configurada).
    fecha: Mapped[date] = mapped_column(Date)
    # Momento exacto en que se guardó el registro.
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"Gasto(id={self.id}, monto={self.monto}, categoria={self.categoria!r}, fecha={self.fecha})"
