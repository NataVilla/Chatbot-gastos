"""Pruebas de punta a punta del resumen del mes (/mes y su botón) y de las preguntas sobre
los gastos. Los updates pasan por la Application real; Claude se reemplaza por objetos falsos."""

from datetime import date
from decimal import Decimal

import pytest
from telegram import CallbackQuery, Chat, Message, User

from app.bot import BOTON_MES, BOTON_REGISTRAR, MENU, build_application, hoy, leer_mes, mes
from app.consultor import ConsultaFallida, HerramientasDeLaBase, Respuesta
from app.interprete import EsPregunta, NoEsGasto, Uso
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO, mensaje
from tests.test_bot import handlers_que_responden
from tests.test_consultas import guardar
from tests.test_conversacion import Charla
from tests.test_lenguaje_natural import InterpreteFalso, hoy_bogota

USO = Uso(tokens_entrada=900, tokens_salida=70, segundos=0.8)


class ConsultorFalso:
    modelo = "modelo-de-prueba"

    def __init__(self):
        self.resultado: str | Exception = "Este mes llevas $33.500 en almuerzos."
        self.preguntas = []

    async def responder(self, pregunta, categorias, hoy_, herramientas):
        self.preguntas.append((pregunta, categorias, hoy_, herramientas))
        if isinstance(self.resultado, Exception):
            raise self.resultado
        return Respuesta(texto=self.resultado, uso=USO, herramientas=("total_periodo",))


@pytest.fixture
def interprete():
    return InterpreteFalso()


@pytest.fixture
def consultor():
    return ConsultorFalso()


@pytest.fixture
async def charla(sesiones, monkeypatch, interprete, consultor):
    application = build_application(
        TOKEN_FALSO, DUENO_ID, webhook_mode=True, sesiones=sesiones, interprete=interprete, consultor=consultor
    )
    bot_usuario = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    application.bot._bot_user = bot_usuario
    c = Charla(application)
    c.fotos = []

    async def get_me(self, *args, **kwargs):
        return bot_usuario

    async def reply_text(self, text, *args, reply_markup=None, **kwargs):
        c.respuestas.append((text, reply_markup))

    async def reply_photo(self, photo, *args, caption=None, reply_markup=None, filename=None, **kwargs):
        c.fotos.append((photo, caption, filename))
        c.respuestas.append((caption, reply_markup))

    async def answer(self, text=None, *args, **kwargs):
        c.avisos.append(text)

    async def edit_message_text(self, text, *args, **kwargs):
        c.ediciones.append(text)

    async def send_action(self, *args, **kwargs):
        return True

    monkeypatch.setattr(Message, "reply_text", reply_text)
    monkeypatch.setattr(Message, "reply_photo", reply_photo)
    monkeypatch.setattr(CallbackQuery, "answer", answer)
    monkeypatch.setattr(CallbackQuery, "edit_message_text", edit_message_text)
    monkeypatch.setattr(Chat, "send_action", send_action)
    monkeypatch.setattr(type(application.bot), "get_me", get_me)
    await application.initialize()
    yield c
    await application.shutdown()


# --- El menú ---


def test_el_menu_tiene_el_boton_del_mes():
    assert [[b.text for b in fila] for fila in MENU.keyboard] == [
        ["Registrar gasto", "Últimos gastos"],
        ["Resumen del mes"],
    ]


def test_mes_solo_para_el_dueno():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(DUENO_ID, "/mes")) == [mes]
    # En el mismo grupo de handlers solo corre el primero que coincide.
    assert handlers_que_responden(application, mensaje(DUENO_ID, BOTON_MES))[0] is mes
    assert handlers_que_responden(application, mensaje(OTRO_ID, "/mes")) == []
    assert handlers_que_responden(application, mensaje(OTRO_ID, BOTON_MES)) == []


def test_leer_mes():
    hoy_ = date(2026, 12, 28)
    assert leer_mes([], hoy_) == (2026, 12)
    assert leer_mes(["2026-11"], hoy_) == (2026, 11)
    assert leer_mes(["2025-1"], hoy_) == (2025, 1)
    for malo in (["2027-01"], ["2026-13"], ["noviembre"], ["2026-11", "x"], ["1999-12"]):
        with pytest.raises(ValueError):
            leer_mes(malo, hoy_)


# --- /mes ---


async def test_boton_del_mes_envia_resumen_y_grafico(charla, sesiones):
    hoy_ = hoy_bogota()
    await guardar(sesiones, 15000, "Almuerzo", hoy_)
    await guardar(sesiones, 3500, "Antojo", hoy_)
    await charla.escribir(BOTON_MES)

    [(imagen, caption, archivo)] = charla.fotos
    assert imagen.startswith(b"\x89PNG")
    assert archivo == f"gastos-{hoy_.year}-{hoy_.month:02d}.png"
    assert caption.startswith("Resumen de ")
    assert "Total: $18.500 en 2 gastos" in caption
    assert "• Almuerzo: $15.000 (81%)" in caption
    assert charla.ultimo_teclado is MENU


