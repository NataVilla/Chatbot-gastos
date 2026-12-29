# Chatbot de gastos personales

[![Pruebas](https://github.com/TU_USUARIO/chatbot-gastos/actions/workflows/pruebas.yml/badge.svg)](https://github.com/TU_USUARIO/chatbot-gastos/actions/workflows/pruebas.yml)

Bot de Telegram para registrar y consultar mis gastos del día a día. Proyecto de portafolio construido por entregas.

## Pruébalo

- **Bot de demo:** [@TU_BOT_DEMO](https://t.me/TU_BOT_DEMO). Arranca con gastos inventados de este mes y del anterior; cada persona ve solo los suyos y con `/reiniciar` vuelve a empezar.
- **Video:** _(aquí va el video del bot)_

<!-- Para poner el video: en GitHub, edita este README, arrastra el archivo .mp4 (máximo 10 MB en cuentas gratis)
     justo debajo de esta línea y guarda. GitHub sube el video y escribe el enlace solo. -->

**Versión 2.3 (esta):** el bot queda en línea en Railway con su PostgreSQL, recibiendo los mensajes por webhook. Las pruebas corren solas en GitHub Actions en cada push, con SQLite y con PostgreSQL. Al arrancar, la app crea la base si falta y aplica las migraciones. Hay un bot de demo abierto, con gastos inventados y un tope diario de mensajes a Claude, y una medición del acierto del intérprete con 32 frases de prueba.

**Versión 2.2:** le preguntas por tus gastos («¿cuánto gasté en almuerzos este mes?», «¿en qué se me fue la plata la semana pasada?») y Claude responde con cifras sacadas de la base, usando tres consultas como herramientas. El botón «Resumen del mes» (o `/mes`) envía el total del mes por categoría con un gráfico de barras hecho con matplotlib.

**Versión 2.1:** le escribes el gasto como lo dirías («gasté 20 mil en el bus», «ayer mercado 85.500», «dos lucas de tinto») y la API de Claude lo entiende: monto, categoría de tu lista, descripción y fecha. Antes de guardar, el bot muestra lo que entendió y tú confirmas con un botón. Nada se guarda sin tu toque.

**Versión 2.0:** menú con botones en Telegram. Se registra un gasto tocando botones, sin escribir comandos, y cada gasto va a una categoría de una lista guardada en la base (Desayuno, Almuerzo, Cena, Antojo y las que se creen). Así los totales y las gráficas no se parten por cómo se escribió cada categoría.

**Versión 1.0:** el bot recibe mensajes por webhook en una app FastAPI, corre en Docker, responde solo a mi cuenta de Telegram y guarda gastos en PostgreSQL con `/gasto` y `/ultimos`.

Los cambios de cada versión están en [CHANGELOG.md](CHANGELOG.md).

## Precisión del intérprete

Medida con las 32 frases de [`evaluacion/frases.json`](evaluacion/frases.json) (gastos escritos como se habla y algunas frases que no son gastos), con `python -m app.evaluar_modelos`:

_(aquí va la tabla de `evaluacion/resultados.md`)_

## Tecnologías

- Python 3.12, FastAPI y Uvicorn
- python-telegram-bot 22 (webhook en producción, polling en desarrollo)
- PostgreSQL 17, SQLAlchemy 2 (asíncrono, con asyncpg) y Alembic para las migraciones
- API de Claude (SDK oficial `anthropic` para Python) con salida estructurada validada con Pydantic y uso de herramientas (tool use)
- matplotlib para el gráfico del mes
- pydantic-settings para la configuración
- Docker y docker-compose
- pytest y GitHub Actions (integración continua)
- Railway (despliegue, con PostgreSQL)

## Cómo funciona

```
Telegram ──POST /webhook/telegram──▶ FastAPI ──▶ python-telegram-bot ──▶ handlers ──▶ PostgreSQL
              (con el header secreto)               (solo si el mensaje viene de ALLOWED_USER_ID)
```

- Telegram envía cada mensaje a `/webhook/telegram` con el header `X-Telegram-Bot-Api-Secret-Token`. Si el secreto no coincide con `WEBHOOK_SECRET`, la app responde 403.
- Al arrancar, la app registra el webhook en Telegram usando `WEBHOOK_URL`.
- Los mensajes y comandos de cualquier otra cuenta se ignoran. El comando `/miid` responde a cualquiera con su propio ID, para configurar el bot por primera vez.
- `GET /health` sirve para revisar que la app está viva. Railway lo usa para saber que el despliegue quedó bien.
- En Railway corren tres servicios en un mismo proyecto: el bot personal, el bot de demo y un PostgreSQL. Los dos bots usan la misma imagen de Docker y el mismo servidor de base de datos, cada uno con su propia base.
- Un mensaje escrito que no es del menú ni un comando va a la API de Claude, que devuelve los datos del gasto en un formato fijo. El bot los muestra con botones y solo guarda cuando tocas «Guardar».
- Si el mensaje es una pregunta sobre tus gastos, va a una segunda llamada a Claude con tres herramientas de consulta. Claude pide la consulta que necesita, el bot la corre en PostgreSQL (solo con tus gastos) y Claude escribe la respuesta con esas cifras:

```
Pregunta ──▶ Claude ──pide total_periodo(1 dic, 28 dic, Almuerzo)──▶ bot ──▶ PostgreSQL
                ◀──────────────── {"total": "$33.500", "gastos": 2} ────────┘
         ──▶ «Este mes llevas $33.500 en almuerzos, en 2 gastos.»
```

## Cómo se usa

Escríbele `/start` al bot. Abajo del chat aparece un menú fijo con tres botones:

- **Registrar gasto:** el bot pregunta el monto, muestra las categorías como botones y pregunta si quieres agregar una descripción (o tocas «Sin descripción»). Al final confirma lo que guardó.
- **Últimos gastos:** lista tus 10 gastos más recientes y su total.
- **Resumen del mes:** envía el total del mes en curso, el promedio por día y cuánto va en cada categoría, con un gráfico de barras.

Un registro se ve así:

```
Tú:   Registrar gasto
Bot:  ¿Cuánto gastaste? Escribe el monto en pesos, por ejemplo 15000 o 15.000.
Tú:   15.000
Bot:  ¿En qué categoría va $15.000?
      [Desayuno] [Almuerzo]
      [Cena]     [Antojo]
      [Nueva categoría]
      [Cancelar]
Tú:   (tocas Almuerzo)
Bot:  ¿Quieres agregar una descripción? Escríbela, por ejemplo «con Ana», o toca Sin descripción.
Tú:   con Ana
Bot:  Listo, guardé $15.000 en Almuerzo (con Ana) con fecha 24/12/2026.
```

En cualquier paso puedes tocar **Cancelar** o escribir `/cancelar`, y no se guarda nada.

### Escribir el gasto como lo dirías

Si configuraste la API de Claude (ver [Configurar la API de Claude](#configurar-la-api-de-claude)), también puedes escribir el gasto en una frase:

```
Tú:   ayer mercado 85.500
Bot:  Entendí esto:
      • Monto: $85.500
      • Categoría: Mercado
      • Fecha: ayer, 23/12/2026
      ¿Lo guardo?
      [Guardar]
      [Cambiar categoría] [Cambiar monto]
      [Cancelar]
Tú:   (tocas Guardar)
Bot:  Listo, guardé $85.500 en Mercado con fecha 23/12/2026.
```

- Entiende expresiones de dinero colombianas: `20 mil`, `dos lucas`, `20 barras`, `15k`, `medio palo`, `85.500` y `1.250.000`.
- Entiende fechas como `ayer`, `antier`, `el lunes` o `el 20`. Sin fecha, usa la de hoy. Nunca pone una fecha futura.
- La categoría solo puede ser una de tu lista. Si ninguna encaja, el bot te pide elegirla y, si Claude propuso una nueva (por ejemplo «Transporte»), te ofrece el botón **Crear «Transporte»**.
- **Cambiar monto** te deja escribir el número correcto; ese número ya no pasa por Claude.
- Si el mensaje no es un gasto (por ejemplo «hola»), el bot lo dice y no guarda nada.
- Si la API falla (sin internet, clave mala, sin saldo), el bot explica qué pasó en palabras sencillas y el resto del bot sigue funcionando.

### Preguntarle por tus gastos

Con la API de Claude configurada, también puedes preguntar:

```
Tú:   ¿cuánto gasté en almuerzos este mes?
Bot:  Este mes llevas $33.500 en almuerzos, en 2 gastos.
Tú:   ¿en qué gasté más la semana pasada?
Bot:  La semana pasada (del 21 al 27 de diciembre) gastaste $104.000. Lo que más pesó:
      • Mercado: $85.500 (82%)
      • Almuerzo: $18.500 (18%)
```

- Las cifras salen de la base, nunca de lo que el modelo crea recordar. Claude tiene tres herramientas que solo leen: `total_por_categoria`, `total_periodo` y `ultimos_gastos`.
- «Este mes», «la semana pasada» o «en noviembre» se calculan con la fecha de hoy en hora de Colombia (`TIMEZONE`).
- Una pregunta nunca guarda nada, aunque nombre montos («¿gasté más de 50 mil en mercado?»).
- Cada pregunta hace de 2 a 3 llamadas a la API (una para saber que es pregunta y una o dos para consultar). Con Haiku 5.5 cuesta alrededor de USD 0,001.

### Resumen del mes

El botón **Resumen del mes** o el comando `/mes` envían una foto con el gráfico y este texto:

```
Resumen de diciembre 2026
Total: $721.500 en 47 gastos
Promedio por día: $25.768 (28 días)

Por categoría:
• Almuerzo: $312.000 (43%)
• Mercado: $245.500 (34%)
• Transporte: $96.000 (13%)
...
```

- Del mes en curso, el promedio se cuenta hasta hoy. `/mes 2026-11` muestra un mes que ya pasó, con todos sus días.
- Si hay más de 10 categorías, el gráfico junta las más pequeñas en «Otras». El texto las muestra todas.
- El resumen y el gráfico no usan la API de Claude: funcionan sin clave.

### Categorías

- El bot arranca con cuatro categorías fijas: **Desayuno, Almuerzo, Cena y Antojo**.
- Con **Nueva categoría** creas otra. Se guarda con la primera letra en mayúscula y el resto en minúscula, sin importar cómo la escribas: `MERCADO` queda `Mercado` y `comida RÁPIDA` queda `Comida rápida`. Las tildes se conservan.
- Si escribes una que ya existe, aunque sea con otras mayúsculas o tildes (`almuérzo`), el bot usa la que ya tienes en lugar de crear otra.
- Si escribes una muy parecida a una que existe (`almuerso`), el bot pregunta «¿Quisiste decir Almuerzo?» con dos botones: usar la que existe o crear la nueva.
- Nombre de 2 a 30 caracteres, con letras, números, espacios o guiones.

### Comandos

Los botones son la forma principal de uso. Los comandos siguen funcionando para quien prefiera escribir:

| Comando | Qué hace |
|---|---|
| `/start` o `/menu` | Muestra el menú con botones. |
| `/gasto <monto> <categoría> [descripción]` | Guarda un gasto con la fecha de hoy, en una categoría que ya exista. |
| `/ultimos [cantidad]` | Lista tus gastos más recientes (10 si no dices cuántos, máximo 50) y su total. |
| `/mes [AAAA-MM]` | Resumen del mes con su gráfico de barras. Sin nada, el mes en curso; `/mes 2026-11`, noviembre de 2026. |
| `/cancelar` | Cancela el registro que está a medias o el gasto escrito que falta confirmar. |
| `/miid` | Te dice tu ID de Telegram. |

Ejemplos:

```
/gasto 15000 almuerzo con Ana
/gasto 3.500 antojo
/ultimos 5
/mes
/mes 2026-11
```

`/gasto` no crea categorías: si la categoría no existe, el bot sugiere la más parecida y lista las que hay. Así un error al escribir no termina en una categoría nueva. Para crear una, usa el botón «Registrar gasto» y luego «Nueva categoría».

Reglas del formato:

- **Monto:** pesos enteros. Acepta `15000`, `15.000`, `15,000` o `$15.000`. Si no lo entiende (por ejemplo `15,5`), el bot explica cómo escribirlo y no guarda nada.
- **Categoría (en `/gasto`):** una palabra, sin importar mayúsculas ni tildes (`ALMUERZO`, `almuérzo` y `almuerzo` sirven igual).
- **Descripción:** opcional. Máximo 200 caracteres.

## Decisiones de diseño

- **Dinero en `Numeric(12, 2)`, nunca `float`.** Los decimales exactos evitan errores de redondeo al sumar. Caben montos de hasta 9.999 millones.
- **Pesos colombianos por defecto.** Cada gasto guarda su moneda (`COP`) en una columna, para no tener que cambiar la tabla si algún día se registran otras monedas. El bot solo acepta pesos enteros porque en Colombia casi no se usan los centavos.
- **Fecha del gasto y fecha de registro, separadas.** `fecha` es el día del gasto, calculado en la zona horaria `TIMEZONE` (Bogotá por defecto); así un gasto de las 11 p. m. no queda con el día siguiente por estar en UTC. `creado_en` es el momento exacto en que se guardó.
- **`telegram_user_id` en `BIGINT`.** Los IDs de Telegram no caben en un `INTEGER`. Cada consulta filtra por este ID, así nadie ve gastos de otra persona.
- **Categorías en su propia tabla.** Cada gasto apunta a una fila de `categorias` (llave foránea), en lugar de guardar el nombre como texto. En la versión 1 «café» y «cafe», o un error como «almuerso», quedaban como categorías distintas; ahora cada gasto usa una categoría de la lista, y las gráficas de la entrega 4 suman bien. La llave foránea usa `ON DELETE RESTRICT`: no se puede borrar una categoría que tenga gastos.
- **Nombre visible y nombre normalizado.** `nombre` es como se muestra (`Almuerzo`, con tildes). `nombre_normalizado` es la versión para comparar: minúsculas, sin tildes y sin espacios de más (`almuerzo`). Esta columna tiene restricción `UNIQUE`, así la base misma impide duplicados como `Café` y `cafe`. La ñ se conserva al normalizar, para no confundir `año` con `ano`.
- **Sugerencias para errores de ortografía.** Al crear una categoría, el bot la compara con las existentes usando `difflib` (de la biblioteca estándar de Python) y, si se parece al menos un 80 %, pregunta antes de crear. No se corrige solo: la persona decide.
- **Categorías fijas marcadas en la base.** La columna `fija` distingue las cuatro iniciales; salen primero en los botones y en su orden. Las creadas salen después, en orden alfabético.
- **Registro paso a paso con `ConversationHandler`.** python-telegram-bot guarda en qué paso va cada persona (monto, categoría, descripción). Si se reinicia el bot a mitad de un registro, ese registro se pierde y los botones viejos avisan que ya no están activos; no se guarda nada a medias.
- **SQLAlchemy asíncrono con asyncpg.** python-telegram-bot y FastAPI son asíncronos, así que la base también lo es para no bloquear el bot mientras espera a PostgreSQL. asyncpg funciona igual en Linux y en Windows.
- **Restricción `monto > 0` en la tabla**, además de la validación del bot, para que la base nunca guarde montos inválidos.
- **Índice por usuario y fecha**, porque la consulta más común es "mis gastos más recientes".
- **Claude solo lee, nunca guarda.** La API devuelve los datos y el bot los muestra con botones. Un error del modelo se corrige con un toque y nunca llega a la base sin confirmación.
- **Salida estructurada con Pydantic.** El SDK de Anthropic convierte un modelo de Pydantic en un esquema JSON (`messages.parse`), y la API obliga a que la respuesta lo cumpla. La categoría es una lista cerrada (`enum`) armada con las categorías de la base en cada mensaje, así el modelo no puede inventar una.
- **Se revisa la razón de parada.** Solo se usa la respuesta si `stop_reason` es `end_turn`. Una negativa, una respuesta cortada o una que no cumplió el formato se descartan.
- **Modelo configurable.** El nombre del modelo va en `CLAUDE_MODEL`, así se cambia de Haiku a Sonnet sin tocar código. Con esfuerzo bajo (`CLAUDE_EFFORT=low`) el modelo piensa menos: responde más rápido y cuesta menos.
- **Errores por tipo, no por texto.** Los errores de la API se distinguen por su clase (clave inválida, modelo inexistente, sin saldo, límite, sin conexión) y cada uno tiene su mensaje. El texto del error de la API nunca se le muestra a la persona.
- **Botones con token.** Cada mensaje «Entendí esto» lleva un código corto en sus botones. Si escribes otro gasto antes de confirmar el primero, los botones viejos ya no hacen nada.
- **Las cifras de las respuestas vienen de herramientas.** Para responder preguntas, Claude no ve la base: pide `total_por_categoria`, `total_periodo` o `ultimos_gastos`, el bot las corre con SQL (`SUM` y `COUNT` agrupados) y le devuelve los montos ya escritos en pesos (`$15.000`). Así el modelo no suma ni redondea, y una cifra de la respuesta siempre sale de la base.
- **Herramientas que solo leen y solo ven tus gastos.** Ninguna herramienta escribe o borra, y cada una filtra por `telegram_user_id` en el código, no en lo que pide el modelo. Las fechas se revisan antes de consultar (formato, orden, nada en el futuro) y un error vuelve a Claude como resultado con `is_error`, para que corrija.
- **Herramientas estrictas (`strict: true`).** La API obliga a que cada llamada cumpla el esquema: fechas `AAAA-MM-DD` y la categoría como lista cerrada de la tabla `categorias` o `null`. Las llamadas solo se corren si `stop_reason` es `tool_use`, y el ciclo se corta después de 5 vueltas.
- **Primero se decide si es gasto o pregunta.** El intérprete de la versión 2.1 ahora también marca `es_pregunta`. Así «¿gasté más de 50 mil en mercado?» no se toma como un gasto de $50.000.
- **Gráfico con `Figure`, sin `pyplot`.** `matplotlib.figure.Figure` no abre ventanas ni guarda estado global, y se dibuja en otro hilo (`asyncio.to_thread`) para que el bot siga atendiendo mientras tanto. Barras horizontales de un solo color, ordenadas de mayor a menor, con el valor escrito al final de cada barra para no tener que leer el eje.
- **Migraciones al arrancar (desde la versión 2.3).** `python -m app.arranque` espera a la base, la crea si falta, aplica las migraciones pendientes y luego levanta uvicorn. Así Railway no necesita ningún comando aparte, y los dos bots (personal y demo) quedan siempre con su base al día. Si una migración falla, la app no arranca, el despliegue no pasa la revisión de salud y Railway deja activa la versión anterior. Cuando no hay migraciones pendientes, el paso tarda menos de un segundo.
- **Webhook en Railway, no polling.** En el plan Free, Railway duerme un servicio que lleva de 5 a 10 minutos sin tráfico de salida, y lo despierta con la siguiente petición. Con webhook el bot no hace nada mientras nadie le escribe, así que se duerme y no gasta crédito; cuando Telegram envía un mensaje, el servicio despierta. En polling el bot le preguntaría a Telegram todo el tiempo y nunca se dormiría. El primer mensaje después de un rato tarda unos segundos más, y si esa primera petición falla, Telegram la reintenta sola.
- **Sin conexiones abiertas esperando (`NullPool`).** Railway cuenta una conexión abierta a la base como actividad y no duerme el servicio. Por eso la app abre una conexión para cada consulta y la cierra al terminar, en lugar de guardar un grupo de conexiones abiertas. Por la red privada de Railway eso tarda unos milisegundos.
- **Una base por bot en el mismo PostgreSQL.** El plan Free permite 3 servicios por proyecto. El bot de demo usa `NOMBRE_BASE=gastos_demo` para tener su propia base en el mismo servidor, así sus datos inventados nunca se mezclan con los gastos reales.
- **Demo abierta, pero con límites.** Con `MODO_DEMO=true` el bot le responde a cualquiera, solo en chats privados. Cada persona ve solo sus gastos (todas las consultas ya filtraban por `telegram_user_id`). No se pueden crear categorías, porque la tabla `categorias` es compartida y alguien podría llenarla de nombres. Claude tiene un tope diario por persona y otro total, guardados en la tabla `uso_claude` y no en memoria, porque en Railway el servicio se duerme y al despertar arranca de cero. El mensaje se cuenta antes de llamar a la API, así el tope se respeta aunque la llamada falle.
- **Gastos inventados repetibles.** Los gastos de la demo salen de plantillas (por ejemplo, almuerzo entre semana de $14.000 a $26.000) con una semilla por persona: la misma persona siempre recibe los mismos gastos y las pruebas no dependen del azar.
- **CI con SQLite y con PostgreSQL.** GitHub Actions corre todas las pruebas dos veces: con SQLite, que es rápido, y con PostgreSQL 17 como servicio, que es la base de verdad. También construye la imagen de Docker, para enterarse antes de desplegar si el `Dockerfile` se rompió.

## Configuración

1. Crea un bot con [@BotFather](https://t.me/BotFather) en Telegram (`/newbot`) y guarda el token.
2. Copia el archivo de ejemplo y llénalo:

   ```bash
   cp .env.example .env
   ```

   | Variable | Qué es |
   |---|---|
   | `TELEGRAM_BOT_TOKEN` | El token de @BotFather. |
   | `ALLOWED_USER_ID` | Tu ID numérico de Telegram (ver abajo). |
   | `WEBHOOK_URL` | URL pública base de la app, sin barra final. Vacía en modo polling. |
   | `WEBHOOK_SECRET` | Texto secreto para el webhook. Genera uno con `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
   | `POSTGRES_USER`, `POSTGRES_DB` | Usuario y nombre de la base. Puedes dejar `gastos`. |
   | `POSTGRES_PASSWORD` | Contraseña de la base. Genera una con `python -c "import secrets; print(secrets.token_urlsafe(24))"` |
   | `POSTGRES_HOST_PORT` | Puerto de tu computador para ver la base (por defecto `5432`). Si ya está ocupado, usa `5433`. |
   | `DATABASE_URL` | Conexión a la base. Con Docker no hace falta tocarla: docker-compose la arma con los valores de arriba. Solo se usa si corres el bot sin Docker. |
   | `TIMEZONE` | Zona horaria para la fecha de cada gasto. Por defecto `America/Bogota`. |
   | `ANTHROPIC_API_KEY` | Clave de la API de Claude (ver abajo). Vacía: el bot funciona igual, sin entender frases. |
   | `CLAUDE_MODEL` | Modelo que lee las frases, por ejemplo `claude-haiku-5-5` o `claude-sonnet-5-6`. |
   | `CLAUDE_EFFORT` | Cuánto piensa el modelo: `low` (por defecto), `medium` o `high`. |
   | `NOMBRE_BASE` | Opcional. Usa otra base del mismo servidor en lugar de la de `DATABASE_URL`. Si no existe, se crea al arrancar. La usa el bot de demo en Railway. |
   | `MODO_DEMO` | `true` para el bot de demo: le responde a cualquiera y arranca con gastos inventados. Por defecto `false`. |
   | `DEMO_LIMITE_POR_PERSONA` | En la demo, mensajes al día que cada persona puede mandarle a Claude. Por defecto `20`. Una pregunta cuenta como dos. `0` apaga Claude en la demo. |
   | `DEMO_LIMITE_TOTAL` | En la demo, mensajes a Claude al día sumando a todas las personas. Por defecto `150`. |

   El `.env` está en `.gitignore`: nunca se sube al repositorio.

3. **Conseguir tu ID:** con `ALLOWED_USER_ID` vacío, corre el bot en modo polling (siguiente sección), escríbele `/miid` en Telegram, copia el número que te responde en `ALLOWED_USER_ID` y reinicia el bot.

## Configurar la API de Claude

La API cobra por mensaje, según los tokens (pedacitos de texto) que lee y escribe. Con saldo prepagado y la recarga automática apagada, no puede gastar más de lo que cargaste.

1. Crea una cuenta en la [Consola de Claude](https://platform.claude.com/). Es una cuenta aparte de claude.ai.
2. En **Billing** (`platform.claude.com/spending/billing`) toca **Buy credits** y carga poco saldo (el mínimo es USD 5). Revisa que diga **Set up auto-reload**: eso significa que la recarga automática está apagada. Si dice **Manage auto-reload**, ábrelo y toca **Turn off**.
3. Opcional: en **Spend limits** (`platform.claude.com/spending/spend-limits`) toca **Set limit** junto a **Monthly spend limit** y pon un tope mensual.
4. En **API keys** (`platform.claude.com/keys/api-keys`) toca **Create key**, ponle un nombre y cópiala. La Consola la muestra una sola vez.
5. Pégala en `ANTHROPIC_API_KEY` dentro de tu `.env` y elige el modelo en `CLAUDE_MODEL`. Reinicia el bot. En los logs verás `Gastos en lenguaje natural activos con el modelo …`.

Para cortar el gasto en cualquier momento, toca **Disable** junto a la clave en **API keys** (se puede volver a activar) o **Delete** (permanente). El bot sigue funcionando con los botones.

La clave va solo en el `.env`, que está en `.gitignore`. Nunca la pongas en el código ni en GitHub.

### Comparar modelos con frases de prueba

`evaluacion/frases.json` tiene 32 frases con la respuesta correcta (monto, categoría y fecha). Cámbialas por frases como las escribirías tú y pon tus categorías en la lista. Luego:

```bash
docker compose build
docker compose run --rm -v ./evaluacion:/code/evaluacion bot python -m app.evaluar_modelos claude-haiku-5-5 claude-opus-5-5 --guardar evaluacion/resultados.md
```

`-v ./evaluacion:/code/evaluacion` comparte la carpeta `evaluacion` con el contenedor: el script lee tus frases sin reconstruir la imagen y la tabla de resultados queda en tu computador.

Antes de empezar, el script muestra cuánto costaría más o menos y pregunta si sigue. Al final muestra, por modelo, cuántas frases acertó completas, los aciertos de monto, categoría y fecha, el tiempo promedio, los tokens y su costo, y las frases que falló. Con `--guardar` escribe además la tabla en Markdown, lista para pegar en este README.

Cada frase es una llamada real a la API y se descuenta de tu saldo. Precios revisados el 29/12/2026, en dólares por millón de tokens de entrada y salida: Haiku 5.5, 0,10 y 0,50; Sonnet 5.6, 2 y 10; Opus 5.5, 4 y 20. Las 32 frases cuestan alrededor de USD 0,01 con Haiku y USD 0,30 con Opus. Tres de las frases son preguntas («¿cuánto llevo en almuerzos?»): el modelo debe reconocerlas como no gasto.

## Correrlo en desarrollo (polling, sin dominio)

En modo polling el bot le pregunta a Telegram por mensajes nuevos, así que no necesitas URL pública. Ideal para probar en tu computador.

Con Docker:

```bash
docker compose build                              # construye la imagen
docker compose up -d db                           # levanta PostgreSQL en segundo plano
docker compose run --rm bot alembic upgrade head  # crea o actualiza las tablas
docker compose run --rm bot python -m app.polling # corre el bot
```

`docker compose up` también sirve: al arrancar, la app aplica sola las migraciones que falten.

Los datos quedan en el volumen `datos_postgres`, así que no se pierden al apagar o reconstruir. Para apagar la base: `docker compose down` (sin `-v`, que borraría el volumen con los gastos).

Sin Docker (necesitas un PostgreSQL corriendo y `DATABASE_URL` apuntando a él):

```bash
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
python -m app.polling
```

Escríbele `/start` y prueba los botones. Detén el bot con `Ctrl+C`.

> Al iniciar en polling se borra el webhook que hubiera registrado. Si el bot ya está en Railway, deja de recibir mensajes allá hasta que reinicies el servicio en Railway (**Restart**), que vuelve a registrar el webhook. Para no pisarlo, crea en @BotFather un tercer bot solo para pruebas y usa su token en tu `.env` local.

> Si ya tienes otro PostgreSQL usando el puerto 5432 en tu computador, pon `POSTGRES_HOST_PORT=5433` en el `.env`.

## Migraciones

Las migraciones de Alembic están en `migrations/versions/`:

- `0001` crea la tabla `gastos` (versión 1).
- `0002` crea la tabla `categorias` con las cuatro fijas y pasa los gastos que ya existían a esa tabla, sin borrar ninguno. Cada categoría escrita a mano se une con la igual (`almuerzo` queda en Almuerzo) o se crea como nueva (`comida` queda en una categoría Comida). Después cambia la columna de texto `gastos.categoria` por `gastos.categoria_id`.
- `0003` crea la tabla `uso_claude`, que cuenta los mensajes a Claude por persona y por día. Solo la usa el bot de demo; en el bot personal queda vacía.

Desde la versión 2.3 la app aplica las migraciones pendientes al arrancar (`python -m app.arranque`, el comando de la imagen de Docker). Los comandos de abajo siguen sirviendo para revisarlas o deshacerlas a mano.

```bash
docker compose run --rm bot alembic upgrade head   # aplicar las pendientes
docker compose run --rm bot alembic current        # ver en qué versión está la base
docker compose run --rm bot alembic downgrade -1   # deshacer la última
```

Cuando cambies un modelo en `app/models.py`, crea una migración nueva y revísala antes de aplicarla:

```bash
alembic revision --autogenerate -m "lo que cambió"
```

## Ver la base de datos

```bash
docker compose exec db psql -U gastos -d gastos -c "SELECT * FROM categorias ORDER BY id;"
docker compose exec db psql -U gastos -d gastos -c "SELECT g.id, g.fecha, g.monto, c.nombre AS categoria, g.descripcion FROM gastos g JOIN categorias c ON c.id = g.categoria_id ORDER BY g.id DESC LIMIT 10;"
```

También puedes conectarte con pgAdmin o DBeaver a `localhost` en el puerto de `POSTGRES_HOST_PORT`, con el usuario y la contraseña de tu `.env`.

## Correrlo con webhook (modo principal)

Telegram necesita una URL pública con HTTPS. En local la forma más simple es un túnel gratuito de Cloudflare:

1. Levanta la app y la base (aplica antes las migraciones, como arriba):

   ```bash
   docker compose up --build
   ```

2. En otra terminal, abre el túnel (instala [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) primero):

   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```

   Te muestra una URL como `https://algo-al-azar.trycloudflare.com`.

3. Pon esa URL en `WEBHOOK_URL` dentro del `.env` y reinicia la app (`Ctrl+C` y otra vez `docker compose up`). En los logs verás `Webhook registrado en …`.

La URL del túnel cambia cada vez que lo abres, así que repite el paso 3 cuando eso pase. En Railway la URL es fija (siguiente sección).

## Desplegar en Railway

El bot personal, el bot de demo y PostgreSQL caben en el plan Free de Railway: un proyecto con hasta 3 servicios y USD 5 de uso al mes, sin tarjeta. Los servicios se duermen cuando nadie les escribe, así que gastan poco. Si se acaba el crédito del mes, los servicios se detienen hasta el mes siguiente; no se cobra nada.

Necesitas el repositorio en GitHub y tu cuenta de Railway. Las claves van solo en las variables de Railway, nunca en el repositorio.

1. **Proyecto y base.** En Railway crea un proyecto nuevo y, en el lienzo del proyecto, toca **+ New** y agrega PostgreSQL. Queda un servicio llamado `Postgres`.
2. **Servicio del bot.** En el mismo proyecto toca **+ New** → **GitHub Repo** y elige `chatbot-gastos`. Railway encuentra el `Dockerfile` y construye la imagen sola.
3. **Variables del bot.** En el servicio, pestaña **Variables**, agrega:

   | Variable | Valor |
   |---|---|
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (Railway la reemplaza por la conexión privada a la base) |
   | `TELEGRAM_BOT_TOKEN` | El token de tu bot personal |
   | `ALLOWED_USER_ID` | Tu ID de Telegram |
   | `WEBHOOK_SECRET` | Un secreto nuevo (`python -c "import secrets; print(secrets.token_urlsafe(32))"`) |
   | `ANTHROPIC_API_KEY` | Una clave de la API creada solo para Railway |
   | `CLAUDE_MODEL` | `claude-haiku-5-5` |
   | `TIMEZONE` | `America/Bogota` |

4. **Dominio público.** En **Settings** → **Networking** → **Public Networking**, toca **Generate Domain**. Railway pone el dominio en la variable `RAILWAY_PUBLIC_DOMAIN` y la app lo usa para registrar el webhook, así que `WEBHOOK_URL` puede quedar vacía.
5. **Revisión de salud y sueño.** En **Settings** → **Deploy**, pon `/health` en **Healthcheck Path** y revisa que **Serverless** esté encendido (**Enable Serverless**), para que el bot se duerma cuando nadie le escribe.
6. **Despliegue.** Railway despliega solo con cada push a la rama principal. En los logs del servicio verás `Base lista: migraciones al día.` y `Webhook registrado en https://…/webhook/telegram`. Escríbele `/start` a tu bot.

Railway pone la variable `PORT` y la app escucha en ella. La conexión entre el bot y la base va por la red privada del proyecto, sin salir a internet.

### El bot de demo

1. En @BotFather crea otro bot (`/newbot`) para la demo y guarda su token.
2. En el proyecto de Railway toca **+ New** → **GitHub Repo** y elige otra vez `chatbot-gastos`. Es el tercer servicio; ponle un nombre como `bot-demo` en **Settings**.
3. Variables del bot de demo:

   | Variable | Valor |
   |---|---|
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
   | `NOMBRE_BASE` | `gastos_demo` (la app la crea al primer arranque) |
   | `MODO_DEMO` | `true` |
   | `TELEGRAM_BOT_TOKEN` | El token del bot de demo |
   | `WEBHOOK_SECRET` | Otro secreto nuevo, distinto al del bot personal |
   | `ANTHROPIC_API_KEY` | Una clave de un espacio de trabajo con tope de gasto (ver abajo) |
   | `CLAUDE_MODEL` | `claude-haiku-5-5` |
   | `DEMO_LIMITE_POR_PERSONA` | `20` (o menos) |
   | `DEMO_LIMITE_TOTAL` | `150` (o menos) |

4. Genera su dominio, pon `/health` en **Healthcheck Path** y enciende **Serverless**, como en el bot personal.

**Cuidar el saldo de la API en la demo.** Cualquiera puede escribirle al bot de demo, así que conviene una clave aparte con su propio tope. En la Consola de Claude, en **Workspaces** (`platform.claude.com/settings/workspaces`), crea un espacio de trabajo `demo` y crea la clave dentro de él. Luego en **Spend limits** (`platform.claude.com/spending/spend-limits`), en **Workspace limits**, elige `demo` y pon un **Monthly spend limit** bajo, por ejemplo USD 1. Con Haiku un gasto escrito cuesta alrededor de USD 0,0002 y una pregunta alrededor de USD 0,001, así que los topes del bot (150 mensajes al día) y el del espacio de trabajo se cuidan entre sí.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```

En GitHub las pruebas corren solas en cada push y en cada pull request ([`.github/workflows/pruebas.yml`](.github/workflows/pruebas.yml)): una vez con SQLite, otra con PostgreSQL 17 y, aparte, se construye la imagen de Docker. El resultado sale en la pestaña **Actions** del repositorio y en la insignia al inicio de este README.

Las pruebas no usan la red, ni un token real de Telegram, ni la API de Claude. También revisan el modo demo (gastos inventados, `/reiniciar`, que no se creen categorías, el tope diario de Claude por persona y total, y que no responda en grupos), el arranque (migraciones, creación de la base y el puerto de Railway) y la configuración para Railway: un intérprete y un cliente de Anthropic falsos reemplazan a Claude. Revisan los totales por categoría y por periodo, el resumen del mes y su gráfico, `/mes` y su botón, el ciclo de herramientas (una o varias llamadas, errores de entrada, respuestas que no terminaron bien, el tope de vueltas), que las herramientas solo vean los gastos de su dueño, el formato que se le pide a Claude, la revisión de su respuesta, el mensaje de cada error de la API, la confirmación con botones (guardar, cambiar categoría o monto, crear la categoría sugerida, cancelar y botones viejos), el script de evaluación,  el webhook, el filtro por usuario, el registro completo con botones (pasando por la `Application` real de python-telegram-bot), la creación de categorías y las sugerencias por ortografía, `/gasto` y `/ultimos`, que las migraciones suban, bajen y coincidan con los modelos, que la migración `0002` no pierda gastos, y que cada persona vea solo sus gastos.

Por defecto usan SQLite en un archivo temporal, así que no necesitas PostgreSQL para correrlas. Para probarlas contra PostgreSQL, crea una base vacía solo para pruebas y define `TEST_DATABASE_URL`:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://gastos:tu_clave@localhost:5432/gastos_test pytest
```

## Estructura

```
app/
  config.py      # Variables de entorno (.env)
  db.py          # Conexión a PostgreSQL
  models.py      # Tablas de categorías y gastos (SQLAlchemy)
  categorias.py  # Nombres, comparación sin tildes, sugerencias y consultas de categorías
  gastos.py      # Lectura del monto y del comando, formato de pesos y consultas de gastos
  interprete.py  # Lectura de gastos en lenguaje natural con la API de Claude
  consultas.py   # Totales por categoría y por periodo (solo leen)
  consultor.py   # Respuestas a preguntas: Claude con las consultas como herramientas
  resumen.py     # Resumen del mes y gráfico de barras con matplotlib
  evaluar_modelos.py  # Compara modelos de Claude con las frases de prueba
  bot.py         # Menú con botones, registro paso a paso, comandos y filtro por usuario
  main.py        # App FastAPI y endpoint del webhook
  arranque.py    # Prepara la base (la crea y la migra) y levanta uvicorn en $PORT
  demo.py        # Bot de demo: gastos inventados y tope diario de Claude
  polling.py     # Modo de desarrollo sin webhook
.github/workflows/pruebas.yml  # CI: pruebas en cada push
migrations/    # Migraciones de Alembic
evaluacion/    # Frases de prueba para comparar modelos
tests/         # Pruebas con pytest
alembic.ini
Dockerfile
docker-compose.yml
.env.example
CHANGELOG.md
```

## Ideas para después

- Comparar con un PostgreSQL administrado y copias de seguridad automáticas.
- Exponer las consultas (`app/consultas.py`) como rutas de FastAPI para otra app.
