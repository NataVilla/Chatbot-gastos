import os
from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Bot

from app.categorias import sembrar_categorias_fijas
from app.config import Settings
from app.db import crear_engine, crear_sesiones
from app.models import Base

TOKEN_FALSO = "123456:TOKEN-DE-PRUEBA"
DUENO_ID = 111
OTRO_ID = 222


@pytest.fixture
def settings() -> Settings:
    return Settings(
        telegram_bot_token=TOKEN_FALSO,
        allowed_user_id=DUENO_ID,
        webhook_url=None,
        webhook_secret="secreto-de-prueba",
        database_url="sqlite+aiosqlite://",
    )


@pytest.fixture
async def sesiones(tmp_path):
    """Una base de datos nueva para cada prueba, con las cuatro categorías fijas.

    Por defecto es SQLite en un archivo temporal (no necesita nada instalado).
    Para probar contra PostgreSQL define TEST_DATABASE_URL, por ejemplo:
    TEST_DATABASE_URL=postgresql+asyncpg://gastos:clave@localhost:5432/gastos_test
    """
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'prueba.db'}"
    engine = crear_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    sesiones = crear_sesiones(engine)
    async with sesiones() as session:
        await sembrar_categorias_fijas(session)
    yield sesiones
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
def fake_telegram_app():
    """Sustituye la Application de Telegram para no llamar a la red."""
    app = MagicMock()
    app.bot = Bot(TOKEN_FALSO)
    for metodo in ("initialize", "start", "stop", "shutdown", "process_update"):
        setattr(app, metodo, AsyncMock())
    return app


def mensaje(user_id: int, texto: str, update_id: int = 1) -> dict:
    """Un update de Telegram como el JSON que llega al webhook."""
    return {
        "update_id": update_id,
        "message": {
            "message_id": 10,
            "date": 1766400000,
            "chat": {"id": user_id, "type": "private"},
            "from": {"id": user_id, "is_bot": False, "first_name": "Prueba"},
            "text": texto,
            **(
                {"entities": [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]}
                if texto.startswith("/")
                else {}
            ),
        },
    }


def boton(user_id: int, data: str, update_id: int = 2) -> dict:
    """Un update de Telegram cuando alguien toca un botón del mensaje del bot."""
    return {
        "update_id": update_id,
        "callback_query": {
            "id": "77",
            "chat_instance": "1",
            "from": {"id": user_id, "is_bot": False, "first_name": "Prueba"},
            "data": data,
            "message": {
                "message_id": 11,
                "date": 1766400000,
                "chat": {"id": user_id, "type": "private"},
                "from": {"id": 999, "is_bot": True, "first_name": "Gastos"},
                "text": "¿En qué categoría va $15.000?",
            },
        },
    }
