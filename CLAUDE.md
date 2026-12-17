# flight-price-scanning — Project Instructions

Automated flight-price watcher, live and collecting daily. One watch since
2026-12-06: **any Japanese city (TYO/OSA/NGO/FUK/SPK/OKA) → any New York
airport (JFK/EWR/LGA)**, one-way economy, **depart Feb 17–27, 2027, max 1
stop** (long layovers fine). Runs on GitHub Actions, accumulates its own
price history (the "learning"), sends a daily recap email in EUR (deals on
top), shows checked-bag status per fare, publishes an HTML dashboard.
Earlier watches (NYC⇄Japan Sep 2026/Mar 2027, PAR→NYC) are retired; their
rows stay in the DB.

**Dashboard**: https://lezerito.github.io/flight-price-scanning/
**Email**: daily recap to whereislm@gmail.com + ssbaran412@gmail.com
(`MAIL_TO` secret, comma-separated).

## Orientation (read in this order)

1. `workflows/flight_scan.md` — the SOP: pipeline order, design decisions,
   learned API constraints (one-way-only legs, economy-only, cache quirks).
2. `log.md` — dated project journal. **Read it to know where things stand;
   append an entry after every working session that changes anything.**
3. `config.json` — watches, deal thresholds. Watch schema: `name`,
   `origins` (list of city codes) or `origin`, `destination`, `months`
   (the API only accepts whole months), optional day-level
   `depart_from`/`depart_to`, `max_transfers`, `short` (chart label),
   `mock_window`. Watches past their window are skipped automatically.

## Key facts

- **Own git repo** (github.com/lezerito/flight-price-scanning, **public** —
  the user's only public repo; all their other repos must stay private),
  nested inside the CLAUDE-PROJECTS repo but independent of it. Commit and
  push here, never to the parent. GitHub Pages serves `main`/`docs/`.
- **Runner**: `.github/workflows/daily-scan.yml`, fires 4×/day (GitHub
  delays crons badly), `tools/run_daily.py --once-a-day` scans only on the
  first run of the UTC day (scan → detect deals → email → rebuild
  dashboard) and commits `data/` + `docs/` back to `main`.
- **Mac job** (since 2026-12-17): free Google Flights scan (fast-flights)
  from the user's Mac at 08:00 JST via launchd, dedicated clone
  `~/.flight-scanner/repo`, pushes `data/inbox/*.json`, loaded by the next
  cloud run. Install/update: `bash tools/mac/install.sh`. See SOP.
- **Sources** (2026-12-06): Travelpayouts (below) + Google Flights via
  SerpApi (Google Flights API, free 250/month, 7 searches/day, secret
  `SERPAPI_KEY`, also stores Google's low/typical/high verdict) +
  `fast-flights` (free Google scraper) run from the user's Mac, since Google
  blocks GitHub runner IPs. Duffel dropped (paid). Aviasales cache is often
  empty for this route (see SOP). The email has a "Sources today" box.
- **Travelpayouts**: Aviasales v3 `prices_for_dates`, one query
  per (watch, origin city, month), `one_way=true`, cached prices (~48h old, re-verify before
  booking). Hard limits verified live: rejects round trips with >30-day
  spread (hence one-way legs) and is **economy-only** (business rejected —
  parked; do not re-add `trip_class`). Amadeus Self-Service is DEAD
  (decommissioned 2026-07-17) — do not reintroduce it. ~6 API calls/day.
- **Data**: `data/prices.sqlite` is the system's memory — never delete it
  (real collection started 2026-07-17). `docs/index.html` is generated;
  edit `tools/dashboard_template.html` instead.
- **Secrets** (all set, live): `.env` locally (gitignored; app password
  must stay quoted), GitHub Actions Secrets in the cloud —
  `TRAVELPAYOUTS_TOKEN`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `MAIL_TO`.
  Update via `gh secret set NAME --body "..."`.
- **Deal rules**: today's best < €450 (from day 1), or ≤ 15th percentile
  of the rolling 30 days AND ≥10% under its median, or ≥25% under the
  median (relative rules need ≥5 scan days), or under the bottom of
  Google's usual price range for that date; 3-day re-flag suppression
  unless ≥1% cheaper.
- **Checked bag**: parsed from the link's undocumented `static_fare_key`
  (`L0` none, `L1_<pcs>_<kg>`), stored in `observations.baggage`. Bag-less
  fares are kept (user decision) and labeled. See SOP.
- **Testing on real history**: `FLIGHT_DB=<copy>.sqlite` + unset GMAIL vars
  → live scan into the copy, email preview in `.tmp/last_email.html`.
- **Empty days are normal**: far-out windows have thin
  cache; coverage grows as departure approaches. Zero observations for a
  watch is not an error.
- **Testing without burning API cache**: `python tools/run_daily.py --mock`
  (generates 30 days of fake data on an empty DB). Delete
  `data/prices.sqlite` afterwards — never let mock rows mix with the real
  history. Real DB present? Don't run mock at all.
- **Dashboard checks**: after template changes, rebuild
  (`python tools/build_dashboard.py`) and screenshot both themes with
  headless Chrome before committing (command in log.md 2026-07-18). Chart
  colors are the validated 4-slot palette — run the dataviz validator if
  slots are added.

## When returning to this project

- Check the Actions tab (or `gh run list --workflow=daily-flight-scan`) —
  scheduled runs should be green; investigate any red run via its logs.
- `log.md` top entry = last known state. Diff `observed_at` dates in the DB
  against today to confirm collection never silently stopped.
- Dates: the runner records `observed_at` in UTC; local manual runs use
  local time — adjacent-date skew is harmless, avoid manual runs near
  06:00 UTC.
