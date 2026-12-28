"""Resumen de un mes: el texto que envía /mes y el gráfico de barras por categoría."""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

# Figure sin pyplot: no abre ventanas y se puede usar desde varios hilos a la vez.
from matplotlib.figure import Figure
from sqlalchemy.ext.asyncio import AsyncSession

from app.consultas import TotalCategoria, nombre_del_mes, rango_del_mes, total_por_categoria
from app.gastos import formatear_pesos

# Si hay más categorías, las más pequeñas se juntan en «Otras» para que el gráfico se lea.
MAX_BARRAS = 10
NOMBRE_OTRAS = "Otras"

# Colores del gráfico (fondo claro): un solo tono de azul, texto gris oscuro, ejes discretos.
COLOR_BARRA = "#257de0"
COLOR_TEXTO = "#191919"
COLOR_TEXTO_SUAVE = "#666666"
COLOR_FONDO = "#ffffff"


@dataclass(frozen=True)
class ResumenMes:
    anio: int
    mes: int
    desde: date
    # Último día contado: hoy si es el mes en curso, o el último día del mes si ya pasó.
    hasta: date
    categorias: list[TotalCategoria]

    @property
    def total(self) -> Decimal:
        return sum((c.total for c in self.categorias), Decimal(0))

    @property
    def cantidad(self) -> int:
        return sum(c.cantidad for c in self.categorias)

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1

    @property
    def titulo(self) -> str:
        return nombre_del_mes(self.anio, self.mes).capitalize()


async def resumen_del_mes(
    session: AsyncSession, telegram_user_id: int, anio: int, mes: int, hoy: date
) -> ResumenMes:
    desde, ultimo = rango_del_mes(anio, mes)
    hasta = min(ultimo, hoy) if desde <= hoy else ultimo
    categorias = await total_por_categoria(session, telegram_user_id, desde, ultimo)
    return ResumenMes(anio=anio, mes=mes, desde=desde, hasta=hasta, categorias=categorias)


def porcentaje(parte: Decimal, total: Decimal) -> str:
    if not total:
        return "0%"
    valor = (parte * 100 / total).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return "menos de 1%" if valor == 0 else f"{valor}%"


def contar_gastos(cantidad: int) -> str:
    return f"{cantidad} gasto" if cantidad == 1 else f"{cantidad} gastos"


def texto_resumen(resumen: ResumenMes) -> str:
    if not resumen.categorias:
        return f"No tienes gastos guardados en {resumen.titulo.lower()}."
    promedio = (resumen.total / resumen.dias).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    lineas = [
        f"Resumen de {resumen.titulo.lower()}",
        f"Total: {formatear_pesos(resumen.total)} en {contar_gastos(resumen.cantidad)}",
        f"Promedio por día: {formatear_pesos(promedio)} ({resumen.dias} días)",
        "",
        "Por categoría:",
    ]
    for c in resumen.categorias:
        lineas.append(f"• {c.nombre}: {formatear_pesos(c.total)} ({porcentaje(c.total, resumen.total)})")
    return "\n".join(lineas)


def barras_del_grafico(categorias: list[TotalCategoria]) -> list[TotalCategoria]:
    """Las categorías ya vienen de mayor a menor; si son muchas, las últimas van en «Otras»."""
    if len(categorias) <= MAX_BARRAS:
        return list(categorias)
    visibles = categorias[: MAX_BARRAS - 1]
    resto = categorias[MAX_BARRAS - 1 :]
    otras = TotalCategoria(
        nombre=NOMBRE_OTRAS,
        total=sum((c.total for c in resto), Decimal(0)),
        cantidad=sum(c.cantidad for c in resto),
    )
    return [*visibles, otras]


def grafico_png(resumen: ResumenMes) -> bytes:
    """Gráfico de barras horizontales con el total de cada categoría, como imagen PNG.

    Es trabajo de CPU: el bot lo llama en otro hilo para no frenar los demás mensajes.
    """
    barras = barras_del_grafico(resumen.categorias)
    nombres = [b.nombre for b in barras]
    valores = [float(b.total) for b in barras]

    alto = 1.6 + 0.55 * len(barras)
    figura = Figure(figsize=(8, alto), dpi=150, facecolor=COLOR_FONDO)
    ejes = figura.add_subplot()
    ejes.set_facecolor(COLOR_FONDO)

    posiciones = range(len(barras))
    ejes.barh(posiciones, valores, height=0.7, color=COLOR_BARRA)
    ejes.invert_yaxis()  # la categoría más grande arriba
    ejes.set_yticks(list(posiciones), labels=nombres, fontsize=11, color=COLOR_TEXTO)
    ejes.tick_params(axis="y", length=0, pad=8)

    # Cada barra lleva su valor escrito al final: así no hace falta leer el eje.
    mayor = max(valores) if valores else 0
    for posicion, barra in zip(posiciones, barras):
        ejes.text(
            float(barra.total) + mayor * 0.015,
            posicion,
            f"{formatear_pesos(barra.total)}  ({porcentaje(barra.total, resumen.total)})",
            va="center",
            fontsize=10,
            color=COLOR_TEXTO,
        )
    # Espacio a la derecha para los textos de las barras.
    ejes.set_xlim(0, mayor * 1.45 if mayor else 1)
    ejes.set_xticks([])
    for borde in ("top", "right", "bottom"):
        ejes.spines[borde].set_visible(False)
    ejes.spines["left"].set_color("#d0d0d0")

    figura.suptitle(
        f"Gastos de {resumen.titulo.lower()} por categoría",
        x=0.02,
        ha="left",
        fontsize=14,
        fontweight="bold",
        color=COLOR_TEXTO,
    )
    ejes.set_title(
        f"Total: {formatear_pesos(resumen.total)} en {contar_gastos(resumen.cantidad)}",
        loc="left",
        fontsize=10,
        color=COLOR_TEXTO_SUAVE,
        pad=10,
    )
    figura.tight_layout()

    salida = BytesIO()
    figura.savefig(salida, format="png", facecolor=COLOR_FONDO)
    return salida.getvalue()
