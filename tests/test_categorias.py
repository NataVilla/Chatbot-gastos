import pytest

from app.categorias import (
    CATEGORIAS_FIJAS,
    NombreInvalido,
    buscar_parecida,
    buscar_por_nombre,
    crear_categoria,
    formatear_nombre,
    listar_categorias,
    normalizar,
    validar_nombre,
)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("Almuerzo", "almuerzo"),
        ("  ALMUÉRZO  ", "almuerzo"),
        ("comida   rápida", "comida rapida"),
        ("Café", "cafe"),
        ("Pingüino", "pinguino"),
        ("Año nuevo", "año nuevo"),  # la ñ no se cambia por n
    ],
)
def test_normalizar(texto, esperado):
    assert normalizar(texto) == esperado


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("mercado", "Mercado"),
        ("MERCADO", "Mercado"),
        ("  comida   RÁPIDA ", "Comida rápida"),
        ("ñapa", "Ñapa"),
    ],
)
def test_formatear_nombre(texto, esperado):
    assert formatear_nombre(texto) == esperado


@pytest.mark.parametrize(
    "texto, error",
    [
        ("a", "al menos 2"),
        ("x" * 31, "máximo 30"),
        ("123", "al menos una letra"),
        ("pan🍞", "Usa solo letras"),
        ("café/pan", "Usa solo letras"),
    ],
)
def test_validar_nombre_rechaza(texto, error):
    with pytest.raises(NombreInvalido, match=error):
        validar_nombre(texto)


def test_validar_nombre_acepta():
    assert validar_nombre("transporte - bus 2") == "Transporte - bus 2"


async def test_migracion_de_prueba_siembra_las_fijas(sesiones):
    async with sesiones() as session:
        categorias = await listar_categorias(session)
    assert tuple(c.nombre for c in categorias) == CATEGORIAS_FIJAS
    assert all(c.fija for c in categorias)


async def test_buscar_ignora_mayusculas_tildes_y_espacios(sesiones):
    async with sesiones() as session:
        assert (await buscar_por_nombre(session, " DESAYÚNO ")).nombre == "Desayuno"
        assert await buscar_por_nombre(session, "mercado") is None


async def test_crear_categoria_y_orden(sesiones):
    async with sesiones() as session:
        await crear_categoria(session, "transporte")
        await crear_categoria(session, "MERCADO")
        nombres = [c.nombre for c in await listar_categorias(session)]
    assert nombres == ["Desayuno", "Almuerzo", "Cena", "Antojo", "Mercado", "Transporte"]


async def test_crear_categoria_repetida_devuelve_la_que_existe(sesiones):
    async with sesiones() as session:
        primera = await crear_categoria(session, "Café")
        segunda = await crear_categoria(session, "cafe")
        assert primera.id == segunda.id
        assert segunda.nombre == "Café"
        assert len(await listar_categorias(session)) == 5


async def test_buscar_parecida(sesiones):
    async with sesiones() as session:
        categorias = await listar_categorias(session)
    assert buscar_parecida("almuerso", categorias).nombre == "Almuerzo"
    assert buscar_parecida("desayno", categorias).nombre == "Desayuno"
    assert buscar_parecida("antojos", categorias).nombre == "Antojo"
    assert buscar_parecida("transporte", categorias) is None
    assert buscar_parecida("cine", categorias) is None
