# Cambios

Todos los cambios importantes del proyecto. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [versionado semántico](https://semver.org/lang/es/).

## 2.2.0 - 2026-12-28

### Agregado

- Preguntas sobre los gastos en lenguaje natural: «¿cuánto gasté en almuerzos este mes?», «¿en qué se me fue la plata la semana pasada?». Claude responde con cifras de la base usando tres herramientas que solo leen: `total_por_categoria`, `total_periodo` y `ultimos_gastos`.
- Botón «Resumen del mes» en el menú y comando `/mes [AAAA-MM]`: total del mes, promedio por día y total por categoría con su porcentaje, más un gráfico de barras hecho con matplotlib.
- Consultas `total_por_categoria` y `total_periodo` en `app/consultas.py`. `ultimos_gastos` acepta filtro por categoría y por fechas.
- Dos frases de prueba nuevas que son preguntas, para revisar que no se tomen como gastos.

### Cambiado

- El intérprete marca si el mensaje es una pregunta (`es_pregunta`). Una pregunta nunca se guarda como gasto, aunque nombre montos.
- Nueva dependencia: `matplotlib`. Hay que reconstruir la imagen de Docker.

## 2.1.0 - 2026-12-24

### Agregado

- Gastos escritos en lenguaje natural con la API de Claude: «gasté 20 mil en el bus», «ayer mercado 85.500», «dos lucas de tinto». Entiende expresiones colombianas de dinero y fechas como «ayer», «antier», «el lunes» o «el 20».
- Confirmación con botones antes de guardar: Guardar, Cambiar categoría, Cambiar monto y Cancelar. Si ninguna categoría encaja, el bot pide elegirla y ofrece crear la que Claude propone.
- Salida estructurada con Pydantic: la categoría solo puede ser una de la tabla `categorias`.
- Variables `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` y `CLAUDE_EFFORT`. Sin clave o sin modelo, el bot funciona como antes.
- Mensajes claros cuando la API falla (clave inválida, modelo que no existe, sin saldo, límite de gasto, sin conexión).
- Script `python -m app.evaluar_modelos` y 30 frases de prueba en `evaluacion/frases.json` para comparar modelos por aciertos, tiempo y costo.
- `/cancelar` también descarta un gasto escrito que falta confirmar.

### Cambiado

- Con la API configurada, los mensajes que no son del menú se interpretan como gastos en lugar de recibir la ayuda.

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
