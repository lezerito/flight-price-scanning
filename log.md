# Project Log

One entry per date, newest first. Append an entry for every session that
changes code, config, data handling, or project status.




## 2026-12-18 — README rewritten as full documentation (French)

- README.md = user documentation: how it works, sources, email, dashboard,
  deal rules, Mac job commands, config fields, setup, local testing, files,
  troubleshooting, limits. `.env.example` gains SERPAPI_KEY.

## 2026-12-17 — Aviasales diagnosis, sources box, Google verdict, Mac job, cron catch-up

- User asked why only SerpApi fares arrive. Diagnosis: Aviasales has had 0
  fares in the Feb 17–27 window since 2026-12-12 (all endpoints checked
  live; only Feb 1–9 for TYO, nothing for other JP cities). Cache = recent
  user searches; not a bug.
- Email: new "Sources today" box (per source: fares, searches, why empty).
- SerpApi `price_insights` stored in `google_insights`, shown as "Google's
  price verdict", new deal rule `google_below_typical`. Not yet verified on
  a live response (no SERPAPI_KEY locally) → check the next run's log.
- Workflow fires 4×/day + `--once-a-day` guard (`runs` table): 2026-12-14
  had no run, others were 10-18h late.
- Mac job: `tools/mac_google_scan.py` + `tools/mac/install.sh` (launchd
  08:00 JST, clone in ~/.flight-scanner). Live test: 435 fares / 66
  searches / 0 errors, best €481 HND→YYZ→EWR AC+UA (bag fee incl.).
  Full pipeline verified on a DB copy (inbox ingest, guard, email render).
- Installed on the Mac (launchd 08:00 JST), first run pushed 419 fares.
  Test Actions run (skip_email): Mac file ingested (419), Aviasales 0,
  SerpApi 34 — but 5/7 searches "no results" and `price_insights` absent on
  both multi-airport responses. Idea (not done, would cost quota to test):
  SerpApi with city kgmids (/m/07dfk Tokyo → /m/02_286 NYC) may give the
  verdict and fewer empty searches.
## 2026-12-07 (2) — full flight details in the daily email

- User wants every flight's details in the email, no clicking. New
  `tools/itinerary.py` + `observations.details` (JSON, auto-migrated).
- Aviasales details decoded from the link `t=` param (local arrival time,
  stop airports) + duration/duration_to (layover) + gate (seller).
  SerpApi: per-leg times, flight numbers, layovers (overnight flag).
- Email: one card per offer (price, date, airline, each leg / stop with
  layover duration, total travel time, bag, source, link as fallback).
- Verified: live Aviasales scan into a DB copy (e.g. AC 2 HND 18:50 → YYZ
  14h25 layover → LGA 08:58 +1, consistent with 28h08) + doc-shaped SerpApi
  mock; screenshot checked. SerpApi real-data rendering confirmed by the
  next scheduled run.
## 2026-12-07 — Duffel removed, Google via SerpApi only (option B)

- User decisions: drop Duffel (paid); Google Flights through SerpApi only,
  fast-flights stays disabled on Actions (local Mac job = maybe later).
- Removed `tools/duffel_client.py`, its config/workflow/doc references.
- `SERPAPI_KEY` set by the user; first Actions run: 27 fares but 5 of 7
  dates empty. Probe workflow (4 searches, since removed) showed the
  8-airport departure list breaks Google; switched to HND,NRT,KIX,FUK,CTS.
  SerpApi one-way results have no bag info → shown as "unknown".
## 2026-12-06 (2) — multi-source: Google Flights, SerpApi, Duffel

- New sources (config `sources`, each optional): `google_flights` via
  fast-flights 3.1.0 (free scraper; `checked_bags=1` so prices include a bag
  fee; 6 cities × 11 dates = 66 queries, ~2.5 min; first live test: 471
  fares, 0 errors, cheapest €494 Delta HND→LGA/EWR with bag), `serpapi`
  (free 250/month → 7 searches/day rotating, all JP airports → JFK/EWR/LGA
  per call), `duffel` (billed $0.005/search with no bookings → capped
  11/day ≈ $1.65/month; prices converted to EUR via frankfurter.app).
