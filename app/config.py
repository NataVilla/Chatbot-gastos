"""Configuración leída de variables de entorno (o del archivo .env)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WEBHOOK_PATH = "/webhook/telegram"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    telegram_bot_token: str
    allowed_user_id: int | None = None
    webhook_url: str | None = None
    webhook_secret: str | None = None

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
