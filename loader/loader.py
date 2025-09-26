import os, json, sys, io, argparse
from datetime import datetime, time
from typing import Iterable, List, Dict, Any, Tuple
import psycopg2
from psycopg2.extras import execute_values
from dateutil import parser as dtparse

# -------- Config por ENV o argumentos --------
def env(name, default=None):
    val = os.getenv(name)
    return val if val is not None else default

# Map day name -> 0..6 (Mon..Sun)
DAY_MAP = {
    "Monday":0,"Tuesday":1,"Wednesday":2,"Thursday":3,"Friday":4,"Saturday":5,"Sunday":6
}

def parse_time_range(rng:str):
    # "10:00-21:00" o "11:00-14:00,17:00-21:00"
    parts = []
    if not rng: return parts
    for seg in rng.replace(';',',').split(','):
        seg = seg.strip()
        if not seg: continue
        if '-' not in seg: continue
        a,b = seg.split('-',1)
        try:
            oa = datetime.strptime(a.strip(), "%H:%M").time()
            ob = datetime.strptime(b.strip(), "%H:%M").time()
            parts.append((oa, ob))
        except: 
            pass
    return parts

def batched(iterable: Iterable, batch_size: int):
    batch = []
    for x in iterable:
        batch.append(x)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch

def stream_json_lines(path: str):
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line=line.strip()
            if not line: 
                continue
            yield json.loads(line)

def connect():
    conn = psycopg2.connect(
        host=env("DB_HOST","localhost"),
        port=int(env("DB_PORT","5432")),
        dbname=env("DB_NAME","yelp"),
        user=env("DB_USER","itba"),
        password=env("DB_PASSWORD","itba123"),
    )
    conn.autocommit=False
    return conn

# --------- Loaders por archivo ---------
def load_business(conn, path, batch_size, limit=None, disable_fk=False):
    cur = conn.cursor()
    if disable_fk:
        cur.execute("SET session_replication_role = replica;")
    inserted = 0

    # tablas: business, business_category, business_hours
    biz_rows, cat_rows, hrs_rows = [], [], []

    for i, obj in enumerate(stream_json_lines(path), 1):
        b = obj
        bid = b.get("business_id")
        # business
        biz_rows.append((
            bid,
            b.get("name"),
            b.get("address"),
            b.get("city"),
            b.get("state"),
            b.get("postal_code"),
            b.get("latitude"),
            b.get("longitude"),
            b.get("stars"),
            b.get("review_count"),
            bool(b.get("is_open")),
            json.dumps(b.get("attributes") or {})
        ))
        # categories -> split by comma
        cats = (b.get("categories") or "")
        for c in [c.strip() for c in cats.split(",") if c.strip()]:
            cat_rows.append((bid, c))

        # hours -> dict day->"HH:MM-HH:MM[,HH:MM-HH:MM]"
        hours = b.get("hours") or {}
        for day, rng in hours.items():
            dnum = DAY_MAP.get(day)
            for (ot, ct) in parse_time_range(rng):
                if dnum is not None:
                    hrs_rows.append((bid, dnum, ot, ct))

        # insertar por lotes
        if i % batch_size == 0:
            _flush_business(cur, biz_rows, cat_rows, hrs_rows)
            inserted += len(biz_rows)
            biz_rows, cat_rows, hrs_rows = [], [], []
        if limit and i >= limit:
            break

    _flush_business(cur, biz_rows, cat_rows, hrs_rows)
    inserted += len(biz_rows)
    if disable_fk:
        cur.execute("SET session_replication_role = DEFAULT;")
    conn.commit()
    cur.close()
    return inserted

def _flush_business(cur, biz_rows, cat_rows, hrs_rows):
    if biz_rows:
        execute_values(cur, """
            INSERT INTO yelp.business
              (id,name,address,city,state,postal_code,latitude,longitude,stars,review_count,is_open,attributes)
            VALUES %s
            ON CONFLICT (id) DO UPDATE
              SET name=EXCLUDED.name, address=EXCLUDED.address, city=EXCLUDED.city, state=EXCLUDED.state,
                  postal_code=EXCLUDED.postal_code, latitude=EXCLUDED.latitude, longitude=EXCLUDED.longitude,
                  stars=EXCLUDED.stars, review_count=EXCLUDED.review_count, is_open=EXCLUDED.is_open,
                  attributes=EXCLUDED.attributes;
        """, biz_rows, page_size=1000)
    if cat_rows:
        execute_values(cur, """
            INSERT INTO yelp.business_category (business_id, category)
            VALUES %s
            ON CONFLICT DO NOTHING;
        """, cat_rows, page_size=5000)
    if hrs_rows:
        execute_values(cur, """
            INSERT INTO yelp.business_hours (business_id, day_of_week, open_time, close_time)
            VALUES %s
            ON CONFLICT DO NOTHING;
        """, hrs_rows, page_size=5000)

