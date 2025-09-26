#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="${1:-itba-postgres12}"
DB_NAME="${2:-yelp}"
DB_USER="${3:-itba}"

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SQL_DIR="$REPO_DIR/sql"

echo "Applying DDL to container='$CONTAINER_NAME' db='$DB_NAME' user='$DB_USER'"
for file in $(ls -1 "$SQL_DIR"/*.sql 2>/dev/null | sort); do
  echo " - Running $file ..."
  docker exec -i "$CONTAINER_NAME" psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" < "$file"
done
echo "Done."
