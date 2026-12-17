# Workflow: Flight Price Scan (Japan → New York)

## Objective
Collect one-way economy fares daily for **any Japanese city → any New York
airport** (JFK/EWR/LGA), departing **Feb 17–27, 2027**, max 1 stop. Build a
price history, detect deals, send a **daily recap email** (deals on top) in
EUR with booking links + checked-bag info, and publish an HTML dashboard.
(Earlier watches — NYC⇄Japan Sep 2026/Mar 2027, PAR→NYC — retired
2026-12-06; their rows stay in the DB with `watch` NULL.)

## Inputs
- `config.json` — watches and deal thresholds. Watch schema: `name`,
  `origins` (list of city codes; or single `origin`), `destination`, `cabin`,
  `months` (API takes whole months), optional `depart_from`/`depart_to`
  (day-level window), `max_transfers`, `mock_window`.
- Secrets in `.env` locally, GitHub Actions Secrets in the cloud:
  `TRAVELPAYOUTS_TOKEN`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `MAIL_TO`
  (comma-separated list of recipients).

## Tools (run in this order — or just `tools/run_daily.py` which chains them)
1. `tools/scan.py` — one Travelpayouts v3 `prices_for_dates` query per
   (watch, origin city, month) (`one_way=true`, limit 1000) → filters to the
   day window / max stops / future dates → appends to `data/prices.sqlite`
   with `watch`, `transfers`, `baggage`. Expired watches are skipped.
2. `tools/detect_deals.py` — `detect()` deals per watch (best across all
   origins); `recap()` builds the daily summary (best, trend, top offers).
3. `tools/send_alert.py` — daily Gmail SMTP email, deal or not (deal → 🔥
   subject). Without mail secrets it writes `.tmp/last_email.html` instead.
4. `tools/build_dashboard.py` — regenerates `docs/index.html`.

## Scheduling
`.github/workflows/daily-scan.yml` fires 4×/day (01:23, 07:23, 13:23, 19:23
UTC) with `run_daily.py --once-a-day`: the first run of the UTC day scans,
emails and records itself in the `runs` table; later runs exit at once.
Reason (2026-12-17): GitHub delayed the single 06:00 cron by up to 18h and
skipped 2026-12-14 entirely. Manual `workflow_dispatch` runs always scan.
The commit step uses `git add -A` (inbox deletions) and pull --rebase before
push (the Mac job may have pushed meanwhile).

### Mac job (free Google Flights scan)
Google blocks fast-flights from GitHub runners, so the user's Mac runs
`tools/mac_google_scan.py` daily at 08:00 JST (launchd, installed by
`bash tools/mac/install.sh`; runs on wake if the Mac slept through it).
It lives in a dedicated clone `~/.flight-scanner/repo` (macOS blocks
background jobs from ~/Documents), scans every watch city × every day
(66 searches, ~3 min, 1 checked-bag fee included) and pushes one file
`data/inbox/google_flights-<UTC stamp>.json`. The cloud run loads the newest
file if < 26h old as today's `google_flights` rows (`scan.ingest_inbox`) and
deletes files > 3 days old. Missing/stale file → ⚠️ line in the email
(`sources.google_flights.mac_job`). Log: `~/.flight-scanner/scan.log`;
run now: `launchctl kickstart gui/$(id -u)/com.flightscanner.google`;
remove: `bash tools/mac/install.sh uninstall`.

## Sources (config `sources`; each optional, skipped if its key is missing)
| Source | Key | Cost | Granularity | Bag info |
|---|---|---|---|---|
| `travelpayouts` (Aviasales cache) | `TRAVELPAYOUTS_TOKEN` | free | month per origin city | parsed from link (`L0`/`L1_…`) |
| `google_flights` (fast-flights scraper) | none | free | exact date × origin city (66/day) | price **includes 1 checked-bag fee** (`checked_bags=1`) |
| `serpapi` (Google Flights API) | `SERPAPI_KEY` | free tier 250/month | exact date, all JP airports → all NYC airports in one call; 7/day rotating | from fare extensions text (best effort) |

