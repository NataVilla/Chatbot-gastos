"""Modelos de la base de datos (tablas) con SQLAlchemy 2."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    String,
    false,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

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


class Categoria(Base):
    """Las categorías de gasto. Los gastos solo pueden usar una categoría de esta tabla,
    así los totales y las gráficas no se parten por cómo se escribió cada nombre."""

    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Nombre como se muestra, con sus tildes y la primera letra en mayúscula: "Almuerzo".
    nombre: Mapped[str] = mapped_column(String(50))
    # Clave para comparar: minúsculas, sin tildes ni espacios de más ("almuerzo").
    # Es única, así no pueden existir "Almuerzo" y "almuérzo" a la vez.
    nombre_normalizado: Mapped[str] = mapped_column(String(50), unique=True)
    # True para las categorías con las que arranca el bot (Desayuno, Almuerzo, Cena, Antojo).
    fija: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"Categoria(id={self.id}, nombre={self.nombre!r})"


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
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id", ondelete="RESTRICT"), index=True)
    # lazy="joined" trae la categoría en la misma consulta del gasto.
    categoria: Mapped[Categoria] = relationship(lazy="joined")
    descripcion: Mapped[str | None] = mapped_column(String(200))
    # Día en que se hizo el gasto (según la zona horaria configurada).
    fecha: Mapped[date] = mapped_column(Date)
    # Momento exacto en que se guardó el registro.
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"Gasto(id={self.id}, monto={self.monto}, categoria_id={self.categoria_id}, fecha={self.fecha})"


class UsoClaude(Base):
    """Cuántos mensajes le mandó cada persona a Claude cada día. Solo lo usa el bot de demo,
    para poner un tope diario y que nadie gaste el saldo de la API.

    Vive en la base (no en memoria) porque en Railway el servicio se duerme y al despertar
    arranca de cero: un contador en memoria se borraría cada vez."""

    __tablename__ = "uso_claude"

    fecha: Mapped[date] = mapped_column(Date, primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    mensajes: Mapped[int] = mapped_column(default=0, server_default="0")

    def __repr__(self) -> str:
        return f"UsoClaude(fecha={self.fecha}, telegram_user_id={self.telegram_user_id}, mensajes={self.mensajes})"
