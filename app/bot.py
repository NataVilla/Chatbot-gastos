"""Lógica del bot de Telegram: menú con botones, registro de gastos paso a paso, gastos escritos
en lenguaje natural (con la API de Claude), preguntas sobre los gastos, resumen del mes y comandos."""

import asyncio
import logging
import re
import secrets
import warnings
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from telegram.warnings import PTBUserWarning

from app.categorias import (
    NombreInvalido,
    buscar_parecida,
    buscar_por_nombre,
    crear_categoria,
    listar_categorias,
    obtener_categoria,
    validar_nombre,
)
from app.gastos import (
    GastoInvalido,
    formatear_fecha,
    formatear_pesos,
    guardar_gasto,
    leer_descripcion,
    leer_gasto,
    leer_monto,
    ultimos_gastos,
)
from app.consultor import ConsultaFallida, Consultor, HerramientasDeLaBase
from app.demo import Tope, TopeAlcanzado, preparar_persona, reiniciar_persona, reservar_mensaje
from app.interprete import EsPregunta, GastoInterpretado, InterpretacionFallida, Interprete, NoEsGasto
from app.models import Categoria, Gasto
from app.resumen import grafico_png, resumen_del_mes, texto_resumen

logger = logging.getLogger(__name__)

# --- Textos y botones ---

BOTON_REGISTRAR = "Registrar gasto"
BOTON_ULTIMOS = "Últimos gastos"
BOTON_MES = "Resumen del mes"

# Menú principal: queda fijo abajo del chat, en lugar del teclado.
MENU = ReplyKeyboardMarkup(
    [[BOTON_REGISTRAR, BOTON_ULTIMOS], [BOTON_MES]],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="Elige una opción del menú",
)

BIENVENIDA = (
    "Hola, soy tu bot de gastos.\n\n"
    f"Toca «{BOTON_REGISTRAR}» para guardar un gasto, «{BOTON_ULTIMOS}» para ver los más recientes "
    f"o «{BOTON_MES}» para ver el total del mes con su gráfico. "
    "Los botones quedan siempre abajo del chat.\n\n"
    "También puedes escribirme el gasto como lo dirías, por ejemplo «gasté 20 mil en el bus» "
    "o «ayer almuerzo 18.500». Antes de guardarlo te muestro lo que entendí.\n\n"
    "Y puedes preguntarme por tus gastos, por ejemplo «¿cuánto gasté en almuerzos este mes?»."
)
EJEMPLOS_LENGUAJE_NATURAL = "Escríbelo como lo dirías, por ejemplo «gasté 20 mil en el bus» o «ayer almuerzo 18.500»."
SIN_CLAUDE = (
    "Para escribir gastos como hablas, falta configurar ANTHROPIC_API_KEY y CLAUDE_MODEL "
    "en el archivo .env (el README explica cómo)."
)
USO_GASTO = (
    "También puedes registrar un gasto en una sola línea:\n"
    "/gasto <monto> <categoría> [descripción]\n\n"
    "Ejemplos:\n"
    "/gasto 15000 almuerzo con Ana\n"
    "/gasto 3.500 antojo"
)
ULTIMOS_POR_DEFECTO = 10
ULTIMOS_MAXIMO = 50
ERROR_BASE_DE_DATOS = (
    "Tuve un problema con la base de datos y no pude completar eso. Intenta de nuevo en un momento."
)
CATEGORIA_NO_EXISTE = "Esa categoría ya no existe. Toca «Registrar gasto» para empezar de nuevo."
BIENVENIDA_DEMO = (
    "Hola, este es el bot de demo de un chatbot de gastos personales.\n\n"
    "Te guardé gastos inventados del mes pasado y de este mes, para que veas cómo funciona. "
    f"Toca «{BOTON_MES}» para ver el gráfico, «{BOTON_ULTIMOS}» para ver los más recientes "
    f"o «{BOTON_REGISTRAR}» para guardar uno con botones.\n\n"
    "También puedes escribir un gasto como lo dirías («gasté 20 mil en el bus») o preguntar "
    "por tus gastos («¿cuánto gasté en almuerzos este mes?»).\n\n"
    "Cada persona ve solo sus propios gastos. Lo que escribas se guarda en una base de prueba: "
    "con /reiniciar lo borras y vuelves a los gastos inventados."
)
SIN_CATEGORIAS_NUEVAS = "En la demo no se crean categorías. Elige una de la lista."
BOTONES_POR_FILA = 2

# Datos que viajan en cada botón (callback_data). Telegram permite hasta 64 bytes.
CB_CATEGORIA = "cat:"  # seguido del id de la categoría, por ejemplo "cat:2"
CB_NUEVA = "nueva"
CB_CANCELAR = "cancelar"
CB_PARECIDA_SI = "parecida:si"
CB_PARECIDA_NO = "parecida:no"
CB_SIN_DESCRIPCION = "sin_descripcion"

# Pasos de la conversación para registrar un gasto.
MONTO, CATEGORIA, NUEVA_CATEGORIA, CONFIRMAR_PARECIDA, DESCRIPCION = range(5)

BOTON_CANCELAR = InlineKeyboardButton("Cancelar", callback_data=CB_CANCELAR)


