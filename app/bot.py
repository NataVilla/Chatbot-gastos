"""Lógica del bot de Telegram: handlers y construcción de la aplicación."""

import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

logger = logging.getLogger(__name__)


async def mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/miid: responde con el ID de quien escribe. Solo revela su propio ID."""
    user = update.effective_user
    await update.message.reply_text(
        f"Tu ID de Telegram es {user.id}. Ponlo en ALLOWED_USER_ID en tu archivo .env."
    )


async def eco(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Responde 'Recibí: …' con el mismo texto que llegó."""
    await update.message.reply_text(f"Recibí: {update.message.text}")


def register_handlers(application: Application, allowed_user_id: int | None) -> None:
    application.add_handler(CommandHandler("miid", mi_id))

    if allowed_user_id is None:
        logger.warning(
            "ALLOWED_USER_ID no está definido: el bot no responderá mensajes "
            "(usa /miid para conocer tu ID)."
        )
        return

    solo_dueno = filters.User(user_id=allowed_user_id)
    application.add_handler(
        MessageHandler(solo_dueno & filters.TEXT & ~filters.COMMAND, eco)
    )


def build_application(token: str, allowed_user_id: int | None, *, webhook_mode: bool) -> Application:
    builder = Application.builder().token(token)
    if webhook_mode:
        # En modo webhook FastAPI recibe los mensajes; no hace falta la cola interna de polling.
        builder = builder.updater(None)
    application = builder.build()
    register_handlers(application, allowed_user_id)
    return application