def load_users(conn, path, batch_size, limit=None, disable_fk=False):
    cur = conn.cursor()
    if disable_fk:
        cur.execute("SET session_replication_role = replica;")
    inserted=0
    user_rows, elite_rows, friend_rows = [], [], []

    for i, u in enumerate(stream_json_lines(path), 1):
        uid = u.get("user_id")
        # app_user
        yelping_since = None
        if u.get("yelping_since"):
            yelping_since = dtparse.parse(u["yelping_since"]).date()
        user_rows.append((
            uid, u.get("name"), yelping_since, u.get("review_count") or 0,
            u.get("useful") or 0, u.get("funny") or 0, u.get("cool") or 0,
            u.get("fans") or 0, u.get("average_stars"),
            ",".join([str(x) for x in (u.get("elite") if isinstance(u.get("elite"), list) else
                                       (u.get("elite") or "").split(",") if u.get("elite") else [])]) or None,
            u.get("compliment_hot") or 0, u.get("compliment_more") or 0, u.get("compliment_profile") or 0,
            u.get("compliment_cute") or 0, u.get("compliment_list") or 0, u.get("compliment_note") or 0,
            u.get("compliment_plain") or 0, u.get("compliment_cool") or 0, u.get("compliment_funny") or 0,
            u.get("compliment_writer") or 0, u.get("compliment_photos") or 0
        ))

        # elite years normalized (optional)
        elite_field = u.get("elite")
        years = []
        if isinstance(elite_field, list):
            years = elite_field
        elif isinstance(elite_field, str) and elite_field.strip():
            years = [e.strip() for e in elite_field.split(",") if e.strip()]
        for y in years:
            try:
                elite_rows.append((uid, int(y)))
            except: pass

        # friends normalized (optional, pueden ser muchos)
        friends_field = u.get("friends")
        if isinstance(friends_field, list):
            friends = friends_field
        elif isinstance(friends_field, str) and friends_field.strip():
            friends = [f.strip() for f in friends_field.split(",") if f.strip()]
        else:
            friends = []
        for fid in friends:
            if fid and fid != uid:
                friend_rows.append((uid, fid))

        if i % batch_size == 0:
            _flush_users(cur, user_rows, elite_rows, friend_rows)
            inserted += len(user_rows)
            user_rows, elite_rows, friend_rows = [], [], []
        if limit and i >= limit:
            break

    _flush_users(cur, user_rows, elite_rows, friend_rows)
    inserted += len(user_rows)
    if disable_fk:
        cur.execute("SET session_replication_role = DEFAULT;")
    conn.commit(); cur.close()
    return inserted

def _flush_users(cur, user_rows, elite_rows, friend_rows):
    if user_rows:
        execute_values(cur, """
            INSERT INTO yelp.app_user
              (id,name,yelping_since,review_count,useful,funny,cool,fans,average_stars,elite_raw,
               compliment_hot,compliment_more,compliment_profile,compliment_cute,compliment_list,
               compliment_note,compliment_plain,compliment_cool,compliment_funny,compliment_writer,compliment_photos)
            VALUES %s
            ON CONFLICT (id) DO UPDATE
              SET name=EXCLUDED.name, yelping_since=EXCLUDED.yelping_since, review_count=EXCLUDED.review_count,
                  useful=EXCLUDED.useful, funny=EXCLUDED.funny, cool=EXCLUDED.cool, fans=EXCLUDED.fans,
                  average_stars=EXCLUDED.average_stars, elite_raw=EXCLUDED.elite_raw;
        """, user_rows, page_size=1000)
    if elite_rows:
        execute_values(cur, """
            INSERT INTO yelp.user_elite (user_id, year)
            VALUES %s ON CONFLICT DO NOTHING;
        """, elite_rows, page_size=5000)
    if friend_rows:
        execute_values(cur, """
            INSERT INTO yelp.user_friend (user_id, friend_id)
            VALUES %s ON CONFLICT DO NOTHING;
        """, friend_rows, page_size=5000)

def load_reviews(conn, path, batch_size, limit=None, disable_fk=False):
    cur = conn.cursor()
    if disable_fk: cur.execute("SET session_replication_role = replica;")
    rows, inserted = [], 0
    for i, r in enumerate(stream_json_lines(path), 1):
        rid = r.get("review_id")
        dt = dtparse.parse(r.get("date")) if r.get("date") else None
        rows.append((
            rid, r.get("user_id"), r.get("business_id"),
            r.get("stars"), r.get("useful") or 0, r.get("funny") or 0, r.get("cool") or 0,
            r.get("text"), dt
        ))
        if i % batch_size == 0:
            _flush_reviews(cur, rows); inserted += len(rows); rows=[]
        if limit and i >= limit: break
    _flush_reviews(cur, rows); inserted += len(rows)
    if disable_fk: cur.execute("SET session_replication_role = DEFAULT;")
    conn.commit(); cur.close()
    return inserted

