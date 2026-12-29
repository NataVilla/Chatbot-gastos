"""Modo de desarrollo: el bot le pregunta a Telegram por mensajes nuevos (polling).

No necesita dominio ni túnel. Corre con:  python -m app.polling
"""

import logging

from telegram import Update
from telegram.ext import Application

from app.bot import build_application
from app.config import get_settings
from app.db import crear_engine, crear_sesiones
from app.consultor import crear_consultor
from app.demo import Tope
from app.interprete import crear_interprete

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)


def main() -> None:
    settings = get_settings()
    engine = crear_engine(settings.database_url)

    async def cerrar_base_de_datos(_: Application) -> None:
        await engine.dispose()

    application = build_application(
        settings.telegram_bot_token,
        settings.allowed_user_id,
        webhook_mode=False,
        sesiones=crear_sesiones(engine),
        zona_horaria=settings.timezone,
        interprete=crear_interprete(settings.clave_claude, settings.claude_model, settings.claude_effort),
        consultor=crear_consultor(settings.clave_claude, settings.claude_model, settings.claude_effort),
        al_cerrar=cerrar_base_de_datos,
        modo_demo=settings.modo_demo,
        tope=Tope(settings.demo_limite_por_persona, settings.demo_limite_total),
    )
    # drop_pending_updates descarta mensajes viejos; run_polling borra el webhook si había uno.
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