- SerpApi + Duffel built and unit-tested on mocked responses only —
  waiting for the user's `SERPAPI_KEY` / `DUFFEL_ACCESS_TOKEN` secrets.
- Same-day reruns now replace that day's rows (no duplicates); recap
  dedupes per day/airline/departure airport; email + dashboard show source.
- Manual workflow run has a `skip_email` input for test runs.
- **Actions test run: Google blocks fast-flights from GitHub runners** (0
  fares, "no flights found; received error"). Disabled `google_flights` in
  config pending user decision (local Mac job vs SerpApi only vs proxy).

## 2026-12-06 — switched to Japan → NYC, Feb 17–27 2027; daily recap

- Status on return: 137 daily-scan commits, all runs green, 958 observations,
  31 deals (alerts did send — `deals.emailed` was just never set).
- Retired all 5 watches (4 had expired windows). New single watch "Japan ->
  New York": origins TYO/OSA/NGO/FUK/SPK/OKA → NYC, month 2027-02, window
  02-17..02-27, max 1 transfer. Live probe: only TYO has cached fares yet
  (3 in window, €467–490).
- Checked bag: decoded from `static_fare_key` in the link (L0 / L1_pcs_kg),
  new `baggage` column; bag-less fares kept and labeled (user decision).
  Also new `watch` + `transfers` columns (auto-migrated on connect).
- Deal rules: + absolute < €450, percentile now also needs ≥10% under median.
- Daily recap email every run (deals on top, top-6 offers, trend, API
  errors); `MAIL_TO` now comma-separated → added ssbaran412@gmail.com.
- Expired watches / past departure days skipped automatically. Dashboard
  generalized to dynamic per-watch panels + "cheapest offers" table with
  stops & bag; round-trip tiles removed. `FLIGHT_DB` env for testing on a
  DB copy. Verified: live scan into a copy, deal-rule cases, screenshots.
- Open idea: extra free sources (see user discussion — Google Flights via
  fast-flights / SerpApi free tier) not built.

## 2026-07-18 (night, 3) — Paris → New York added as 5th watch

- One-off search PAR→NYC one-way Aug 25 – Sep 3 found €292–€396 (cheapest
  Sep 1 BVA→JFK self-transfer; best direct €322 Sep 3 ORY→EWR French Bee).
  User asked to track it permanently.
- Watch schema extended: `months` (list, for windows spanning months) and
  `depart_to` (upper day bound) alongside `depart_from`. Calendar view now
  renders one weekday grid per month spanned.
- Dashboard: third chart panel (PAR→NYC), title updated. First scan
  recorded 8 fare-days for the window.

## 2026-07-18 (night, 2) — outbound window narrowed to Sep 21–30

- User decision: departure must be **after Sep 20**. Added `depart_from:
  2026-09-21` to the outbound watches; scan filters day-level (the API only
  accepts whole months). Deleted the 10 already-collected out-of-scope
  fares (incl. the €371 Sep 15) so baselines reflect the real window.
- In-window cache is thinner: cheapest NYC→TYO after Sep 20 is currently
  €534 (Sep 23). Mock windows, dashboard texts, and search default updated.

## 2026-07-18 (night) — repo public, dashboard hosted on GitHub Pages

- User approved making this repo (and only this repo) public — repo
  visibility is per-repository, other repos unaffected (verified: it is the
  only public repo on the account). Secrets stay in Actions Secrets /
  gitignored `.env`, never in the repo.
- GitHub Pages enabled (main branch, `/docs`). Dashboard URL:
  https://lezerito.github.io/flight-price-scanning/ — refreshes
  automatically with each daily scan commit.

## 2026-07-18 (evening) — live: one-way legs, first real data, secrets set

