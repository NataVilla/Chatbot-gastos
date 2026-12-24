# Chatbot de gastos personales

Bot de Telegram para registrar y consultar mis gastos del día a día. Proyecto de portafolio construido por entregas.

**Versión 2.0 (esta):** menú con botones en Telegram. Se registra un gasto tocando botones, sin escribir comandos, y cada gasto va a una categoría de una lista guardada en la base (Desayuno, Almuerzo, Cena, Antojo y las que se creen). Así los totales y las gráficas no se parten por cómo se escribió cada categoría.

**Versión 1.0:** el bot recibe mensajes por webhook en una app FastAPI, corre en Docker, responde solo a mi cuenta de Telegram y guarda gastos en PostgreSQL con `/gasto` y `/ultimos`.

Los cambios de cada versión están en [CHANGELOG.md](CHANGELOG.md).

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

## Cómo se usa

Escríbele `/start` al bot. Abajo del chat aparece un menú fijo con dos botones:

- **Registrar gasto:** el bot pregunta el monto, muestra las categorías como botones y pregunta si quieres agregar una descripción (o tocas «Sin descripción»). Al final confirma lo que guardó.
- **Últimos gastos:** lista tus 10 gastos más recientes y su total.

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
| `/cancelar` | Cancela el registro que está a medias. |
| `/miid` | Te dice tu ID de Telegram. |

Ejemplos:

```
/gasto 15000 almuerzo con Ana
/gasto 3.500 antojo
/ultimos 5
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
   | `POSTGRES_HOST_PORT` | Puerto de tu computador para ver la base (por defecto `5432`). Si ya está ocupado, usa `5433`. |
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

Escríbele `/start` y prueba los botones. Detén el bot con `Ctrl+C`.

> Al iniciar en polling se borra el webhook que hubiera registrado. Cuando vuelvas al modo webhook, la app lo registra otra vez al arrancar.

> Si ya tienes otro PostgreSQL usando el puerto 5432 en tu computador, pon `POSTGRES_HOST_PORT=5433` en el `.env`.

## Migraciones

Las migraciones de Alembic están en `migrations/versions/`:

- `0001` crea la tabla `gastos` (versión 1).
- `0002` crea la tabla `categorias` con las cuatro fijas y pasa los gastos que ya existían a esa tabla, sin borrar ninguno. Cada categoría escrita a mano se une con la igual (`almuerzo` queda en Almuerzo) o se crea como nueva (`comida` queda en una categoría Comida). Después cambia la columna de texto `gastos.categoria` por `gastos.categoria_id`.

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

La URL del túnel cambia cada vez que lo abres, así que repite el paso 3 cuando eso pase. En la entrega 5 el bot quedará desplegado en Railway con una URL fija.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```

Las pruebas no usan la red ni un token real. Revisan el webhook, el filtro por usuario, el registro completo con botones (pasando por la `Application` real de python-telegram-bot), la creación de categorías y las sugerencias por ortografía, `/gasto` y `/ultimos`, que las migraciones suban, bajen y coincidan con los modelos, que la migración `0002` no pierda gastos, y que cada persona vea solo sus gastos.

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
  bot.py         # Menú con botones, registro paso a paso, comandos y filtro por usuario
  main.py        # App FastAPI y endpoint del webhook
  polling.py     # Modo de desarrollo sin webhook
migrations/    # Migraciones de Alembic
tests/         # Pruebas con pytest
alembic.ini
Dockerfile
docker-compose.yml
.env.example
CHANGELOG.md
```

## Próximas entregas

3. Entender mensajes en lenguaje natural con la API de Claude, eligiendo entre las mismas categorías.
4. Consultas y gráficas con matplotlib.
5. CI con GitHub Actions y despliegue en Railway.
