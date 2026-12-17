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

def health(source, ok, text):
    """One line of the email's "Sources today" box."""
    return {"source": source, "ok": ok, "text": text}


def scan_travelpayouts(conn, cfg, today):
    """Returns (observations inserted, errors, health lines)."""
    import travelpayouts_client
    n, errors, raw, outside = 0, [], 0, []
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
                raw += len(rows)
                for r in rows:
                    if not keep(watch, r, today):
                        outside.append(r["depart_date"])
                        continue
                    _insert(conn, watch, origin, "travelpayouts", r, today)
                    n += 1
                time.sleep(0.3)
    if n:
        h = health("travelpayouts", True, f"{n} fares in your window")
    elif raw:
        days = sorted(set(d for d in outside if d))
        span = f" ({days[0]} … {days[-1]})" if days else ""
        h = health("travelpayouts", False,
                   f"0 fares in your window — the cache only had {raw} fare(s) "
                   f"outside your dates or over the stop limit{span}. Aviasales only "
                   "knows prices its users searched in the last ~48h.")
    else:
        h = health("travelpayouts", False,
                   "0 fares — nobody searched this route recently on Aviasales")
    return n, errors, [h]


# ---------------------------------------------------------------- date-based sources
# Google Flights (fast-flights) and SerpApi search one exact date per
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
        "baggage": r["baggage"], "details": r.get("details"),
        "deep_link": r["link"] or google_flights_link(
            r["origin_airport"] or origin, r["destination_airport"] or watch["destination"],
            r["depart_date"]),
    })


def scan_dated(cfg, today, source, fetch, scfg, emit, airports=False):
    """Run `fetch(watch, origin, date)` over (origin, date) jobs of every
    active watch and pass each kept fare to `emit(watch, origin, row)`.
    airports=True → one job per date with the watch's airport lists
    (SerpApi). Stops the source for the day after 3 consecutive failures
    (likely blocked/quota) so it can't stall the run.
    Returns (fares kept, errors, searches done)."""
    n, errors, fails, searches = 0, [], 0, 0
    for watch in active_watches(cfg, today):
        dates = watch_dates(watch, today)
        if airports:
            jobs = [(None, d) for d in dates]
        else:
            jobs = [(o, d) for o in (scfg.get("origins") or origins(watch)) for d in dates]
        for origin, date in rotate(jobs, scfg.get("searches_per_day"), today):
            searches += 1
            try:
                rows = fetch(watch, origin, date)
                fails = 0
            except Exception as e:
                fails += 1
                errors.append(f"{source} {origin or ''} {date}: {str(e)[:160]}")
                print(f"  {errors[-1]}")
                if fails >= 3:
                    errors.append(f"{source}: 3 failures in a row, skipped for today")
                    return n, errors, searches
                continue
            for r in rows:
                if keep(watch, r, today):
                    emit(watch, origin or (r["origin_airport"] or "?"), r)
                    n += 1
            time.sleep(scfg.get("pause_s", 0.5))
    return n, errors, searches


def google_fetch(cfg, g):
    """fast-flights fetch function (shared by Actions and the Mac job)."""
    import google_flights_client as gf
    return lambda w, o, d: gf.one_way_prices(
        o, w["destination"], d, currency=cfg["currency"],
        max_stops=w.get("max_transfers", 1),
        checked_bags=g.get("checked_bags", 1))


def save_insights(conn, watch_name, today, insights):
    conn.executemany(
        """INSERT OR REPLACE INTO google_insights
           (observed_at, watch, depart_date, lowest_price, price_level,
            typical_low, typical_high) VALUES (?,?,?,?,?,?,?)""",
        [(today, watch_name, i["depart_date"], i["lowest_price"], i["price_level"],
          i["typical_low"], i["typical_high"]) for i in insights])


# ---------------------------------------------------------------- Mac inbox
# The free Google scraper is blocked from GitHub's servers, so the user's Mac
# runs it (tools/mac_google_scan.py) and pushes a JSON file into data/inbox/.
# The next cloud run loads the newest fresh file as today's google_flights
# rows. Files older than INBOX_KEEP_DAYS are deleted.

INBOX = os.environ.get("FLIGHT_INBOX") or os.path.join(
    os.path.dirname(__file__), "..", "data", "inbox")
INBOX_MAX_AGE_H = 26
INBOX_KEEP_DAYS = 3


