"""Pruebas del registro con botones, de punta a punta: los updates pasan por la Application
real de python-telegram-bot (con su ConversationHandler), pero sin llamar a Telegram."""

from decimal import Decimal

import pytest
from telegram import CallbackQuery, Message, Update, User

from app.bot import (
    BOTON_REGISTRAR,
    BOTON_ULTIMOS,
    CB_CANCELAR,
    CB_CATEGORIA,
    CB_NUEVA,
    CB_PARECIDA_NO,
    CB_PARECIDA_SI,
    CB_SIN_DESCRIPCION,
    MENU,
    build_application,
)
from app.categorias import buscar_por_nombre, listar_categorias
from app.gastos import ultimos_gastos
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO, boton, mensaje


class Charla:
    """Envía mensajes y toques de botón al bot y guarda lo que el bot responde."""

    def __init__(self, application):
        self.application = application
        self.respuestas: list[tuple[str, object]] = []  # (texto, teclado)
        self.ediciones: list[str] = []
        self.avisos: list[str | None] = []
        self._update_id = 0

    async def _procesar(self, data: dict) -> None:
        self._update_id += 1
        data["update_id"] = self._update_id
        await self.application.process_update(Update.de_json(data, self.application.bot))

    async def escribir(self, texto: str, user_id: int = DUENO_ID) -> None:
        await self._procesar(mensaje(user_id, texto))

    async def tocar(self, data: str, user_id: int = DUENO_ID) -> None:
        await self._procesar(boton(user_id, data))

    @property
    def ultima(self) -> str:
        return self.respuestas[-1][0]

    @property
    def ultimo_teclado(self):
        return self.respuestas[-1][1]

    def botones(self) -> dict[str, str]:
        """Texto de cada botón del último mensaje -> su callback_data."""
        return {b.text: b.callback_data for fila in self.ultimo_teclado.inline_keyboard for b in fila}


@pytest.fixture
async def charla(sesiones, monkeypatch):
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True, sesiones=sesiones)
    # Los comandos necesitan saber el nombre del bot; normalmente lo pide a Telegram.
    bot_usuario = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    application.bot._bot_user = bot_usuario
    c = Charla(application)

    async def get_me(self, *args, **kwargs):
        return bot_usuario

    async def reply_text(self, text, *args, reply_markup=None, **kwargs):
        c.respuestas.append((text, reply_markup))

    async def answer(self, text=None, *args, **kwargs):
        c.avisos.append(text)

    async def edit_message_text(self, text, *args, **kwargs):
        c.ediciones.append(text)

    monkeypatch.setattr(Message, "reply_text", reply_text)
    monkeypatch.setattr(CallbackQuery, "answer", answer)
    monkeypatch.setattr(CallbackQuery, "edit_message_text", edit_message_text)
    monkeypatch.setattr(type(application.bot), "get_me", get_me)
    await application.initialize()
    yield c
    await application.shutdown()


async def id_de(sesiones, nombre: str) -> int:
    async with sesiones() as session:
        return (await buscar_por_nombre(session, nombre)).id


async def gastos_guardados(sesiones):
    async with sesiones() as session:
        return await ultimos_gastos(session, DUENO_ID, limite=50)


async def test_start_muestra_el_menu(charla):
    await charla.escribir("/start")
    assert "Hola, soy tu bot de gastos" in charla.ultima
    assert charla.ultimo_teclado is MENU


