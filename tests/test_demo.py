"""Pruebas del bot de demo: abierto a cualquiera, gastos inventados, sin categorías nuevas
y con tope diario de mensajes a Claude. Claude se reemplaza por un intérprete falso."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from telegram import CallbackQuery, Chat, Message, User

from app.bot import BIENVENIDA_DEMO, BOTON_REGISTRAR, SIN_CATEGORIAS_NUEVAS, build_application
from app.categorias import listar_categorias
from app.demo import (
    PLANTILLAS,
    Tope,
    TopeAlcanzado,
    gastos_inventados,
    preparar_persona,
    primer_dia_del_mes_anterior,
    reiniciar_persona,
    reservar_mensaje,
)
from app.gastos import guardar_gasto
from app.models import Gasto, UsoClaude
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO, mensaje
from tests.test_bot import handlers_que_responden
from tests.test_conversacion import Charla
from tests.test_lenguaje_natural import InterpreteFalso
from tests.test_lenguaje_natural import charla as charla  # noqa: F401 - fixture del bot personal

HOY = date(2026, 12, 29)


async def contar_gastos(sesiones, user_id: int) -> int:
    async with sesiones() as session:
        return await session.scalar(select(func.count()).select_from(Gasto).where(Gasto.telegram_user_id == user_id))


# --- Gastos inventados ---


def test_gastos_inventados_son_repetibles_y_razonables():
    desde = primer_dia_del_mes_anterior(HOY)
    assert desde == date(2026, 11, 1)
    gastos = gastos_inventados(desde, HOY, semilla=7)
    assert gastos == gastos_inventados(desde, HOY, semilla=7)
    assert gastos != gastos_inventados(desde, HOY, semilla=8)
    # Unos tres gastos por día en dos meses: suficiente para que el resumen tenga gráfico.
    assert 80 < len(gastos) < 400
    nombres = {p.categoria for p in PLANTILLAS}
    for fecha, categoria, monto, _ in gastos:
        assert desde <= fecha <= HOY
        assert categoria in nombres
        assert monto > 0 and monto % 500 == 0
    # Sin almuerzos ni transporte los fines de semana.
    assert not any(f.weekday() >= 5 and c in ("Almuerzo", "Transporte") for f, c, _, _ in gastos)


def test_primer_dia_del_mes_anterior_en_enero():
    assert primer_dia_del_mes_anterior(date(2027, 1, 15)) == date(2026, 12, 1)


async def test_preparar_persona_solo_la_primera_vez(sesiones):
    async with sesiones() as session:
        assert await preparar_persona(session, OTRO_ID, HOY) is True
    primera = await contar_gastos(sesiones, OTRO_ID)
    assert primera > 0
    async with sesiones() as session:
        assert await preparar_persona(session, OTRO_ID, HOY) is False
        nombres = [c.nombre for c in await listar_categorias(session)]
    assert await contar_gastos(sesiones, OTRO_ID) == primera
    assert "Transporte" in nombres and "Mercado" in nombres


async def test_reiniciar_borra_solo_los_gastos_de_esa_persona(sesiones):
    async with sesiones() as session:
        await preparar_persona(session, OTRO_ID, HOY)
        [almuerzo] = [c for c in await listar_categorias(session) if c.nombre == "Almuerzo"]
        await guardar_gasto(session, OTRO_ID, Decimal(999000), almuerzo, "escrito por la persona", HOY)
        await guardar_gasto(session, DUENO_ID, Decimal(15000), almuerzo, None, HOY)
        cantidad = await reiniciar_persona(session, OTRO_ID, HOY)
        montos = list(await session.scalars(select(Gasto.monto).where(Gasto.telegram_user_id == OTRO_ID)))
    assert cantidad == len(montos) > 0
    assert Decimal(999000) not in montos
    assert await contar_gastos(sesiones, DUENO_ID) == 1


# --- Tope diario de Claude ---


async def test_tope_por_persona(sesiones):
    tope = Tope(por_persona=2, total=100)
    async with sesiones() as session:
        await reservar_mensaje(session, OTRO_ID, HOY, tope)
        await reservar_mensaje(session, OTRO_ID, HOY, tope)
        with pytest.raises(TopeAlcanzado, match="2 mensajes al día"):
            await reservar_mensaje(session, OTRO_ID, HOY, tope)
        # Otra persona y otro día tienen su propio cupo.
        await reservar_mensaje(session, DUENO_ID, HOY, tope)
        await reservar_mensaje(session, OTRO_ID, HOY + timedelta(days=1), tope)
        uso = await session.get(UsoClaude, (HOY, OTRO_ID))
    assert uso.mensajes == 2


async def test_tope_total_del_dia(sesiones):
    tope = Tope(por_persona=10, total=3)
    async with sesiones() as session:
        for user_id in (1, 2, 3):
            await reservar_mensaje(session, user_id, HOY, tope)
        with pytest.raises(TopeAlcanzado, match="todos los mensajes a Claude de hoy"):
            await reservar_mensaje(session, 4, HOY, tope)


async def test_tope_en_cero_apaga_claude(sesiones):
    async with sesiones() as session:
        with pytest.raises(TopeAlcanzado):
            await reservar_mensaje(session, OTRO_ID, HOY, Tope(por_persona=0, total=100))


# --- El bot en modo demo ---


def test_demo_responde_a_cualquiera_y_el_normal_no():
    demo = build_application(TOKEN_FALSO, None, webhook_mode=True, modo_demo=True, tope=Tope(5, 50))
    normal = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(demo, mensaje(OTRO_ID, "/ultimos"))
    assert handlers_que_responden(demo, mensaje(OTRO_ID, "/reiniciar"))
    assert handlers_que_responden(normal, mensaje(OTRO_ID, "/ultimos")) == []
    # /reiniciar solo existe en la demo: en el bot personal no borra nada.
    assert all(h.__name__ != "reiniciar" for h in handlers_que_responden(normal, mensaje(DUENO_ID, "/reiniciar")))


def test_demo_no_responde_en_grupos():
    demo = build_application(TOKEN_FALSO, None, webhook_mode=True, modo_demo=True, tope=Tope(5, 50))
    datos = mensaje(OTRO_ID, "/ultimos")
    datos["message"]["chat"] = {"id": -100, "type": "group", "title": "Grupo"}
    assert handlers_que_responden(demo, datos) == []


@pytest.fixture
def interprete():
    return InterpreteFalso()


@pytest.fixture
async def demo(sesiones, monkeypatch, interprete):
    application = build_application(
        TOKEN_FALSO,
        None,
        webhook_mode=True,
        sesiones=sesiones,
        interprete=interprete,
        modo_demo=True,
        tope=Tope(por_persona=1, total=50),
    )
    bot_usuario = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    application.bot._bot_user = bot_usuario
    c = Charla(application)

    async def get_me(self, *args, **kwargs):
        return bot_usuario

    async def reply_text(self, text, *args, reply_markup=None, **kwargs):
        c.respuestas.append((text, reply_markup))

    async def answer(self, text=None, *args, **kwargs):
        c.avisos.append(text)

    async def edit_message_text(self, text, *args, reply_markup=None, **kwargs):
        c.ediciones.append(text)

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


async def test_start_en_la_demo_guarda_gastos_inventados(demo, sesiones):
    await demo.escribir("/start", user_id=OTRO_ID)
    assert demo.ultima == BIENVENIDA_DEMO
    primera = await contar_gastos(sesiones, OTRO_ID)
    assert primera > 0
    await demo.escribir("/start", user_id=OTRO_ID)
    assert await contar_gastos(sesiones, OTRO_ID) == primera

    await demo.escribir("/reiniciar", user_id=OTRO_ID)
    assert demo.ultima.startswith("Listo, borré tus gastos y te dejé ")


async def test_demo_no_ofrece_categorias_nuevas(demo):
    await demo.escribir(BOTON_REGISTRAR, user_id=OTRO_ID)
    await demo.escribir("15000", user_id=OTRO_ID)
    assert "Nueva categoría" not in demo.botones()
    # Aunque alguien mande el botón a mano, no se abre el paso de crear categoría.
    await demo.tocar("nueva", user_id=OTRO_ID)
    assert demo.avisos[-1] == SIN_CATEGORIAS_NUEVAS


async def test_demo_no_ofrece_crear_la_categoria_que_propone_claude(demo, interprete):
    interprete.preparar(categoria=None, categoria_nueva="Gimnasio", descripcion=None)
    await demo.escribir("pagué 80 mil del gimnasio", user_id=OTRO_ID)
    assert not any(texto.startswith("Crear") for texto in demo.botones())


async def test_demo_corta_claude_al_llegar_al_tope(demo, interprete):
    interprete.preparar()
    await demo.escribir("helado de 20 lucas", user_id=OTRO_ID)
    assert demo.ultima.startswith("Entendí esto:")
    await demo.escribir("otro helado de 20 lucas", user_id=OTRO_ID)
    assert "ya usaste los de hoy" in demo.ultima
    # El segundo mensaje no llegó a Claude.
    assert len(interprete.preguntas) == 1


async def test_el_bot_personal_no_tiene_tope(charla, interprete):
    interprete.preparar()
    for _ in range(3):
        await charla.escribir("helado de 20 lucas")
    assert len(interprete.preguntas) == 3
