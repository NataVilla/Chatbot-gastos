"""Configuración leída de variables de entorno (o del archivo .env)."""

from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.interprete import ESFUERZO_POR_DEFECTO, ESFUERZOS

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


class ClaudeSettings(BaseSettings):
    """Lo que necesita la API de Claude para entender gastos escritos como se habla.
    El script de evaluación usa solo esta clase, así no necesita Telegram ni la base."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SecretStr evita que la clave aparezca si se imprime la configuración.
    anthropic_api_key: SecretStr | None = None
    # Nombre del modelo, por ejemplo claude-haiku-5-5 o claude-sonnet-5-6.
    claude_model: str | None = None
    claude_effort: str = ESFUERZO_POR_DEFECTO

    @field_validator("anthropic_api_key", "claude_model", mode="before")
    @classmethod
    def vacio_es_none_claude(cls, value):
        if isinstance(value, str) and value.strip() == "":
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("claude_effort", mode="before")
    @classmethod
    def esfuerzo_valido(cls, value):
        value = (value or ESFUERZO_POR_DEFECTO).strip().lower()
        if value not in ESFUERZOS:
            raise ValueError(f"CLAUDE_EFFORT debe ser uno de: {', '.join(ESFUERZOS)}")
        return value

    @property
    def clave_claude(self) -> str | None:
        return self.anthropic_api_key.get_secret_value() if self.anthropic_api_key else None


class Settings(DatabaseSettings, ClaudeSettings):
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
