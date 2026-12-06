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


# ---------------------------------------------------------------- date-based sources
# Google Flights (fast-flights), SerpApi and Duffel search one exact date per
# call, unlike Travelpayouts' month cache. Each is optional: skipped when its
# key is missing or `enabled` is false in config "sources".

def watch_dates(watch, today):
    """Every future departure day in the watch window."""
    start = max(dt.date.fromisoformat(watch.get("depart_from") or months(watch)[0] + "-01"),
                dt.date.fromisoformat(today))
    end = dt.date.fromisoformat(window_end(watch))
    return [(start + dt.timedelta(days=i)).isoformat()
            for i in range((end - start).days + 1)]


def rotate(jobs, per_day, today):
    """Pick `per_day` jobs, rotating daily so every job gets covered over
    successive days (quota-limited sources)."""
    if not per_day or per_day >= len(jobs):
        return jobs
    k = (dt.date.fromisoformat(today).toordinal() * per_day) % len(jobs)
    return [jobs[(k + i) % len(jobs)] for i in range(per_day)]


def _insert(conn, watch, origin, source, r, today):
    db.insert_observation(conn, {
        "observed_at": today, "source": source, "watch": watch["name"],
        "origin": origin, "destination": watch["destination"],
        "origin_airport": r["origin_airport"],
        "destination_airport": r["destination_airport"],
        "depart_date": r["depart_date"], "return_date": None,
        "cabin": watch["cabin"], "price_eur": r["price_eur"],
        "airline": r["airline"], "transfers": r["transfers"],
        "baggage": r["baggage"],
        "deep_link": r["link"] or google_flights_link(
            r["origin_airport"] or origin, r["destination_airport"] or watch["destination"],
            r["depart_date"]),
    })


def scan_dated(conn, cfg, today, source, fetch, scfg, airports=False):
    """Run `fetch(origin, date)` over (origin, date) jobs of every active
    watch. airports=True → one job per date with the watch's airport lists
    (SerpApi). Stops the source for the day after 3 consecutive failures
    (likely blocked/quota) so it can't stall the run."""
    n, errors, fails = 0, [], 0
    for watch in active_watches(cfg, today):
        dates = watch_dates(watch, today)
        if airports:
            jobs = [(None, d) for d in dates]
        else:
            jobs = [(o, d) for o in (scfg.get("origins") or origins(watch)) for d in dates]
        for origin, date in rotate(jobs, scfg.get("searches_per_day"), today):
            try:
                rows = fetch(watch, origin, date)
                fails = 0
            except Exception as e:
                fails += 1
                errors.append(f"{source} {origin or ''} {date}: {str(e)[:160]}")
                print(f"  {errors[-1]}")
                if fails >= 3:
                    errors.append(f"{source}: 3 failures in a row, skipped for today")
                    return n, errors
                continue
            for r in rows:
                if keep(watch, r, today):
                    _insert(conn, watch, origin or (r["origin_airport"] or "?"), source, r, today)
                    n += 1
            time.sleep(scfg.get("pause_s", 0.5))
    return n, errors


def clear_today(conn, today):
    """Re-running a day replaces its rows (keeps any a deal points to)."""
    conn.execute("""DELETE FROM observations WHERE observed_at=? AND watch IS NOT NULL
                    AND id NOT IN (SELECT observation_id FROM deals)""", (today,))


def scan_all(conn, cfg, today):
    """Every enabled source. Returns ({source: count}, errors)."""
    sources = cfg.get("sources", {"travelpayouts": {}})
    counts, errors = {}, []
    clear_today(conn, today)
    if sources.get("travelpayouts", {}).get("enabled", True):
        counts["travelpayouts"], e = scan_travelpayouts(conn, cfg, today)
        errors += e
    g = sources.get("google_flights")
    if g and g.get("enabled", True):
        import google_flights_client as gf
        counts["google_flights"], e = scan_dated(
            conn, cfg, today, "google_flights",
            lambda w, o, d: gf.one_way_prices(
                o, w["destination"], d, currency=cfg["currency"],
                max_stops=w.get("max_transfers", 1),
                checked_bags=g.get("checked_bags", 1)), g)
        errors += e
    sp = sources.get("serpapi")
    if sp and sp.get("enabled", True):
        if os.environ.get("SERPAPI_KEY"):
            import serpapi_client
            counts["serpapi"], e = scan_dated(
                conn, cfg, today, "serpapi",
                lambda w, o, d: serpapi_client.one_way_prices(
                    sp.get("origin_airports") or origins(w),
                    sp.get("destination_airports") or [w["destination"]], d,
                    currency=cfg["currency"], max_stops=w.get("max_transfers", 1)),
                sp, airports=True)
            errors += e
        else:
            print("  serpapi: SERPAPI_KEY not set, skipped")
    du = sources.get("duffel")
    if du and du.get("enabled", True):
        if os.environ.get("DUFFEL_ACCESS_TOKEN"):
            import duffel_client
            counts["duffel"], e = scan_dated(
                conn, cfg, today, "duffel",
                lambda w, o, d: duffel_client.one_way_prices(
                    o, w["destination"], d, max_stops=w.get("max_transfers", 1)), du)
            errors += e
        else:
            print("  duffel: DUFFEL_ACCESS_TOKEN not set, skipped")
    return counts, errors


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
            counts, errors = scan_all(conn, cfg, today)
            print(f"scan: {counts}, {len(errors)} errors")
    conn.close()


if __name__ == "__main__":
    main()
