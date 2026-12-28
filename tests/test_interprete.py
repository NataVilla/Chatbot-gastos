"""Pruebas del intérprete de gastos. Ninguna llama a la API real: el cliente de Anthropic
se reemplaza por uno falso que devuelve respuestas preparadas o lanza errores."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.lib._parse._transform import transform_schema

from app.config import ClaudeSettings
from app.interprete import (
    INSTRUCCIONES,
    InterpretacionFallida,
    Interprete,
    NoEsGasto,
    Uso,
    crear_interprete,
    formato_de_respuesta,
    mensaje_de_error_api,
    mensaje_para_claude,
    revisar,
)

CATEGORIAS = ("Desayuno", "Almuerzo", "Cena", "Antojo", "Transporte")
HOY = date(2026, 12, 24)  # jueves
USO = Uso(tokens_entrada=500, tokens_salida=80, segundos=0.5)


def leido(**campos):
    base = dict(
        es_gasto=True,
        es_pregunta=False,
        monto=20000,
        categoria="Transporte",
        categoria_nueva=None,
        descripcion="bus",
        fecha=HOY,
    )
    base.update(campos)
    return formato_de_respuesta(CATEGORIAS)(**base)


class ClienteFalso:
    """Imita anthropic.AsyncAnthropic: guarda lo que se le pidió y devuelve lo preparado."""

    def __init__(self, respuesta=None, error=None):
        self.respuesta = respuesta
        self.error = error
        self.pedidos = []
        self.messages = self

    async def parse(self, **kwargs):
        self.pedidos.append(kwargs)
        if self.error:
            raise self.error
        return self.respuesta


def respuesta(parsed, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason,
        parsed_output=parsed,
        usage=SimpleNamespace(input_tokens=500, output_tokens=80),
    )


def error_http(clase, status: int):
    peticion = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return clase(
        "mensaje de prueba",
        response=httpx2.Response(status, request=peticion),
        body={"type": "error", "error": {"type": "x", "message": "mensaje de prueba"}},
    )


# --- El formato que se le pide a Claude ---


def test_formato_solo_acepta_categorias_de_la_lista():
    esquema = transform_schema(formato_de_respuesta(CATEGORIAS))
    opciones = esquema["properties"]["categoria"]["anyOf"]
    assert {"enum": list(CATEGORIAS)} in opciones
    assert {"type": "null"} in opciones
    assert esquema["additionalProperties"] is False
    assert set(esquema["required"]) == {
        "es_gasto",
        "es_pregunta",
        "monto",
        "categoria",
        "categoria_nueva",
        "descripcion",
        "fecha",
    }
    with pytest.raises(ValueError):
        formato_de_respuesta(CATEGORIAS)(
            es_gasto=True, es_pregunta=False, monto=1, categoria="Inventada", categoria_nueva=None, descripcion=None, fecha=HOY
        )


def test_mensaje_lleva_la_fecha_las_categorias_y_el_texto():
    texto = mensaje_para_claude("ayer mercado 85.500", CATEGORIAS, HOY)
    assert "jueves 2026-12-24" in texto
    assert "Desayuno, Almuerzo, Cena, Antojo, Transporte" in texto
    assert "<mensaje>ayer mercado 85.500</mensaje>" in texto


def test_instrucciones_explican_el_dinero_colombiano():
    for expresion in ("lucas", "barras", "palo", "85.500"):
        assert expresion in INSTRUCCIONES


# --- Revisión de lo que devuelve Claude ---


def test_revisar_un_gasto_completo():
    gasto = revisar(leido(), CATEGORIAS, HOY, USO)
    assert gasto.monto == Decimal(20000)
    assert gasto.categoria == "Transporte"
    assert gasto.categoria_nueva is None
    assert gasto.descripcion == "bus"
    assert gasto.fecha == HOY


def test_sin_fecha_o_con_fecha_futura_usa_hoy():
    assert revisar(leido(fecha=None), CATEGORIAS, HOY, USO).fecha == HOY
    assert revisar(leido(fecha=date(2026, 12, 31)), CATEGORIAS, HOY, USO).fecha == HOY
    assert revisar(leido(fecha=date(2026, 12, 23)), CATEGORIAS, HOY, USO).fecha == date(2026, 12, 23)


def test_no_es_gasto():
    with pytest.raises(NoEsGasto):
        revisar(leido(es_gasto=False, monto=None), CATEGORIAS, HOY, USO)
    with pytest.raises(NoEsGasto):
        revisar(leido(monto=None), CATEGORIAS, HOY, USO)


@pytest.mark.parametrize("monto", [0, -5000, 99_999_999_999])
def test_montos_sin_sentido(monto):
    with pytest.raises(InterpretacionFallida):
        revisar(leido(monto=monto), CATEGORIAS, HOY, USO)


def test_categoria_nueva_se_formatea():
    gasto = revisar(leido(categoria=None, categoria_nueva="  MERCADO "), CATEGORIAS, HOY, USO)
    assert gasto.categoria is None
    assert gasto.categoria_nueva == "Mercado"


def test_categoria_nueva_que_ya_existe_usa_la_existente():
    gasto = revisar(leido(categoria=None, categoria_nueva="transporté"), CATEGORIAS, HOY, USO)
    assert gasto.categoria == "Transporte"
    assert gasto.categoria_nueva is None


def test_categoria_nueva_invalida_se_descarta():
    gasto = revisar(leido(categoria=None, categoria_nueva="$$$"), CATEGORIAS, HOY, USO)
    assert gasto.categoria is None
    assert gasto.categoria_nueva is None


def test_descripcion_se_limpia_y_se_recorta():
    assert revisar(leido(descripcion="  "), CATEGORIAS, HOY, USO).descripcion is None
    assert len(revisar(leido(descripcion="x" * 300), CATEGORIAS, HOY, USO).descripcion) == 200


# --- La llamada a la API (con cliente falso) ---


async def test_interpretar_arma_bien_la_peticion():
    cliente = ClienteFalso(respuesta(leido()))
    interprete = Interprete(cliente, "claude-haiku-5-5", "low")
    gasto = await interprete.interpretar("gasté 20 mil en el bus", list(CATEGORIAS), HOY)

    assert gasto.monto == Decimal(20000)
    assert gasto.uso.tokens_entrada == 500
    [pedido] = cliente.pedidos
    assert pedido["model"] == "claude-haiku-5-5"
    assert pedido["output_config"] == {"effort": "low"}
    assert pedido["system"] == INSTRUCCIONES
    assert "gasté 20 mil en el bus" in pedido["messages"][0]["content"]
    # No se envía thinking ni temperature: los modelos actuales rechazan algunos valores.
    assert "thinking" not in pedido
    assert "temperature" not in pedido


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
async def test_respuesta_incompleta_no_se_usa(stop_reason):
    interprete = Interprete(ClienteFalso(respuesta(leido(), stop_reason)), "m", "low")
    with pytest.raises(InterpretacionFallida):
        await interprete.interpretar("algo", list(CATEGORIAS), HOY)


async def test_respuesta_vacia_no_se_usa():
    interprete = Interprete(ClienteFalso(respuesta(None)), "m", "low")
    with pytest.raises(InterpretacionFallida):
        await interprete.interpretar("algo", list(CATEGORIAS), HOY)


@pytest.mark.parametrize(
    "clase, status, contiene",
    [
        (anthropic.AuthenticationError, 401, "ANTHROPIC_API_KEY"),
        (anthropic.PermissionDeniedError, 403, "permiso"),
        (anthropic.NotFoundError, 404, "CLAUDE_MODEL"),
        (anthropic.PaymentRequiredError, 402, "saldo"),
        (anthropic.RateLimitError, 429, "un minuto"),
        (anthropic.BadRequestError, 400, "límite de gasto"),
        (anthropic.InternalServerError, 500, "no está disponible"),
    ],
)
async def test_errores_de_la_api_se_explican(clase, status, contiene):
    interprete = Interprete(ClienteFalso(error=error_http(clase, status)), "claude-haiku-5-5", "low")
    with pytest.raises(InterpretacionFallida) as error:
        await interprete.interpretar("algo", list(CATEGORIAS), HOY)
    assert contiene in str(error.value)


async def test_sin_conexion_se_explica():
    peticion = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    interprete = Interprete(ClienteFalso(error=anthropic.APIConnectionError(request=peticion)), "m", "low")
    with pytest.raises(InterpretacionFallida) as error:
        await interprete.interpretar("algo", list(CATEGORIAS), HOY)
    assert "conectarme" in str(error.value)


def test_tope_de_gasto_del_mes_tiene_su_propio_mensaje():
    error = error_http(anthropic.EnforcedSpendLimitReachedError, 429)
    assert "tope de gasto" in mensaje_de_error_api(error, "m")


# --- Configuración ---


def test_sin_clave_o_sin_modelo_no_hay_interprete():
    assert crear_interprete(None, "claude-haiku-5-5", "low") is None
    assert crear_interprete("sk-ant-prueba", None, "low") is None
    assert crear_interprete("sk-ant-prueba", "claude-haiku-5-5", "low").modelo == "claude-haiku-5-5"


def test_configuracion_de_claude(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-prueba")
    monkeypatch.setenv("CLAUDE_MODEL", " claude-sonnet-5-6 ")
    monkeypatch.setenv("CLAUDE_EFFORT", "")
    ajustes = ClaudeSettings(_env_file=None)
    assert ajustes.clave_claude == "sk-ant-prueba"
    assert "sk-ant-prueba" not in repr(ajustes)
    assert ajustes.claude_model == "claude-sonnet-5-6"
    assert ajustes.claude_effort == "low"


def test_configuracion_vacia(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("CLAUDE_MODEL", "")
    monkeypatch.delenv("CLAUDE_EFFORT", raising=False)
    ajustes = ClaudeSettings(_env_file=None)
    assert ajustes.clave_claude is None
    assert ajustes.claude_model is None


def test_esfuerzo_invalido(monkeypatch):
    monkeypatch.setenv("CLAUDE_EFFORT", "muchisimo")
    with pytest.raises(ValueError):
        ClaudeSettings(_env_file=None)


def test_pregunta_sobre_gastos():
    from app.interprete import EsPregunta

    with pytest.raises(EsPregunta):
        revisar(leido(es_gasto=False, es_pregunta=True, monto=None), CATEGORIAS, HOY, USO)
    # Una pregunta también es «no es gasto»: el script de evaluación la cuenta así.
    assert issubclass(EsPregunta, NoEsGasto)
