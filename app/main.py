"""App FastAPI: recibe los mensajes de Telegram por webhook."""

import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request
from telegram import Update
from telegram.ext import Application

from app import __version__
from app.bot import build_application
from app.config import WEBHOOK_PATH, Settings, get_settings
from app.db import crear_engine, crear_sesiones
from app.consultor import crear_consultor
from app.demo import Tope
from app.interprete import crear_interprete

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
# httpx registra cada URL, y la URL de Telegram lleva el token: lo silenciamos.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, telegram_app: Application | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = None
    if telegram_app is None:
        engine = crear_engine(settings.database_url)
        telegram_app = build_application(
            settings.telegram_bot_token,
            settings.allowed_user_id,
            webhook_mode=True,
            sesiones=crear_sesiones(engine),
            zona_horaria=settings.timezone,
            interprete=crear_interprete(settings.clave_claude, settings.claude_model, settings.claude_effort),
            consultor=crear_consultor(settings.clave_claude, settings.claude_model, settings.claude_effort),
            modo_demo=settings.modo_demo,
            tope=Tope(settings.demo_limite_por_persona, settings.demo_limite_total),
        )

    if not settings.webhook_secret:
        logger.warning("WEBHOOK_SECRET está vacío: cualquiera que conozca la URL podría enviar updates.")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await telegram_app.initialize()
        if settings.full_webhook_url:
            await telegram_app.bot.set_webhook(
                url=settings.full_webhook_url,
                secret_token=settings.webhook_secret,
                allowed_updates=Update.ALL_TYPES,
            )
            logger.info("Webhook registrado en %s", settings.full_webhook_url)
        else:
            logger.warning("WEBHOOK_URL está vacío: Telegram no sabrá a dónde enviar los mensajes.")
        await telegram_app.start()
        yield
        await telegram_app.stop()
        await telegram_app.shutdown()
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="Chatbot de gastos", version=__version__, lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.post(WEBHOOK_PATH)
    async def telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: str | None = Header(default=None),
    ) -> dict:
        if settings.webhook_secret and not hmac.compare_digest(
            x_telegram_bot_api_secret_token or "", settings.webhook_secret
        ):
            raise HTTPException(status_code=403, detail="Secreto inválido")

        data = await request.json()
        update = Update.de_json(data, telegram_app.bot)
        await telegram_app.process_update(update)
        return {"ok": True}

    return app


_app: FastAPI | None = None


def __getattr__(name: str):
    # Permite `uvicorn app.main:app` sin construir la app al importar el módulo en los tests.
    # La app se construye una sola vez, aunque uvicorn la pida más de una.
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)