- **SerpApi limits (probe 2026-12-07)**: an 8-airport `departure_id` list
  returns "hasn't returned any results"; 5 airports (HND,NRT,KIX,FUK,CTS)
  works, as do 2-airport lists and kgmids (/m/07dfk Tokyo, /m/02_286 NYC).
  One-way results carry no checked-bag text → baggage "unknown". "No
  results" responses still count against the quota.
- **SerpApi `price_insights`** (Google's own verdict: `price_level`
  low/typical/high, `typical_price_range`, `lowest_price`) is stored per
  searched date in `google_insights`, shown in the email, and is a deal rule:
  today's best below the bottom of Google's usual range for its date
  (`deal_rules.google_below_typical`). Not every response carries it.
- **Aviasales empty since 2026-12-12 (diagnosed 2026-12-17)**: not a bug —
  all Aviasales endpoints (prices_for_dates, grouped_prices, month-matrix,
  calendar, cheap) only hold Feb 1–9 fares for TYO→NYC, none on Feb 17–27,
  and nothing at all for OSA/NGO/FUK/SPK/OKA→NYC. The cache only holds what
  Aviasales users searched recently. The email's "Sources today" box now
  says so instead of staying silent.
- Quota sources rotate through (origin, date) jobs day by day (`rotate()`),
  so the whole window is covered every few days.
- A source failing 3 times in a row is dropped for that day (blocked/quota)
  and the error shows in the recap email; other sources continue.
- **fast-flights is blocked from GitHub Actions (2026-12-06)**: same code
  returns 471 fares from a home Mac but "no flights found; received error"
  / empty page from the Actions runner (Google bot-blocks datacenter IPs).
  `google_flights` is disabled in config until it runs from a residential
  connection (local scheduled job) or via a paid proxy integration
  (fast-flights ships BrightData / SearchApi hooks).
- fast-flights (3.1.0, verified 2026-12-06 from a home connection): city codes TYO/OSA/SPK/NYC work;
  ~1.3s/query; first request sometimes returns an unparseable page → 3
  retries. Unofficial — expect breakage on Google changes or datacenter-IP
  blocks; check the recap email for `google_flights` errors.
- **Duffel dropped (user decision 2026-12-06)**: not free for search-only
  use ($0.005/search with no bookings). Don't re-add without asking.
