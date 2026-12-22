from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

RAIZ = Path(__file__).resolve().parent.parent


def configuracion(url: str) -> Config:
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def test_migraciones_suben_bajan_y_coinciden_con_los_modelos(tmp_path):
    archivo = tmp_path / "migraciones.db"
    config = configuracion(f"sqlite+aiosqlite:///{archivo}")

    command.upgrade(config, "head")
    tablas = inspect(create_engine(f"sqlite:///{archivo}")).get_table_names()
    assert "gastos" in tablas

    # Falla si cambiaste un modelo y olvidaste crear la migración.
    command.check(config)

    command.downgrade(config, "base")
    assert "gastos" not in inspect(create_engine(f"sqlite:///{archivo}")).get_table_names()
