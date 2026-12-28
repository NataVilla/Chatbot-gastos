"""Pruebas de las consultas (totales por categoría y por periodo) y del resumen del mes."""

from datetime import date
from decimal import Decimal

from app.categorias import buscar_por_nombre, crear_categoria
from app.consultas import nombre_del_mes, rango_del_mes, total_periodo, total_por_categoria
from app.gastos import guardar_gasto, ultimos_gastos
from app.resumen import (
    MAX_BARRAS,
    NOMBRE_OTRAS,
    ResumenMes,
    barras_del_grafico,
    grafico_png,
    porcentaje,
    resumen_del_mes,
    texto_resumen,
)
from app.consultas import TotalCategoria
from tests.conftest import DUENO_ID, OTRO_ID


async def guardar(sesiones, monto: int, categoria: str, fecha: date, user_id: int = DUENO_ID, descripcion=None):
    async with sesiones() as session:
        cat = await buscar_por_nombre(session, categoria) or await crear_categoria(session, categoria)
        await guardar_gasto(session, user_id, Decimal(monto), cat, descripcion, fecha)


async def id_de(sesiones, nombre: str) -> int:
    async with sesiones() as session:
        return (await buscar_por_nombre(session, nombre)).id


async def datos_de_diciembre(sesiones):
    await guardar(sesiones, 15000, "Almuerzo", date(2026, 12, 1))
    await guardar(sesiones, 18500, "Almuerzo", date(2026, 12, 20))
    await guardar(sesiones, 3500, "Antojo", date(2026, 12, 20))
    await guardar(sesiones, 85500, "Mercado", date(2026, 12, 27))
    # Fuera del mes y de otra persona: no deben contar.
    await guardar(sesiones, 99000, "Almuerzo", date(2026, 11, 30))
    await guardar(sesiones, 50000, "Almuerzo", date(2026, 12, 5), user_id=OTRO_ID)


# --- Fechas ---


def test_rango_del_mes():
    assert rango_del_mes(2026, 12) == (date(2026, 12, 1), date(2026, 12, 31))
    assert rango_del_mes(2026, 2) == (date(2026, 2, 1), date(2026, 2, 28))
    assert rango_del_mes(2028, 2) == (date(2028, 2, 1), date(2028, 2, 29))


def test_nombre_del_mes():
    assert nombre_del_mes(2026, 12) == "diciembre 2026"


# --- Consultas ---


async def test_total_por_categoria(sesiones):
    await datos_de_diciembre(sesiones)
    async with sesiones() as session:
        filas = await total_por_categoria(session, DUENO_ID, date(2026, 12, 1), date(2026, 12, 31))
    assert [(f.nombre, f.total, f.cantidad) for f in filas] == [
        ("Mercado", Decimal("85500.00"), 1),
        ("Almuerzo", Decimal("33500.00"), 2),
        ("Antojo", Decimal("3500.00"), 1),
    ]
    assert all(isinstance(f.total, Decimal) for f in filas)


async def test_total_por_categoria_sin_gastos(sesiones):
    async with sesiones() as session:
        assert await total_por_categoria(session, DUENO_ID, date(2026, 12, 1), date(2026, 12, 31)) == []


async def test_total_periodo(sesiones):
    await datos_de_diciembre(sesiones)
    almuerzo = await id_de(sesiones, "Almuerzo")
    async with sesiones() as session:
        todo = await total_periodo(session, DUENO_ID, date(2026, 12, 1), date(2026, 12, 31))
        solo_almuerzo = await total_periodo(session, DUENO_ID, date(2026, 12, 1), date(2026, 12, 31), almuerzo)
        un_dia = await total_periodo(session, DUENO_ID, date(2026, 12, 20), date(2026, 12, 20))
        vacio = await total_periodo(session, DUENO_ID, date(2025, 1, 1), date(2025, 1, 31))
    assert (todo.total, todo.cantidad) == (Decimal("122500.00"), 4)
    assert (solo_almuerzo.total, solo_almuerzo.cantidad) == (Decimal("33500.00"), 2)
    assert (un_dia.total, un_dia.cantidad) == (Decimal("22000.00"), 2)
    assert (vacio.total, vacio.cantidad) == (Decimal(0), 0)


