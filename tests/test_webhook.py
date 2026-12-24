from fastapi.testclient import TestClient
from telegram import Update

from app import __version__
from app.config import WEBHOOK_PATH
from app.main import create_app
from tests.conftest import DUENO_ID, mensaje


def test_health(settings, fake_telegram_app):
    with TestClient(create_app(settings, fake_telegram_app)) as client:
        assert client.get("/health").json() == {"status": "ok", "version": __version__}
    fake_telegram_app.initialize.assert_awaited_once()
    fake_telegram_app.shutdown.assert_awaited_once()


def test_webhook_rechaza_secreto_incorrecto(settings, fake_telegram_app):
    with TestClient(create_app(settings, fake_telegram_app)) as client:
        r = client.post(
            WEBHOOK_PATH,
            json=mensaje(DUENO_ID, "hola"),
            headers={"X-Telegram-Bot-Api-Secret-Token": "otro"},
        )
    assert r.status_code == 403
    fake_telegram_app.process_update.assert_not_awaited()


def test_webhook_rechaza_sin_secreto(settings, fake_telegram_app):
    with TestClient(create_app(settings, fake_telegram_app)) as client:
        r = client.post(WEBHOOK_PATH, json=mensaje(DUENO_ID, "hola"))
    assert r.status_code == 403


def test_webhook_pasa_el_update_al_bot(settings, fake_telegram_app):
    with TestClient(create_app(settings, fake_telegram_app)) as client:
        r = client.post(
            WEBHOOK_PATH,
            json=mensaje(DUENO_ID, "hola"),
            headers={"X-Telegram-Bot-Api-Secret-Token": "secreto-de-prueba"},
        )
    assert r.status_code == 200
    update = fake_telegram_app.process_update.await_args.args[0]
    assert isinstance(update, Update)
    assert update.message.text == "hola"


def test_registra_webhook_si_hay_url(settings, fake_telegram_app, monkeypatch):
    from unittest.mock import AsyncMock

    settings.webhook_url = "https://ejemplo.trycloudflare.com/"
    set_webhook = AsyncMock()
    monkeypatch.setattr(type(fake_telegram_app.bot), "set_webhook", set_webhook)
    with TestClient(create_app(settings, fake_telegram_app)):
        pass
    kwargs = set_webhook.await_args.kwargs
    assert kwargs["url"] == "https://ejemplo.trycloudflare.com/webhook/telegram"
    assert kwargs["secret_token"] == "secreto-de-prueba"
