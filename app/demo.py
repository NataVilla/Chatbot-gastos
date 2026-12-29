"""Bot de demo: gastos inventados para quien lo pruebe y un tope diario de mensajes a Claude.

El bot de demo corre el mismo código que el bot personal, con MODO_DEMO=true y su propia
base de datos. Así quien vea el portafolio puede probarlo sin tocar los gastos reales.
"""

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.categorias import buscar_por_nombre, crear_categoria
from app.models import Categoria, Gasto, UsoClaude

# Categorías que la demo agrega a las cuatro fijas para que los gastos se vean variados.
CATEGORIAS_DE_LA_DEMO = ("Transporte", "Mercado")


@dataclass(frozen=True)
class Plantilla:
    """Un tipo de gasto inventado: en qué categoría va, qué tan seguido y entre qué montos."""

    categoria: str
    probabilidad: float  # de 0 a 1, cada día
    minimo: int  # en miles de pesos
    maximo: int
    descripciones: tuple[str | None, ...]
    solo_entre_semana: bool = False


PLANTILLAS = (
    Plantilla("Desayuno", 0.45, 6, 14, ("Pan y café", "Arepa con huevo", None)),
    Plantilla("Almuerzo", 0.85, 14, 26, ("Corrientazo", "Almuerzo ejecutivo", "Almuerzo con compañeros", None), True),
    Plantilla("Cena", 0.35, 12, 35, ("Pizza", "Hamburguesa", "Comida china", None)),
    Plantilla("Antojo", 0.5, 2, 9, ("Tinto", "Helado", "Empanada", "Chocolatina", None)),
    Plantilla("Transporte", 0.7, 3, 12, ("Bus", "Metro", "Taxi", None), True),
    Plantilla("Mercado", 0.15, 45, 160, ("Mercado de la semana", "Fruver", "Tienda del barrio")),
)


def gastos_inventados(desde: date, hasta: date, semilla: int) -> list[tuple[date, str, Decimal, str | None]]:
    """Gastos de mentira entre dos fechas (incluidas): (fecha, categoría, monto, descripción).

    Con la misma semilla salen siempre los mismos gastos, así las pruebas son repetibles.
    """
    azar = random.Random(semilla)
    gastos = []
    dia = desde
    while dia <= hasta:
        entre_semana = dia.weekday() < 5
        for plantilla in PLANTILLAS:
            if plantilla.solo_entre_semana and not entre_semana:
                continue
            if azar.random() < plantilla.probabilidad:
                # Montos redondeados a 500 pesos, como se paga en la vida real.
                pesos = azar.randint(plantilla.minimo * 2, plantilla.maximo * 2) * 500
                gastos.append((dia, plantilla.categoria, Decimal(pesos), azar.choice(plantilla.descripciones)))
        dia += timedelta(days=1)
    return gastos


def primer_dia_del_mes_anterior(hoy: date) -> date:
    primero_de_este_mes = hoy.replace(day=1)
    return (primero_de_este_mes - timedelta(days=1)).replace(day=1)


async def categorias_de_la_demo(session: AsyncSession) -> dict[str, Categoria]:
    """Las categorías que usan los gastos inventados. Crea las que falten."""
    por_nombre = {}
    for plantilla in PLANTILLAS:
        categoria = await buscar_por_nombre(session, plantilla.categoria)
        if categoria is None:
            categoria = await crear_categoria(session, plantilla.categoria)
        por_nombre[plantilla.categoria] = categoria
    return por_nombre


async def tiene_gastos(session: AsyncSession, telegram_user_id: int) -> bool:
    consulta = select(func.count()).select_from(Gasto).where(Gasto.telegram_user_id == telegram_user_id)
    return (await session.scalar(consulta)) > 0


async def sembrar_gastos(session: AsyncSession, telegram_user_id: int, hoy: date) -> int:
    """Guarda gastos inventados desde el mes anterior hasta hoy. Devuelve cuántos guardó."""
    categorias = await categorias_de_la_demo(session)
    inventados = gastos_inventados(primer_dia_del_mes_anterior(hoy), hoy, semilla=telegram_user_id)
    for fecha, categoria, monto, descripcion in inventados:
        session.add(
            Gasto(
                telegram_user_id=telegram_user_id,
                monto=monto,
                categoria_id=categorias[categoria].id,
                descripcion=descripcion,
                fecha=fecha,
            )
        )
    await session.commit()
    return len(inventados)


async def preparar_persona(session: AsyncSession, telegram_user_id: int, hoy: date) -> bool:
    """Si es la primera vez que la persona usa la demo, le guarda gastos inventados.
    Devuelve True si los acaba de guardar."""
    if await tiene_gastos(session, telegram_user_id):
        return False
    await sembrar_gastos(session, telegram_user_id, hoy)
    return True


async def reiniciar_persona(session: AsyncSession, telegram_user_id: int, hoy: date) -> int:
    """Borra todos los gastos de la persona y le guarda unos inventados nuevos."""
    await session.execute(delete(Gasto).where(Gasto.telegram_user_id == telegram_user_id))
    await session.commit()
    return await sembrar_gastos(session, telegram_user_id, hoy)


@dataclass(frozen=True)
class Tope:
    """Mensajes a Claude permitidos por día en la demo."""

    por_persona: int
    total: int


class TopeAlcanzado(Exception):
    """Ya se usaron los mensajes a Claude de hoy. El texto se le muestra a la persona."""


async def reservar_mensaje(session: AsyncSession, telegram_user_id: int, hoy: date, tope: Tope) -> None:
    """Cuenta un mensaje a Claude de la persona, o lanza TopeAlcanzado si ya no le quedan.

    Se cuenta antes de llamar a la API: así el tope se respeta aunque la llamada falle.
    """
    total = await session.scalar(select(func.coalesce(func.sum(UsoClaude.mensajes), 0)).where(UsoClaude.fecha == hoy))
    if total >= tope.total:
        raise TopeAlcanzado(
            "La demo ya usó todos los mensajes a Claude de hoy. Mañana se renuevan. "
            "Mientras tanto puedes usar los botones del menú."
        )
    uso = await session.get(UsoClaude, (hoy, telegram_user_id))
    if uso is None:
        uso = UsoClaude(fecha=hoy, telegram_user_id=telegram_user_id, mensajes=0)
        session.add(uso)
    if uso.mensajes >= tope.por_persona:
        raise TopeAlcanzado(
            f"En la demo cada persona puede escribirle a Claude {tope.por_persona} mensajes al día, "
            "y ya usaste los de hoy. Mañana se renuevan. Mientras tanto puedes usar los botones del menú."
        )
    uso.mensajes += 1
    await session.commit()
