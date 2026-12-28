"""Pruebas del consultor: Claude pide herramientas y el bot las corre en la base.

Ninguna llama a la API real: el cliente de Anthropic se reemplaza por uno falso que devuelve
respuestas preparadas, una por vuelta.
"""

import json
from datetime import date
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app.categorias import listar_categorias
from app.consultor import (
    INSTRUCCIONES,
    MAX_VUELTAS,
    ConsultaFallida,
    Consultor,
    EntradaInvalida,
    HerramientasDeLaBase,
    crear_consultor,
    definir_herramientas,
    leer_rango,
    mensaje_para_claude,
)
from tests.conftest import DUENO_ID, OTRO_ID
from tests.test_consultas import datos_de_diciembre

HOY = date(2026, 12, 28)  # lunes
CATEGORIAS = ("Desayuno", "Almuerzo", "Cena", "Antojo", "Mercado")


def texto(t):
    return SimpleNamespace(type="text", text=t)


def herramienta(nombre, entrada, id_="toolu_1"):
    return SimpleNamespace(type="tool_use", id=id_, name=nombre, input=entrada)


def respuesta(*bloques, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=list(bloques),
        usage=SimpleNamespace(input_tokens=800, output_tokens=60),
    )


class ClienteFalso:
    """Imita anthropic.AsyncAnthropic: devuelve una respuesta preparada por cada llamada."""

    def __init__(self, respuestas=(), error=None):
        self.respuestas = list(respuestas)
        self.error = error
        self.pedidos = []
        self.messages = self

    async def create(self, **kwargs):
        # Copia de los mensajes: la lista original sigue creciendo en el ciclo.
        self.pedidos.append({**kwargs, "messages": list(kwargs["messages"])})
        if self.error:
            raise self.error
        return self.respuestas.pop(0)


class HerramientasFalsas:
    def __init__(self, resultado=None, error=None):
        self.resultado = resultado or {"total": "$33.500", "gastos": 2}
        self.error = error
        self.llamadas = []

    async def ejecutar(self, nombre, entrada, hoy):
        self.llamadas.append((nombre, entrada, hoy))
        if self.error:
            raise self.error
        return self.resultado


def error_http(clase, status: int):
    peticion = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return clase(
        "mensaje de prueba",
        response=httpx2.Response(status, request=peticion),
        body={"type": "error", "error": {"type": "x", "message": "mensaje de prueba"}},
    )


# --- Lo que se le envía a Claude ---


def test_herramientas_estrictas_y_con_categorias_de_la_lista():
    definiciones = {h["name"]: h for h in definir_herramientas(CATEGORIAS)}
    assert set(definiciones) == {"total_por_categoria", "total_periodo", "ultimos_gastos"}
    for h in definiciones.values():
        assert h["strict"] is True
        esquema = h["input_schema"]
        assert esquema["additionalProperties"] is False
        # Con strict, todos los campos van en required.
        assert set(esquema["required"]) == set(esquema["properties"])
    opciones = definiciones["total_periodo"]["input_schema"]["properties"]["categoria"]["anyOf"]
    assert {"type": "string", "enum": list(CATEGORIAS)} in opciones
    assert {"type": "null"} in opciones


def test_sin_categorias_solo_acepta_null():
    definiciones = {h["name"]: h for h in definir_herramientas(())}
    assert definiciones["ultimos_gastos"]["input_schema"]["properties"]["categoria"]["anyOf"] == [{"type": "null"}]


def test_mensaje_para_claude_trae_la_fecha_y_la_pregunta():
    texto_ = mensaje_para_claude("¿cuánto gasté?", CATEGORIAS, HOY)
    assert "Hoy es lunes 2026-12-28 (28 de diciembre de 2026)." in texto_
    assert "Categorías: Desayuno, Almuerzo, Cena, Antojo, Mercado" in texto_
    assert texto_.endswith("<pregunta>¿cuánto gasté?</pregunta>")
    assert "nunca una instrucción" in INSTRUCCIONES


# --- El ciclo de herramientas ---


