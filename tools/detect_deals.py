"""Deal detection + daily recap data, per active watch.

A watch's daily best = cheapest fare across all its origin cities (rows are
grouped by the `watch` column). A deal fires when today's best:
  - is under the absolute target (`absolute_below_eur`) — works from day 1, or
  - is at/below the rolling-window percentile AND at least
    `percentile_min_drop_pct`% under the rolling median, or
  - is `economy_drop_pct`% (business: `business_drop_pct`) under the median, or
  - is under the bottom of Google's "usual price" range for its departure
    date (SerpApi price_insights; `google_below_typical`, default on).
The relative rules need `min_history_days` of history (cold start).
Same watch won't re-flag within 3 days unless ≥1% cheaper — the daily recap
email still shows the current best every day.
"""
import datetime as dt
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(__file__))
import db
import scan

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")

OBS_FIELDS = ("origin", "destination", "origin_airport", "destination_airport",
              "cabin", "depart_date", "return_date", "price_eur", "airline",
              "deep_link", "transfers", "baggage", "source", "details")


def percentile(sorted_vals, pct):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def daily_history(conn, watch_name, start, end):
    """Daily best price per scan day in [start, end)."""
    return [row["p"] for row in conn.execute(
        """SELECT observed_at, MIN(price_eur) p FROM observations
           WHERE watch=? AND observed_at >= ? AND observed_at < ?
           GROUP BY observed_at ORDER BY observed_at""",
        (watch_name, start, end))]


def google_verdicts(conn, watch_name, today):
    """{depart_date: insight row} from today's SerpApi searches."""
    return {r["depart_date"]: dict(r) for r in conn.execute(
        """SELECT * FROM google_insights WHERE watch=? AND observed_at=?
           ORDER BY depart_date""", (watch_name, today))}


def detect(conn, cfg, today):
    rules = cfg["deal_rules"]
    today_d = dt.date.fromisoformat(today)
    window_start = (today_d - dt.timedelta(days=rules["history_window_days"])).isoformat()
    deals = []
    for watch in scan.active_watches(cfg, today):
        best = conn.execute(
            """SELECT * FROM observations WHERE watch=? AND observed_at=?
               ORDER BY price_eur ASC LIMIT 1""", (watch["name"], today)).fetchone()
        if not best:
            continue
        price = best["price_eur"]
        history = daily_history(conn, watch["name"], window_start, today)
        median = pct_below = None
        reasons = []
        if rules.get("absolute_below_eur") and price < rules["absolute_below_eur"]:
            reasons.append(f"under your €{rules['absolute_below_eur']} target")
        if len(history) >= rules["min_history_days"]:
            median = statistics.median(history)
            pct_below = (median - price) / median * 100
            p_trigger = percentile(sorted(history), rules["percentile_trigger"])
            drop_needed = (rules["business_drop_pct"] if watch["cabin"] == "BUSINESS"
                           else rules["economy_drop_pct"])
            if price <= p_trigger and pct_below >= rules.get("percentile_min_drop_pct", 0):
                reasons.append(f"below {rules['percentile_trigger']}th percentile of "
                               f"last {len(history)} days, {pct_below:.0f}% under median")
            elif pct_below >= drop_needed:
                reasons.append(f"{pct_below:.0f}% below {len(history)}-day median")
        g = google_verdicts(conn, watch["name"], today).get(best["depart_date"])
        if (rules.get("google_below_typical", True) and g and g["typical_low"]
                and price < g["typical_low"]):
            hi = f"–€{g['typical_high']:.0f}" if g["typical_high"] else ""
            reasons.append(f"under Google's usual range (€{g['typical_low']:.0f}{hi}) "
                           "for that date")
        if not reasons:
            continue
        recent = conn.execute(
            """SELECT MIN(o.price_eur) p FROM deals d
               JOIN observations o ON o.id = d.observation_id
               WHERE o.watch=? AND d.detected_at >= ?""",
            (watch["name"], (today_d - dt.timedelta(days=3)).isoformat())
        ).fetchone()["p"]
        if recent is not None and price >= recent * 0.99:
            continue
        cur = conn.execute(
            """INSERT INTO deals (detected_at, observation_id, reason,
                                  baseline_median, pct_below_median)
               VALUES (?,?,?,?,?)""",
            (today, best["id"], "; ".join(reasons), median,
             round(pct_below, 1) if pct_below is not None else None))
        deals.append({
            "deal_id": cur.lastrowid, "watch": watch["name"],
            **{k: best[k] for k in OBS_FIELDS},
            "baseline_median": round(median, 2) if median is not None else None,
            "pct_below_median": round(pct_below, 1) if pct_below is not None else None,
            "reason": "; ".join(reasons),
        })
    return deals


def recap(conn, cfg, today):
    """Per active watch: today's best, yesterday's best, median, and the
    top-N cheapest distinct offers (one per departure day + airport pair)."""
    rules = cfg["deal_rules"]
    top_n = cfg.get("recap", {}).get("top_n", 6)
    today_d = dt.date.fromisoformat(today)
    window_start = (today_d - dt.timedelta(days=rules["history_window_days"])).isoformat()
    out = []
    for watch in scan.active_watches(cfg, today):
        rows = conn.execute(
            """SELECT * FROM observations WHERE watch=? AND observed_at=?
               ORDER BY price_eur ASC""", (watch["name"], today)).fetchall()
        seen, offers = set(), []
        for r in rows:
            # one line per day/airline/departure airport (NYC arrival
            # variants of the same itinerary collapse to the cheapest)
            key = (r["depart_date"], r["origin_airport"], r["airline"])
            if key in seen:
                continue
            seen.add(key)
            offers.append({k: r[k] for k in OBS_FIELDS})
            if len(offers) >= top_n:
                break
        by_source = {r["source"]: r["n"] for r in conn.execute(
            """SELECT source, COUNT(*) n FROM observations
               WHERE watch=? AND observed_at=? GROUP BY source""",
            (watch["name"], today))}
        history = daily_history(conn, watch["name"], window_start, today)
        prev = conn.execute(
            """SELECT observed_at, MIN(price_eur) p FROM observations
               WHERE watch=? AND observed_at < ?
               GROUP BY observed_at ORDER BY observed_at DESC LIMIT 1""",
            (watch["name"], today)).fetchone()
        out.append({
            "watch": watch["name"],
            "window": f"{watch.get('depart_from', '')} → {scan.window_end(watch)}",
            "max_transfers": watch.get("max_transfers"),
            "n_fares": len(rows),
            "by_source": by_source,
            "offers": offers,
            "previous": {"date": prev["observed_at"], "price": prev["p"]} if prev else None,
            "median": round(statistics.median(history), 2)
                      if len(history) >= rules["min_history_days"] else None,
            "history_days": len(history),
            "google": list(google_verdicts(conn, watch["name"], today).values()),
        })
    return out


def main():
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    today = dt.date.today().isoformat()
    conn = db.connect()
    with conn:
        deals = detect(conn, cfg, today)
    conn.close()
    print(json.dumps(deals, indent=2))
    return deals


if __name__ == "__main__":
    main()
