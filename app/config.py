"""Configuración leída de variables de entorno (o del archivo .env)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WEBHOOK_PATH = "/webhook/telegram"


def normalizar_database_url(url: str) -> str:
    """Asegura que la URL use el driver asíncrono asyncpg.

    Servicios como Railway entregan URLs del tipo postgres://... o postgresql://...,
    sin driver. SQLAlchemy necesita saber cuál usar, así que lo agregamos.
    """
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+asyncpg://" + url[len(prefijo):]
    return url


class DatabaseSettings(BaseSettings):
    """Solo lo que necesita la base de datos. Alembic usa esta clase, así las
    migraciones no dependen del token de Telegram."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str

    @field_validator("database_url")
    @classmethod
    def con_driver_async(cls, value: str) -> str:
        return normalizar_database_url(value.strip())


class Settings(DatabaseSettings):
    telegram_bot_token: str
    allowed_user_id: int | None = None
    webhook_url: str | None = None
    webhook_secret: str | None = None
    # Zona horaria con la que se calcula la fecha de cada gasto.
    timezone: str = "America/Bogota"

    @field_validator("allowed_user_id", "webhook_url", "webhook_secret", mode="before")
    @classmethod
    def vacio_es_none(cls, value):
        # En el .env una variable vacía llega como "", la tratamos como "no definida".
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @property
    def full_webhook_url(self) -> str | None:
        if not self.webhook_url:
            return None
        return self.webhook_url.rstrip("/") + WEBHOOK_PATH


@lru_cache
def get_settings() -> Settings:
    return Settings()
