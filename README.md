# ITBA - Cloud Data Engineering TP
Repo para el TP Foundations.

## End-to-End: Yelp → PostgreSQL → Reportes (E1–E6)

**Stack:** Docker Desktop, Docker Compose v2, PostgreSQL 12.7, Python 3.11 (dos imágenes: `yelp-loader` y `yelp-reporter`).

### E1 — Dataset
Usé el **Yelp Open Dataset** (uso académico/no comercial). Viene en **NDJSON** (una línea = un JSON completo), ideal para lectura **en streaming**. Documenté el dataset y preguntas de negocio en [`docs/dataset.md`](./docs/dataset.md).

### E2 — Base de datos en Docker
Archivo [`infra/docker-compose.yml`](./infra/docker-compose.yml) crea **PostgreSQL 12.7** con:
- DB `yelp`, usuario `itba`, password `itba123`
- puerto publicado **55432** (host) → **5432** (contenedor)
- volumen `pgdata` (persistencia)
- healthcheck con `pg_isready`

### E3 — DDL
Script SQL [`sql/001_schema.sql`](./sql/001_schema.sql):
- esquema `yelp`
- tablas: `business`, `business_category`, `business_hours`, `app_user`, `user_elite`, `user_friend`, `review`, `checkin`, `tip`
- PK/FK/índices y checks

Runner PowerShell [`scripts/run_ddl.ps1`](./scripts/run_ddl.ps1) copia los `.sql` al contenedor y los ejecuta.

### E4 — Carga (ETL en contenedor)
Imagen **`yelp-loader`** (ver [`loader/`]):
- Lee `yelp_academic_dataset_*.json` **en streaming**
- Normaliza categorías/horarios/elite/amigos
- Inserta por **lotes** con `psycopg2.execute_values`
- Flags: `--batch-size`, `--limit`, `--disable-fk`
- Los datos **no están en la imagen**: se montan por volumen desde `./data/yelp_dataset/`

### E5 — Reportes (en contenedor)
Imagen **`yelp-reporter`** (ver [`reporter/`]):
- Ejecuta ≥6 consultas con valor de negocio (**KPIs**, ciudades/categorías top, **reputación vs afluencia**, **tendencia de reviews**, outliers) y 5 consultas extras vinculadas con econometría y IoB (**"IoB – Ratio reviews/checkins (engagement)"**, **"IoB – Efecto manada (next 3 reviews)"**, **"Econometría – Corr(stars, ln(checkins))"**, **"IoB/Econometría – Influencia elite (t+1)"** y **"IoB – Reseñas largas vs reputación"**).
- Exporta CSVs a `./reports_out/`

---

## Requisitos

1. **Docker Desktop** corriendo.
2. Archivos del Yelp Open Dataset (5 JSON) en:  
   `./data/yelp_dataset/`  
   Nombres aceptados:  
   `yelp_academic_dataset_business.json`, `..._user.json`, `..._review.json`, `..._checkin.json`, `..._tip.json`
3. (Windows) Compartir la carpeta en **Docker Desktop → Settings → Resources → File Sharing** si hace falta.

> Sugerencia de `.gitignore`:
> ```
> data/yelp_dataset/
> reports_out/
> ```

---

## Cómo correr el **end-to-end**

### Opción A — Bash (Git Bash / WSL)
```bash
bash scripts/e2e.sh --build --fast
# --build: build de imágenes loader y reporter
# --fast: usa --limit para una corrida corta de prueba

### Opción B — PowerShell (Windows)
.\scripts\e2e.ps1 -Build -Fast

Por defecto el script:

Levanta Postgres (docker compose up -d) y espera healthy.

Aplica DDLs del directorio sql/.

(si --build/-Build) hace docker build de loader y reporter.

Ejecuta loader (monta ./data/yelp_dataset).

Ejecuta reporter (exporta CSVs a ./reports_out).

### Detener y limpiar

docker compose -f infra/docker-compose.yml down          # detiene + borra contenedor
docker compose -f infra/docker-compose.yml down -v       # idem + BORRA datos (volumen)