def teclado_categorias(categorias: list[Categoria], permitir_nueva: bool = True) -> InlineKeyboardMarkup:
    botones = [InlineKeyboardButton(c.nombre, callback_data=f"{CB_CATEGORIA}{c.id}") for c in categorias]
    filas = [botones[i : i + BOTONES_POR_FILA] for i in range(0, len(botones), BOTONES_POR_FILA)]
    if permitir_nueva:
        filas.append([InlineKeyboardButton("Nueva categoría", callback_data=CB_NUEVA)])
    filas.append([BOTON_CANCELAR])
    return InlineKeyboardMarkup(filas)


def sesiones_de(context: ContextTypes.DEFAULT_TYPE) -> async_sessionmaker[AsyncSession]:
    return context.bot_data["sesiones"]


def hoy(context: ContextTypes.DEFAULT_TYPE) -> date:
    return datetime.now(context.bot_data["zona_horaria"]).date()


def es_demo(context: ContextTypes.DEFAULT_TYPE) -> bool:
    return bool(context.bot_data.get("modo_demo"))


async def hay_cupo_para_claude(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """En la demo, cuenta un mensaje a Claude y dice si todavía quedan por hoy.
    Fuera de la demo no hay tope: siempre devuelve True."""
    tope: Tope | None = context.bot_data.get("tope")
    if tope is None:
        return True
    try:
        async with sesiones_de(context)() as session:
            await reservar_mensaje(session, update.effective_user.id, hoy(context), tope)
    except TopeAlcanzado as error:
        await update.message.reply_text(str(error), reply_markup=MENU)
        return False
    except SQLAlchemyError:
        logger.exception("No se pudo revisar el tope de la demo")
        await update.message.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return False
    return True


def confirmacion(guardado: Gasto) -> str:
    detalle = f" ({guardado.descripcion})" if guardado.descripcion else ""
    return (
        f"Listo, guardé {formatear_pesos(guardado.monto)} en {guardado.categoria.nombre}{detalle} "
        f"con fecha {formatear_fecha(guardado.fecha)}."
    )


def mensaje_categoria_desconocida(texto: str, categorias: list[Categoria], demo: bool = False) -> str:
    lineas = [f"No tengo la categoría «{texto}»."]
    parecida = buscar_parecida(texto, categorias)
    if parecida:
        lineas.append(f"¿Quisiste decir {parecida.nombre}? Escríbela así en el comando.")
    if categorias:
        lineas.append("Tus categorías son: " + ", ".join(c.nombre for c in categorias) + ".")
    if not demo:
        lineas.append(f"Para crear una nueva, toca «{BOTON_REGISTRAR}» y luego «Nueva categoría».")
    return "\n".join(lineas)


# --- Comandos y botones del menú ---


async def mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/miid: responde con el ID de quien escribe. Solo revela su propio ID."""
    user = update.effective_user
    await update.message.reply_text(
        f"Tu ID de Telegram es {user.id}. Ponlo en ALLOWED_USER_ID en tu archivo .env."
    )


async def inicio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/start y /menu: saluda y muestra el menú con botones.

    En la demo, la primera vez también le guarda a la persona gastos inventados."""
    if not es_demo(context):
        await update.message.reply_text(BIENVENIDA, reply_markup=MENU)
        return
    try:
        async with sesiones_de(context)() as session:
            await preparar_persona(session, update.effective_user.id, hoy(context))
    except SQLAlchemyError:
        logger.exception("No se pudieron preparar los gastos de la demo")
        await update.message.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return
    await update.message.reply_text(BIENVENIDA_DEMO, reply_markup=MENU)


async def reiniciar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/reiniciar (solo en la demo): borra los gastos de la persona y le pone otros inventados."""
    context.user_data.clear()
    try:
        async with sesiones_de(context)() as session:
            cantidad = await reiniciar_persona(session, update.effective_user.id, hoy(context))
    except SQLAlchemyError:
        logger.exception("No se pudo reiniciar la demo")
        await update.message.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return
    await update.message.reply_text(
        f"Listo, borré tus gastos y te dejé {cantidad} gastos inventados nuevos.", reply_markup=MENU
    )


async def texto_libre(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Un mensaje escrito que no es del menú.

    Si Claude está configurado, se interpreta como un gasto en lenguaje natural, o como una
    pregunta sobre los gastos si eso es lo que parece. Si no, se recuerda cómo usar el bot.
    """
    pendiente = context.user_data.get(PENDIENTE)
    if pendiente and pendiente.get("esperando") == "monto":
        await recibir_monto_corregido(update, context, pendiente)
        return

    interprete: Interprete | None = context.bot_data.get("interprete")
    if interprete is None:
        await update.message.reply_text(
            f"No entendí ese mensaje. Usa los botones del menú, por ejemplo «{BOTON_REGISTRAR}».\n\n"
            f"{USO_GASTO}\n\n{SIN_CLAUDE}",
            reply_markup=MENU,
        )
        return
    await interpretar_gasto(update, context, interprete)


async def gasto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/gasto <monto> <categoría> [descripción]: guarda un gasto en una categoría que ya existe.

    El comando no crea categorías: así un error de ortografía no termina en una categoría nueva.
    """
    try:
        nuevo = leer_gasto(context.args or [])
    except GastoInvalido as error:
        await update.message.reply_text(f"{error}\n\n{USO_GASTO}")
        return

    try:
        async with sesiones_de(context)() as session:
            categoria = await buscar_por_nombre(session, nuevo.categoria)
            if categoria is None:
                categorias = await listar_categorias(session)
                await update.message.reply_text(
                    mensaje_categoria_desconocida(nuevo.categoria, categorias, es_demo(context))
                )
                return
            guardado = await guardar_gasto(
                session, update.effective_user.id, nuevo.monto, categoria, nuevo.descripcion, hoy(context)
            )
    except SQLAlchemyError:
        logger.exception("No se pudo guardar el gasto")
        await update.message.reply_text(ERROR_BASE_DE_DATOS)
        return

    await update.message.reply_text(confirmacion(guardado), reply_markup=MENU)


async def ultimos(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/ultimos [cantidad] o el botón «Últimos gastos»: lista los gastos más recientes."""
    mensaje = update.effective_message
    args = context.args or []
    limite = ULTIMOS_POR_DEFECTO
    if args:
        if not args[0].isdigit() or not 1 <= int(args[0]) <= ULTIMOS_MAXIMO:
            await mensaje.reply_text(
                f"Escribe cuántos gastos quieres ver, un número de 1 a {ULTIMOS_MAXIMO}. "
                "Por ejemplo: /ultimos 5"
            )
            return
        limite = int(args[0])

    try:
        async with sesiones_de(context)() as session:
            gastos = await ultimos_gastos(session, update.effective_user.id, limite)
    except SQLAlchemyError:
        logger.exception("No se pudieron consultar los gastos")
        await mensaje.reply_text(ERROR_BASE_DE_DATOS)
        return

    if not gastos:
        await mensaje.reply_text(
            f"Todavía no tienes gastos guardados. Toca «{BOTON_REGISTRAR}» para guardar el primero.",
            reply_markup=MENU,
        )
        return

    titulo = "Tu último gasto:" if len(gastos) == 1 else f"Tus últimos {len(gastos)} gastos:"
    lineas = [titulo]
    for g in gastos:
        partes = [formatear_fecha(g.fecha), formatear_pesos(g.monto), g.categoria.nombre]
        if g.descripcion:
            partes.append(g.descripcion)
        lineas.append("• " + " · ".join(partes))
    total = sum((g.monto for g in gastos), Decimal(0))
    lineas.append(f"\nTotal: {formatear_pesos(total)}")
    await mensaje.reply_text("\n".join(lineas), reply_markup=MENU)


# --- Resumen del mes ---

# Caption de una foto en Telegram: máximo 1024 caracteres.
MAX_CAPTION = 1024
_PATRON_MES = re.compile(r"^(\d{4})-(\d{1,2})$")
USO_MES = (
    "Para ver otro mes escribe /mes con el año y el mes, por ejemplo /mes 2026-11. "
    "Sin nada, te muestro el mes en curso."
)


def leer_mes(args: list[str], hoy_: date) -> tuple[int, int]:
    """/mes -> mes en curso. /mes 2026-11 -> noviembre de 2026. Un mes futuro no vale."""
    if not args:
        return hoy_.year, hoy_.month
    coincide = _PATRON_MES.match(args[0].strip())
    if not coincide or len(args) > 1:
        raise ValueError(USO_MES)
    anio, mes = int(coincide.group(1)), int(coincide.group(2))
    if not 1 <= mes <= 12 or anio < 2000:
        raise ValueError(USO_MES)
    if (anio, mes) > (hoy_.year, hoy_.month):
        raise ValueError("Ese mes todavía no llega. " + USO_MES)
    return anio, mes


async def mes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/mes [AAAA-MM] o el botón «Resumen del mes»: total, categorías y gráfico de barras."""
    mensaje = update.effective_message
    hoy_ = hoy(context)
    try:
        anio, numero_mes = leer_mes(context.args or [], hoy_)
    except ValueError as error:
        await mensaje.reply_text(str(error), reply_markup=MENU)
        return

    try:
        async with sesiones_de(context)() as session:
            resumen = await resumen_del_mes(session, update.effective_user.id, anio, numero_mes, hoy_)
    except SQLAlchemyError:
        logger.exception("No se pudo armar el resumen del mes")
        await mensaje.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return

    texto = texto_resumen(resumen)
    if not resumen.categorias:
        await mensaje.reply_text(texto, reply_markup=MENU)
        return

    try:
        # El gráfico se dibuja en otro hilo: así el bot sigue atendiendo mientras tanto.
        imagen = await asyncio.to_thread(grafico_png, resumen)
    except Exception:  # noqa: BLE001 - sin gráfico, el resumen en texto sigue sirviendo
        logger.exception("No se pudo dibujar el gráfico del mes")
        await mensaje.reply_text(texto + "\n\n(No pude dibujar el gráfico esta vez.)", reply_markup=MENU)
        return

    nombre_archivo = f"gastos-{anio}-{numero_mes:02d}.png"
    if len(texto) <= MAX_CAPTION:
        await mensaje.reply_photo(photo=imagen, filename=nombre_archivo, caption=texto, reply_markup=MENU)
    else:
        await mensaje.reply_text(texto)
        await mensaje.reply_photo(photo=imagen, filename=nombre_archivo, reply_markup=MENU)


async def boton_vencido(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Se tocó un botón de un registro que ya terminó (o de antes de reiniciar el bot)."""
    await update.callback_query.answer(
        f"Ese botón ya no está activo. Toca «{BOTON_REGISTRAR}» para empezar de nuevo."
    )


# --- Gastos escritos en lenguaje natural ---
# Claude lee el mensaje y el bot muestra lo que entendió con botones. Nada se guarda sin tocar
# «Guardar». Lo que está por confirmar vive en context.user_data[PENDIENTE]. El registro con
# botones borra user_data al empezar, así los dos caminos no se mezclan.

PENDIENTE = "lenguaje_natural"
CB_NL = "nl:"
# Acciones de los botones: nl:<acción>:<token>[:<id de categoría>]
NL_GUARDAR = "g"
NL_CAMBIAR_CATEGORIA = "c"
NL_ELEGIR_CATEGORIA = "k"
NL_CREAR_CATEGORIA = "n"
NL_CAMBIAR_MONTO = "m"
NL_VOLVER = "v"
NL_CANCELAR = "x"
BOTON_YA_NO_SIRVE = "Ese botón ya no está activo. Escribe el gasto de nuevo o usa el menú."


def cb_nl(accion: str, token: str, *extra: object) -> str:
    return ":".join([CB_NL.rstrip(":"), accion, token, *map(str, extra)])


def describir_fecha(fecha: date, hoy_: date) -> str:
    if fecha == hoy_:
        return f"hoy, {formatear_fecha(fecha)}"
    if fecha == hoy_ - timedelta(days=1):
        return f"ayer, {formatear_fecha(fecha)}"
    return formatear_fecha(fecha)


def texto_pendiente(pendiente: dict, categoria: Categoria | None, hoy_: date) -> str:
    lineas = [
        "Entendí esto:",
        f"• Monto: {formatear_pesos(pendiente['monto'])}",
        f"• Categoría: {categoria.nombre if categoria else 'sin elegir'}",
        f"• Fecha: {describir_fecha(pendiente['fecha'], hoy_)}",
    ]
    if pendiente["descripcion"]:
        lineas.append(f"• Descripción: {pendiente['descripcion']}")
    if categoria:
        lineas.append("\n¿Lo guardo?")
    else:
        lineas.append("\nElige la categoría para guardarlo.")
    return "\n".join(lineas)


def teclado_confirmar(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Guardar", callback_data=cb_nl(NL_GUARDAR, token))],
            [
                InlineKeyboardButton("Cambiar categoría", callback_data=cb_nl(NL_CAMBIAR_CATEGORIA, token)),
                InlineKeyboardButton("Cambiar monto", callback_data=cb_nl(NL_CAMBIAR_MONTO, token)),
            ],
            [InlineKeyboardButton("Cancelar", callback_data=cb_nl(NL_CANCELAR, token))],
        ]
    )


