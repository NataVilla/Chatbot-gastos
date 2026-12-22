from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Bot

from app.config import Settings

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
    )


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
