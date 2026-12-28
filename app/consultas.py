"""Consultas de los gastos guardados: totales por categoría, total de un periodo y meses.

Estas funciones solo leen la base. Las usan el comando /mes y Claude (como herramientas)
para responder preguntas como «¿cuánto gasté en almuerzos este mes?».
"""

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Categoria, Gasto

MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

CENTAVOS = Decimal("0.01")


@dataclass(frozen=True)
class TotalCategoria:
    nombre: str
    total: Decimal
    cantidad: int


@dataclass(frozen=True)
class TotalPeriodo:
    total: Decimal
    cantidad: int


def a_decimal(valor) -> Decimal:
    """SQLite puede devolver la suma como float; PostgreSQL, como Decimal. Siempre Decimal."""
    if valor is None:
        return Decimal(0)
    return Decimal(str(valor)).quantize(CENTAVOS)


def rango_del_mes(anio: int, mes: int) -> tuple[date, date]:
    """Primer y último día del mes: rango_del_mes(2026, 2) -> (2026-02-01, 2026-02-28)."""
    ultimo = calendar.monthrange(anio, mes)[1]
    return date(anio, mes, 1), date(anio, mes, ultimo)


def nombre_del_mes(anio: int, mes: int) -> str:
    return f"{MESES[mes - 1]} {anio}"


def _filtro_basico(telegram_user_id: int, desde: date, hasta: date):
    return (
        Gasto.telegram_user_id == telegram_user_id,
        Gasto.fecha >= desde,
        Gasto.fecha <= hasta,
    )


async def total_por_categoria(
    session: AsyncSession, telegram_user_id: int, desde: date, hasta: date
) -> list[TotalCategoria]:
    """Cuánto se gastó en cada categoría entre dos fechas (incluidas), de mayor a menor.

    Solo salen las categorías que tienen gastos en ese rango.
    """
    suma = func.sum(Gasto.monto)
    consulta = (
        select(Categoria.nombre, suma, func.count(Gasto.id))
        .select_from(Gasto)
        .join(Categoria, Gasto.categoria_id == Categoria.id)
        .where(*_filtro_basico(telegram_user_id, desde, hasta))
        .group_by(Categoria.id, Categoria.nombre)
        .order_by(suma.desc(), Categoria.nombre)
    )
    filas = await session.execute(consulta)
    return [TotalCategoria(nombre, a_decimal(total), cantidad) for nombre, total, cantidad in filas]


async def total_periodo(
    session: AsyncSession,
    telegram_user_id: int,
    desde: date,
    hasta: date,
    categoria_id: int | None = None,
) -> TotalPeriodo:
    """Total y número de gastos entre dos fechas (incluidas), de todo o de una categoría."""
    consulta = select(func.sum(Gasto.monto), func.count(Gasto.id)).where(
        *_filtro_basico(telegram_user_id, desde, hasta)
    )
    if categoria_id is not None:
        consulta = consulta.where(Gasto.categoria_id == categoria_id)
    total, cantidad = (await session.execute(consulta)).one()
    return TotalPeriodo(total=a_decimal(total), cantidad=cantidad or 0)
