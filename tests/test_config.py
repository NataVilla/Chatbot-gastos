import pytest

from app.config import normalizar_database_url


@pytest.mark.parametrize(
    "url, esperada",
    [
        ("postgres://u:c@host:5432/db", "postgresql+asyncpg://u:c@host:5432/db"),
        ("postgresql://u:c@host:5432/db", "postgresql+asyncpg://u:c@host:5432/db"),
        ("postgresql+asyncpg://u:c@host/db", "postgresql+asyncpg://u:c@host/db"),
        ("sqlite+aiosqlite://", "sqlite+aiosqlite://"),
    ],
)
def test_normaliza_la_url_de_la_base(url, esperada):
    assert normalizar_database_url(url) == esperada