def ingest_inbox(conn, cfg, today, now=None):
    """Returns (fares inserted, health lines)."""
    mac = (cfg.get("sources", {}).get("google_flights") or {}).get("mac_job")
    now = now or dt.datetime.now(dt.timezone.utc)
    files = sorted(f for f in os.listdir(INBOX) if f.endswith(".json")) \
        if os.path.isdir(INBOX) else []
    batches = []
    for f in files:
        path = os.path.join(INBOX, f)
        try:
            with open(path) as fh:
                b = json.load(fh)
            at = dt.datetime.fromisoformat(b["scanned_at"].replace("Z", "+00:00"))
        except Exception as e:
            print(f"  inbox: unreadable {f}: {e}")
            continue
        age_h = (now - at).total_seconds() / 3600
        if age_h > INBOX_KEEP_DAYS * 24:
            os.remove(path)
            continue
        batches.append((at, age_h, b))
    if not batches:
        return 0, ([health("google_flights", False,
                           "no scan received from the Mac yet (is the Mac job installed "
                           "and the Mac switched on?)")] if mac else [])
    at, age_h, b = max(batches, key=lambda x: x[0])
    if age_h > INBOX_MAX_AGE_H:
        return 0, [health("google_flights", False,
                          f"no fresh scan from the Mac — last one {age_h / 24:.1f} days ago "
                          f"({at:%Y-%m-%d %H:%M} UTC). Mac asleep or job failing? "
                          "See ~/.flight-scanner/scan.log")]
    watches = {w["name"]: w for w in active_watches(cfg, today)}
    n = 0
    for r in b.get("rows", []):
        w = watches.get(r.get("watch"))
        if w and keep(w, r, today):
            _insert(conn, w, r["origin"], "google_flights", r, today)
            n += 1
    errs = b.get("errors") or []
    text = (f"{n} fares from {b.get('searches', '?')} searches on the Mac "
            f"({age_h:.0f}h ago)")
    if errs:
        text += f", {len(errs)} failed search(es)"
    return n, [health("google_flights", n > 0, text)]


def clear_today(conn, today):
    """Re-running a day replaces its rows (keeps any a deal points to)."""
    conn.execute("""DELETE FROM observations WHERE observed_at=? AND watch IS NOT NULL
                    AND id NOT IN (SELECT observation_id FROM deals)""", (today,))
    conn.execute("DELETE FROM google_insights WHERE observed_at=?", (today,))


def scan_all(conn, cfg, today):
    """Every enabled source. Returns ({source: count}, errors, health lines)."""
    sources = cfg.get("sources", {"travelpayouts": {}})
    counts, errors, hl = {}, [], []
    clear_today(conn, today)
    if sources.get("travelpayouts", {}).get("enabled", True):
        counts["travelpayouts"], e, h = scan_travelpayouts(conn, cfg, today)
        errors += e
        hl += h
    g = sources.get("google_flights") or {}
    if g.get("enabled"):  # only from a home connection (Google blocks Actions)
        counts["google_flights"], e, s = scan_dated(
            cfg, today, "google_flights", google_fetch(cfg, g), g,
            lambda w, o, r: _insert(conn, w, o, "google_flights", r, today))
        errors += e
        hl.append(health("google_flights", counts["google_flights"] > 0,
                         f"{counts['google_flights']} fares from {s} searches"))
    else:
        counts["google_flights"], h = ingest_inbox(conn, cfg, today)
        hl += h
    sp = sources.get("serpapi")
    if sp and sp.get("enabled", True):
        if os.environ.get("SERPAPI_KEY"):
            import serpapi_client
            insights = {}

            def fetch(w, o, d):
                sink = insights.setdefault(w["name"], [])
                return serpapi_client.one_way_prices(
                    sp.get("origin_airports") or origins(w),
                    sp.get("destination_airports") or [w["destination"]], d,
                    currency=cfg["currency"], max_stops=w.get("max_transfers", 1),
                    insights=sink)
            counts["serpapi"], e, s = scan_dated(
                cfg, today, "serpapi", fetch, sp,
                lambda w, o, r: _insert(conn, w, o, "serpapi", r, today),
                airports=True)
            for name, ins in insights.items():
                save_insights(conn, name, today, ins)
            errors += e
            n_ins = sum(len(v) for v in insights.values())
            hl.append(health("serpapi", counts["serpapi"] > 0,
                             f"{counts['serpapi']} fares from {s} searches "
                             f"(free quota: {sp.get('searches_per_day')}/day, dates rotate)"
                             + (f", Google price verdict for {n_ins} date(s)" if n_ins else "")))
        else:
            print("  serpapi: SERPAPI_KEY not set, skipped")
            hl.append(health("serpapi", False, "skipped: SERPAPI_KEY not set"))
    return counts, errors, hl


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
            counts, errors, _ = scan_all(conn, cfg, today)
            print(f"scan: {counts}, {len(errors)} errors")
    conn.close()


if __name__ == "__main__":
    main()
