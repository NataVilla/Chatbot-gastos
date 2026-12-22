from datetime import date
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

from sqlalchemy.exc import OperationalError

from app.bot import build_application, gasto, ultimos
from app.gastos import guardar_gasto, leer_gasto, ultimos_gastos
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO, mensaje
from tests.test_bot import handlers_que_responden


def preparar(sesiones, args: list[str], user_id: int = DUENO_ID):
    """Un update y un context de mentira, con una base de datos de prueba de verdad."""
    update = MagicMock()
    update.effective_user.id = user_id
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = args
    context.bot_data = {"sesiones": sesiones, "zona_horaria": ZoneInfo("America/Bogota")}
    return update, context


def respuesta(update) -> str:
    return update.message.reply_text.await_args.args[0]


def test_comandos_solo_para_el_dueno():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(DUENO_ID, "/gasto 15000 comida")) == [gasto]
    assert handlers_que_responden(application, mensaje(DUENO_ID, "/ultimos")) == [ultimos]
    assert handlers_que_responden(application, mensaje(OTRO_ID, "/gasto 15000 comida")) == []
    assert handlers_que_responden(application, mensaje(OTRO_ID, "/ultimos")) == []


async def test_gasto_guarda_y_confirma(sesiones):
    update, context = preparar(sesiones, ["15.000", "comida", "almuerzo"])
    await gasto(update, context)

    texto = respuesta(update)
    assert texto.startswith("Listo, guardé $15.000 en comida (almuerzo) con fecha ")
    async with sesiones() as session:
        guardados = await ultimos_gastos(session, DUENO_ID, limite=10)
    assert len(guardados) == 1
    assert guardados[0].categoria == "comida"


async def test_gasto_con_error_explica_el_formato(sesiones):
    update, context = preparar(sesiones, ["mucho", "comida"])
    await gasto(update, context)

    texto = respuesta(update)
    assert "No entendí el monto «mucho»" in texto
    assert "/gasto <monto> <categoría> [descripción]" in texto
    async with sesiones() as session:
        assert await ultimos_gastos(session, DUENO_ID, limite=10) == []


async def test_gasto_avisa_si_falla_la_base():
    sesiones = MagicMock(side_effect=OperationalError("SELECT", {}, Exception("sin conexión")))
    update, context = preparar(sesiones, ["15000", "comida"])
    await gasto(update, context)
    assert "problema con la base de datos" in respuesta(update)


async def test_ultimos_sin_gastos(sesiones):
    update, context = preparar(sesiones, [])
    await ultimos(update, context)
    assert "Todavía no tienes gastos guardados" in respuesta(update)


async def test_ultimos_lista_y_suma(sesiones):
    async with sesiones() as session:
        await guardar_gasto(session, DUENO_ID, leer_gasto(["10.000", "comida", "almuerzo"]), date(2026, 12, 21))
        await guardar_gasto(session, DUENO_ID, leer_gasto(["2950", "transporte"]), date(2026, 12, 22))

    update, context = preparar(sesiones, [])
    await ultimos(update, context)

    assert respuesta(update) == (
        "Tus últimos 2 gastos:\n"
        "• 22/12/2026 · $2.950 · transporte\n"
        "• 21/12/2026 · $10.000 · comida · almuerzo\n"
        "\nTotal: $12.950"
    )


async def test_ultimos_con_cantidad(sesiones):
    async with sesiones() as session:
        for monto in ("1000", "2000", "3000"):
            await guardar_gasto(session, DUENO_ID, leer_gasto([monto, "comida"]), date(2026, 12, 22))

    update, context = preparar(sesiones, ["1"])
    await ultimos(update, context)
    assert respuesta(update).startswith("Tu último gasto:\n• 22/12/2026 · $3.000")


async def test_ultimos_no_muestra_gastos_de_otra_persona(sesiones):
    async with sesiones() as session:
        await guardar_gasto(session, OTRO_ID, leer_gasto(["5000", "comida"]), date(2026, 12, 22))
    update, context = preparar(sesiones, [])
    await ultimos(update, context)
    assert "Todavía no tienes gastos guardados" in respuesta(update)


async def test_ultimos_cantidad_invalida(sesiones):
    for args in (["cinco"], ["0"], ["51"]):
        update, context = preparar(sesiones, args)
        await ultimos(update, context)
        assert "un número de 1 a 50" in respuesta(update)
