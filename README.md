# Chatbot de gastos personales

Bot de Telegram para registrar y consultar mis gastos del día a día. Proyecto de portafolio construido por entregas.

**Entrega 1 (esta):** el bot recibe mensajes por webhook en una app FastAPI, corre en Docker y responde `Recibí: …` solo a mi cuenta de Telegram.

## Tecnologías

- Python 3.12, FastAPI y Uvicorn
- python-telegram-bot 22 (webhook en producción, polling en desarrollo)
- pydantic-settings para la configuración
- Docker y docker-compose
- pytest

## Cómo funciona

```
Telegram ──POST /webhook/telegram──▶ FastAPI ──▶ python-telegram-bot ──▶ responde "Recibí: …"
              (con el header secreto)               (solo si el mensaje viene de ALLOWED_USER_ID)
```

- Telegram envía cada mensaje a `/webhook/telegram` con el header `X-Telegram-Bot-Api-Secret-Token`. Si el secreto no coincide con `WEBHOOK_SECRET`, la app responde 403.
- Al arrancar, la app registra el webhook en Telegram usando `WEBHOOK_URL`.
- Los mensajes de cualquier otra cuenta se ignoran. El comando `/miid` responde a cualquiera con su propio ID, para configurar el bot por primera vez.
- `GET /health` sirve para revisar que la app está viva.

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

   El `.env` está en `.gitignore`: nunca se sube al repositorio.

3. **Conseguir tu ID:** con `ALLOWED_USER_ID` vacío, corre el bot en modo polling (siguiente sección), escríbele `/miid` en Telegram, copia el número que te responde en `ALLOWED_USER_ID` y reinicia el bot.

## Correrlo en desarrollo (polling, sin dominio)

En modo polling el bot le pregunta a Telegram por mensajes nuevos, así que no necesitas URL pública. Ideal para probar en tu computador.

Con Docker:

```bash
docker compose run --rm bot python -m app.polling
```

Sin Docker:

```bash
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app.polling
```

Escríbele cualquier cosa al bot y debe contestar `Recibí: …`. Detén el bot con `Ctrl+C`.

> Al iniciar en polling se borra el webhook que hubiera registrado. Cuando vuelvas al modo webhook, la app lo registra otra vez al arrancar.

## Correrlo con webhook (modo principal)

Telegram necesita una URL pública con HTTPS. En local la forma más simple es un túnel gratuito de Cloudflare:

1. Levanta la app:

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

Las pruebas no usan la red ni un token real: revisan el endpoint de salud, el rechazo del secreto incorrecto, que el update llegue al bot y que solo se responda a `ALLOWED_USER_ID`.

## Estructura

```
app/
  config.py    # Variables de entorno (.env)
  bot.py       # Handlers de Telegram y filtro por usuario
  main.py      # App FastAPI y endpoint del webhook
  polling.py   # Modo de desarrollo sin webhook
tests/         # Pruebas con pytest
Dockerfile
docker-compose.yml
.env.example
```

## Próximas entregas

2. Registrar gastos en PostgreSQL (SQLAlchemy + Alembic).
3. Entender mensajes en lenguaje natural con la API de Claude.
4. Consultas y gráficas con matplotlib.
5. CI con GitHub Actions y despliegue en Railway.