- First live API tests forced two design corrections (both verified against
  the real API, documented in the SOP):
  1. v3 rejects round trips with a >30-day spread → the Sep→Mar trip is now
     **four one-way leg watches** (NYC→TYO/OSA Sep 2026; TYO/OSA→NYC Mar
     2027), with round-trip totals (out+back) computed on the dashboard.
  2. The API is **economy only** (v2: "Only economy trip class is
     supported"; v3 silently ignores trip_class) → business watches removed;
     feature parked until a free business-fare source exists.
- Dashboard reworked: leg tiles + round-trip total tiles, outbound/return
  panels, month-calendar heatmap (weekday grid) instead of the depart×return
  matrix; deals/emails handle one-way rows.
- **First real scan succeeded**: 7 NYC→TYO cached fares, cheapest €371
  (LGA→NRT 2026-09-15, F9). OSA + Mar 2027 returns empty — normal 8 months
  out. No alerts until 5 days of history (cold start).
- User provided credentials in `.env` (gitignored; app password quoted —
  spaces break `source` otherwise; mailer strips spaces before SMTP login).
  Gmail SMTP login verified. All 4 GitHub Actions secrets set via
  `gh secret set`.

## 2026-07-18 (later) — Amadeus decommissioned → Travelpayouts is primary

- User reported the Amadeus for Developers self-service portal was shut down
  on 2026-07-17. Verified: announced Feb 2026, new registrations closed
  spring 2026, all self-service keys deactivated. Enterprise portal is
  contract-only → not viable for a free system.
- Reworked the scanner around Travelpayouts/Aviasales v3 `prices_for_dates`:
  one query per watch with whole months (`departure_at=2026-09`,
  `return_at=2027-03`), `trip_class` 0/1 for economy/business, EUR, and
  aviasales booking links. 4 calls/day total (was ~48 with Amadeus grids).
- Removed `tools/amadeus_client.py` and all Amadeus references (secrets,
  workflow env, docs). Deal detection and dashboard no longer exclude
  `travelpayouts` observations — it is now the primary, comparable source.
- Added a 4th watch (NYC→OSA business — now cheap to track) and a 4th
  validated series color (yellow) to the dashboard.
- Caveat recorded in the SOP: prices are cached from real Aviasales searches
  (~48h window), not live quotes — re-verify before booking; sparse days are
  normal for a Sep→Mar long round trip.
- Secrets needed shrank to: `TRAVELPAYOUTS_TOKEN`, `GMAIL_ADDRESS`,
  `GMAIL_APP_PASSWORD`, `MAIL_TO`.

## 2026-07-18 — v1 built and deployed (awaiting API keys)

- Built the full v1 pipeline: `tools/scan.py` (Amadeus flight-offers over
  date grids + Travelpayouts month cache) → `data/prices.sqlite` →
  `tools/detect_deals.py` (rolling 30-day baseline; below 15th percentile
  or ≥25% eco / ≥30% biz under median) → `tools/send_alert.py` (Gmail SMTP,
  EUR, Google Flights links) → `tools/build_dashboard.py` → `docs/index.html`.
- Watches configured: NYC→TYO eco, NYC→OSA eco, NYC→TYO business; depart
  2026-09-10..25, return 2027-03-01..31; ~48 Amadeus calls/day (~1,450/mo
  vs 2,000 free quota).
- Verified end-to-end in mock mode (1,440 observations, deal detected,
  alert composed, dashboard rendered). Screenshot check (both themes) via:
  `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless
  --disable-gpu --window-size=1100,2000 --screenshot=out.png "file://$PWD/docs/index.html"`
  → fixed: business series moved to its own panel (scale squash), staggered
  line end-labels, x-tick collision. Mock DB deleted after testing.
- Created private repo github.com/lezerito/flight-price-scanning, pushed,
  daily Actions schedule live (06:00 UTC). Runs exit cleanly with a clear
  message until secrets are added.
- GitHub Pages blocked on free plan for private repos — decision pending:
  make repo public for a hosted dashboard URL, or view locally.
- **Next**: user adds Actions secrets (Amadeus, Travelpayouts, Gmail), then
  trigger *daily-flight-scan* manually for the first real scan; decide on
  Pages; consider switching `AMADEUS_ENV=production` once test data looks ok.