async def test_ultimos_gastos_con_filtros(sesiones):
    await datos_de_diciembre(sesiones)
    almuerzo = await id_de(sesiones, "Almuerzo")
    async with sesiones() as session:
        todos = await ultimos_gastos(session, DUENO_ID, 10)
        de_almuerzo = await ultimos_gastos(session, DUENO_ID, 10, categoria_id=almuerzo)
        de_diciembre = await ultimos_gastos(session, DUENO_ID, 10, desde=date(2026, 12, 1), hasta=date(2026, 12, 20))
    assert len(todos) == 5
    assert [g.monto for g in de_almuerzo] == [Decimal(18500), Decimal(15000), Decimal(99000)]
    assert [g.fecha for g in de_diciembre] == [date(2026, 12, 20), date(2026, 12, 20), date(2026, 12, 1)]


# --- Resumen del mes ---


async def test_resumen_del_mes_en_curso(sesiones):
    await datos_de_diciembre(sesiones)
    async with sesiones() as session:
        resumen = await resumen_del_mes(session, DUENO_ID, 2026, 12, hoy=date(2026, 12, 28))
    assert resumen.total == Decimal("122500.00")
    assert resumen.cantidad == 4
    # El promedio se cuenta hasta hoy, no hasta el fin del mes.
    assert resumen.dias == 28

    texto = texto_resumen(resumen)
    assert texto.splitlines()[:3] == [
        "Resumen de diciembre 2026",
        "Total: $122.500 en 4 gastos",
        "Promedio por día: $4.375 (28 días)",
    ]
    assert "• Mercado: $85.500 (70%)" in texto
    assert "• Antojo: $3.500 (3%)" in texto


async def test_resumen_de_un_mes_pasado_cuenta_todo_el_mes(sesiones):
    await guardar(sesiones, 99000, "Almuerzo", date(2026, 11, 30))
    async with sesiones() as session:
        resumen = await resumen_del_mes(session, DUENO_ID, 2026, 11, hoy=date(2026, 12, 28))
    assert resumen.dias == 30
    assert "Total: $99.000 en 1 gasto" in texto_resumen(resumen)


async def test_resumen_sin_gastos(sesiones):
    async with sesiones() as session:
        resumen = await resumen_del_mes(session, DUENO_ID, 2026, 12, hoy=date(2026, 12, 28))
    assert texto_resumen(resumen) == "No tienes gastos guardados en diciembre 2026."


def test_porcentaje():
    assert porcentaje(Decimal(1), Decimal(3)) == "33%"
    assert porcentaje(Decimal(1), Decimal(1000)) == "menos de 1%"
    assert porcentaje(Decimal(5), Decimal(0)) == "0%"


def test_muchas_categorias_se_juntan_en_otras():
    categorias = [TotalCategoria(f"Cat {i}", Decimal(1000 * (20 - i)), 1) for i in range(14)]
    barras = barras_del_grafico(categorias)
    assert len(barras) == MAX_BARRAS
    assert barras[-1].nombre == NOMBRE_OTRAS
    assert sum(b.total for b in barras) == sum(c.total for c in categorias)
    assert barras[-1].cantidad == 14 - (MAX_BARRAS - 1)


def test_grafico_es_un_png():
    resumen = ResumenMes(
        anio=2026,
        mes=12,
        desde=date(2026, 12, 1),
        hasta=date(2026, 12, 28),
        categorias=[
            TotalCategoria("Almuerzo", Decimal(312000), 18),
            TotalCategoria("Comida rápida", Decimal(3500), 1),
        ],
    )
    imagen = grafico_png(resumen)
    assert imagen.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(imagen) > 5000
