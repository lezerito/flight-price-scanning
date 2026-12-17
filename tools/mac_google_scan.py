"""Daily free Google Flights scan from the user's Mac (fast-flights).

Google blocks the scraper from GitHub's servers but not from a home
connection, so this runs on the Mac (launchd, see tools/mac/install.sh) in a
dedicated clone (~/.flight-scanner/repo), then pushes the fares as one JSON
file into data/inbox/. The next cloud run loads it (scan.ingest_inbox) and
the fares show up in the email and the dashboard as "Google Flights (Mac)".

Scans every Japanese city of each active watch × every departure day
(≈66 searches, ~2-3 min). Prices include 1 checked-bag fee.

    python tools/mac_google_scan.py            # scan + git push
    python tools/mac_google_scan.py --dry-run  # scan only, print summary
    python tools/mac_google_scan.py --no-push  # write the inbox file, no git
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import scan  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def git(*args, check=True):
    return subprocess.run(["git", "-C", ROOT, *args], check=check,
                          capture_output=True, text=True)


def main():
    dry = "--dry-run" in sys.argv
    no_push = "--no-push" in sys.argv
    stamp = dt.datetime.now(dt.timezone.utc)
    print(f"=== {stamp:%Y-%m-%d %H:%M} UTC — Mac Google Flights scan ===")
    if not (dry or no_push):
        git("pull", "--rebase", "-q")
    cfg = scan.load_config()
    today = stamp.date().isoformat()
    g = dict(cfg.get("sources", {}).get("google_flights") or {})
    g.pop("searches_per_day", None)  # no quota: scan the whole window
    rows = []

    def emit(watch, origin, r):
        rows.append({**r, "watch": watch["name"], "origin": origin})

    n, errors, searches = scan.scan_dated(
        cfg, today, "google_flights", scan.google_fetch(cfg, g), g, emit)
    best = min(rows, key=lambda r: r["price_eur"], default=None)
    print(f"{n} fares from {searches} searches, {len(errors)} errors"
          + (f"; best €{best['price_eur']:.0f} {best['depart_date']} "
             f"{best['origin_airport']}→{best['destination_airport']} {best['airline']}"
             if best else ""))
    if dry:
        return
    if searches and not rows and len(errors) >= 3:
        print("every search failed — still pushing the file so the email shows it")

    os.makedirs(scan.INBOX, exist_ok=True)
    name = f"google_flights-{stamp:%Y%m%dT%H%M%SZ}.json"
    with open(os.path.join(scan.INBOX, name), "w") as f:
        json.dump({"source": "google_flights",
                   "scanned_at": stamp.isoformat(timespec="seconds"),
                   "searches": searches, "errors": errors, "rows": rows}, f)
    if no_push:
        print(f"wrote {os.path.join(scan.INBOX, name)}")
        return
    git("add", os.path.join("data", "inbox", name))
    git("commit", "-q", "-m", f"mac google scan {stamp:%Y-%m-%d}")
    for attempt in range(4):
        if git("push", "-q", check=False).returncode == 0:
            print(f"pushed {name}")
            return
        time.sleep(5 * (attempt + 1))
        git("pull", "--rebase", "-q", check=False)
    sys.exit("git push failed 4 times — see above; the file stays committed "
             "locally and goes out with tomorrow's push")


if __name__ == "__main__":
    main()
