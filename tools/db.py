"""SQLite storage for flight price observations and detected deals."""
import os
import sqlite3

# FLIGHT_DB overrides the path (testing against a copy of the real history).
DB_PATH = os.environ.get("FLIGHT_DB") or os.path.join(
    os.path.dirname(__file__), "..", "data", "prices.sqlite")

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL,          -- ISO date of the scan
    source TEXT NOT NULL,               -- amadeus | travelpayouts | mock
    origin TEXT NOT NULL,               -- IATA city code searched (NYC)
    destination TEXT NOT NULL,          -- IATA city code searched (TYO/OSA)
    origin_airport TEXT,                -- actual airport in the offer (EWR/JFK)
    destination_airport TEXT,
    depart_date TEXT NOT NULL,
    return_date TEXT,
    cabin TEXT NOT NULL,                -- ECONOMY | BUSINESS
    price_eur REAL NOT NULL,
    airline TEXT,
    deep_link TEXT,
    watch TEXT,                         -- config watch name (multi-origin watches)
    transfers INTEGER,                  -- number of stops
    baggage TEXT,                       -- checked bag: "none" | "1 pc, 23 kg" | NULL=unknown
    details TEXT                        -- itinerary JSON (see tools/itinerary.py)
);
CREATE INDEX IF NOT EXISTS idx_obs_route ON observations
    (origin, destination, cabin, observed_at);

CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY,
    detected_at TEXT NOT NULL,
    observation_id INTEGER NOT NULL REFERENCES observations(id),
    reason TEXT NOT NULL,
    baseline_median REAL,
    pct_below_median REAL,
    emailed INTEGER DEFAULT 0
);

-- Google's own price verdict per departure date (SerpApi price_insights).
CREATE TABLE IF NOT EXISTS google_insights (
    observed_at TEXT NOT NULL,
    watch TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    lowest_price REAL,                  -- cheapest fare Google saw for that date
    price_level TEXT,                   -- low | typical | high
    typical_low REAL,                   -- Google's usual range for the route/date
    typical_high REAL,
    PRIMARY KEY (observed_at, watch, depart_date)
);

-- One row per completed daily run (the workflow fires several times a day;
-- only the first run of a UTC day scans).
CREATE TABLE IF NOT EXISTS runs (
    run_date TEXT PRIMARY KEY,
    finished_at TEXT NOT NULL
);
"""


# Columns added after the first release: migrated in place on connect.
MIGRATIONS = {"watch": "TEXT", "transfers": "INTEGER", "baggage": "TEXT",
              "details": "TEXT"}


def connect():
    path = os.path.abspath(DB_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    have = {r[1] for r in conn.execute("PRAGMA table_info(observations)")}
    if have:
        for col, typ in MIGRATIONS.items():
            if col not in have:
                conn.execute(f"ALTER TABLE observations ADD COLUMN {col} {typ}")
    conn.executescript(SCHEMA)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_obs_watch ON observations"
                 " (watch, observed_at)")
    return conn


def insert_observation(conn, obs: dict) -> int:
    cols = ("observed_at", "source", "origin", "destination", "origin_airport",
            "destination_airport", "depart_date", "return_date", "cabin",
            "price_eur", "airline", "deep_link", "watch", "transfers",
            "baggage", "details")
    cur = conn.execute(
        f"INSERT INTO observations ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        [obs.get(c) for c in cols],
    )
    return cur.lastrowid
