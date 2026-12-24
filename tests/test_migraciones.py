from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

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
    assert {"gastos", "categorias"} <= set(tablas)

    # Falla si cambiaste un modelo y olvidaste crear la migración.
    command.check(config)

    command.downgrade(config, "base")
    assert "gastos" not in inspect(create_engine(f"sqlite:///{archivo}")).get_table_names()


def test_migracion_0002_pasa_las_categorias_sin_perder_gastos(tmp_path):
    """Simula una base de la versión 1 con gastos de categoría escrita a mano."""
    archivo = tmp_path / "v1.db"
    config = configuracion(f"sqlite+aiosqlite:///{archivo}")
    command.upgrade(config, "0001")

    engine = create_engine(f"sqlite:///{archivo}")
    with engine.begin() as conexion:
        for categoria in ("almuerzo", "comida", "comída", "antojo", "transporte"):
            conexion.execute(
                text(
                    "INSERT INTO gastos (telegram_user_id, monto, moneda, categoria, fecha) "
                    "VALUES (111, 1000, 'COP', :categoria, '2026-12-22')"
                ),
                {"categoria": categoria},
            )

    command.upgrade(config, "head")
    with engine.begin() as conexion:
        categorias = conexion.execute(text("SELECT nombre, fija FROM categorias ORDER BY id")).all()
        gastos = conexion.execute(
            text(
                "SELECT c.nombre FROM gastos g JOIN categorias c ON c.id = g.categoria_id ORDER BY g.id"
            )
        ).all()

    # Las cuatro fijas primero; las escritas a mano que no existían quedan como nuevas.
    assert [(n, bool(f)) for n, f in categorias] == [
        ("Desayuno", True),
        ("Almuerzo", True),
        ("Cena", True),
        ("Antojo", True),
        ("Comida", False),
        ("Transporte", False),
    ]
    # Ningún gasto se perdió; "comida" y "comída" quedaron juntos.
    assert [g[0] for g in gastos] == ["Almuerzo", "Comida", "Comida", "Antojo", "Transporte"]

    command.downgrade(config, "0001")
    with engine.begin() as conexion:
        assert conexion.execute(text("SELECT categoria FROM gastos ORDER BY id")).scalars().all() == [
            "almuerzo",
            "comida",
            "comida",
            "antojo",
            "transporte",
        ]
