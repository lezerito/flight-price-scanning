"""Build docs/index.html from the SQLite history (served via GitHub Pages).

Shows active watches only (expired windows drop off; their rows stay in the
DB). A watch's series = daily best across all its origin cities.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import db
import detect_deals
import scan

ROOT = os.path.join(os.path.dirname(__file__), "..")
TEMPLATE = os.path.join(os.path.dirname(__file__), "dashboard_template.html")
OUT = os.path.join(ROOT, "docs", "index.html")
CONFIG_PATH = os.path.join(ROOT, "config.json")


def build_data(conn, cfg):
    meta = conn.execute(
        """SELECT COUNT(*) n, MIN(observed_at) first, MAX(observed_at) last
           FROM observations""").fetchone()
    last_day = meta["last"] or dt.date.today().isoformat()
    window_start = (dt.date.fromisoformat(last_day) - dt.timedelta(
        days=cfg["deal_rules"]["history_window_days"])).isoformat()
    active = scan.active_watches(cfg, dt.date.today().isoformat())
    recaps = {r["watch"]: r for r in detect_deals.recap(conn, cfg, last_day)}

    watches, series = [], []
    for i, w in enumerate(active):
        rc = recaps.get(w["name"], {})
        best = rc.get("offers", [None])[0] if rc.get("offers") else None
        daily = conn.execute(
            """SELECT observed_at d, MIN(price_eur) p FROM observations
               WHERE watch=? AND observed_at >= ?
               GROUP BY observed_at ORDER BY observed_at""",
            (w["name"], window_start)).fetchall()
        # cheapest per departure day, latest scan (the month calendar)
        cal = conn.execute(
            """SELECT depart_date, MIN(price_eur) p, airline, origin_airport,
                      destination_airport, baggage FROM observations
               WHERE watch=? AND observed_at=?
               GROUP BY depart_date ORDER BY depart_date""",
            (w["name"], last_day)).fetchall()
        watches.append({
            "name": w["name"], "slot": i % 4,
            "window": rc.get("window"), "max_transfers": w.get("max_transfers"),
            "origins": scan.origins(w), "months": scan.months(w),
            "median": rc.get("median"),
            "best": best,
            "offers": rc.get("offers", []),
            "calendar": [dict(c) for c in cal],
        })
        series.append({
            "label": w["name"], "short": w.get("short", w["name"]),
            "panel": w["name"], "color_slot": i % 4,
            "points": [{"date": r["d"], "price": r["p"]} for r in daily],
        })

    names = [w["name"] for w in active] or [""]
    deals = conn.execute(
        f"""SELECT d.detected_at, d.pct_below_median, d.reason, o.watch,
                  o.origin_airport, o.destination_airport, o.depart_date,
                  o.price_eur, o.baggage, o.transfers, o.deep_link
           FROM deals d JOIN observations o ON o.id = d.observation_id
           WHERE o.watch IN ({','.join('?' * len(names))})
           ORDER BY d.detected_at DESC, o.price_eur ASC LIMIT 15""",
        names).fetchall()

    return {
        "generated_at": last_day,
        "n_observations": meta["n"],
        "first_observation": meta["first"] or "—",
        "rules": cfg["deal_rules"],
        "watches": watches,
        "series": series,
        "deals": [dict(d) for d in deals],
    }


def main():
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    conn = db.connect()
    data = build_data(conn, cfg)
    conn.close()
    with open(TEMPLATE) as f:
        html = f.read()
    html = html.replace("/*__DATA__*/null", json.dumps(data))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        f.write(html)
    print(f"dashboard written: {os.path.abspath(OUT)} "
          f"({data['n_observations']} observations)")


if __name__ == "__main__":
    main()