async def test_mes_sin_gastos_no_envia_grafico(charla):
    await charla.escribir("/mes")
    assert charla.fotos == []
    assert charla.ultima.startswith("No tienes gastos guardados en ")


async def test_mes_de_otro_mes(charla, sesiones):
    await guardar(sesiones, 99000, "Almuerzo", date(2026, 11, 30))
    await charla.escribir("/mes 2026-11")
    [(_, caption, archivo)] = charla.fotos
    assert archivo == "gastos-2026-11.png"
    assert caption.startswith("Resumen de noviembre 2026")


async def test_mes_con_formato_malo(charla):
    await charla.escribir("/mes noviembre")
    assert charla.fotos == []
    assert "/mes 2026-11" in charla.ultima


async def test_mes_en_mitad_de_un_registro_lo_cierra(charla, interprete):
    interprete.resultado = NoEsGasto("x")
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir(BOTON_MES)
    assert charla.ultima.startswith("No tienes gastos guardados en ")
    # El registro quedó cerrado: un número escrito ya no se toma como el monto.
    await charla.escribir("15000")
    assert charla.ultima.startswith("No vi un gasto")


async def test_si_el_grafico_falla_igual_llega_el_texto(charla, sesiones, monkeypatch):
    await guardar(sesiones, 15000, "Almuerzo", hoy_bogota())

    def falla(_):
        raise RuntimeError("sin fuentes")

    monkeypatch.setattr("app.bot.grafico_png", falla)
    await charla.escribir("/mes")
    assert charla.fotos == []
    assert "Total: $15.000 en 1 gasto" in charla.ultima
    assert "No pude dibujar el gráfico" in charla.ultima


# --- Preguntas sobre los gastos ---


async def test_pregunta_la_responde_el_consultor(charla, interprete, consultor, sesiones):
    interprete.resultado = EsPregunta("x")
    await charla.escribir("¿cuánto gasté en almuerzos este mes?")

    [(pregunta, categorias, fecha, herramientas)] = consultor.preguntas
    assert pregunta == "¿cuánto gasté en almuerzos este mes?"
    assert categorias == ["Desayuno", "Almuerzo", "Cena", "Antojo"]
    assert fecha == hoy_bogota()
    assert isinstance(herramientas, HerramientasDeLaBase)
    assert herramientas.telegram_user_id == DUENO_ID
    assert charla.ultima == "Este mes llevas $33.500 en almuerzos."
    assert charla.ultimo_teclado is MENU


async def test_si_la_consulta_falla_el_bot_lo_dice(charla, interprete, consultor):
    interprete.resultado = EsPregunta("x")
    consultor.resultado = ConsultaFallida("No pude conectarme con Claude.")
    await charla.escribir("¿cuánto llevo en transporte?")
    assert charla.ultima.startswith("No pude conectarme con Claude.")
    assert BOTON_MES in charla.ultima
    assert charla.ultimo_teclado is MENU


async def test_un_gasto_no_pasa_por_el_consultor(charla, interprete, consultor):
    interprete.preparar(monto=Decimal(20000))
    await charla.escribir("gasté 20 mil en un helado")
    assert consultor.preguntas == []
    assert charla.ultima.startswith("Entendí esto:")


async def test_sin_consultor_la_pregunta_recibe_ayuda(sesiones, monkeypatch, interprete):
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True, sesiones=sesiones, interprete=interprete)
    bot_usuario = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    application.bot._bot_user = bot_usuario
    c = Charla(application)

    async def reply_text(self, text, *args, reply_markup=None, **kwargs):
        c.respuestas.append((text, reply_markup))

    async def send_action(self, *args, **kwargs):
        return True

    async def get_me(self, *args, **kwargs):
        return bot_usuario

    monkeypatch.setattr(Message, "reply_text", reply_text)
    monkeypatch.setattr(Chat, "send_action", send_action)
    monkeypatch.setattr(type(application.bot), "get_me", get_me)
    await application.initialize()
    interprete.resultado = EsPregunta("x")
    await c.escribir("¿cuánto gasté?")
    await application.shutdown()
    assert c.ultima.startswith("Por ahora no puedo responder preguntas.")


def test_hoy_usa_la_zona_de_colombia():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)

    class Contexto:
        bot_data = application.bot_data

    assert hoy(Contexto()) == hoy_bogota()
