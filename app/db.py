"""Conexión a la base de datos con SQLAlchemy en modo asíncrono."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


def crear_engine(database_url: str) -> AsyncEngine:
    # NullPool abre una conexión por consulta y la cierra al terminar, en lugar de dejar
    # conexiones abiertas esperando. Así, en Railway, el bot y la base pueden dormirse cuando
    # nadie escribe (una conexión abierta cuenta como actividad). Para un bot personal, abrir
    # una conexión por la red privada tarda unos milisegundos.
    return create_async_engine(database_url, poolclass=NullPool)


def crear_sesiones(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False deja leer los datos del gasto después de guardarlo.
    return async_sessionmaker(engine, expire_on_commit=False)
