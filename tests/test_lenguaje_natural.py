"""Pruebas de punta a punta de los gastos escritos como se habla. Los updates pasan por la
Application real de python-telegram-bot, y Claude se reemplaza por un intérprete falso."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from telegram import CallbackQuery, Chat, Message, User

from app.bot import BOTON_REGISTRAR, BOTON_ULTIMOS, MENU, build_application, hoy
from app.interprete import GastoInterpretado, InterpretacionFallida, NoEsGasto, Uso
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO
from tests.test_conversacion import Charla, gastos_guardados

USO = Uso(tokens_entrada=500, tokens_salida=80, segundos=0.5)


class InterpreteFalso:
    """Devuelve lo que la prueba le prepara y recuerda qué se le preguntó."""

    modelo = "modelo-de-prueba"

    def __init__(self):
        self.resultado: GastoInterpretado | Exception | None = None
        self.preguntas: list[tuple[str, list[str], date]] = []

    def preparar(self, **campos) -> None:
        base = dict(
            monto=Decimal(20000),
            categoria="Antojo",
            categoria_nueva=None,
            descripcion="helado",
            fecha=None,
            uso=USO,
        )
        base.update(campos)
        self.resultado = base

    async def interpretar(self, texto, categorias, hoy_):
        self.preguntas.append((texto, categorias, hoy_))
        if isinstance(self.resultado, Exception):
            raise self.resultado
        datos = dict(self.resultado)
        datos["fecha"] = datos["fecha"] or hoy_
        return GastoInterpretado(**datos)


@pytest.fixture
def interprete():
    return InterpreteFalso()


@pytest.fixture
async def charla(sesiones, monkeypatch, interprete):
    application = build_application(
        TOKEN_FALSO, DUENO_ID, webhook_mode=True, sesiones=sesiones, interprete=interprete
    )
    bot_usuario = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    application.bot._bot_user = bot_usuario
    c = Charla(application)
    c.teclados_editados = []

    async def get_me(self, *args, **kwargs):
        return bot_usuario

    async def reply_text(self, text, *args, reply_markup=None, **kwargs):
        c.respuestas.append((text, reply_markup))

    async def answer(self, text=None, *args, **kwargs):
        c.avisos.append(text)

    async def edit_message_text(self, text, *args, reply_markup=None, **kwargs):
        c.ediciones.append(text)
        c.teclados_editados.append(reply_markup)

    async def send_action(self, *args, **kwargs):
        return True

    monkeypatch.setattr(Message, "reply_text", reply_text)
    monkeypatch.setattr(CallbackQuery, "answer", answer)
    monkeypatch.setattr(CallbackQuery, "edit_message_text", edit_message_text)
    monkeypatch.setattr(Chat, "send_action", send_action)
    monkeypatch.setattr(type(application.bot), "get_me", get_me)
    await application.initialize()
    yield c
    await application.shutdown()


def botones_editados(charla) -> dict[str, str]:
    teclado = charla.teclados_editados[-1]
    return {b.text: b.callback_data for fila in teclado.inline_keyboard for b in fila}


def hoy_bogota() -> date:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/Bogota")).date()


async def test_entiende_confirma_y_guarda(charla, interprete, sesiones):
    interprete.preparar()
    await charla.escribir("me comí un helado de 20 lucas")

    texto, categorias, fecha = interprete.preguntas[0]
    assert texto == "me comí un helado de 20 lucas"
    assert categorias == ["Desayuno", "Almuerzo", "Cena", "Antojo"]
    assert fecha == hoy_bogota()

    assert charla.ultima.startswith("Entendí esto:")
    assert "• Monto: $20.000" in charla.ultima
    assert "• Categoría: Antojo" in charla.ultima
    assert "• Fecha: hoy, " in charla.ultima
    assert "• Descripción: helado" in charla.ultima
    assert charla.ultima.endswith("¿Lo guardo?")
    botones = charla.botones()
    assert list(botones) == ["Guardar", "Cambiar categoría", "Cambiar monto", "Cancelar"]
    # Todavía no se guarda nada.
    assert await gastos_guardados(sesiones) == []

    await charla.tocar(botones["Guardar"])
    assert charla.ediciones[-1] == "Guardado."
    assert charla.ultima.startswith("Listo, guardé $20.000 en Antojo (helado) con fecha ")
    assert charla.ultimo_teclado is MENU

    [guardado] = await gastos_guardados(sesiones)
    assert guardado.monto == Decimal(20000)
    assert guardado.categoria.nombre == "Antojo"
    assert guardado.descripcion == "helado"
    assert guardado.fecha == hoy_bogota()


async def test_guarda_con_la_fecha_que_entendio(charla, interprete, sesiones):
    ayer = hoy_bogota() - timedelta(days=1)
    interprete.preparar(fecha=ayer, categoria="Almuerzo", descripcion=None, monto=Decimal(18500))
    await charla.escribir("ayer almuerzo 18.500")
    assert f"• Fecha: ayer, {ayer.strftime('%d/%m/%Y')}" in charla.ultima
    assert "Descripción" not in charla.ultima
    await charla.tocar(charla.botones()["Guardar"])
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.fecha == ayer
    assert guardado.descripcion is None


async def test_cancelar_no_guarda(charla, interprete, sesiones):
    interprete.preparar()
    await charla.escribir("helado 20 mil")
    await charla.tocar(charla.botones()["Cancelar"])
    assert charla.ediciones[-1] == "Cancelado."
    assert charla.ultima == "Listo, no guardé nada."
    assert await gastos_guardados(sesiones) == []


async def test_cancelar_con_comando(charla, interprete, sesiones):
    interprete.preparar()
    await charla.escribir("helado 20 mil")
    guardar = charla.botones()["Guardar"]
    await charla.escribir("/cancelar")
    assert charla.ultima == "Listo, no guardé nada."
    await charla.tocar(guardar)
    assert charla.avisos[-1].startswith("Ese botón ya no está activo")
    assert await gastos_guardados(sesiones) == []


async def test_cambiar_categoria(charla, interprete, sesiones):
    interprete.preparar(categoria="Antojo")
    await charla.escribir("20 mil")
    await charla.tocar(charla.botones()["Cambiar categoría"])
    assert charla.ediciones[-1] == "¿En qué categoría va?"
    opciones = botones_editados(charla)
    assert list(opciones) == ["Desayuno", "Almuerzo", "Cena", "Antojo", "Volver", "Cancelar"]

    await charla.tocar(opciones["Cena"])
    assert "• Categoría: Cena" in charla.ediciones[-1]
    await charla.tocar(botones_editados(charla)["Guardar"])
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.categoria.nombre == "Cena"


async def test_volver_deja_todo_igual(charla, interprete):
    interprete.preparar()
    await charla.escribir("20 mil")
    await charla.tocar(charla.botones()["Cambiar categoría"])
    await charla.tocar(botones_editados(charla)["Volver"])
    assert "• Categoría: Antojo" in charla.ediciones[-1]


async def test_cambiar_monto(charla, interprete, sesiones):
    interprete.preparar(monto=Decimal(2000))
    await charla.escribir("dos lucas de tinto")
    await charla.tocar(charla.botones()["Cambiar monto"])
    assert charla.ediciones[-1].startswith("Escribe el monto correcto")

    await charla.escribir("veinte")
    assert charla.ultima.startswith("No entendí el monto")
    assert len(interprete.preguntas) == 1  # el monto corregido no se le manda a Claude

    await charla.escribir("2.500")
    assert "• Monto: $2.500" in charla.ultima
    await charla.tocar(charla.botones()["Guardar"])
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.monto == Decimal(2500)


async def test_sin_categoria_pide_elegirla_y_ofrece_crear(charla, interprete, sesiones):
    interprete.preparar(categoria=None, categoria_nueva="Transporte", descripcion="bus")
    await charla.escribir("gasté 20 mil en el bus")
    assert "• Categoría: sin elegir" in charla.ultima
    assert charla.ultima.endswith("Elige la categoría para guardarlo.")
    botones = charla.botones()
    assert "Guardar" not in botones
    assert "Crear «Transporte»" in botones

    await charla.tocar(botones["Crear «Transporte»"])
    assert "• Categoría: Transporte" in charla.ediciones[-1]
    await charla.tocar(botones_editados(charla)["Guardar"])
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.categoria.nombre == "Transporte"
    assert guardado.monto == Decimal(20000)


async def test_sin_categoria_ni_sugerencia(charla, interprete):
    interprete.preparar(categoria=None, categoria_nueva=None)
    await charla.escribir("20 mil en algo")
    assert list(charla.botones()) == ["Desayuno", "Almuerzo", "Cena", "Antojo", "Cancelar"]


async def test_no_es_gasto(charla, interprete, sesiones):
    interprete.resultado = NoEsGasto("x")
    await charla.escribir("hola, ¿cómo vas?")
    assert charla.ultima.startswith("No vi un gasto con su monto en ese mensaje.")
    assert charla.ultimo_teclado is MENU


async def test_si_claude_falla_el_bot_responde_y_sigue(charla, interprete, sesiones):
    interprete.resultado = InterpretacionFallida("La clave de la API de Claude no funciona.")
    await charla.escribir("gasté 20 mil")
    assert charla.ultima.startswith("La clave de la API de Claude no funciona.")
    assert BOTON_REGISTRAR in charla.ultima
    assert charla.ultimo_teclado is MENU

    # El resto del bot sigue funcionando.
    await charla.escribir(BOTON_ULTIMOS)
    assert charla.ultima.startswith("Todavía no tienes gastos guardados")


async def test_boton_de_un_gasto_anterior_no_sirve(charla, interprete, sesiones):
    interprete.preparar(monto=Decimal(1000))
    await charla.escribir("mil")
    guardar_viejo = charla.botones()["Guardar"]
    interprete.preparar(monto=Decimal(5000))
    await charla.escribir("cinco mil")

    await charla.tocar(guardar_viejo)
    assert charla.avisos[-1].startswith("Ese botón ya no está activo")
    assert await gastos_guardados(sesiones) == []

    await charla.tocar(charla.botones()["Guardar"])
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.monto == Decimal(5000)


async def test_empezar_registro_con_botones_descarta_lo_pendiente(charla, interprete, sesiones):
    interprete.preparar()
    await charla.escribir("helado 20 mil")
    guardar = charla.botones()["Guardar"]
    await charla.escribir(BOTON_REGISTRAR)
    assert charla.ultima.startswith("¿Cuánto gastaste?")
    # Durante el registro con botones, lo escrito es el monto, no se manda a Claude.
    await charla.escribir("3.000")
    assert charla.ultima == "¿En qué categoría va $3.000?"
    assert len(interprete.preguntas) == 1
    await charla.tocar(guardar)
    assert await gastos_guardados(sesiones) == []


async def test_otra_persona_no_puede_usarlo(charla, interprete):
    interprete.preparar()
    await charla.escribir("helado 20 mil", user_id=OTRO_ID)
    assert interprete.preguntas == []
    assert charla.respuestas == []


async def test_sin_interprete_explica_que_falta(charla):
    # Igual que cuando falta ANTHROPIC_API_KEY o CLAUDE_MODEL en el .env.
    charla.application.bot_data["interprete"] = None
    await charla.escribir("gasté 20 mil en el bus")
    assert charla.ultima.startswith("No entendí ese mensaje.")
    assert "ANTHROPIC_API_KEY" in charla.ultima
    assert "CLAUDE_MODEL" in charla.ultima


def test_sin_interprete_por_defecto():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert application.bot_data["interprete"] is None


def test_hoy_usa_la_zona_horaria(sesiones):
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True, sesiones=sesiones)

    class Contexto:
        bot_data = application.bot_data

    assert hoy(Contexto()) == hoy_bogota()