async def test_registrar_con_categoria_fija_y_descripcion(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    assert charla.ultima.startswith("¿Cuánto gastaste?")

    await charla.escribir("15.000")
    assert charla.ultima == "¿En qué categoría va $15.000?"
    botones = charla.botones()
    # Las fijas salen primero y en su orden, luego crear y cancelar.
    assert list(botones) == ["Desayuno", "Almuerzo", "Cena", "Antojo", "Nueva categoría", "Cancelar"]

    await charla.tocar(botones["Almuerzo"])
    assert charla.ediciones[-1] == "Categoría: Almuerzo"
    assert charla.ultima.startswith("¿Quieres agregar una descripción?")

    await charla.escribir("con  Ana")
    assert charla.ultima.startswith("Listo, guardé $15.000 en Almuerzo (con Ana) con fecha ")
    assert charla.ultimo_teclado is MENU

    [guardado] = await gastos_guardados(sesiones)
    assert guardado.monto == Decimal(15000)
    assert guardado.categoria.nombre == "Almuerzo"
    assert guardado.descripcion == "con Ana"


async def test_registrar_sin_descripcion(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("3500")
    await charla.tocar(f"{CB_CATEGORIA}{await id_de(sesiones, 'Antojo')}")
    await charla.tocar(CB_SIN_DESCRIPCION)
    assert charla.ultima.startswith("Listo, guardé $3.500 en Antojo con fecha ")
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.descripcion is None


async def test_monto_invalido_vuelve_a_preguntar(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("mucho")
    assert "No entendí el monto «mucho»" in charla.ultima
    await charla.escribir("2000")
    assert charla.ultima == "¿En qué categoría va $2.000?"


async def test_texto_cuando_esperaba_un_boton(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("2000")
    await charla.escribir("almuerzo")
    assert charla.ultima.startswith("Toca uno de los botones")
    # Sigue en el mismo paso: tocar la categoría funciona.
    await charla.tocar(f"{CB_CATEGORIA}{await id_de(sesiones, 'Almuerzo')}")
    assert charla.ultima.startswith("¿Quieres agregar una descripción?")


async def test_crear_categoria_nueva(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_NUEVA)
    assert charla.ultima.startswith("Escribe el nombre de la nueva categoría")

    await charla.escribir("  TRANSPORTE  público ")
    assert charla.ultima.startswith("¿Quieres agregar una descripción?")
    assert ("Creé la categoría Transporte público.", None) in charla.respuestas
    await charla.tocar(CB_SIN_DESCRIPCION)
    assert charla.ultima.startswith("Listo, guardé $8.000 en Transporte público")

    # La próxima vez sale entre los botones, después de las fijas.
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    assert list(charla.botones())[4] == "Transporte público"


async def test_crear_una_que_ya_existe_usa_la_existente(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_NUEVA)
    await charla.escribir("almuérzo")
    assert ("Ya tienes la categoría Almuerzo, uso esa.", None) in charla.respuestas
    async with sesiones() as session:
        assert len(await listar_categorias(session)) == 4


async def test_nombre_parecido_pregunta_y_si_usa_la_existente(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_NUEVA)
    await charla.escribir("almuerso")
    assert charla.ultima == "¿Quisiste decir Almuerzo?"
    assert charla.botones() == {
        "Sí, usar Almuerzo": CB_PARECIDA_SI,
        "No, crear Almuerso": CB_PARECIDA_NO,
        "Cancelar": CB_CANCELAR,
    }

    await charla.tocar(CB_PARECIDA_SI)
    await charla.tocar(CB_SIN_DESCRIPCION)
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.categoria.nombre == "Almuerzo"
    async with sesiones() as session:
        assert len(await listar_categorias(session)) == 4


async def test_nombre_parecido_y_no_crea_la_nueva(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_NUEVA)
    await charla.escribir("antojos")
    assert charla.ultima == "¿Quisiste decir Antojo?"
    await charla.tocar(CB_PARECIDA_NO)
    assert charla.ediciones[-1] == "Creé la categoría Antojos."
    await charla.tocar(CB_SIN_DESCRIPCION)
    [guardado] = await gastos_guardados(sesiones)
    assert guardado.categoria.nombre == "Antojos"


async def test_nombre_invalido_vuelve_a_preguntar(charla):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_NUEVA)
    await charla.escribir("!!")
    assert "al menos una letra" in charla.ultima
    await charla.escribir("Mercado")
    assert ("Creé la categoría Mercado.", None) in charla.respuestas


async def test_cancelar_no_guarda_nada(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("8000")
    await charla.tocar(CB_CANCELAR)
    assert charla.ediciones[-1] == "Registro cancelado."
    assert charla.ultima == "Listo, no guardé nada."
    assert await gastos_guardados(sesiones) == []
    # Después de cancelar, un número suelto ya no es un monto.
    await charla.escribir("8000")
    assert charla.ultima.startswith("No entendí ese mensaje")


async def test_comando_cancelar(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir("/cancelar")
    assert charla.ultima == "Listo, no guardé nada."


async def test_ultimos_en_mitad_del_registro_lo_cierra(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR)
    await charla.escribir(BOTON_ULTIMOS)
    assert charla.ultima.startswith("Todavía no tienes gastos guardados")
    await charla.escribir("8000")
    assert charla.ultima.startswith("No entendí ese mensaje")


async def test_boton_de_un_registro_que_ya_termino(charla, sesiones):
    await charla.tocar(f"{CB_CATEGORIA}{await id_de(sesiones, 'Cena')}")
    assert "ya no está activo" in charla.avisos[-1]
    assert await gastos_guardados(sesiones) == []


async def test_otra_persona_no_puede_registrar(charla, sesiones):
    await charla.escribir(BOTON_REGISTRAR, user_id=OTRO_ID)
    await charla.escribir("8000", user_id=OTRO_ID)
    assert charla.respuestas == []


async def test_boton_ultimos_lista_los_gastos(charla, sesiones):
    await charla.escribir("/gasto 2950 cena")
    await charla.escribir(BOTON_ULTIMOS)
    assert charla.ultima.startswith("Tu último gasto:\n• ")
    assert "· $2.950 · Cena" in charla.ultima