def _flush_reviews(cur, rows):
    if rows:
        execute_values(cur, """
            INSERT INTO yelp.review
              (id,user_id,business_id,stars,useful,funny,cool,text,date)
            VALUES %s
            ON CONFLICT (id) DO NOTHING;
        """, rows, page_size=2000)

def load_tips(conn, path, batch_size, limit=None, disable_fk=False):
    cur = conn.cursor()
    if disable_fk: cur.execute("SET session_replication_role = replica;")
    rows, inserted = [], 0
    for i, t in enumerate(stream_json_lines(path), 1):
        dt = dtparse.parse(t.get("date")) if t.get("date") else None
        rows.append((
            t.get("user_id"), t.get("business_id"), t.get("text"), dt, t.get("likes") or 0
        ))
        if i % batch_size == 0:
            _flush_tips(cur, rows); inserted += len(rows); rows=[]
        if limit and i >= limit: break
    _flush_tips(cur, rows); inserted += len(rows)
    if disable_fk: cur.execute("SET session_replication_role = DEFAULT;")
    conn.commit(); cur.close()
    return inserted

def _flush_tips(cur, rows):
    if rows:
        execute_values(cur, """
            INSERT INTO yelp.tip (user_id,business_id,text,date,likes)
            VALUES %s
            ON CONFLICT DO NOTHING;
        """, rows, page_size=5000)

def load_checkins(conn, path, batch_size, limit=None, disable_fk=False):
    cur = conn.cursor()
    if disable_fk: cur.execute("SET session_replication_role = replica;")
    rows, inserted = [], 0
    i = 0
    for obj in stream_json_lines(path):
        i += 1
        bid = obj.get("business_id")
        # checkin.json suele traer "date": "YYYY-MM-DD HH:MM:SS, YYYY-...,..."
        date_field = obj.get("date") or ""
        for ts in [x.strip() for x in date_field.split(",") if x.strip()]:
            try:
                dt = dtparse.parse(ts)
                rows.append((bid, dt))
            except:
                pass
        if i % 200 == 0 or (limit and i >= limit):
            _flush_checkins(cur, rows); inserted += len(rows); rows=[]
        if limit and i >= limit: break
    _flush_checkins(cur, rows); inserted += len(rows)
    if disable_fk: cur.execute("SET session_replication_role = DEFAULT;")
    conn.commit(); cur.close()
    return inserted

def _flush_checkins(cur, rows):
    if rows:
        execute_values(cur, """
            INSERT INTO yelp.checkin (business_id, checkin_ts)
            VALUES %s
            ON CONFLICT DO NOTHING;
        """, rows, page_size=10000)

# ------------- CLI -------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True, help="Carpeta con los .json de Yelp")
    ap.add_argument("--batch-size", type=int, default=2000)
    ap.add_argument("--limit", type=int, default=None, help="Para pruebas: limita filas por archivo")
    ap.add_argument("--disable-fk", action="store_true", help="Desactiva FK/chequeos durante la carga (rápido)")
    args = ap.parse_args()

    files = {
        "business": os.path.join(args.data_dir, "business.json"),
        "user":     os.path.join(args.data_dir, "user.json"),
        "review":   os.path.join(args.data_dir, "review.json"),
        "checkin":  os.path.join(args.data_dir, "checkin.json"),
        "tip":      os.path.join(args.data_dir, "tip.json"),
    }
    for k,p in files.items():
        if not os.path.exists(p):
            print(f"[WARN] No encontré {p} (saltando {k})", file=sys.stderr)

    conn = connect()
    print("[INFO] Conectado")

    # Orden recomendado (padres -> hijos):
    if os.path.exists(files["business"]):
        n = load_business(conn, files["business"], args.batch_size, limit=args.limit, disable_fk=args.disable_fk)
        print(f"[OK] business: {n} negocios")

    if os.path.exists(files["user"]):
        n = load_users(conn, files["user"], args.batch_size, limit=args.limit, disable_fk=args.disable_fk)
        print(f"[OK] users: {n} usuarios")

    if os.path.exists(files["review"]):
        n = load_reviews(conn, files["review"], args.batch_size, limit=args.limit, disable_fk=args.disable_fk)
        print(f"[OK] reviews: {n} reseñas")

    if os.path.exists(files["tip"]):
        n = load_tips(conn, files["tip"], args.batch_size, limit=args.limit, disable_fk=args.disable_fk)
        print(f"[OK] tips: {n} tips")

    if os.path.exists(files["checkin"]):
        n = load_checkins(conn, files["checkin"], args.batch_size, limit=args.limit, disable_fk=args.disable_fk)
        print(f"[OK] checkins: {n} timestamps")

    conn.close()
    print("[DONE] Carga completa")

if __name__ == "__main__":
    main()
