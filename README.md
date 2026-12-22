# Chatbot de gastos personales

Bot de Telegram para registrar y consultar mis gastos del día a día. Proyecto de portafolio construido por entregas.

**Entrega 2 (esta):** el bot guarda gastos de verdad en PostgreSQL con `/gasto` y los lista con `/ultimos`. Todavía sin IA: los gastos se escriben con un formato fijo.

**Entrega 1:** el bot recibe mensajes por webhook en una app FastAPI, corre en Docker y responde solo a mi cuenta de Telegram.

## Tecnologías

- Python 3.12, FastAPI y Uvicorn
- python-telegram-bot 22 (webhook en producción, polling en desarrollo)
- PostgreSQL 17, SQLAlchemy 2 (asíncrono, con asyncpg) y Alembic para las migraciones
- pydantic-settings para la configuración
- Docker y docker-compose
- pytest

## Cómo funciona

```
Telegram ──POST /webhook/telegram──▶ FastAPI ──▶ python-telegram-bot ──▶ handlers ──▶ PostgreSQL
              (con el header secreto)               (solo si el mensaje viene de ALLOWED_USER_ID)
```

- Telegram envía cada mensaje a `/webhook/telegram` con el header `X-Telegram-Bot-Api-Secret-Token`. Si el secreto no coincide con `WEBHOOK_SECRET`, la app responde 403.
- Al arrancar, la app registra el webhook en Telegram usando `WEBHOOK_URL`.
- Los mensajes y comandos de cualquier otra cuenta se ignoran. El comando `/miid` responde a cualquiera con su propio ID, para configurar el bot por primera vez.
- `GET /health` sirve para revisar que la app está viva.

## Comandos

| Comando | Qué hace |
|---|---|
| `/gasto <monto> <categoría> [descripción]` | Guarda un gasto con la fecha de hoy. |
| `/ultimos [cantidad]` | Lista tus gastos más recientes (10 si no dices cuántos, máximo 50) y su total. |
| `/miid` | Te dice tu ID de Telegram. |

Ejemplos:

```
/gasto 15000 comida almuerzo con Ana
/gasto 2.950 transporte
/gasto $1.250.000 casa arriendo de enero
/ultimos
/ultimos 5
```

El bot responde, por ejemplo:

```
Tus últimos 2 gastos:
• 22/12/2026 · $2.950 · transporte
• 22/12/2026 · $15.000 · comida · almuerzo con Ana

Total: $17.950
```

Reglas del formato:

- **Monto:** pesos enteros. Acepta `15000`, `15.000`, `15,000` o `$15.000`. Si no lo entiende (por ejemplo `15,5`), el bot explica cómo escribirlo y no guarda nada.
- **Categoría:** una palabra. Se guarda en minúscula, así `Comida` y `comida` quedan juntas. Máximo 50 letras.
- **Descripción:** opcional, todo lo que va después de la categoría. Máximo 200 caracteres.

## Decisiones de diseño

- **Dinero en `Numeric(12, 2)`, nunca `float`.** Los decimales exactos evitan errores de redondeo al sumar. Caben montos de hasta 9.999 millones.
- **Pesos colombianos por defecto.** Cada gasto guarda su moneda (`COP`) en una columna, para no tener que cambiar la tabla si algún día se registran otras monedas. El bot solo acepta pesos enteros porque en Colombia casi no se usan los centavos.
- **Fecha del gasto y fecha de registro, separadas.** `fecha` es el día del gasto, calculado en la zona horaria `TIMEZONE` (Bogotá por defecto); así un gasto de las 11 p. m. no queda con el día siguiente por estar en UTC. `creado_en` es el momento exacto en que se guardó.
- **`telegram_user_id` en `BIGINT`.** Los IDs de Telegram no caben en un `INTEGER`. Cada consulta filtra por este ID, así nadie ve gastos de otra persona.
- **Categorías libres.** No hay una lista fija todavía. En la entrega 3 la IA ayudará a elegirlas.
- **SQLAlchemy asíncrono con asyncpg.** python-telegram-bot y FastAPI son asíncronos, así que la base también lo es para no bloquear el bot mientras espera a PostgreSQL. asyncpg funciona igual en Linux y en Windows.
- **Restricción `monto > 0` en la tabla**, además de la validación del bot, para que la base nunca guarde montos inválidos.
- **Índice por usuario y fecha**, porque la consulta más común es "mis gastos más recientes".
- **Migraciones con un comando, no al arrancar.** Así se ve claro cuándo cambia la base. En Railway (entrega 5) se puede correr el mismo comando antes de cada despliegue.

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
   | `DATABASE_URL` | Conexión a la base. Con Docker no hace falta tocarla: docker-compose la arma con los valores de arriba. Solo se usa si corres el bot sin Docker. |
   | `TIMEZONE` | Zona horaria para la fecha de cada gasto. Por defecto `America/Bogota`. |

   El `.env` está en `.gitignore`: nunca se sube al repositorio.

