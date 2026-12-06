"""Daily scan: one Travelpayouts v3 one-way query per (watch, origin city,
departure month), recording every cached fare in SQLite.

A watch may list several origin cities (`origins`, e.g. every Japanese city
with NYC service) — results are stored per searched city but grouped by the
watch name for deals and the dashboard. Fares are tracked one-way because the
API rejects round trips with a >30-day spread.

Per-watch filters: day-level `depart_from`/`depart_to` (the API only takes
whole months), `max_transfers`. Watches whose window has fully passed are
skipped, and departure days already in the past are dropped.

MOCK_SCAN=1 (or --mock) generates plausible data with no API calls, including
a 30-day backfill on an empty DB so the full pipeline can be tested.
"""
import datetime as dt
import hashlib
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import db

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")


def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)


def date_grid(window):
    start = dt.date.fromisoformat(window["start"])
    end = dt.date.fromisoformat(window["end"])
    step = dt.timedelta(days=window["step_days"])
    dates, d = [], start
    while d <= end:
        dates.append(d.isoformat())
        d += step
    return dates


def google_flights_link(origin, destination, depart):
    return (f"https://www.google.com/travel/flights?q=Flights%20from%20{origin}"
            f"%20to%20{destination}%20on%20{depart}%20one%20way")


# ---------------------------------------------------------------- watches

def origins(watch):
    return watch.get("origins") or [watch["origin"]]


def months(watch):
    return watch.get("months") or [watch["month"]]


def window_end(watch):
    """Last departure day the watch cares about."""
    if watch.get("depart_to"):
        return watch["depart_to"]
    y, m = map(int, months(watch)[-1].split("-"))
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - dt.timedelta(days=1)).isoformat()


def active_watches(cfg, today):
    """Watches whose departure window hasn't fully passed."""
    return [w for w in cfg["watches"] if window_end(w) >= today]


def keep(watch, row, today):
    d = row["depart_date"]
    if not d or d < today:
        return False
    if watch.get("depart_from") and d < watch["depart_from"]:
        return False
    if watch.get("depart_to") and d > watch["depart_to"]:
        return False
    mx = watch.get("max_transfers")
    if mx is not None and row.get("transfers") is not None and row["transfers"] > mx:
        return False
    return True


# ---------------------------------------------------------------- real scan

def scan_travelpayouts(conn, cfg, today):
    """Returns (observations inserted, list of error strings)."""
    import travelpayouts_client
    n, errors = 0, []
    for watch in active_watches(cfg, today):
        for origin in origins(watch):
            for month in months(watch):
                if month < today[:7]:
                    continue
                try:
                    rows = travelpayouts_client.one_way_prices(
                        origin, watch["destination"], month,
                        currency=cfg["currency"])
                except Exception as e:  # keep scanning the rest
                    errors.append(f"{watch['name']} {origin} {month}: {e}")
                    print(f"  travelpayouts error {errors[-1]}")
                    rows = []
                for r in rows:
                    if not keep(watch, r, today):
                        continue
                    db.insert_observation(conn, {
                        "observed_at": today, "source": "travelpayouts",
                        "watch": watch["name"],
                        "origin": origin, "destination": watch["destination"],
                        "origin_airport": r["origin_airport"],
                        "destination_airport": r["destination_airport"],
                        "depart_date": r["depart_date"], "return_date": None,
                        "cabin": watch["cabin"], "price_eur": r["price_eur"],
                        "airline": r["airline"], "transfers": r["transfers"],
                        "baggage": r["baggage"],
                        "deep_link": r["link"] or google_flights_link(
                            origin, watch["destination"], r["depart_date"]),
                    })
                    n += 1
                time.sleep(0.3)
    return n, errors


# ---------------------------------------------------------------- mock scan

MOCK_AIRPORTS = {"TYO": "NRT", "OSA": "KIX", "NGO": "NGO", "FUK": "FUK",
                 "SPK": "CTS", "OKA": "OKA", "NYC": "JFK"}


def _mock_price(origin, destination, depart, day):
    seed = int(hashlib.md5(f"{origin}{destination}{depart}{day}".encode())
               .hexdigest()[:8], 16)
    rng = random.Random(seed)
    price = 520 * rng.uniform(0.85, 1.25)
    if rng.random() < 0.04:  # occasional genuine dip
        price *= 0.70
    return round(price, 2), rng


def scan_mock(conn, cfg, today):
    today_d = dt.date.fromisoformat(today)
    empty = conn.execute("SELECT COUNT(*) c FROM observations").fetchone()["c"] == 0
    days = [today_d - dt.timedelta(days=i) for i in range(29, -1, -1)] if empty \
        else [today_d]
    n = 0
    for day in days:
        day_s = day.isoformat()
        for watch in active_watches(cfg, today):
            for origin in origins(watch):
                for depart in date_grid(watch["mock_window"]):
                    price, rng = _mock_price(origin, watch["destination"], depart, day_s)
                    db.insert_observation(conn, {
                        "observed_at": day_s, "source": "mock",
                        "watch": watch["name"],
                        "origin": origin, "destination": watch["destination"],
                        "origin_airport": MOCK_AIRPORTS.get(origin, origin),
                        "destination_airport": rng.choice(["JFK", "EWR", "LGA"]),
                        "depart_date": depart, "return_date": None,
                        "cabin": watch["cabin"], "price_eur": price,
                        "airline": rng.choice(["NH", "JL", "KE", "UA"]),
                        "transfers": rng.choice([0, 1, 1]),
                        "baggage": rng.choice(["none", "1 pc, 23 kg", "2 pc, 46 kg"]),
                        "deep_link": google_flights_link(
                            origin, watch["destination"], depart),
                    })
                    n += 1
    return n


def main():
    cfg = load_config()
    today = dt.date.today().isoformat()
    mock = os.environ.get("MOCK_SCAN") == "1" or "--mock" in sys.argv
    conn = db.connect()
    with conn:
        if mock:
            n = scan_mock(conn, cfg, today)
            print(f"mock scan: {n} observations")
        else:
            n, errors = scan_travelpayouts(conn, cfg, today)
            print(f"travelpayouts: {n} observations, {len(errors)} errors")
    conn.close()


if __name__ == "__main__":
    main()
