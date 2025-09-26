FROM python:3.11-slim

# Evita que Python genere .pyc y buffers
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# libs del sistema que ayudan a psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 ca-certificates curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY loader.py .

# Punto de entrada por defecto (podés sobreescribir con "docker run ... python loader.py ...")
CMD ["python", "loader.py", "--help"]