def teclado_elegir_categoria(
    token: str, categorias: list[Categoria], sugerida: str | None, con_volver: bool
) -> InlineKeyboardMarkup:
    botones = [
        InlineKeyboardButton(c.nombre, callback_data=cb_nl(NL_ELEGIR_CATEGORIA, token, c.id))
        for c in categorias
    ]
    filas = [botones[i : i + BOTONES_POR_FILA] for i in range(0, len(botones), BOTONES_POR_FILA)]
    if sugerida:
        filas.append([InlineKeyboardButton(f"Crear «{sugerida}»", callback_data=cb_nl(NL_CREAR_CATEGORIA, token))])
    if con_volver:
        filas.append([InlineKeyboardButton("Volver", callback_data=cb_nl(NL_VOLVER, token))])
    filas.append([InlineKeyboardButton("Cancelar", callback_data=cb_nl(NL_CANCELAR, token))])
    return InlineKeyboardMarkup(filas)


async def contenido_pendiente(
    context: ContextTypes.DEFAULT_TYPE, pendiente: dict
) -> tuple[str, InlineKeyboardMarkup]:
    """Texto y botones de lo que falta confirmar: si no hay categoría, se pide elegirla."""
    async with sesiones_de(context)() as session:
        categoria = None
        if pendiente["categoria_id"] is not None:
            categoria = await obtener_categoria(session, pendiente["categoria_id"])
        categorias = [] if categoria else await listar_categorias(session)
    texto = texto_pendiente(pendiente, categoria, hoy(context))
    if categoria:
        return texto, teclado_confirmar(pendiente["token"])
    return texto, teclado_elegir_categoria(
        pendiente["token"], categorias, pendiente["categoria_nueva"], con_volver=False
    )


