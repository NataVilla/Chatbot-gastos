"""Pruebas del script que compara modelos. No llaman a la API real."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import evaluar_modelos
from app.evaluar_modelos import (
    Resultado,
    calificar,
    cargar_frases,
    costo_estimado,
    evaluar_modelo,
    leer_argumentos,
    principal,
)
from app.interprete import formato_de_respuesta

RAIZ = Path(__file__).resolve().parent.parent


def test_el_archivo_de_frases_es_valido():
    hoy, categorias, frases = cargar_frases(RAIZ / "evaluacion" / "frases.json")
    assert hoy == date(2026, 12, 24)
    assert len(frases) == 32
    assert "Transporte" in categorias
    assert any(not f["es_gasto"] for f in frases)


def test_categoria_que_no_esta_en_la_lista(tmp_path):
    archivo = tmp_path / "frases.json"
    archivo.write_text(
        '{"fecha_de_referencia": "2026-12-24", "categorias": ["Cena"], "frases": '
        '[{"frase": "x", "es_gasto": true, "monto": 1, "categoria": "Bus", "fecha": "2026-12-24"}]}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        cargar_frases(archivo)


def obtenido(monto=20000, categoria="Cena", fecha=date(2026, 12, 24)):
    return SimpleNamespace(monto=Decimal(monto), categoria=categoria, fecha=fecha)


def test_calificar():
    r = Resultado(modelo="m")
    esperado = {"es_gasto": True, "monto": 20000, "categoria": "Cena", "fecha": "2026-12-24"}
    assert calificar(esperado, obtenido(), r)
    assert not calificar(esperado, obtenido(monto=2000), r)
    assert not calificar(esperado, obtenido(categoria=None), r)
    assert not calificar(esperado, None, r)
    assert calificar({"es_gasto": False}, None, r)
    assert not calificar({"es_gasto": False}, obtenido(), r)
    assert (r.monto_ok, r.categoria_ok, r.fecha_ok) == (2, 2, 3)


def test_costo_estimado():
    assert costo_estimado("claude-haiku-5-5", 30) < Decimal("0.02")
    assert costo_estimado("claude-sonnet-5-6", 30) < Decimal("0.20")
    assert costo_estimado("modelo-desconocido", 30) is None


class ClienteFalso:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.messages = self
        self.llamadas = 0

    async def parse(self, **kwargs):
        self.llamadas += 1
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def respuesta(**campos):
    base = dict(es_gasto=True, es_pregunta=False, monto=20000, categoria="Cena", categoria_nueva=None, descripcion=None,
                fecha=date(2026, 12, 24))
    base.update(campos)
    parsed = formato_de_respuesta(("Cena", "Antojo"))(**base)
    return SimpleNamespace(
        stop_reason="end_turn", parsed_output=parsed, usage=SimpleNamespace(input_tokens=1000, output_tokens=200)
    )


async def test_evaluar_modelo_cuenta_aciertos_y_tokens():
    frases = [
        {"frase": "cena 20 mil", "es_gasto": True, "monto": 20000, "categoria": "Cena", "fecha": "2026-12-24"},
        {"frase": "hola", "es_gasto": False},
        {"frase": "helado 5 mil", "es_gasto": True, "monto": 5000, "categoria": "Antojo", "fecha": "2026-12-24"},
    ]
    cliente = ClienteFalso([respuesta(), respuesta(es_gasto=False, monto=None), respuesta(monto=50000)])
    r = await evaluar_modelo(cliente, "claude-haiku-5-5", "low", date(2026, 12, 24), ["Cena", "Antojo"], frases)
    assert (r.aciertos, r.total) == (2, 3)
    assert r.tokens_entrada == 3000
    assert len(r.fallos) == 1 and "helado 5 mil" in r.fallos[0]
    assert r.costo() == Decimal("0.0006")  # 3000 × 0,10 + 600 × 0,50 por millón


async def test_evaluar_modelo_se_detiene_si_la_clave_no_sirve():
    peticion = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.AuthenticationError(
        "x", response=httpx2.Response(401, request=peticion), body=None
    )
    frases = [{"frase": "a", "es_gasto": False}, {"frase": "b", "es_gasto": False}]
    cliente = ClienteFalso([error, error])
    r = await evaluar_modelo(cliente, "m", "low", date(2026, 12, 24), ["Cena"], frases)
    assert cliente.llamadas == 1
    assert r.errores_api == 1


async def test_sin_clave_no_hace_nada(monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(evaluar_modelos.ClaudeSettings, "model_config", {"env_file": None, "extra": "ignore"})
    assert await principal(leer_argumentos(["claude-haiku-5-5"])) == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out


async def test_si_no_confirma_no_llama_a_la_api(monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-prueba")
    monkeypatch.setattr(evaluar_modelos.ClaudeSettings, "model_config", {"env_file": None, "extra": "ignore"})
    monkeypatch.setattr("builtins.input", lambda _: "n")

    def no_crear_cliente(*args, **kwargs):
        raise AssertionError("No debía crear el cliente de la API")

    monkeypatch.setattr(evaluar_modelos.anthropic, "AsyncAnthropic", no_crear_cliente)
    argumentos = leer_argumentos(["claude-haiku-5-5", "claude-sonnet-5-6", "--archivo",
                                  str(RAIZ / "evaluacion" / "frases.json")])
    assert await principal(argumentos) == 0
    salida = capsys.readouterr().out
    assert "Costo aproximado total: USD" in salida
    assert "no hice ninguna llamada" in salida


def test_costo_estimado_de_opus():
    # 32 frases × (1000 × 4 + 300 × 20) por millón = USD 0,32 como mucho.
    assert costo_estimado("claude-opus-5-5", 32) == Decimal("0.32")


async def test_guarda_la_tabla_de_resultados(monkeypatch, tmp_path, capsys):
    from app.evaluar_modelos import tabla_markdown

    frases = [
        {"frase": "cena 20 mil", "es_gasto": True, "monto": 20000, "categoria": "Cena", "fecha": "2026-12-24"},
        {"frase": "hola", "es_gasto": False},
    ]
    cliente = ClienteFalso([respuesta(), respuesta(es_gasto=False, monto=None)])
    r = await evaluar_modelo(cliente, "claude-haiku-5-5", "low", date(2026, 12, 24), ["Cena", "Antojo"], frases)
    tabla = tabla_markdown([r], "low", date(2026, 12, 24), Path("evaluacion/frases.json"))
    assert "| `claude-haiku-5-5` | 2 de 2 (100 %) | 2 de 2 | 1 de 1 | 1 de 1 | 1 de 1 |" in tabla
    assert "USD 0.0004" in tabla


def test_argumento_guardar():
    argumentos = leer_argumentos(["claude-haiku-5-5", "--guardar", "evaluacion/resultados.md"])
    assert argumentos.guardar == Path("evaluacion/resultados.md")
