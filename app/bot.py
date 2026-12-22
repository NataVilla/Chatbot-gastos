"""Lógica del bot de Telegram: handlers y construcción de la aplicación."""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from app.gastos import (
    GastoInvalido,
    formatear_fecha,
    formatear_pesos,
    guardar_gasto,
    leer_gasto,
    ultimos_gastos,
)

logger = logging.getLogger(__name__)

USO_GASTO = (
    "Para registrar un gasto escribe:\n"
    "/gasto <monto> <categoría> [descripción]\n\n"
    "Ejemplos:\n"
    "/gasto 15000 comida almuerzo con Ana\n"
    "/gasto 2.950 transporte"
)
ULTIMOS_POR_DEFECTO = 10
ULTIMOS_MAXIMO = 50
ERROR_BASE_DE_DATOS = (
    "Tuve un problema con la base de datos y no pude completar eso. Intenta de nuevo en un momento."
)


async def mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/miid: responde con el ID de quien escribe. Solo revela su propio ID."""
    user = update.effective_user
    await update.message.reply_text(
        f"Tu ID de Telegram es {user.id}. Ponlo en ALLOWED_USER_ID en tu archivo .env."
    )


async def eco(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Responde 'Recibí: …' con el mismo texto que llegó."""
    await update.message.reply_text(f"Recibí: {update.message.text}")


async def gasto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/gasto <monto> <categoría> [descripción]: guarda un gasto con la fecha de hoy."""
    try:
        nuevo = leer_gasto(context.args or [])
    except GastoInvalido as error:
        await update.message.reply_text(f"{error}\n\n{USO_GASTO}")
        return

    sesiones: async_sessionmaker[AsyncSession] = context.bot_data["sesiones"]
    hoy = datetime.now(context.bot_data["zona_horaria"]).date()
    try:
        async with sesiones() as session:
            guardado = await guardar_gasto(session, update.effective_user.id, nuevo, hoy)
    except SQLAlchemyError:
        logger.exception("No se pudo guardar el gasto")
        await update.message.reply_text(ERROR_BASE_DE_DATOS)
        return

    detalle = f" ({guardado.descripcion})" if guardado.descripcion else ""
    await update.message.reply_text(
        f"Listo, guardé {formatear_pesos(guardado.monto)} en {guardado.categoria}{detalle} "
        f"con fecha {formatear_fecha(guardado.fecha)}."
    )


async def ultimos(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/ultimos [cantidad]: lista los gastos más recientes (10 si no se indica)."""
    args = context.args or []
    limite = ULTIMOS_POR_DEFECTO
    if args:
        if not args[0].isdigit() or not 1 <= int(args[0]) <= ULTIMOS_MAXIMO:
            await update.message.reply_text(
                f"Escribe cuántos gastos quieres ver, un número de 1 a {ULTIMOS_MAXIMO}. "
                "Por ejemplo: /ultimos 5"
            )
            return
        limite = int(args[0])

    sesiones: async_sessionmaker[AsyncSession] = context.bot_data["sesiones"]
    try:
        async with sesiones() as session:
            gastos = await ultimos_gastos(session, update.effective_user.id, limite)
    except SQLAlchemyError:
        logger.exception("No se pudieron consultar los gastos")
        await update.message.reply_text(ERROR_BASE_DE_DATOS)
        return

    if not gastos:
        await update.message.reply_text(
            "Todavía no tienes gastos guardados. Registra el primero así:\n/gasto 15000 comida almuerzo"
        )
        return

    titulo = "Tu último gasto:" if len(gastos) == 1 else f"Tus últimos {len(gastos)} gastos:"
    lineas = [titulo]
    for g in gastos:
        partes = [formatear_fecha(g.fecha), formatear_pesos(g.monto), g.categoria]
        if g.descripcion:
            partes.append(g.descripcion)
        lineas.append("• " + " · ".join(partes))
    total = sum((g.monto for g in gastos), Decimal(0))
    lineas.append(f"\nTotal: {formatear_pesos(total)}")
    await update.message.reply_text("\n".join(lineas))


def register_handlers(application: Application, allowed_user_id: int | None) -> None:
    application.add_handler(CommandHandler("miid", mi_id))

    if allowed_user_id is None:
        logger.warning(
            "ALLOWED_USER_ID no está definido: el bot no responderá mensajes "
            "(usa /miid para conocer tu ID)."
        )
        return

    solo_dueno = filters.User(user_id=allowed_user_id)
    application.add_handler(CommandHandler("gasto", gasto, filters=solo_dueno))
    application.add_handler(CommandHandler("ultimos", ultimos, filters=solo_dueno))
    application.add_handler(
        MessageHandler(solo_dueno & filters.TEXT & ~filters.COMMAND, eco)
    )


def build_application(
    token: str,
    allowed_user_id: int | None,
    *,
    webhook_mode: bool,
    sesiones: async_sessionmaker[AsyncSession] | None = None,
    zona_horaria: str = "America/Bogota",
    al_cerrar: Callable[[Application], Awaitable[None]] | None = None,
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
    register_handlers(application, allowed_user_id)
    return application
