"""Arranque del servicio web (lo usa la imagen de Docker, también en Railway).

Pasos:
1. Espera a que la base responda. En Railway la base puede estar dormida y tarda unos
   segundos en despertar.
2. Si la base de DATABASE_URL (o NOMBRE_BASE) no existe en el servidor, la crea.
   Así el bot de demo puede tener su propia base en el mismo PostgreSQL.
3. Aplica las migraciones que falten (alembic upgrade head). Si no falta ninguna, no hace nada.
4. Levanta la app con uvicorn en el puerto PORT (Railway lo pone solo; por defecto 8000).

Corre con:  python -m app.arranque
"""

import asyncio
import logging
import os
import re
import time
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.config import DatabaseSettings

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logger = logging.getLogger("arranque")
# alembic.ini sube el nivel general a WARNING al migrar: este logger sigue mostrando sus avisos.
logger.setLevel(logging.INFO)

RAIZ = Path(__file__).resolve().parent.parent
PUERTO_POR_DEFECTO = "8000"
# Segundos que se espera a que la base responda antes de rendirse.
ESPERA_MAXIMA = 90
PAUSA_ENTRE_INTENTOS = 3
# Nombre de base que se puede crear sin riesgo: empieza con letra; minúsculas, números y _.
_NOMBRE_SEGURO = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


class ArranqueFallido(RuntimeError):
    """No se pudo preparar la base. El mensaje explica qué revisar."""


def dsn_de_asyncpg(url: str) -> str:
    """asyncpg no entiende el prefijo de SQLAlchemy (postgresql+asyncpg://)."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def es_postgres(url: str) -> bool:
    return make_url(url).get_backend_name() == "postgresql"


async def conectar(dsn: str, espera_maxima: float = ESPERA_MAXIMA, pausa: float = PAUSA_ENTRE_INTENTOS):
    """Se conecta a la base, reintentando mientras el servidor no responda.

    Si la base no existe, el error sale de una vez (no tiene sentido esperar)."""
    limite = time.monotonic() + espera_maxima
    while True:
        try:
            return await asyncpg.connect(dsn, timeout=10)
        except asyncpg.InvalidCatalogNameError:
            raise
        except (OSError, asyncio.TimeoutError, asyncpg.CannotConnectNowError) as error:
            if time.monotonic() >= limite:
                raise ArranqueFallido(
                    f"La base de datos no respondió en {espera_maxima:.0f} segundos ({error}). "
                    "Revisa que el servicio de PostgreSQL esté encendido y que DATABASE_URL esté bien."
                ) from error
            logger.info("La base todavía no responde (%s). Reintento en %s s.", type(error).__name__, pausa)
            await asyncio.sleep(pausa)


async def crear_base_si_falta(url: str, espera_maxima: float = ESPERA_MAXIMA) -> bool:
    """Crea la base de la URL si no existe en el servidor. Devuelve True si la creó."""
    dsn = dsn_de_asyncpg(url)
    try:
        conexion = await conectar(dsn, espera_maxima)
    except asyncpg.InvalidCatalogNameError:
        pass
    else:
        await conexion.close()
        return False

    nombre = make_url(url).database or ""
    if not _NOMBRE_SEGURO.match(nombre):
        raise ArranqueFallido(
            f"La base «{nombre}» no existe y no la creo porque su nombre tiene caracteres especiales. "
            "Usa solo minúsculas, números y guion bajo."
        )
    # Para crear una base hay que conectarse a otra que sí exista: "postgres" siempre está.
    dsn_servidor = dsn_de_asyncpg(make_url(url).set(database="postgres").render_as_string(hide_password=False))
    conexion = await conectar(dsn_servidor, espera_maxima)
    try:
        # El nombre ya se validó arriba; CREATE DATABASE no acepta parámetros ($1).
        await conexion.execute(f'CREATE DATABASE "{nombre}"')
    except asyncpg.DuplicateDatabaseError:
        return False  # Otro servicio la creó al mismo tiempo.
    except asyncpg.InsufficientPrivilegeError as error:
        raise ArranqueFallido(
            f"La base «{nombre}» no existe y el usuario de la base no tiene permiso para crearla. "
            "Créala a mano en el servidor o usa un usuario con permiso CREATEDB."
        ) from error
    finally:
        await conexion.close()
    logger.info("Creé la base «%s».", nombre)
    return True


def migrar(url: str) -> None:
    """alembic upgrade head con la URL dada."""
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")


def preparar_base(url: str) -> None:
    if es_postgres(url):
        asyncio.run(crear_base_si_falta(url))
    migrar(url)
    logger.info("Base lista: migraciones al día.")


def comando_uvicorn(puerto: str | None) -> list[str]:
    return [
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        puerto or PUERTO_POR_DEFECTO,
        # Railway pone un proxy delante: así las URLs y las IPs de los logs salen bien.
        "--proxy-headers",
        "--forwarded-allow-ips",
        "*",
    ]


def main() -> None:
    try:
        preparar_base(DatabaseSettings().database_url)
    except ValidationError as error:
        # Una variable mal puesta: se explica cuál y por qué, sin mostrar su valor.
        for detalle in error.errors(include_input=False, include_url=False):
            campo = ".".join(str(parte) for parte in detalle["loc"]).upper() or "Configuración"
            logger.error("%s: %s", campo, detalle["msg"].removeprefix("Value error, "))
        raise SystemExit(1) from None
    except ArranqueFallido as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    argumentos = comando_uvicorn(os.environ.get("PORT"))
    logger.info("Levanto la app en el puerto %s.", argumentos[5])
    # execvp reemplaza este proceso por uvicorn: Railway y Docker le mandan las señales directo.
    os.execvp(argumentos[0], argumentos)


if __name__ == "__main__":
    main()