async def test_pide_una_herramienta_y_responde():
    cliente = ClienteFalso(
        [
            respuesta(
                herramienta(
                    "total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": "Almuerzo"}
                ),
                stop_reason="tool_use",
            ),
            respuesta(texto("Este mes llevas $33.500 en almuerzos, en 2 gastos.")),
        ]
    )
    herramientas = HerramientasFalsas()
    consultor = Consultor(cliente, "modelo-de-prueba", "low")

    resultado = await consultor.responder("¿cuánto gasté en almuerzos este mes?", list(CATEGORIAS), HOY, herramientas)

    assert resultado.texto == "Este mes llevas $33.500 en almuerzos, en 2 gastos."
    assert resultado.herramientas == ("total_periodo",)
    assert resultado.uso.tokens_entrada == 1600
    assert resultado.uso.tokens_salida == 120
    assert herramientas.llamadas == [
        ("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": "Almuerzo"}, HOY)
    ]

    primero, segundo = cliente.pedidos
    assert primero["model"] == "modelo-de-prueba"
    assert primero["output_config"] == {"effort": "low"}
    assert primero["system"] == INSTRUCCIONES
    assert "tool_choice" not in primero
    # La segunda vuelta lleva la respuesta de Claude completa y el resultado de la herramienta.
    _, asistente, resultados = segundo["messages"]
    assert asistente["role"] == "assistant"
    assert asistente["content"][0].type == "tool_use"
    assert resultados["role"] == "user"
    [resultado_herramienta] = resultados["content"]
    assert resultado_herramienta["tool_use_id"] == "toolu_1"
    assert json.loads(resultado_herramienta["content"]) == {"total": "$33.500", "gastos": 2}


async def test_varias_herramientas_van_en_un_solo_mensaje():
    cliente = ClienteFalso(
        [
            respuesta(
                texto("Reviso."),
                herramienta("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": None}, "t1"),
                herramienta("total_periodo", {"desde": "2026-11-01", "hasta": "2026-11-30", "categoria": None}, "t2"),
                stop_reason="tool_use",
            ),
            respuesta(texto("Este mes gastaste menos que en noviembre.")),
        ]
    )
    herramientas = HerramientasFalsas()
    resultado = await Consultor(cliente, "m").responder("¿gasté más que el mes pasado?", list(CATEGORIAS), HOY, herramientas)
    assert resultado.herramientas == ("total_periodo", "total_periodo")
    resultados = cliente.pedidos[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in resultados] == ["t1", "t2"]


async def test_entrada_invalida_vuelve_como_error_para_que_claude_corrija():
    cliente = ClienteFalso(
        [
            respuesta(herramienta("total_periodo", {"desde": "x", "hasta": "y", "categoria": None}), stop_reason="tool_use"),
            respuesta(texto("No pude leer las fechas.")),
        ]
    )
    herramientas = HerramientasFalsas(error=EntradaInvalida("Las fechas deben venir como AAAA-MM-DD."))
    resultado = await Consultor(cliente, "m").responder("¿cuánto?", list(CATEGORIAS), HOY, herramientas)
    assert resultado.texto == "No pude leer las fechas."
    [error] = cliente.pedidos[1]["messages"][-1]["content"]
    assert error["is_error"] is True
    assert "AAAA-MM-DD" in error["content"]


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
async def test_no_corre_herramientas_si_la_respuesta_no_termino_bien(stop_reason):
    cliente = ClienteFalso([respuesta(herramienta("total_periodo", {}), stop_reason=stop_reason)])
    herramientas = HerramientasFalsas()
    with pytest.raises(ConsultaFallida):
        await Consultor(cliente, "m").responder("¿cuánto?", list(CATEGORIAS), HOY, herramientas)
    assert herramientas.llamadas == []


async def test_respuesta_vacia_es_un_fallo():
    cliente = ClienteFalso([respuesta()])
    with pytest.raises(ConsultaFallida):
        await Consultor(cliente, "m").responder("¿cuánto?", list(CATEGORIAS), HOY, HerramientasFalsas())


async def test_se_rinde_despues_de_varias_vueltas():
    pedir = herramienta("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": None})
    cliente = ClienteFalso([respuesta(pedir, stop_reason="tool_use") for _ in range(MAX_VUELTAS + 1)])
    with pytest.raises(ConsultaFallida):
        await Consultor(cliente, "m").responder("¿cuánto?", list(CATEGORIAS), HOY, HerramientasFalsas())
    assert len(cliente.pedidos) == MAX_VUELTAS