3. **Conseguir tu ID:** con `ALLOWED_USER_ID` vacío, corre el bot en modo polling (siguiente sección), escríbele `/miid` en Telegram, copia el número que te responde en `ALLOWED_USER_ID` y reinicia el bot.

## Correrlo en desarrollo (polling, sin dominio)

En modo polling el bot le pregunta a Telegram por mensajes nuevos, así que no necesitas URL pública. Ideal para probar en tu computador.

Con Docker:

```bash
docker compose build                              # construye la imagen
docker compose up -d db                           # levanta PostgreSQL en segundo plano
docker compose run --rm bot alembic upgrade head  # crea o actualiza las tablas
docker compose run --rm bot python -m app.polling # corre el bot
```

Los datos quedan en el volumen `datos_postgres`, así que no se pierden al apagar o reconstruir. Para apagar la base: `docker compose down` (sin `-v`, que borraría el volumen con los gastos).

Sin Docker (necesitas un PostgreSQL corriendo y `DATABASE_URL` apuntando a él):

```bash
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
python -m app.polling
```

Escríbele `/gasto 15000 comida almuerzo` y luego `/ultimos`. Detén el bot con `Ctrl+C`.

> Al iniciar en polling se borra el webhook que hubiera registrado. Cuando vuelvas al modo webhook, la app lo registra otra vez al arrancar.

> Si ya tienes otro PostgreSQL usando el puerto 5432 en tu computador, cambia en `docker-compose.yml` la línea `"127.0.0.1:5432:5432"` por `"127.0.0.1:5433:5432"`.

## Migraciones

Las migraciones de Alembic están en `migrations/versions/`. La primera (`0001`) crea la tabla `gastos`.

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
docker compose exec db psql -U gastos -d gastos -c "SELECT * FROM gastos ORDER BY id DESC LIMIT 10;"
```

También puedes conectarte con pgAdmin o DBeaver a `localhost:5432` con el usuario y la contraseña de tu `.env`.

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

La URL del túnel cambia cada vez que lo abres, así que repite el paso 3 cuando eso pase. En la entrega 5 el bot quedará desplegado en Railway con una URL fija.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```

Las pruebas no usan la red ni un token real. Revisan el webhook, el filtro por usuario, la lectura del comando `/gasto`, los mensajes de error, `/ultimos`, que las migraciones suban, bajen y coincidan con los modelos, y que cada persona vea solo sus gastos.

Por defecto usan SQLite en un archivo temporal, así que no necesitas PostgreSQL para correrlas. Para probarlas contra PostgreSQL, crea una base vacía solo para pruebas y define `TEST_DATABASE_URL`:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://gastos:tu_clave@localhost:5432/gastos_test pytest
```

## Estructura

```
app/
  config.py    # Variables de entorno (.env)
  db.py        # Conexión a PostgreSQL
  models.py    # Tabla de gastos (SQLAlchemy)
  gastos.py    # Lectura del comando, formato de pesos y consultas a la base
  bot.py       # Handlers de Telegram y filtro por usuario
  main.py      # App FastAPI y endpoint del webhook
  polling.py   # Modo de desarrollo sin webhook
migrations/    # Migraciones de Alembic
tests/         # Pruebas con pytest
alembic.ini
Dockerfile
docker-compose.yml
.env.example
```

## Próximas entregas

3. Entender mensajes en lenguaje natural con la API de Claude.
4. Consultas y gráficas con matplotlib.
5. CI con GitHub Actions y despliegue en Railway.