- **Google Flights strategy (user decision 2026-12-06)**: option B — rely
  on SerpApi for Google prices; fast-flights stays disabled on Actions.
  Option A (daily fast-flights job on the user's Mac feeding the repo) may
  come later.
- Mixing sources: the daily best is the cheapest across all sources, so the
  baseline shifts when a source is added/removed; Google prices include a
  bag fee, Aviasales ones often don't — the bag column tells which.

## Design decisions & constraints (learned)
- **2026-07-17: Amadeus Self-Service portal decommissioned** (keys dead, new
  registrations closed since spring 2026). Travelpayouts/Aviasales v3
  `prices_for_dates` is now the primary source: free, month-granularity
  `departure_at` (YYYY-MM), EUR support, aviasales booking links. Enterprise
  Amadeus is contract-only — not an option for a free system.
- **One-way legs, not round trips (2026-07-18, verified live)**: the API
  rejects round trips with return >30 days after departure ("diff between max
  depart date and min return date exceeds supported maximum of 30"). The
  Sep→Mar trip is therefore tracked as two one-way legs per city; the
  dashboard sums them into a round-trip total.
- **Economy only (2026-07-18, verified live)**: v3 ignores `trip_class`; v2
  `prices/latest` returns "Only economy trip class is supported". Business
  tracking is parked — no free API carries business fares. Do not re-add
  `trip_class` params.
- **Cached, not live**: prices are what Aviasales users found in the last
  ~48h. Great for trends/deals; always re-verify before booking. Return legs
  8 months out have little/no cache at first (first real scan: 7 NYC→TYO
  fares, 0 for OSA and the Mar 2027 returns) — coverage grows as departure
  approaches; empty days are normal, not errors.
- **City code `NYC`** covers EWR + JFK + LGA (all three seen in live data);
  the actual airport of each offer is recorded per observation.
- **Japan = 6 city codes**: TYO (NRT/HND), OSA (KIX/ITM), NGO, FUK, SPK
  (CTS), OKA. The API has no country-level origin. 2026-12-06 probe: only
  TYO had cached Feb-2027 fares (3 in window); the others return empty this
  far out — expected, coverage grows.
- **Checked baggage (2026-12-06)**: no API field/filter. Parsed from the
  link's undocumented `static_fare_key`: `L0` = none, `L1_<pcs>_<kg total>`
  = included (`kg` 0 = unspecified). ~42% of historical fares had no
  checked bag. User decision: **keep bag-less fares** (bags can be added at
  booking) and display the status; unparseable → "unknown". If every fare
  starts showing "unknown", Aviasales changed the link format.
- **Flight details in the email (user request 2026-12-07)**: the email
  must be self-sufficient — every offer shows times, stops, layover
  durations, flight numbers, seller; the link is secondary. Stored as JSON
  in `observations.details` (`tools/itinerary.py`). Aviasales: decoded from
  the link's undocumented `t=` param = airline(2) + local dep ts(10) + local
  arr ts(10) + duration(6) + airport chain (e.g. `HNDYYZLGA`); layover =
  `duration - duration_to`. SerpApi: per-leg times/flight numbers +
  `layovers`. Airport/airline names: static maps in itinerary.py (unknown
  codes fall back to the code — add new ones there).
- **Max 1 stop, no layover limit** (user: long layovers welcome). Filter
  uses the API `transfers` field at scan time (2+ stops never stored).
- **Quota**: Travelpayouts ~6 calls/day; other sources see the table above. Travelpayouts
  asks to keep request rates modest; 0.3s pause between calls.
- **Deal rules (user decision 2026-12-06)**: (a) day's best < €450
  (`absolute_below_eur`, works from day 1); or (b) ≤ 15th percentile of the
  last 30 days AND ≥10% under their median (`percentile_min_drop_pct` —
  added because the percentile alone fired at -4%); or (c) ≥25% under the
  median. (b)/(c) need ≥5 scan days (`min_history_days`).
- **Daily recap email** (user decision 2026-12-06): sent every run, so
  silence = something broke; API errors are listed in the email. One email
  per day, deals shown on top. Recipients: whereislm@gmail.com +
  ssbaran412@gmail.com (in `MAIL_TO`).
- **Y-1/Y-2/Y-3 comparison**: impossible to backfill (no free historical
  airfare data). The dashboard overlays previous years automatically as the
  DB accumulates them (first Y-1 in Sep 2027).
- **Re-alert suppression**: same watch won't re-flag a deal within 3 days
  unless ≥1% cheaper (the recap still shows the current best daily).
- **Testing against real history**: `FLIGHT_DB=/path/copy.sqlite` points
  every tool at a copy; unset the GMAIL vars to get the email preview.
- `deals.emailed` was never set before 2026-12-06 (emails did go out, per
  Actions logs); set since.
- **Mock mode** (`MOCK_SCAN=1` or `--mock`): full pipeline with generated
  data (uses `mock_*_window` grids in config), incl. a 30-day backfill on an
  empty DB. Delete `data/prices.sqlite` after mock testing.

## Outputs
- `data/prices.sqlite` — growing observation + deal history (committed).
- `docs/index.html` — dashboard (GitHub Pages), active watches only.
- Daily recap email (deals on top).

## Edge cases
- Dates are recorded from the machine's clock: the Actions runner uses UTC,
  local manual runs use local time — a manual scan can land on the adjacent
  `observed_at` date. Harmless at daily granularity (baselines use MIN per
  day); avoid running manual scans right around the 06:00 UTC schedule.
- Per-watch API errors are logged and skipped; the scan continues.
- Empty cache for a month pair → no observations that day (not an error).
- Mail failure → non-fatal; scan data and dashboard still commit.
