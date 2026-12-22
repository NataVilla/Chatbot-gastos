"""Conexión a la base de datos con SQLAlchemy en modo asíncrono."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


def crear_engine(database_url: str) -> AsyncEngine:
    # pool_pre_ping revisa que la conexión siga viva antes de usarla
    # (útil si la base se reinicia mientras el bot corre).
    return create_async_engine(database_url, pool_pre_ping=True)


def crear_sesiones(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False deja leer los datos del gasto después de guardarlo.
    return async_sessionmaker(engine, expire_on_commit=False)
