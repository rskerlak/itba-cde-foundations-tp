import os, argparse, sys
import pandas as pd
import psycopg2
from tabulate import tabulate

def env(name, default=None): 
    v = os.getenv(name)
    return v if v is not None else default

def connect():
    return psycopg2.connect(
        host=env("DB_HOST","localhost"),
        port=int(env("DB_PORT","5432")),
        dbname=env("DB_NAME","yelp"),
        user=env("DB_USER","itba"),
        password=env("DB_PASSWORD","itba123"),
    )

def run_query(conn, sql: str, name: str, outdir: str|None):
    try:
        df = pd.read_sql(sql, conn)
    except Exception as e:
        print(f"[ERROR] {name}: {e}", file=sys.stderr)
        return
    if df.empty:
        print(f"\n# {name}\n(0 filas)")
    else:
        print(f"\n# {name}")
        print(tabulate(df, headers="keys", tablefmt="psql", showindex=False))
        if outdir:
            os.makedirs(outdir, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name.lower())
            path = os.path.join(outdir, f"{safe}.csv")
            df.to_csv(path, index=False)
            print(f"[saved] {path}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="/out", help="Carpeta donde exportar CSVs (se crea si no existe)")
    ap.add_argument("--months", type=int, default=12, help="Meses para la tendencia de reviews")
    args = ap.parse_args()

    conn = connect()

    # 1) KPI globales
    run_query(conn, """
        SELECT
          (SELECT COUNT(*) FROM yelp.business) AS businesses,
          (SELECT COUNT(*) FROM yelp.app_user) AS users,
          (SELECT COUNT(*) FROM yelp.review)   AS reviews,
          (SELECT COUNT(*) FROM yelp.tip)      AS tips,
          (SELECT COUNT(*) FROM yelp.checkin)  AS checkins;
    """, "KPI – conteo de entidades", args.outdir)

    # 2) Ciudades: promedio ponderado por reviews (umbral mínimo)
    run_query(conn, """
        SELECT state, city,
               COUNT(*) AS businesses,
               SUM(review_count) AS total_reviews,
               ROUND( (SUM(stars * review_count)::numeric / NULLIF(SUM(review_count),0)), 2) AS weighted_avg_stars
        FROM yelp.business
        GROUP BY state, city
        HAVING SUM(review_count) >= 1000
        ORDER BY weighted_avg_stars DESC, total_reviews DESC
        LIMIT 15;
    """, "Ciudades top por reputación (ponderada, min 1000 reviews)", args.outdir)

    # 3) Categorías: desempeño reputacional (ponderado)
    run_query(conn, """
        SELECT bc.category,
               COUNT(DISTINCT b.id) AS businesses,
               SUM(b.review_count)  AS total_reviews,
               ROUND( (SUM(b.stars * b.review_count)::numeric / NULLIF(SUM(b.review_count),0)), 2) AS weighted_avg_stars
        FROM yelp.business b
        JOIN yelp.business_category bc ON bc.business_id = b.id
        GROUP BY bc.category
        HAVING SUM(b.review_count) >= 10000
        ORDER BY weighted_avg_stars DESC, total_reviews DESC
        LIMIT 20;
    """, "Categorías top por reputación (ponderada, min 10k reviews)", args.outdir)

    # 4) Check-ins vs estrellas (promedio de checkins por negocio por bucket de estrellas)
    run_query(conn, """
        WITH c AS (
          SELECT business_id, COUNT(*) AS checkins FROM yelp.checkin GROUP BY business_id
        ),
        s AS (
          SELECT id, FLOOR(stars)::int AS star_bucket FROM yelp.business
        )
        SELECT s.star_bucket,
               COUNT(*) AS businesses,
               ROUND(AVG(COALESCE(c.checkins,0))::numeric, 2) AS avg_checkins_per_business,
               SUM(COALESCE(c.checkins,0)) AS total_checkins
        FROM s
        LEFT JOIN c ON c.business_id = s.id
        GROUP BY s.star_bucket
        ORDER BY s.star_bucket;
    """, "Relación reputación (estrellas) vs afluencia (checkins)", args.outdir)

    # 5) Tendencia de reviews (últimos N meses)
    run_query(conn, f"""
        WITH lastm AS (SELECT date_trunc('month', MAX(date)) AS maxm FROM yelp.review)
        SELECT date_trunc('month', r.date)::date AS month,
               COUNT(*) AS reviews,
               ROUND(AVG(r.stars)::numeric, 2) AS avg_stars
        FROM yelp.review r, lastm
        WHERE r.date >= (lastm.maxm - INTERVAL '{args.months-1} months')
          AND r.date <  (lastm.maxm + INTERVAL '1 month')
        GROUP BY 1
        ORDER BY 1;
    """, f"Tendencia de reviews – últimos {args.months} meses", args.outdir)

    # 6) “Desajuste” reputación–afluencia: muchos checkins con baja estrella
    run_query(conn, """
        WITH c AS (SELECT business_id, COUNT(*) AS checkins FROM yelp.checkin GROUP BY business_id)
        SELECT b.id, b.name, b.city, b.state, b.stars, c.checkins
        FROM yelp.business b
        JOIN c ON c.business_id = b.id
        WHERE b.stars < 3.5
        ORDER BY c.checkins DESC
        LIMIT 20;
    """, "Mucha afluencia con baja reputación (candidatos a investigar)", args.outdir)

    # --- IoB/Econometría extra ---
  
    run_query(conn, """
    WITH monthly AS (
      SELECT
        b.city, b.state, r.business_id, r.month,
        COALESCE(c.checkins,0) AS checkins,
        COALESCE(r.reviews,0)  AS reviews
      FROM (
        SELECT business_id, date_trunc('month', date)::date AS month, COUNT(*) AS reviews
        FROM yelp.review GROUP BY 1,2
      ) r
      LEFT JOIN (
        SELECT business_id, date_trunc('month', checkin_ts)::date AS month, COUNT(*) AS checkins
        FROM yelp.checkin GROUP BY 1,2
      ) c USING (business_id, month)
      JOIN yelp.business b ON b.id = r.business_id
    )
    SELECT state, city,
           ROUND(AVG(CASE WHEN checkins>0 THEN 1.0*reviews/checkins END)::numeric,4) AS avg_review_to_checkin_ratio,
           SUM(reviews) AS total_reviews, SUM(checkins) AS total_checkins
    FROM monthly
    GROUP BY state, city
    HAVING SUM(checkins) >= 1000
    ORDER BY avg_review_to_checkin_ratio DESC
    LIMIT 20;
    """, "IoB – Ratio reviews/checkins (engagement)", args.outdir)
    
    run_query(conn, """
    WITH seq AS (
      SELECT
        business_id, date, stars,
        AVG(stars) OVER (PARTITION BY business_id ORDER BY date
                         ROWS BETWEEN 1 FOLLOWING AND 3 FOLLOWING) AS next3_avg
      FROM yelp.review
    ),
    extreme AS (
      SELECT *, CASE WHEN stars <= 2 THEN 'low'
                     WHEN stars >= 5 THEN 'high' END AS kind
      FROM seq
      WHERE stars <= 2 OR stars >= 5
    )
    SELECT kind,
           ROUND(AVG(next3_avg)::numeric,3) AS avg_of_next3,
           COUNT(*) AS events
    FROM extreme
    GROUP BY kind;
    """, "IoB – Efecto manada (next 3 reviews)", args.outdir)
    
    run_query(conn, """
    WITH c AS (
      SELECT business_id, COUNT(*) AS checkins FROM yelp.checkin GROUP BY business_id
    ),
    s AS (
      SELECT id AS business_id, AVG(stars) AS avg_stars FROM yelp.business GROUP BY 1
    )
    SELECT
      COUNT(*) AS n,
      ROUND(CORR(s.avg_stars, LN(1 + COALESCE(c.checkins,0)))::numeric,4) AS corr_stars_lncheckins
    FROM s
    LEFT JOIN c USING (business_id);
    """, "Econometría – Corr(stars, ln(checkins))", args.outdir)
    
    run_query(conn, """
    WITH r AS (
      SELECT
        r.business_id, date_trunc('month', r.date)::date AS month,
        AVG(r.stars) AS avg_stars,
        1.0 * SUM(CASE WHEN ue.year = EXTRACT(YEAR FROM r.date)::int THEN 1 ELSE 0 END)
            / NULLIF(COUNT(*),0) AS share_elite
      FROM yelp.review r
      LEFT JOIN yelp.user_elite ue ON ue.user_id = r.user_id
      GROUP BY 1,2
    ),
    lagged AS (
      SELECT business_id, month, share_elite,
             avg_stars,
             LEAD(avg_stars) OVER (PARTITION BY business_id ORDER BY month) AS next_avg_stars
      FROM r
    )
    SELECT
      COUNT(*) AS n_pairs,
      ROUND(AVG(share_elite)::numeric,4) AS avg_share_elite,
      ROUND(AVG(next_avg_stars - avg_stars)::numeric,4) AS avg_delta_stars_next,
      ROUND(regr_slope(next_avg_stars - avg_stars, share_elite)::numeric,4) AS slope_delta_on_share_elite
    FROM lagged
    WHERE next_avg_stars IS NOT NULL;
    """, "IoB/Econometría – Influencia elite (t+1)", args.outdir)
    
    run_query(conn, """
    WITH m AS (
      SELECT business_id,
             AVG(stars) AS avg_stars,
             AVG(length(text)) AS avg_len
      FROM yelp.review
      GROUP BY 1
      HAVING COUNT(*) >= 50
    )
    SELECT
      (SELECT ROUND(CORR(avg_len, avg_stars)::numeric,4) FROM m) AS corr_len_stars,
      (SELECT json_agg(x) FROM (
         SELECT business_id, ROUND(avg_len,1) AS avg_len, ROUND(avg_stars,2) AS avg_stars
         FROM m ORDER BY avg_len DESC LIMIT 5
      ) x) AS longest_examples,
      (SELECT json_agg(x) FROM (
         SELECT business_id, ROUND(avg_len,1) AS avg_len, ROUND(avg_stars,2) AS avg_stars
         FROM m ORDER BY avg_len ASC LIMIT 5
      ) x) AS shortest_examples;
    """, "IoB – Reseñas largas vs reputación", args.outdir)

    conn.close()
    print("\n[DONE] Reporte generado")

if __name__ == "__main__":
    main()

