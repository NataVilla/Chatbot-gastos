"""Reglas de los gastos: leer el comando /gasto y los montos, dar formato y guardar o consultar en la base."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Categoria, Gasto

MAX_CATEGORIA = 50
MAX_DESCRIPCION = 200
# Numeric(12, 2) guarda hasta 9.999.999.999,99
MONTO_MAXIMO = Decimal("9999999999")

# Pesos enteros: 15000, 15.000, 15,000, $15.000 o 1.250.000.
# El separador de miles (punto o coma) debe ser el mismo en todo el número.
_PATRON_MONTO = re.compile(r"^\$?(?:\d{1,3}(?:([.,])\d{3})(?:\1\d{3})*|\d+)$")


class GastoInvalido(ValueError):
    """El texto del comando no tiene el formato esperado. El mensaje se le muestra a la persona."""


@dataclass(frozen=True)
class GastoNuevo:
    """Lo que se lee del comando /gasto. La categoría todavía es texto: el bot la busca
    entre las categorías guardadas antes de guardar el gasto."""

    monto: Decimal
    categoria: str
    descripcion: str | None


def leer_monto(texto: str) -> Decimal:
    texto = texto.strip()
    if not _PATRON_MONTO.match(texto):
        raise GastoInvalido(
            f"No entendí el monto «{texto}». Escríbelo en pesos enteros, por ejemplo 15000 o 15.000."
        )
    monto = Decimal(re.sub(r"[$.,]", "", texto))
    if monto <= 0:
        raise GastoInvalido("El monto debe ser mayor que cero.")
    if monto > MONTO_MAXIMO:
        raise GastoInvalido("El monto es demasiado grande. ¿Revisas que esté bien escrito?")
    return monto


def leer_gasto(args: list[str]) -> GastoNuevo:
    """Convierte los argumentos de /gasto en un gasto. Formato: <monto> <categoría> [descripción]."""
    if not args:
        raise GastoInvalido("Me faltan los datos del gasto.")

    monto = leer_monto(args[0])

    if len(args) < 2:
        raise GastoInvalido("Me falta la categoría, por ejemplo almuerzo o antojo.")
    categoria = args[1]
    if len(categoria) > MAX_CATEGORIA:
        raise GastoInvalido(f"La categoría puede tener máximo {MAX_CATEGORIA} letras.")

    descripcion = leer_descripcion(" ".join(args[2:]))

    return GastoNuevo(monto=monto, categoria=categoria, descripcion=descripcion)


def leer_descripcion(texto: str) -> str | None:
    descripcion = " ".join(texto.split()) or None
    if descripcion and len(descripcion) > MAX_DESCRIPCION:
        raise GastoInvalido(f"La descripción puede tener máximo {MAX_DESCRIPCION} caracteres.")
    return descripcion


def formatear_pesos(monto: Decimal) -> str:
    """15000 -> $15.000 (punto como separador de miles, como se usa en Colombia)."""
    entero = int(monto)
    texto = f"${entero:,}".replace(",", ".")
    centavos = monto - entero
    if centavos:
        texto += f",{int(centavos * 100):02d}"
    return texto


def formatear_fecha(fecha: date) -> str:
    return fecha.strftime("%d/%m/%Y")


async def guardar_gasto(
    session: AsyncSession,
    telegram_user_id: int,
    monto: Decimal,
    categoria: Categoria,
    descripcion: str | None,
    fecha: date,
) -> Gasto:
    gasto = Gasto(
        telegram_user_id=telegram_user_id,
        monto=monto,
        categoria=categoria,
        descripcion=descripcion,
        fecha=fecha,
    )
    session.add(gasto)
    await session.commit()
    return gasto


async def ultimos_gastos(
    session: AsyncSession,
    telegram_user_id: int,
    limite: int,
    categoria_id: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[Gasto]:
    """Los gastos más recientes, si se quiere de una categoría o entre dos fechas (incluidas)."""
    consulta = select(Gasto).where(Gasto.telegram_user_id == telegram_user_id)
    if categoria_id is not None:
        consulta = consulta.where(Gasto.categoria_id == categoria_id)
    if desde is not None:
        consulta = consulta.where(Gasto.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Gasto.fecha <= hasta)
    consulta = consulta.order_by(Gasto.fecha.desc(), Gasto.id.desc()).limit(limite)
    resultado = await session.scalars(consulta)
    return list(resultado)