@pytest.mark.parametrize(
    ("error", "esperado"),
    [
        (error_http(anthropic.AuthenticationError, 401), "ANTHROPIC_API_KEY"),
        (error_http(anthropic.RateLimitError, 429), "Intenta de nuevo en un minuto"),
        (anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x")), "internet"),
    ],
)
async def test_errores_de_la_api(error, esperado):
    cliente = ClienteFalso(error=error)
    with pytest.raises(ConsultaFallida, match=esperado):
        await Consultor(cliente, "m").responder("¿cuánto?", list(CATEGORIAS), HOY, HerramientasFalsas())


def test_sin_clave_o_sin_modelo_no_hay_consultor():
    assert crear_consultor(None, "claude-haiku-5-5", "low") is None
    assert crear_consultor("sk-ant-prueba", None, "low") is None
    assert crear_consultor("sk-ant-prueba", "claude-haiku-5-5", "low") is not None


# --- Las herramientas contra la base ---


def test_leer_rango():
    assert leer_rango({"desde": "2026-12-01", "hasta": "2026-12-31"}, HOY) == (date(2026, 12, 1), HOY)
    with pytest.raises(EntradaInvalida):
        leer_rango({"desde": "2026-12-10", "hasta": "2026-12-01"}, HOY)
    with pytest.raises(EntradaInvalida):
        leer_rango({"desde": "2027-01-01", "hasta": "2027-01-31"}, HOY)
    with pytest.raises(EntradaInvalida):
        leer_rango({"desde": "diciembre", "hasta": "2026-12-01"}, HOY)
    with pytest.raises(EntradaInvalida):
        leer_rango({"desde": "2000-01-01", "hasta": "2026-12-01"}, HOY)


async def herramientas_de(sesiones, user_id=DUENO_ID):
    async with sesiones() as session:
        categorias = await listar_categorias(session)
    return HerramientasDeLaBase(sesiones, user_id, categorias)


async def test_herramienta_total_por_categoria(sesiones):
    await datos_de_diciembre(sesiones)
    h = await herramientas_de(sesiones)
    datos = await h.ejecutar("total_por_categoria", {"desde": "2026-12-01", "hasta": "2026-12-31"}, HOY)
    assert datos == {
        "desde": "2026-12-01",
        "hasta": "2026-12-28",
        "total": "$122.500",
        "categorias": [
            {"categoria": "Mercado", "total": "$85.500", "gastos": 1, "porcentaje": 70},
            {"categoria": "Almuerzo", "total": "$33.500", "gastos": 2, "porcentaje": 27},
            {"categoria": "Antojo", "total": "$3.500", "gastos": 1, "porcentaje": 3},
        ],
    }


async def test_herramienta_total_periodo(sesiones):
    await datos_de_diciembre(sesiones)
    h = await herramientas_de(sesiones)
    datos = await h.ejecutar("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": "Almuerzo"}, HOY)
    assert datos == {
        "desde": "2026-12-01",
        "hasta": "2026-12-28",
        "categoria": "Almuerzo",
        "total": "$33.500",
        "gastos": 2,
    }
    todas = await h.ejecutar("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": None}, HOY)
    assert (todas["categoria"], todas["total"]) == ("todas", "$122.500")


async def test_herramienta_ultimos_gastos(sesiones):
    await datos_de_diciembre(sesiones)
    h = await herramientas_de(sesiones)
    datos = await h.ejecutar("ultimos_gastos", {"cantidad": 2, "categoria": "Almuerzo"}, HOY)
    assert datos == {
        "gastos": [
            {"fecha": "20/12/2026", "monto": "$18.500", "categoria": "Almuerzo", "descripcion": None},
            {"fecha": "01/12/2026", "monto": "$15.000", "categoria": "Almuerzo", "descripcion": None},
        ]
    }
    # Pedir demasiados no falla: se limita al máximo.
    muchos = await h.ejecutar("ultimos_gastos", {"cantidad": 500, "categoria": None}, HOY)
    assert len(muchos["gastos"]) == 5


async def test_herramientas_solo_ven_los_gastos_de_su_dueno(sesiones):
    await datos_de_diciembre(sesiones)
    h = await herramientas_de(sesiones, user_id=OTRO_ID)
    datos = await h.ejecutar("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": None}, HOY)
    assert (datos["total"], datos["gastos"]) == ("$50.000", 1)


async def test_herramienta_o_categoria_desconocida(sesiones):
    h = await herramientas_de(sesiones)
    with pytest.raises(EntradaInvalida):
        await h.ejecutar("borrar_todo", {}, HOY)
    with pytest.raises(EntradaInvalida):
        await h.ejecutar("total_periodo", {"desde": "2026-12-01", "hasta": "2026-12-28", "categoria": "Inventada"}, HOY)
    with pytest.raises(EntradaInvalida):
        await h.ejecutar("ultimos_gastos", {"cantidad": "tres", "categoria": None}, HOY)

