from datetime import date
from decimal import Decimal

import pytest

from app.gastos import (
    GastoInvalido,
    formatear_fecha,
    formatear_pesos,
    guardar_gasto,
    leer_gasto,
    leer_monto,
    ultimos_gastos,
)
from tests.conftest import DUENO_ID, OTRO_ID


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("15000", 15000),
        ("15.000", 15000),
        ("15,000", 15000),
        ("$15.000", 15000),
        ("1.250.000", 1250000),
        ("950", 950),
    ],
)
def test_lee_montos_validos(texto, esperado):
    assert leer_monto(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", ["abc", "15.5", "15,50", "1.000,000", "-500", "15.00", "", "1.2345"])
def test_rechaza_montos_con_formato_raro(texto):
    with pytest.raises(GastoInvalido, match="No entendí el monto"):
        leer_monto(texto)


def test_rechaza_monto_cero():
    with pytest.raises(GastoInvalido, match="mayor que cero"):
        leer_monto("0")


def test_rechaza_monto_gigante():
    with pytest.raises(GastoInvalido, match="demasiado grande"):
        leer_monto("99999999999")


def test_lee_gasto_completo():
    gasto = leer_gasto(["15.000", "Comida", "almuerzo", "con", "Ana"])
    assert gasto.monto == Decimal(15000)
    assert gasto.categoria == "comida"
    assert gasto.descripcion == "almuerzo con Ana"


def test_descripcion_es_opcional():
    assert leer_gasto(["2950", "transporte"]).descripcion is None


def test_sin_datos():
    with pytest.raises(GastoInvalido, match="Me faltan los datos"):
        leer_gasto([])


def test_sin_categoria():
    with pytest.raises(GastoInvalido, match="Me falta la categoría"):
        leer_gasto(["15000"])


def test_categoria_muy_larga():
    with pytest.raises(GastoInvalido, match="máximo 50"):
        leer_gasto(["15000", "x" * 51])


def test_descripcion_muy_larga():
    with pytest.raises(GastoInvalido, match="máximo 200"):
        leer_gasto(["15000", "comida", "x" * 201])


def test_formatear_pesos():
    assert formatear_pesos(Decimal("15000")) == "$15.000"
    assert formatear_pesos(Decimal("1250000.00")) == "$1.250.000"
    assert formatear_pesos(Decimal("950")) == "$950"
    assert formatear_pesos(Decimal("10.50")) == "$10,50"


def test_formatear_fecha():
    assert formatear_fecha(date(2026, 12, 5)) == "05/12/2026"


async def test_guarda_y_lista_gastos(sesiones):
    async with sesiones() as session:
        await guardar_gasto(session, DUENO_ID, leer_gasto(["10000", "comida"]), date(2026, 12, 20))
        await guardar_gasto(session, DUENO_ID, leer_gasto(["5000", "transporte", "bus"]), date(2026, 12, 22))
        await guardar_gasto(session, DUENO_ID, leer_gasto(["7000", "casa"]), date(2026, 12, 22))
        await guardar_gasto(session, OTRO_ID, leer_gasto(["99000", "otro"]), date(2026, 12, 22))

    async with sesiones() as session:
        gastos = await ultimos_gastos(session, DUENO_ID, limite=10)

    # Más reciente primero; en el mismo día, el último que se guardó.
    assert [g.categoria for g in gastos] == ["casa", "transporte", "comida"]
    assert gastos[1].monto == Decimal(5000)
    assert gastos[1].descripcion == "bus"
    assert all(g.moneda == "COP" for g in gastos)
    assert all(g.creado_en is not None for g in gastos)


async def test_respeta_el_limite(sesiones):
    async with sesiones() as session:
        for i in range(5):
            await guardar_gasto(session, DUENO_ID, leer_gasto([str(1000 + i), "comida"]), date(2026, 12, 22))
        gastos = await ultimos_gastos(session, DUENO_ID, limite=2)
    assert [g.monto for g in gastos] == [Decimal(1004), Decimal(1003)]
