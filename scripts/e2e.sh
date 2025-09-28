#!/usr/bin/env bash
set -euo pipefail

# ---------- Config ----------
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$REPO_DIR/infra/docker-compose.yml}"
DATA_DIR="${DATA_DIR:-$REPO_DIR/data/yelp_dataset}"
OUT_DIR="${OUT_DIR:-$REPO_DIR/reports_out}"
PG_CONTAINER="${PG_CONTAINER:-itba-postgres12}"

DB_NAME="${DB_NAME:-yelp}"
DB_USER="${DB_USER:-itba}"
DB_PASSWORD="${DB_PASSWORD:-itba123}"

BATCH_SIZE="${BATCH_SIZE:-2000}"
TIMEOUT_SEC="${TIMEOUT_SEC:-600}"  # 10 min por defecto

BUILD=0
FAST=0
LIMIT=""
USE_HOST_NET=0

usage() {
  cat <<EOF
Uso: $(basename "$0") [opciones]
  --build           Build de imágenes yelp-loader / yelp-reporter
  --fast            Corrida corta (limit=100000 por archivo)
  --limit N         Limita filas por archivo en el loader
  --host-net        Conectar via host.docker.internal:55432 (en vez de red de compose)
  --timeout-sec N   statement_timeout en segundos (default 600)
  --help            Esta ayuda
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --build) BUILD=1; shift;;
    --fast) FAST=1; shift;;
    --limit) LIMIT="$2"; shift 2;;
    --host-net) USE_HOST_NET=1; shift;;
    --timeout-sec) TIMEOUT_SEC="$2"; shift 2;;
    --help|-h) usage; exit 0;;
    *) echo "Opción desconocida: $1"; usage; exit 1;;
  esac
done
[[ $FAST -eq 1 && -z "$LIMIT" ]] && LIMIT=100000

# ---------- Checks ----------
[[ -f "$COMPOSE_FILE" ]] || { echo "[ERR] No encuentro $COMPOSE_FILE" >&2; exit 1; }
[[ -d "$DATA_DIR" ]] || { echo "[ERR] No encuentro carpeta de datos: $DATA_DIR" >&2; exit 1; }
mkdir -p "$OUT_DIR"

# ---------- 1) Levantar Postgres ----------
echo "[1/5] Levantando Postgres..."
docker compose -f "$COMPOSE_FILE" up -d

echo "[1/5] Esperando HEALTHY..."
for i in {1..60}; do
  status="$(docker inspect -f '{{.State.Health.Status}}' "$PG_CONTAINER" 2>/dev/null || true)"
  [[ "$status" == "healthy" ]] && break
  echo "  estado: ${status:-desconocido} (intento $i)"; sleep 2
done
[[ "$status" == "healthy" ]] || { echo "[ERR] Postgres no está healthy"; exit 1; }

# ---------- 2) Aplicar DDLs ----------
echo "[2/5] Aplicando DDLs..."
INSIDE_DIR="/tmp/sql_ddl"
docker exec "$PG_CONTAINER" sh -lc "rm -rf '$INSIDE_DIR' && mkdir -p '$INSIDE_DIR'"
for f in "$REPO_DIR"/sql/*.sql; do
  [[ -f "$f" ]] || continue
  base="$(basename "$f")"
  echo "  - $base"
  docker cp "$f" "${PG_CONTAINER}:${INSIDE_DIR}/$base"
  docker exec "$PG_CONTAINER" sh -lc "psql -v ON_ERROR_STOP=1 -U '$DB_USER' -d '$DB_NAME' -f '${INSIDE_DIR}/$base'"
done
docker exec "$PG_CONTAINER" sh -lc "rm -rf '$INSIDE_DIR'"

# ---------- 3) Build imágenes (opcional) ----------
if [[ $BUILD -eq 1 ]]; then
  echo "[3/5] Construyendo imágenes..."
  docker build -t yelp-loader:latest   "$REPO_DIR/loader"
  docker build -t yelp-reporter:latest "$REPO_DIR/reporter"
else
  echo "[3/5] Saltando build (usa imágenes existentes)"
fi

# ---------- 4) Ejecutar loader ----------
echo "[4/5] Ejecutando loader..."
if [[ $USE_HOST_NET -eq 1 ]]; then
  DB_HOST="host.docker.internal"; DB_PORT=55432; NET_ARGS=()
else
  NET_NAME="$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$PG_CONTAINER" | head -n1 | tr -d '\r\n')"
  # Fallback si no se detecta la red
  [[ -z "$NET_NAME" ]] && NET_NAME="infra_default"
  DB_HOST="postgres"; DB_PORT=5432; NET_ARGS=(--network "$NET_NAME")
  echo "  Usando red: $NET_NAME"
fi
LOADER_ARGS=(python /app/loader.py --data-dir /data --batch-size "$BATCH_SIZE" --disable-fk)
[[ -n "$LIMIT" ]] && LOADER_ARGS+=(--limit "$LIMIT")

docker run --rm --name yelp-loader \
  "${NET_ARGS[@]}" \
  -v "$DATA_DIR:/data" \
  -e DB_HOST="$DB_HOST" -e DB_PORT="$DB_PORT" \
  -e DB_NAME="$DB_NAME" -e DB_USER="$DB_USER" -e DB_PASSWORD="$DB_PASSWORD" \
  -e PGOPTIONS="-c statement_timeout=${TIMEOUT_SEC}000" \
  yelp-loader:latest "${LOADER_ARGS[@]}"

# ---------- 5) Ejecutar reporter ----------
echo "[5/5] Ejecutando reporter..."
docker run --rm --name yelp-reporter \
  "${NET_ARGS[@]}" \
  -v "$OUT_DIR:/out" \
  -e DB_HOST="$DB_HOST" -e DB_PORT="$DB_PORT" \
  -e DB_NAME="$DB_NAME" -e DB_USER="$DB_USER" -e DB_PASSWORD="$DB_PASSWORD" \
  -e PGOPTIONS="-c statement_timeout=${TIMEOUT_SEC}000" \
  yelp-reporter:latest python /app/report.py --months 12

echo "[OK] End-to-end completo. CSVs en: $OUT_DIR"