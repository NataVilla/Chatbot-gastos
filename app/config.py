"""Configuración leída de variables de entorno (o del archivo .env)."""

from functools import lru_cache

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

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


def cambiar_nombre_de_base(url: str, nombre: str) -> str:
    """La misma conexión, pero a otra base del mismo servidor.

    En Railway el bot de demo usa el mismo PostgreSQL que el bot real, con su propia base:
    DATABASE_URL=${{Postgres.DATABASE_URL}} y NOMBRE_BASE=gastos_demo.
    """
    return make_url(url).set(database=nombre).render_as_string(hide_password=False)


class DatabaseSettings(BaseSettings):
    """Solo lo que necesita la base de datos. Alembic usa esta clase, así las
    migraciones no dependen del token de Telegram."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # Opcional: usa otra base del mismo servidor en lugar de la que trae DATABASE_URL.
    nombre_base: str | None = None

    @field_validator("database_url")
    @classmethod
    def con_driver_async(cls, value: str) -> str:
        # Los mensajes no muestran la URL: lleva la contraseña de la base.
        value = value.strip()
        if not value:
            raise ValueError(
                "DATABASE_URL está vacía. En Railway, revisa que exista el servicio de PostgreSQL "
                "y que la variable sea una referencia a él, por ejemplo ${{Postgres.DATABASE_URL}}."
            )
        if "${{" in value:
            raise ValueError(
                "DATABASE_URL tiene una referencia de Railway sin resolver. Revisa que el servicio "
                "de PostgreSQL exista y que el nombre dentro de ${{...}} sea el mismo del servicio."
            )
        try:
            make_url(value)
        except ArgumentError:
            raise ValueError(
                "DATABASE_URL no parece una conexión a una base de datos: debe empezar con "
                "postgresql:// (o postgres://)."
            ) from None
        return normalizar_database_url(value)

    @field_validator("nombre_base", mode="before")
    @classmethod
    def nombre_base_valido(cls, value):
        if value is None or (isinstance(value, str) and value.strip() == ""):
            return None
        value = value.strip()
        # Solo letras minúsculas, números y guion bajo: así el nombre sirve tal cual en SQL.
        if not all(c.islower() or c.isdigit() or c == "_" for c in value) or not value[0].isalpha():
            raise ValueError("NOMBRE_BASE debe empezar con letra y tener solo minúsculas, números o _")
        return value

    @model_validator(mode="after")
    def usar_nombre_base(self):
        if self.nombre_base:
            self.database_url = cambiar_nombre_de_base(self.database_url, self.nombre_base)
        return self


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
    # Railway la pone sola cuando el servicio tiene dominio público (sin https://).
    # Si WEBHOOK_URL está vacía, se usa esta.
    railway_public_domain: str | None = None
    # Zona horaria con la que se calcula la fecha de cada gasto.
    timezone: str = "America/Bogota"

    # --- Bot de demo (entrega 5) ---
    # True: el bot le responde a cualquiera, cada persona ve solo sus gastos y arranca con
    # gastos inventados. No se pueden crear categorías y Claude tiene un tope diario.
    modo_demo: bool = False
    # Mensajes al día que cada persona puede mandarle a Claude en la demo.
    demo_limite_por_persona: int = 20
    # Mensajes al día a Claude sumando a todas las personas de la demo.
    demo_limite_total: int = 150

    @field_validator(
        "allowed_user_id", "webhook_url", "webhook_secret", "railway_public_domain", mode="before"
    )
    @classmethod
    def vacio_es_none(cls, value):
        # En el .env una variable vacía llega como "", la tratamos como "no definida".
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("demo_limite_por_persona", "demo_limite_total")
    @classmethod
    def limite_no_negativo(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Los límites de la demo no pueden ser negativos")
        return value

    @property
    def full_webhook_url(self) -> str | None:
        base = self.webhook_url
        if not base and self.railway_public_domain:
            base = "https://" + self.railway_public_domain.strip().removeprefix("https://")
        if not base:
            return None
        return base.rstrip("/") + WEBHOOK_PATH


@lru_cache
def get_settings() -> Settings:
    return Settings()