async def mostrar_escribiendo(update: Update) -> None:
    """Muestra «escribiendo…» mientras Claude responde. Si falla, no pasa nada."""
    try:
        await update.effective_chat.send_action(ChatAction.TYPING)
    except Exception:  # noqa: BLE001 - es solo un detalle visual
        logger.debug("No se pudo mostrar «escribiendo…»", exc_info=True)


async def interpretar_gasto(update: Update, context: ContextTypes.DEFAULT_TYPE, interprete: Interprete) -> None:
    mensaje = update.message
    try:
        async with sesiones_de(context)() as session:
            categorias = await listar_categorias(session)
    except SQLAlchemyError:
        logger.exception("No se pudieron leer las categorías")
        await mensaje.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return

    if not await hay_cupo_para_claude(update, context):
        return
    await mostrar_escribiendo(update)
    try:
        leido = await interprete.interpretar(mensaje.text, [c.nombre for c in categorias], hoy(context))
    except EsPregunta:
        await responder_pregunta(update, context, categorias)
        return
    except NoEsGasto:
        await mensaje.reply_text(
            f"No vi un gasto con su monto en ese mensaje. {EJEMPLOS_LENGUAJE_NATURAL}\n"
            f"También puedes usar «{BOTON_REGISTRAR}».",
            reply_markup=MENU,
        )
        return
    except InterpretacionFallida as error:
        await mensaje.reply_text(
            f"{error}\nMientras tanto puedes registrar el gasto con «{BOTON_REGISTRAR}».",
            reply_markup=MENU,
        )
        return

    pendiente = nuevo_pendiente(leido, categorias)
    if es_demo(context):
        # En la demo no se crean categorías: no se ofrece crear la que propone Claude.
        pendiente["categoria_nueva"] = None
    context.user_data[PENDIENTE] = pendiente
    try:
        texto, teclado = await contenido_pendiente(context, pendiente)
    except SQLAlchemyError:
        logger.exception("No se pudo preparar la confirmación")
        context.user_data.pop(PENDIENTE, None)
        await mensaje.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return
    await mensaje.reply_text(texto, reply_markup=teclado)


