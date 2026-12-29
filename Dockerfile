FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic.ini .
COPY migrations ./migrations
COPY evaluacion ./evaluacion

# Usuario sin privilegios para correr la app
RUN useradd --create-home bot
USER bot

EXPOSE 8000
# Prepara la base (la crea si falta y aplica las migraciones) y levanta la app en $PORT.
CMD ["python", "-m", "app.arranque"]
