"""Reglas de las categorías: nombres, comparación sin tildes, sugerencias y consultas a la base."""

import difflib
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Categoria

# Las categorías con las que arranca el bot, en el orden en que salen los botones.
CATEGORIAS_FIJAS = ("Desayuno", "Almuerzo", "Cena", "Antojo")

MIN_NOMBRE = 2
MAX_NOMBRE = 30
# Qué tan parecido debe ser un nombre para preguntar "¿Quisiste decir...?" (0 a 1).
PARECIDO_MINIMO = 0.8

_ESPACIOS = re.compile(r"\s+")


class NombreInvalido(ValueError):
    """El nombre de la categoría no sirve. El mensaje se le muestra a la persona."""


def limpiar_espacios(texto: str) -> str:
    return _ESPACIOS.sub(" ", texto).strip()


def normalizar(texto: str) -> str:
    """Clave para comparar nombres: minúsculas, sin tildes y sin espacios de más.

    "  Almuérzo " y "almuerzo" dan la misma clave. La ñ se conserva, para que
    "año" y "ano" no se confundan.
    """
    texto = limpiar_espacios(texto).lower()
    letras = []
    for letra in texto:
        if letra == "ñ":
            letras.append(letra)
            continue
        # NFD separa la letra de su tilde ("é" -> "e" + "´"); nos quedamos sin la tilde.
        descompuesta = unicodedata.normalize("NFD", letra)
        letras.append("".join(c for c in descompuesta if not unicodedata.combining(c)))
    return "".join(letras)


def formatear_nombre(texto: str) -> str:
    """Nombre como se muestra: primera letra en mayúscula y el resto en minúscula.

    Las tildes se conservan: "COMIDA RÁPIDA" -> "Comida rápida".
    """
    texto = limpiar_espacios(texto).lower()
    return texto[:1].upper() + texto[1:]


def validar_nombre(texto: str) -> str:
    """Devuelve el nombre ya formateado o explica por qué no sirve."""
    nombre = formatear_nombre(texto)
    if len(nombre) < MIN_NOMBRE:
        raise NombreInvalido(f"El nombre debe tener al menos {MIN_NOMBRE} letras.")
    if len(nombre) > MAX_NOMBRE:
        raise NombreInvalido(f"El nombre puede tener máximo {MAX_NOMBRE} caracteres.")
    if not any(c.isalpha() for c in nombre):
        raise NombreInvalido("El nombre debe tener al menos una letra.")
    if not all(c.isalnum() or c in " -" for c in nombre):
        raise NombreInvalido("Usa solo letras, números, espacios o guiones en el nombre.")
    return nombre


def buscar_parecida(texto: str, categorias: list[Categoria]) -> Categoria | None:
    """La categoría existente que más se parece al texto, si se parece lo suficiente.

    Sirve para atrapar errores de ortografía: "almuerso" -> Almuerzo.
    """
    por_clave = {c.nombre_normalizado: c for c in categorias}
    parecidas = difflib.get_close_matches(normalizar(texto), list(por_clave), n=1, cutoff=PARECIDO_MINIMO)
    return por_clave[parecidas[0]] if parecidas else None


async def listar_categorias(session: AsyncSession) -> list[Categoria]:
    """Primero las fijas, en su orden; luego las creadas, en orden alfabético."""
    resultado = await session.scalars(select(Categoria))
    categorias = list(resultado)
    fijas = sorted((c for c in categorias if c.fija), key=lambda c: c.id)
    creadas = sorted((c for c in categorias if not c.fija), key=lambda c: c.nombre_normalizado)
    return fijas + creadas


async def buscar_por_nombre(session: AsyncSession, texto: str) -> Categoria | None:
    """Busca la categoría con el mismo nombre, sin importar mayúsculas, tildes o espacios."""
    consulta = select(Categoria).where(Categoria.nombre_normalizado == normalizar(texto))
    return await session.scalar(consulta)


async def obtener_categoria(session: AsyncSession, categoria_id: int) -> Categoria | None:
    return await session.get(Categoria, categoria_id)


async def crear_categoria(session: AsyncSession, texto: str) -> Categoria:
    """Crea la categoría. Si ya existe una con el mismo nombre normalizado, devuelve esa."""
    nombre = validar_nombre(texto)
    existente = await buscar_por_nombre(session, nombre)
    if existente:
        return existente

    categoria = Categoria(nombre=nombre, nombre_normalizado=normalizar(nombre), fija=False)
    session.add(categoria)
    try:
        await session.commit()
    except IntegrityError:
        # Otra petición la creó al mismo tiempo: usamos la que quedó guardada.
        await session.rollback()
        existente = await buscar_por_nombre(session, nombre)
        if existente is None:
            raise
        return existente
    return categoria


async def sembrar_categorias_fijas(session: AsyncSession) -> None:
    """Crea las categorías fijas que falten. La migración 0002 hace lo mismo en la base real;
    esta función la usan las pruebas, que crean las tablas sin migraciones."""
    for nombre in CATEGORIAS_FIJAS:
        if await buscar_por_nombre(session, nombre) is None:
            session.add(Categoria(nombre=nombre, nombre_normalizado=normalizar(nombre), fija=True))
            await session.flush()
    await session.commit()