async def responder_pregunta(
    update: Update, context: ContextTypes.DEFAULT_TYPE, categorias: list[Categoria]
) -> None:
    """Una pregunta sobre los gastos guardados: Claude la responde con las herramientas de consulta."""
    mensaje = update.message
    consultor: Consultor | None = context.bot_data.get("consultor")
    if consultor is None:
        await mensaje.reply_text(
            f"Por ahora no puedo responder preguntas. Toca «{BOTON_MES}» o «{BOTON_ULTIMOS}».",
            reply_markup=MENU,
        )
        return

    # Una pregunta usa una segunda llamada a Claude (la primera fue para saber que era pregunta).
    if not await hay_cupo_para_claude(update, context):
        return
    herramientas = HerramientasDeLaBase(sesiones_de(context), update.effective_user.id, categorias)
    await mostrar_escribiendo(update)
    try:
        respuesta = await consultor.responder(mensaje.text, [c.nombre for c in categorias], hoy(context), herramientas)
    except ConsultaFallida as error:
        await mensaje.reply_text(
            f"{error}\nMientras tanto puedes ver tus cifras con «{BOTON_MES}» o «{BOTON_ULTIMOS}».",
            reply_markup=MENU,
        )
        return
    except SQLAlchemyError:
        logger.exception("Falló una consulta de la base para responder una pregunta")
        await mensaje.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return
    await mensaje.reply_text(respuesta.texto, reply_markup=MENU)


def nuevo_pendiente(leido: GastoInterpretado, categorias: list[Categoria]) -> dict:
    por_nombre = {c.nombre: c for c in categorias}
    categoria = por_nombre.get(leido.categoria) if leido.categoria else None
    return {
        # El token va en cada botón: así un botón de un mensaje viejo no cambia el gasto nuevo.
        "token": secrets.token_hex(4),
        "monto": leido.monto,
        "categoria_id": categoria.id if categoria else None,
        "categoria_nueva": leido.categoria_nueva,
        "descripcion": leido.descripcion,
        "fecha": leido.fecha,
        "esperando": None,
    }


async def recibir_monto_corregido(update: Update, context: ContextTypes.DEFAULT_TYPE, pendiente: dict) -> None:
    try:
        monto = leer_monto(update.message.text)
    except GastoInvalido as error:
        await update.message.reply_text(
            f"{error}\nEscribe solo el número, o toca Cancelar.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Cancelar", callback_data=cb_nl(NL_CANCELAR, pendiente["token"]))]]
            ),
        )
        return
    pendiente["monto"] = monto
    pendiente["esperando"] = None
    try:
        texto, teclado = await contenido_pendiente(context, pendiente)
    except SQLAlchemyError:
        logger.exception("No se pudo preparar la confirmación")
        context.user_data.pop(PENDIENTE, None)
        await update.message.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)
        return
    await update.message.reply_text(texto, reply_markup=teclado)


