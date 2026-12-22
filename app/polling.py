"""Modo de desarrollo: el bot le pregunta a Telegram por mensajes nuevos (polling).

No necesita dominio ni túnel. Corre con:  python -m app.polling
"""

import logging

from telegram import Update

from app.bot import build_application
from app.config import get_settings

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)


def main() -> None:
    settings = get_settings()
    application = build_application(
        settings.telegram_bot_token, settings.allowed_user_id, webhook_mode=False
    )
    # drop_pending_updates descarta mensajes viejos; run_polling borra el webhook si había uno.
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
