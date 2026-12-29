"""Mide qué tan bien entiende cada modelo de Claude las frases de prueba.

OJO: cada frase es una llamada real a la API y gasta saldo de tu cuenta (centavos de dólar).
Antes de empezar, el script muestra cuánto costaría más o menos y te pregunta si sigue.

Uso (dentro de Docker):
    docker compose run --rm bot python -m app.evaluar_modelos claude-haiku-5-5 claude-opus-5-5

Opciones:
    --archivo RUTA   archivo de frases (por defecto evaluacion/frases.json)
    --esfuerzo NIVEL low, medium o high (por defecto, CLAUDE_EFFORT del .env)
    --guardar RUTA   además, escribe la tabla de resultados en Markdown (para el README),
                     por ejemplo evaluacion/resultados.md
    --si             no preguntar antes de empezar
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import anthropic

from app.config import ClaudeSettings
from app.interprete import ESFUERZOS, InterpretacionFallida, Interprete, NoEsGasto, TIEMPO_MAXIMO

ARCHIVO_POR_DEFECTO = Path("evaluacion/frases.json")

# Dólares por millón de tokens (entrada, salida), de la página de precios de Anthropic
# (platform.claude.com/docs/en/about-claude/pricing), revisada el 29/12/2026. Revísala si pasó tiempo.
PRECIOS = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-6": (Decimal("2"), Decimal("10")),
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-opus-5-6": (Decimal("4"), Decimal("20")),
}
# Tokens aproximados por frase, para estimar el costo antes de empezar.
ENTRADA_ESTIMADA = 1000
SALIDA_ESTIMADA = 300


@dataclass
class Resultado:
    modelo: str
    aciertos: int = 0
    total: int = 0
    monto_ok: int = 0
    categoria_ok: int = 0
    fecha_ok: int = 0
    gasto_ok: int = 0
    errores_api: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    segundos: float = 0.0
    respuestas: int = 0
    # Frases que sí son gastos: sobre ellas se cuentan monto, categoría y fecha.
    monto_ok_posibles: int = 0
    fallos: list[str] = field(default_factory=list)

    def costo(self) -> Decimal | None:
        if self.modelo not in PRECIOS:
            return None
        entrada, salida = PRECIOS[self.modelo]
        return (self.tokens_entrada * entrada + self.tokens_salida * salida) / Decimal(1_000_000)


def costo_estimado(modelo: str, frases: int) -> Decimal | None:
    if modelo not in PRECIOS:
        return None
    entrada, salida = PRECIOS[modelo]
    return frases * (ENTRADA_ESTIMADA * entrada + SALIDA_ESTIMADA * salida) / Decimal(1_000_000)


def cargar_frases(ruta: Path) -> tuple[date, list[str], list[dict]]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    hoy = date.fromisoformat(datos["fecha_de_referencia"])
    categorias = datos["categorias"]
    frases = datos["frases"]
    for i, f in enumerate(frases, start=1):
        if f.get("es_gasto") and f.get("categoria") not in (None, *categorias):
            raise ValueError(f"Frase {i}: la categoría «{f['categoria']}» no está en la lista de categorías.")
    return hoy, categorias, frases


def calificar(esperado: dict, obtenido, resultado: Resultado) -> bool:
    """Compara lo que se esperaba con lo que entendió el modelo. Devuelve True si todo coincide."""
    if not esperado["es_gasto"]:
        bien = obtenido is None
        resultado.gasto_ok += bien
        return bien
    if obtenido is None:
        return False
    resultado.gasto_ok += 1
    monto = obtenido.monto == Decimal(esperado["monto"])
    categoria = obtenido.categoria == esperado["categoria"]
    fecha = obtenido.fecha == date.fromisoformat(esperado["fecha"])
    resultado.monto_ok += monto
    resultado.categoria_ok += categoria
    resultado.fecha_ok += fecha
    return monto and categoria and fecha


def describir(obtenido) -> str:
    if obtenido is None:
        return "no es gasto"
    return f"{obtenido.monto} · {obtenido.categoria} · {obtenido.fecha.isoformat()}"


def describir_esperado(esperado: dict) -> str:
    if not esperado["es_gasto"]:
        return "no es gasto"
    return f"{esperado['monto']} · {esperado['categoria']} · {esperado['fecha']}"


def sumar_uso(resultado: Resultado, uso) -> None:
    if uso is None:
        return
    resultado.tokens_entrada += uso.tokens_entrada
    resultado.tokens_salida += uso.tokens_salida
    resultado.segundos += uso.segundos
    resultado.respuestas += 1


async def evaluar_modelo(
    cliente: anthropic.AsyncAnthropic,
    modelo: str,
    esfuerzo: str,
    hoy: date,
    categorias: list[str],
    frases: list[dict],
) -> Resultado:
    interprete = Interprete(cliente, modelo, esfuerzo)
    resultado = Resultado(modelo=modelo)
    for numero, esperado in enumerate(frases, start=1):
        resultado.total += 1
        resultado.monto_ok_posibles += bool(esperado["es_gasto"])
        try:
            obtenido = await interprete.interpretar(esperado["frase"], categorias, hoy)
            sumar_uso(resultado, obtenido.uso)
        except NoEsGasto as error:
            sumar_uso(resultado, error.uso)
            obtenido = None
        except InterpretacionFallida as error:
            sumar_uso(resultado, error.uso)
            resultado.errores_api += 1
            resultado.fallos.append(f"  {numero}. «{esperado['frase']}»: error: {error}")
            if isinstance(error.__cause__, anthropic.APIStatusError):
                # Clave inválida, sin saldo, modelo que no existe...: no tiene sentido seguir.
                print(f"\n{modelo}: {error} Detengo la prueba de este modelo.")
                break
            continue
        if calificar(esperado, obtenido, resultado):
            resultado.aciertos += 1
        else:
            resultado.fallos.append(
                f"  {numero}. «{esperado['frase']}»: esperaba {describir_esperado(esperado)}, "
                f"entendió {describir(obtenido)}"
            )
        print(".", end="", flush=True)
    print()
    return resultado


def imprimir(resultado: Resultado) -> None:
    print(f"\n=== {resultado.modelo} ===")
    print(f"Aciertos completos: {resultado.aciertos} de {resultado.total}")
    print(f"  Distinguió bien si era gasto: {resultado.gasto_ok} de {resultado.total}")
    print(
        f"  Monto bien: {resultado.monto_ok} · Categoría bien: {resultado.categoria_ok} · "
        f"Fecha bien: {resultado.fecha_ok}"
    )
    if resultado.errores_api:
        print(f"  Frases sin respuesta útil (error o respuesta incompleta): {resultado.errores_api}")
    if resultado.respuestas:
        print(f"  Tiempo promedio por frase: {resultado.segundos / resultado.respuestas:.1f} s")
    costo = resultado.costo()
    tokens = f"{resultado.tokens_entrada} tokens de entrada y {resultado.tokens_salida} de salida"
    print(f"  Uso: {tokens}" + (f", unos USD {costo:.4f}" if costo is not None else ""))
    if resultado.fallos:
        print("  Frases que no acertó:")
        print("\n".join(resultado.fallos))


def porcentaje(parte: int, total: int) -> str:
    return f"{100 * parte / total:.0f} %" if total else "-"


def tabla_markdown(resultados: list[Resultado], esfuerzo: str, hoy: date, archivo: Path) -> str:
    """Los resultados como tabla de Markdown, lista para pegar en el README."""
    lineas = [
        f"Frases de `{archivo.as_posix()}`, esfuerzo `{esfuerzo}`, fecha de referencia {hoy.isoformat()}.",
        "",
        "| Modelo | Aciertos completos | Gasto o no | Monto | Categoría | Fecha | Tiempo por frase | Costo de la prueba |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in resultados:
        gastos = r.monto_ok_posibles
        tiempo = f"{r.segundos / r.respuestas:.1f} s" if r.respuestas else "-"
        costo = r.costo()
        lineas.append(
            f"| `{r.modelo}` | {r.aciertos} de {r.total} ({porcentaje(r.aciertos, r.total)}) "
            f"| {r.gasto_ok} de {r.total} | {r.monto_ok} de {gastos} | {r.categoria_ok} de {gastos} "
            f"| {r.fecha_ok} de {gastos} | {tiempo} | {f'USD {costo:.4f}' if costo is not None else '-'} |"
        )
    lineas.append("")
    lineas.append(
        "Un acierto completo es distinguir bien si la frase es un gasto y, si lo es, sacar bien "
        "el monto, la categoría y la fecha."
    )
    return "\n".join(lineas) + "\n"


async def principal(argumentos: argparse.Namespace) -> int:
    ajustes = ClaudeSettings()
    if not ajustes.clave_claude:
        print("Falta ANTHROPIC_API_KEY en el archivo .env.")
        return 1
    esfuerzo = argumentos.esfuerzo or ajustes.claude_effort
    hoy, categorias, frases = cargar_frases(argumentos.archivo)

    print(f"Voy a probar {len(frases)} frases con: {', '.join(argumentos.modelos)} (esfuerzo {esfuerzo}).")
    total = Decimal(0)
    for modelo in argumentos.modelos:
        estimado = costo_estimado(modelo, len(frases))
        if estimado is None:
            print(f"  {modelo}: no tengo su precio, revisa la página de precios antes de seguir.")
        else:
            total += estimado
            print(f"  {modelo}: alrededor de USD {estimado:.3f}")
    print(f"Costo aproximado total: USD {total:.3f} (se descuenta de tu saldo en la Consola de Claude).")
    if not argumentos.si:
        if input("¿Sigo? Escribe s y Enter para continuar: ").strip().lower() not in ("s", "si", "sí"):
            print("Listo, no hice ninguna llamada.")
            return 0

    cliente = anthropic.AsyncAnthropic(api_key=ajustes.clave_claude, timeout=TIEMPO_MAXIMO)
    resultados = []
    for modelo in argumentos.modelos:
        print(f"\nProbando {modelo}", end=" ", flush=True)
        resultados.append(await evaluar_modelo(cliente, modelo, esfuerzo, hoy, categorias, frases))
    for resultado in resultados:
        imprimir(resultado)
    if argumentos.guardar:
        argumentos.guardar.write_text(
            tabla_markdown(resultados, esfuerzo, hoy, argumentos.archivo), encoding="utf-8"
        )
        print(f"\nGuardé la tabla de resultados en {argumentos.guardar}.")
    return 0


def leer_argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compara modelos de Claude con las frases de prueba.")
    parser.add_argument("modelos", nargs="+", help="por ejemplo claude-haiku-5-5 claude-sonnet-5-6")
    parser.add_argument("--archivo", type=Path, default=ARCHIVO_POR_DEFECTO)
    parser.add_argument("--esfuerzo", choices=ESFUERZOS)
    parser.add_argument("--guardar", type=Path, help="archivo Markdown para la tabla de resultados")
    parser.add_argument("--si", action="store_true", help="no preguntar antes de empezar")
    return parser.parse_args(argv)


def main() -> None:
    sys.exit(asyncio.run(principal(leer_argumentos())))


if __name__ == "__main__":
    main()
