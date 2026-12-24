from unittest.mock import AsyncMock, MagicMock

from telegram import Bot, Update, User

from app.bot import MENU, build_application, mi_id, texto_libre
from tests.conftest import DUENO_ID, OTRO_ID, TOKEN_FALSO, mensaje


def bot_de_prueba() -> Bot:
    bot = Bot(TOKEN_FALSO)
    # Los comandos necesitan saber el nombre del bot; normalmente lo pide a Telegram.
    bot._bot_user = User(id=999, is_bot=True, first_name="Gastos", username="gastos_prueba_bot")
    return bot


def handlers_que_responden(application, data: dict):
    update = Update.de_json(data, bot_de_prueba())
    return [
        h.callback
        for grupo in application.handlers.values()
        for h in grupo
        if h.check_update(update)
    ]


def test_responde_al_dueno():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(DUENO_ID, "hola")) == [texto_libre]


def test_ignora_a_otras_personas():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(OTRO_ID, "hola")) == []


def test_miid_funciona_para_cualquiera():
    application = build_application(TOKEN_FALSO, DUENO_ID, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(OTRO_ID, "/miid")) == [mi_id]


def test_sin_allowed_user_id_no_responde_mensajes():
    application = build_application(TOKEN_FALSO, None, webhook_mode=True)
    assert handlers_que_responden(application, mensaje(DUENO_ID, "hola")) == []
    assert handlers_que_responden(application, mensaje(DUENO_ID, "/miid")) == [mi_id]


async def test_texto_libre_recuerda_el_menu():
    update = MagicMock()
    update.message.text = "almuerzo 15000"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {"interprete": None}
    await texto_libre(update, context)
    texto = update.message.reply_text.await_args.args[0]
    assert texto.startswith("No entendí ese mensaje")
    # Sin clave ni modelo, el bot explica qué falta para escribir gastos como se habla.
    assert "ANTHROPIC_API_KEY" in texto
    assert update.message.reply_text.await_args.kwargs["reply_markup"] is MENU


async def test_miid_dice_el_id():
    update = MagicMock()
    update.effective_user.id = 4242
    update.message.reply_text = AsyncMock()
    await mi_id(update, MagicMock())
    assert "4242" in update.message.reply_text.await_args.args[0]
