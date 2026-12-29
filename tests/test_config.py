import pytest

from app.config import normalizar_database_url


@pytest.mark.parametrize(
    "url, esperada",
    [
        ("postgres://u:c@host:5432/db", "postgresql+asyncpg://u:c@host:5432/db"),
        ("postgresql://u:c@host:5432/db", "postgresql+asyncpg://u:c@host:5432/db"),
        ("postgresql+asyncpg://u:c@host/db", "postgresql+asyncpg://u:c@host/db"),
        ("sqlite+aiosqlite://", "sqlite+aiosqlite://"),
    ],
)
def test_normaliza_la_url_de_la_base(url, esperada):
    assert normalizar_database_url(url) == esperada


def test_nombre_base_cambia_la_base_de_la_url():
    from app.config import DatabaseSettings

    ajustes = DatabaseSettings(database_url="postgresql://u:clave@postgres.railway.internal:5432/railway", nombre_base="gastos_demo")
    assert ajustes.database_url == "postgresql+asyncpg://u:clave@postgres.railway.internal:5432/gastos_demo"


@pytest.mark.parametrize("nombre", ["Demo", "1demo", "gastos-demo", "a; drop"])
def test_nombre_base_invalido(nombre):
    from pydantic import ValidationError

    from app.config import DatabaseSettings

    with pytest.raises(ValidationError):
        DatabaseSettings(database_url="postgresql://u:c@h/db", nombre_base=nombre)


def test_webhook_usa_el_dominio_de_railway_si_falta_webhook_url(settings):
    settings.railway_public_domain = "chatbot-gastos-production.up.railway.app"
    assert settings.full_webhook_url == "https://chatbot-gastos-production.up.railway.app/webhook/telegram"
    # Si WEBHOOK_URL está definida, gana ella.
    settings.webhook_url = "https://otro.ejemplo.com/"
    assert settings.full_webhook_url == "https://otro.ejemplo.com/webhook/telegram"


def test_modo_demo_por_defecto_apagado(settings):
    assert settings.modo_demo is False
    assert settings.demo_limite_por_persona == 20
    assert settings.demo_limite_total == 150
