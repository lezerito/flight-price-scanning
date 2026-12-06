# flight-price-scanning

Automated flight-price watcher: **any Japanese city → New York (JFK/EWR/LGA)**,
one-way economy, departing **Feb 17–27, 2027**, max 1 stop. Scans daily on
GitHub Actions, records every price in SQLite, sends a daily recap email in
EUR (deals on top, checked-bag status per fare) and publishes an HTML
dashboard.

Data sources: **Google Flights** (via the free `fast-flights` scraper,
prices include 1 checked bag), **SerpApi** (free tier) and **Duffel**
(optional, ~$1.65/month), plus the **Travelpayouts/Aviasales Data API** (free; cached prices from
real searches). Amadeus Self-Service was decommissioned on 2026-07-17.
**Economy only** — the free API rejects business class, so business tracking
is parked until a viable free source exists.

## Setup (one time)

1. **Travelpayouts** (free): register at https://www.travelpayouts.com →
   API token (profile → API).
2. **Gmail app password**: https://myaccount.google.com/apppasswords.
3. Add GitHub repo **Secrets** (Settings → Secrets and variables → Actions):
   `TRAVELPAYOUTS_TOKEN`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `MAIL_TO`
   (comma-separated for several recipients). Optional: `SERPAPI_KEY`
   (https://serpapi.com, free plan), `DUFFEL_ACCESS_TOKEN` (https://duffel.com,
   live token — billed per search beyond the free ratio).
4. Enable **GitHub Pages**: Settings → Pages → Deploy from branch →
   `main` / `docs/`. The dashboard then lives at
   `https://<user>.github.io/flight-price-scanning/`.

The daily workflow runs at 06:00 UTC (Actions tab → *daily-flight-scan* →
*Run workflow* to trigger manually).

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in keys
set -a; source .env; set +a
python tools/run_daily.py     # full pipeline
python tools/run_daily.py --mock   # test without API keys (fake data)
open docs/index.html
```

After mock testing, delete `data/prices.sqlite` so real data starts clean.

See `workflows/flight_scan.md` for the full SOP and design decisions.
