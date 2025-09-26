-- Crea un esquema lógico para aislar las tablas del proyecto
CREATE SCHEMA IF NOT EXISTS yelp;

-- Configura el esquema por defecto de la base
ALTER DATABASE yelp SET search_path TO yelp, public;
SET search_path TO yelp, public;

-- =======================
-- Negocios
-- =======================
CREATE TABLE IF NOT EXISTS business (
  id            TEXT PRIMARY KEY,
  name          TEXT NOT NULL,
  address       TEXT,
  city          TEXT,
  state         TEXT,
  postal_code   TEXT,
  latitude      DOUBLE PRECISION,
  longitude     DOUBLE PRECISION,
  stars         NUMERIC(2,1) CHECK (stars BETWEEN 1 AND 5),
  review_count  INTEGER DEFAULT 0 CHECK (review_count >= 0),
  is_open       BOOLEAN,
  attributes    JSONB,                     -- crudo; se puede normalizar luego
  created_at    TIMESTAMPTZ DEFAULT now()
);

-- Categorías 1:N
CREATE TABLE IF NOT EXISTS business_category (
  business_id   TEXT REFERENCES business(id) ON DELETE CASCADE,
  category      TEXT NOT NULL,
  PRIMARY KEY (business_id, category)
);

-- Horarios (0=Mon ... 6=Sun)
CREATE TABLE IF NOT EXISTS business_hours (
  business_id   TEXT REFERENCES business(id) ON DELETE CASCADE,
  day_of_week   SMALLINT CHECK (day_of_week BETWEEN 0 AND 6),
  open_time     TIME,
  close_time    TIME,
  PRIMARY KEY (business_id, day_of_week, open_time, close_time)
);

CREATE INDEX IF NOT EXISTS idx_business_city_state ON business(state, city);
CREATE INDEX IF NOT EXISTS idx_business_stars      ON business(stars);

-- =======================
-- Usuarios
-- =======================
CREATE TABLE IF NOT EXISTS app_user (
  id              TEXT PRIMARY KEY,
  name            TEXT,
  yelping_since   DATE,
  review_count    INTEGER DEFAULT 0 CHECK (review_count >= 0),
  useful          INTEGER DEFAULT 0,
  funny           INTEGER DEFAULT 0,
  cool            INTEGER DEFAULT 0,
  fans            INTEGER DEFAULT 0 CHECK (fans >= 0),
  average_stars   NUMERIC(3,2) CHECK (average_stars BETWEEN 0 AND 5),
  elite_raw       TEXT,   -- "2016,2017,2018"; opcional normalizar en user_elite
  compliment_hot        INTEGER DEFAULT 0,
  compliment_more       INTEGER DEFAULT 0,
  compliment_profile    INTEGER DEFAULT 0,
  compliment_cute       INTEGER DEFAULT 0,
  compliment_list       INTEGER DEFAULT 0,
  compliment_note       INTEGER DEFAULT 0,
  compliment_plain      INTEGER DEFAULT 0,
  compliment_cool       INTEGER DEFAULT 0,
  compliment_funny      INTEGER DEFAULT 0,
  compliment_writer     INTEGER DEFAULT 0,
  compliment_photos     INTEGER DEFAULT 0
);

-- Años "elite" del usuario (opcional)
CREATE TABLE IF NOT EXISTS user_elite (
  user_id   TEXT REFERENCES app_user(id) ON DELETE CASCADE,
  year      INTEGER,
  PRIMARY KEY (user_id, year)
);

-- Amistades (opcional; FK diferible para facilitar carga en E4)
CREATE TABLE IF NOT EXISTS user_friend (
  user_id    TEXT NOT NULL,
  friend_id  TEXT NOT NULL,
  PRIMARY KEY (user_id, friend_id),
  CONSTRAINT fk_user_friend_user
    FOREIGN KEY (user_id)  REFERENCES app_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
  CONSTRAINT fk_user_friend_friend
    FOREIGN KEY (friend_id) REFERENCES app_user(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
);

-- =======================
-- Reseñas
-- =======================
CREATE TABLE IF NOT EXISTS review (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  business_id  TEXT NOT NULL REFERENCES business(id) ON DELETE CASCADE,
  stars        SMALLINT NOT NULL CHECK (stars BETWEEN 1 AND 5),
  useful       INTEGER DEFAULT 0,
  funny        INTEGER DEFAULT 0,
  cool         INTEGER DEFAULT 0,
  text         TEXT,
  date         TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_review_business_date ON review (business_id, date DESC);
CREATE INDEX IF NOT EXISTS idx_review_user_date     ON review (user_id, date DESC);

-- =======================
-- Check-ins (afluencia temporal)
-- =======================
CREATE TABLE IF NOT EXISTS checkin (
  business_id   TEXT NOT NULL REFERENCES business(id) ON DELETE CASCADE,
  checkin_ts    TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (business_id, checkin_ts)
);

CREATE INDEX IF NOT EXISTS idx_checkin_business_ts ON checkin (business_id, checkin_ts DESC);

-- =======================
-- Tips (mensajes cortos)
-- =======================
CREATE TABLE IF NOT EXISTS tip (
  user_id      TEXT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  business_id  TEXT NOT NULL REFERENCES business(id) ON DELETE CASCADE,
  text         TEXT,
  date         TIMESTAMPTZ NOT NULL,
  likes        INTEGER DEFAULT 0,
  PRIMARY KEY (user_id, business_id, date)
);

CREATE INDEX IF NOT EXISTS idx_tip_business_date ON tip (business_id, date DESC);
