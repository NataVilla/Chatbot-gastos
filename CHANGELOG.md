# Cambios

Todos los cambios importantes del proyecto. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [versionado semántico](https://semver.org/lang/es/).

## 2.0.0 - 2026-12-24

### Agregado

- Menú fijo con botones en Telegram: «Registrar gasto» y «Últimos gastos». Se abre con `/start` o `/menu`.
- Registro paso a paso con botones: monto, categoría, descripción opcional («Sin descripción») y confirmación. Se puede cancelar en cualquier paso con el botón Cancelar o con `/cancelar`.
- Tabla `categorias` con cuatro categorías fijas: Desayuno, Almuerzo, Cena y Antojo.
- Botón «Nueva categoría». El nombre se guarda con la primera letra en mayúscula, sin importar cómo se escriba, y conserva las tildes.
- Si el nombre nuevo ya existe con otras mayúsculas o tildes, se usa el que existe. Si se parece mucho a uno que existe, el bot pregunta «¿Quisiste decir…?» antes de crearlo.
- Variable `POSTGRES_HOST_PORT` para elegir el puerto de la base en el computador.
- El endpoint `/health` muestra la versión.

### Cambiado

- **Cambio incompatible:** los gastos ya no guardan la categoría como texto (`gastos.categoria`). Ahora apuntan a una fila de `categorias` (`gastos.categoria_id`). La migración `0002` pasa los gastos existentes sin perder ninguno.
- `/gasto` solo acepta categorías que ya existan y sugiere la más parecida si no la encuentra. Ya no crea categorías.
- Los mensajes que no son del menú reciben una ayuda con los botones, en lugar del eco «Recibí: …».

## 1.0.0 - 2026-12-22

### Agregado

- Bot de Telegram con FastAPI: recibe mensajes por webhook con header secreto y tiene modo polling para desarrollo.
- Responde solo a la cuenta de `ALLOWED_USER_ID`. `/miid` le dice a cualquiera su propio ID.
- PostgreSQL 17 con SQLAlchemy asíncrono y migraciones de Alembic (`0001`).
- `/gasto <monto> <categoría> [descripción]` para guardar gastos en pesos y `/ultimos [cantidad]` para listarlos con su total.
- Docker y docker-compose, pruebas con pytest.