async def boton_lenguaje_natural(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Los botones del mensaje «Entendí esto»: guardar, corregir o cancelar."""
    query = update.callback_query
    partes = query.data.split(":")
    accion, token, extra = partes[1], partes[2], partes[3:]
    pendiente = context.user_data.get(PENDIENTE)
    if not pendiente or pendiente["token"] != token:
        await query.answer(BOTON_YA_NO_SIRVE)
        return
    await query.answer()

    try:
        if accion == NL_CANCELAR:
            context.user_data.pop(PENDIENTE, None)
            await query.edit_message_text("Cancelado.")
            await query.message.reply_text("Listo, no guardé nada.", reply_markup=MENU)
            return

        if accion == NL_GUARDAR:
            await guardar_pendiente(update, context, pendiente)
            return

        if accion == NL_CAMBIAR_MONTO:
            pendiente["esperando"] = "monto"
            await query.edit_message_text(
                "Escribe el monto correcto, por ejemplo 20000 o 20.000.",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("Cancelar", callback_data=cb_nl(NL_CANCELAR, token))]]
                ),
            )
            return

        if accion == NL_CAMBIAR_CATEGORIA:
            async with sesiones_de(context)() as session:
                categorias = await listar_categorias(session)
            await query.edit_message_text(
                "¿En qué categoría va?",
                reply_markup=teclado_elegir_categoria(token, categorias, pendiente["categoria_nueva"], con_volver=True),
            )
            return

        if accion == NL_ELEGIR_CATEGORIA:
            async with sesiones_de(context)() as session:
                categoria = await obtener_categoria(session, int(extra[0]))
            if categoria is None:
                await query.message.reply_text("Esa categoría ya no existe. Elige otra.")
                return
            pendiente["categoria_id"] = categoria.id
        elif accion == NL_CREAR_CATEGORIA and pendiente["categoria_nueva"]:
            async with sesiones_de(context)() as session:
                categoria = await crear_categoria(session, pendiente["categoria_nueva"])
            pendiente["categoria_id"] = categoria.id
            pendiente["categoria_nueva"] = None
        # NL_VOLVER (y lo anterior) vuelve a mostrar lo que se va a guardar.
        texto, teclado = await contenido_pendiente(context, pendiente)
        await query.edit_message_text(texto, reply_markup=teclado)
    except (SQLAlchemyError, NombreInvalido):
        logger.exception("Falló un botón del gasto en lenguaje natural")
        context.user_data.pop(PENDIENTE, None)
        await query.message.reply_text(ERROR_BASE_DE_DATOS, reply_markup=MENU)


async def guardar_pendiente(update: Update, context: ContextTypes.DEFAULT_TYPE, pendiente: dict) -> None:
    query = update.callback_query
    async with sesiones_de(context)() as session:
        categoria = None
        if pendiente["categoria_id"] is not None:
            categoria = await obtener_categoria(session, pendiente["categoria_id"])
        if categoria is None:
            await query.message.reply_text("Primero elige una categoría.")
            return
        guardado = await guardar_gasto(
            session,
            update.effective_user.id,
            pendiente["monto"],
            categoria,
            pendiente["descripcion"],
            pendiente["fecha"],
        )
    context.user_data.pop(PENDIENTE, None)
    await query.edit_message_text("Guardado.")
    await query.message.reply_text(confirmacion(guardado), reply_markup=MENU)


async def cancelar_fuera_de_registro(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/cancelar cuando no hay un registro con botones: descarta el gasto por confirmar."""
    context.user_data.pop(PENDIENTE, None)
    await update.message.reply_text("Listo, no guardé nada.", reply_markup=MENU)


# --- Conversación para registrar un gasto con botones ---
# Pasos: monto -> categoría (o crear una nueva) -> descripción opcional -> guardar.
# Lo que se va eligiendo queda en context.user_data hasta guardar o cancelar.


async def iniciar_registro(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(
        "¿Cuánto gastaste? Escribe el monto en pesos, por ejemplo 15000 o 15.000.",
        reply_markup=InlineKeyboardMarkup([[BOTON_CANCELAR]]),
    )
    return MONTO


async def recibir_monto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        monto = leer_monto(update.message.text)
    except GastoInvalido as error:
        await update.message.reply_text(f"{error}\nEscribe solo el número, o toca Cancelar.")
        return MONTO

    try:
        async with sesiones_de(context)() as session:
            categorias = await listar_categorias(session)
    except SQLAlchemyError:
        logger.exception("No se pudieron leer las categorías")
        return await terminar(update, context, ERROR_BASE_DE_DATOS)

    context.user_data["monto"] = monto
    await update.message.reply_text(
        f"¿En qué categoría va {formatear_pesos(monto)}?",
        reply_markup=teclado_categorias(categorias, permitir_nueva=not es_demo(context)),
    )
    return CATEGORIA


async def elegir_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    categoria_id = int(query.data.removeprefix(CB_CATEGORIA))
    try:
        async with sesiones_de(context)() as session:
            categoria = await obtener_categoria(session, categoria_id)
    except SQLAlchemyError:
        logger.exception("No se pudo leer la categoría")
        return await terminar(update, context, ERROR_BASE_DE_DATOS)

    if categoria is None:
        return await terminar(update, context, CATEGORIA_NO_EXISTE)
    # Cambia el mensaje de los botones por la opción elegida, así no se tocan dos veces.
    await query.edit_message_text(f"Categoría: {categoria.nombre}")
    return await pedir_descripcion(update, context, categoria)


async def recordar_botones(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Se escribió algo cuando el bot esperaba que se tocara un botón."""
    await update.message.reply_text("Toca uno de los botones del mensaje de arriba, o Cancelar.")
    # Sin return: la conversación se queda en el mismo paso.


async def pedir_nombre_nueva(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if es_demo(context):
        await query.answer(SIN_CATEGORIAS_NUEVAS, show_alert=True)
        return CATEGORIA
    await query.answer()
    await query.edit_message_text("Categoría nueva.")
    await query.message.reply_text(
        "Escribe el nombre de la nueva categoría, por ejemplo Transporte o Mercado.",
        reply_markup=InlineKeyboardMarkup([[BOTON_CANCELAR]]),
    )
    return NUEVA_CATEGORIA


async def recibir_nombre_nueva(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        nombre = validar_nombre(update.message.text)
    except NombreInvalido as error:
        await update.message.reply_text(f"{error}\nEscribe otro nombre, o toca Cancelar.")
        return NUEVA_CATEGORIA

    try:
        async with sesiones_de(context)() as session:
            existente = await buscar_por_nombre(session, nombre)
            if existente:
                await update.message.reply_text(f"Ya tienes la categoría {existente.nombre}, uso esa.")
                return await pedir_descripcion(update, context, existente)

            parecida = buscar_parecida(nombre, await listar_categorias(session))
            if parecida is None:
                creada = await crear_categoria(session, nombre)
                await update.message.reply_text(f"Creé la categoría {creada.nombre}.")
                return await pedir_descripcion(update, context, creada)
    except SQLAlchemyError:
        logger.exception("No se pudo crear la categoría")
        return await terminar(update, context, ERROR_BASE_DE_DATOS)

    # Se parece a una que ya existe: puede ser un error de ortografía.
    context.user_data["nombre_nuevo"] = nombre
    context.user_data["parecida_id"] = parecida.id
    await update.message.reply_text(
        f"¿Quisiste decir {parecida.nombre}?",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(f"Sí, usar {parecida.nombre}", callback_data=CB_PARECIDA_SI)],
                [InlineKeyboardButton(f"No, crear {nombre}", callback_data=CB_PARECIDA_NO)],
                [BOTON_CANCELAR],
            ]
        ),
    )
    return CONFIRMAR_PARECIDA


async def confirmar_parecida(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    usar_parecida = query.data == CB_PARECIDA_SI
    try:
        async with sesiones_de(context)() as session:
            if usar_parecida:
                categoria = await obtener_categoria(session, context.user_data["parecida_id"])
            else:
                categoria = await crear_categoria(session, context.user_data["nombre_nuevo"])
    except SQLAlchemyError:
        logger.exception("No se pudo elegir o crear la categoría")
        return await terminar(update, context, ERROR_BASE_DE_DATOS)

    if categoria is None:
        return await terminar(update, context, CATEGORIA_NO_EXISTE)
    if usar_parecida:
        await query.edit_message_text(f"Categoría: {categoria.nombre}")
    else:
        await query.edit_message_text(f"Creé la categoría {categoria.nombre}.")
    return await pedir_descripcion(update, context, categoria)


async def pedir_descripcion(update: Update, context: ContextTypes.DEFAULT_TYPE, categoria: Categoria) -> int:
    context.user_data["categoria_id"] = categoria.id
    await update.effective_message.reply_text(
        "¿Quieres agregar una descripción? Escríbela, por ejemplo «con Ana», o toca Sin descripción.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("Sin descripción", callback_data=CB_SIN_DESCRIPCION)], [BOTON_CANCELAR]]
        ),
    )
    return DESCRIPCION


async def recibir_descripcion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        descripcion = leer_descripcion(update.message.text)
    except GastoInvalido as error:
        await update.message.reply_text(f"{error}\nEscribe una más corta, o toca Sin descripción.")
        return DESCRIPCION
    return await guardar_y_confirmar(update, context, descripcion)


async def sin_descripcion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Sin descripción.")
    return await guardar_y_confirmar(update, context, None)


async def guardar_y_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE, descripcion: str | None) -> int:
    datos = context.user_data
    try:
        async with sesiones_de(context)() as session:
            categoria = await obtener_categoria(session, datos["categoria_id"])
            if categoria is None:
                return await terminar(update, context, CATEGORIA_NO_EXISTE)
            guardado = await guardar_gasto(
                session, update.effective_user.id, datos["monto"], categoria, descripcion, hoy(context)
            )
    except SQLAlchemyError:
        logger.exception("No se pudo guardar el gasto")
        return await terminar(update, context, ERROR_BASE_DE_DATOS)
    return await terminar(update, context, confirmacion(guardado))


async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("Registro cancelado.")
    return await terminar(update, context, "Listo, no guardé nada.")


async def terminar(update: Update, context: ContextTypes.DEFAULT_TYPE, texto: str) -> int:
    """Cierra la conversación, borra los datos a medias y vuelve a mostrar el menú."""
    context.user_data.clear()
    await update.effective_message.reply_text(texto, reply_markup=MENU)
    return ConversationHandler.END


def saliendo(callback: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]):
    """Si en mitad del registro se usa otro botón o comando, se cierra el registro y se atiende eso."""

    async def envoltura(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data.clear()
        await callback(update, context)
        return ConversationHandler.END

    envoltura.__name__ = f"saliendo_{callback.__name__}"
    return envoltura


def conversacion_de_registro(solo_dueno: filters.BaseFilter) -> ConversationHandler:
    boton_registrar = filters.Text([BOTON_REGISTRAR])
    boton_ultimos = filters.Text([BOTON_ULTIMOS])
    boton_mes = filters.Text([BOTON_MES])
    # Texto que escribe la persona: ni comandos ni los botones del menú.
    texto = filters.TEXT & ~filters.COMMAND & ~boton_registrar & ~boton_ultimos & ~boton_mes

    with warnings.catch_warnings():
        # PTB avisa que con per_message=False los botones se siguen por chat y no por mensaje.
        # Es lo que queremos: un solo registro a la vez por persona.
        warnings.filterwarnings("ignore", category=PTBUserWarning, message=".*per_message.*")
        return ConversationHandler(
            entry_points=[MessageHandler(solo_dueno & boton_registrar, iniciar_registro)],
            states={
                MONTO: [MessageHandler(texto, recibir_monto)],
                CATEGORIA: [
                    CallbackQueryHandler(elegir_categoria, pattern=rf"^{CB_CATEGORIA}\d+$"),
                    CallbackQueryHandler(pedir_nombre_nueva, pattern=f"^{CB_NUEVA}$"),
                    MessageHandler(texto, recordar_botones),
                ],
                NUEVA_CATEGORIA: [MessageHandler(texto, recibir_nombre_nueva)],
                CONFIRMAR_PARECIDA: [
                    CallbackQueryHandler(confirmar_parecida, pattern=f"^({CB_PARECIDA_SI}|{CB_PARECIDA_NO})$"),
                    MessageHandler(texto, recordar_botones),
                ],
                DESCRIPCION: [
                    MessageHandler(texto, recibir_descripcion),
                    CallbackQueryHandler(sin_descripcion, pattern=f"^{CB_SIN_DESCRIPCION}$"),
                ],
            },
            fallbacks=[
                CallbackQueryHandler(cancelar, pattern=f"^{CB_CANCELAR}$"),
                CommandHandler("cancelar", cancelar),
                MessageHandler(boton_ultimos, saliendo(ultimos)),
                CommandHandler("ultimos", saliendo(ultimos)),
                MessageHandler(boton_mes, saliendo(mes)),
                CommandHandler("mes", saliendo(mes)),
                CommandHandler("gasto", saliendo(gasto)),
                CommandHandler(["start", "menu"], saliendo(inicio)),
            ],
            # Tocar «Registrar gasto» en mitad de un registro empieza uno nuevo.
            allow_reentry=True,
            name="registro_de_gasto",
        )


def register_handlers(application: Application, allowed_user_id: int | None, modo_demo: bool = False) -> None:
    application.add_handler(CommandHandler("miid", mi_id))

    if modo_demo:
        # La demo le responde a cualquiera, pero solo en chats privados (no en grupos).
        # Cada persona ve solo sus gastos: todas las consultas filtran por su ID de Telegram.
        solo_dueno = filters.ChatType.PRIVATE
        application.add_handler(CommandHandler("reiniciar", reiniciar, filters=solo_dueno))
    elif allowed_user_id is None:
        logger.warning(
            "ALLOWED_USER_ID no está definido: el bot no responderá mensajes "
            "(usa /miid para conocer tu ID)."
        )
        return
    else:
        solo_dueno = filters.User(user_id=allowed_user_id)
    # La conversación va primero: mientras hay un registro a medias, ella recibe los mensajes.
    # Solo la dueña puede empezarla, así que los pasos siguientes también son solo suyos.
    application.add_handler(conversacion_de_registro(solo_dueno))
    application.add_handler(CommandHandler(["start", "menu"], inicio, filters=solo_dueno))
    application.add_handler(CommandHandler("gasto", gasto, filters=solo_dueno))
    application.add_handler(CommandHandler("ultimos", ultimos, filters=solo_dueno))
    application.add_handler(MessageHandler(solo_dueno & filters.Text([BOTON_ULTIMOS]), ultimos))
    application.add_handler(CommandHandler("mes", mes, filters=solo_dueno))
    application.add_handler(MessageHandler(solo_dueno & filters.Text([BOTON_MES]), mes))
    application.add_handler(CommandHandler("cancelar", cancelar_fuera_de_registro, filters=solo_dueno))
    application.add_handler(
        CallbackQueryHandler(boton_lenguaje_natural, pattern=rf"^{CB_NL}[a-z]:[0-9a-f]+(:\d+)?$")
    )
    # Botones de un registro que ya terminó: solo se avisa que ya no sirven, no se guarda nada.
    application.add_handler(CallbackQueryHandler(boton_vencido))
    application.add_handler(MessageHandler(solo_dueno & filters.TEXT & ~filters.COMMAND, texto_libre))


def build_application(
    token: str,
    allowed_user_id: int | None,
    *,
    webhook_mode: bool,
    sesiones: async_sessionmaker[AsyncSession] | None = None,
    zona_horaria: str = "America/Bogota",
    interprete: Interprete | None = None,
    consultor: Consultor | None = None,
    al_cerrar: Callable[[Application], Awaitable[None]] | None = None,
    modo_demo: bool = False,
    tope: Tope | None = None,
) -> Application:
    builder = Application.builder().token(token)
    if webhook_mode:
        # En modo webhook FastAPI recibe los mensajes; no hace falta la cola interna de polling.
        builder = builder.updater(None)
    if al_cerrar:
        builder = builder.post_shutdown(al_cerrar)
    application = builder.build()
    # bot_data está disponible en todos los handlers como context.bot_data.
    application.bot_data["sesiones"] = sesiones
    application.bot_data["zona_horaria"] = ZoneInfo(zona_horaria)
    # None si falta ANTHROPIC_API_KEY o CLAUDE_MODEL: el bot funciona igual, sin lenguaje natural.
    application.bot_data["interprete"] = interprete
    # Responde preguntas sobre los gastos. None si falta ANTHROPIC_API_KEY o CLAUDE_MODEL.
    application.bot_data["consultor"] = consultor
    # Bot de demo: abierto a cualquiera, sin categorías nuevas y con tope diario de Claude.
    application.bot_data["modo_demo"] = modo_demo
    application.bot_data["tope"] = tope if modo_demo else None
    if modo_demo:
        logger.info("Modo demo activo: el bot le responde a cualquier persona en chat privado.")
    if interprete is None:
        logger.info("Gastos en lenguaje natural desactivados: falta ANTHROPIC_API_KEY o CLAUDE_MODEL.")
    else:
        logger.info("Gastos en lenguaje natural activos con el modelo %s.", interprete.modelo)
    register_handlers(application, allowed_user_id, modo_demo)
    return application
