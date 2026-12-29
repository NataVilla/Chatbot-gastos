# Cambios

Todos los cambios importantes del proyecto. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [versionado semántico](https://semver.org/lang/es/).

## 2.3.1 - 2026-12-29

### Arreglado

- Si `DATABASE_URL` llega vacía, con una referencia de Railway sin resolver (`${{...}}`) o con algo que no es una conexión, el arranque explica en una línea qué revisar, en lugar de mostrar un error largo de SQLAlchemy. El mensaje nunca muestra la URL, porque lleva la contraseña.

## 2.3.0 - 2026-12-29

### Agregado

- Integración continua con GitHub Actions (`.github/workflows/pruebas.yml`): en cada push y pull request corre todas las pruebas con SQLite y con PostgreSQL 17, y construye la imagen de Docker.
- Despliegue en Railway: `python -m app.arranque` espera a la base, la crea si falta, aplica las migraciones pendientes y levanta uvicorn en el puerto `PORT` que pone Railway. Es el nuevo comando de la imagen de Docker.
- Si `WEBHOOK_URL` está vacía, el webhook se registra con el dominio público que da Railway (`RAILWAY_PUBLIC_DOMAIN`).
- Variable `NOMBRE_BASE` para usar otra base del mismo servidor. Así el bot de demo tiene su propia base en el mismo PostgreSQL.
- Bot de demo con `MODO_DEMO=true`: le responde a cualquiera en chat privado, cada persona arranca con gastos inventados del mes anterior y del actual, y `/reiniciar` borra sus gastos y le pone otros inventados. En la demo no se crean categorías.
- Tope diario de mensajes a Claude en la demo, por persona (`DEMO_LIMITE_POR_PERSONA`) y total (`DEMO_LIMITE_TOTAL`), guardado en la tabla nueva `uso_claude` (migración `0003`).
- `python -m app.evaluar_modelos --guardar RUTA` escribe la tabla de resultados en Markdown para el README. Se agregaron los precios de Claude Opus 5.5 y Opus 5.6.

### Cambiado

- Las migraciones se aplican al arrancar la app (antes había que correr `alembic upgrade head` a mano). El comando sigue sirviendo.
- La conexión a la base ya no deja conexiones abiertas esperando (`NullPool`), para que Railway pueda dormir el servicio cuando nadie escribe.
- La app web se construye una sola vez al arrancar uvicorn (antes se construía dos veces).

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
