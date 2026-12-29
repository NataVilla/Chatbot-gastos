"""Pruebas del arranque del servicio: preparar la base y armar el comando de uvicorn."""

import os
import secrets

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

from app import arranque
from app.arranque import ArranqueFallido, comando_uvicorn, crear_base_si_falta, dsn_de_asyncpg, preparar_base


def test_comando_uvicorn_usa_el_puerto_de_railway():
    comando = comando_uvicorn("7777")
    assert comando[:2] == ["uvicorn", "app.main:app"]
    assert comando[comando.index("--host") + 1] == "0.0.0.0"
    assert comando[comando.index("--port") + 1] == "7777"


def test_comando_uvicorn_sin_port_usa_8000():
    assert comando_uvicorn(None)[comando_uvicorn(None).index("--port") + 1] == "8000"


def test_dsn_de_asyncpg_quita_el_driver():
    dsn = dsn_de_asyncpg("postgresql+asyncpg://u:c%40v@host:5432/db")
    assert dsn == "postgresql://u:c%40v@host:5432/db"


def test_preparar_base_aplica_las_migraciones_en_sqlite(tmp_path):
    archivo = tmp_path / "arranque.db"
    preparar_base(f"sqlite+aiosqlite:///{archivo}")
    # Correrlo otra vez no hace nada: las migraciones ya están al día.
    preparar_base(f"sqlite+aiosqlite:///{archivo}")
    tablas = set(inspect(create_engine(f"sqlite:///{archivo}")).get_table_names())
    assert {"gastos", "categorias", "uso_claude", "alembic_version"} <= tablas


def test_main_falla_con_mensaje_claro(monkeypatch, caplog):
    def falla(_url):
        raise ArranqueFallido("La base de datos no respondió.")

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:c@localhost:1/db")
    monkeypatch.setattr(arranque, "preparar_base", falla)
    monkeypatch.setattr(arranque.os, "execvp", lambda *a: pytest.fail("no debía levantar uvicorn"))
    with pytest.raises(SystemExit):
        arranque.main()
    assert "no respondió" in caplog.text


def test_main_levanta_uvicorn(monkeypatch):
    llamado = {}
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite://")
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setattr(arranque, "preparar_base", lambda url: llamado.setdefault("url", url))
    monkeypatch.setattr(arranque.os, "execvp", lambda archivo, args: llamado.setdefault("args", args))
    arranque.main()
    assert llamado["args"][llamado["args"].index("--port") + 1] == "9090"


async def test_espera_y_se_rinde_si_la_base_no_responde():
    # Nadie escucha en el puerto 1: la conexión se rechaza enseguida.
    with pytest.raises(ArranqueFallido, match="no respondió"):
        await crear_base_si_falta("postgresql+asyncpg://u:c@127.0.0.1:1/db", espera_maxima=0)


URL_POSTGRES = os.environ.get("TEST_DATABASE_URL", "")


@pytest.mark.skipif(not URL_POSTGRES.startswith("postgresql"), reason="necesita TEST_DATABASE_URL de PostgreSQL")
async def test_crea_la_base_si_falta_en_postgres():
    import asyncpg

    nombre = "prueba_" + secrets.token_hex(4)
    url = make_url(URL_POSTGRES).set(database=nombre).render_as_string(hide_password=False)
    try:
        assert await crear_base_si_falta(url) is True
        assert await crear_base_si_falta(url) is False
    finally:
        servidor = make_url(URL_POSTGRES).set(drivername="postgresql", database="postgres")
        conexion = await asyncpg.connect(servidor.render_as_string(hide_password=False))
        await conexion.execute(f'DROP DATABASE IF EXISTS "{nombre}"')
        await conexion.close()


@pytest.mark.parametrize(
    "valor, pista",
    [
        ("", "está vacía"),
        ("${{Postgres.DATABASE_URL}}", "sin resolver"),
        ("no-es-una-url", "postgresql://"),
    ],
)
def test_main_explica_una_database_url_mal_puesta(monkeypatch, caplog, valor, pista):
    monkeypatch.setenv("DATABASE_URL", valor)
    monkeypatch.setattr(arranque.DatabaseSettings, "model_config", {"env_file": None, "extra": "ignore"})
    monkeypatch.setattr(arranque.os, "execvp", lambda *a: pytest.fail("no debía levantar uvicorn"))
    with pytest.raises(SystemExit):
        arranque.main()
    assert "DATABASE_URL" in caplog.text
    assert pista in caplog.text
    assert "Traceback" not in caplog.text
