"""Travelpayouts (Aviasales) Data API client — free, token-based.

Primary source since Amadeus Self-Service was decommissioned (2026-07-17).
Prices are cached from real Aviasales user searches (last ~48h): great for
trend tracking and deal detection, but re-verify before booking.

Hard constraints learned from the live API (2026-07-18):
- prices_for_dates rejects round trips with return > 30 days after departure
  → long stays must be tracked as two one-way legs.
- Economy only: trip_class is ignored by v3 and v2 rejects trip_class=1 with
  "Only economy trip class is supported". No business-class data exists here.

- No baggage filter or field. The fare's checked-bag allowance is encoded in
  the link's undocumented `static_fare_key` (e.g. TY|P1|H1|L1_1_23|...):
  L0 = no checked bag, L1_<pieces>_<total kg> = included (kg 0 = unspecified).
  Inferred from 958 live links (2026-12-06); parsed by baggage_from_link().

Docs: https://support.travelpayouts.com/hc/en-us/articles/203956163
"""
import os
import re
from urllib.parse import unquote

import requests

import itinerary

API = "https://api.travelpayouts.com"


def baggage_from_link(link):
    """Checked-bag allowance from the fare key: 'none', '1 pc, 23 kg',
    '1 pc', or None when the key is missing/unrecognised."""
    m = re.search(r"static_fare_key=([^&]+)", link or "")
    if not m:
        return None
    for part in unquote(m.group(1)).split("|"):
        if part == "L0":
            return "none"
        lm = re.fullmatch(r"L1_(\d+)_(\d+)", part)
        if lm:
            pcs, kg = int(lm.group(1)), int(lm.group(2))
            return f"{pcs} pc" + (f", {kg} kg" if kg else "")
    return None


def one_way_prices(origin, destination, month, currency="EUR", limit=1000):
    """Cheapest cached one-way tickets for a whole departure month.

    month: 'YYYY-MM'. Returns a list of dicts:
    {depart_date, price_eur, airline, origin_airport, destination_airport,
     transfers, baggage, link}
    """
    resp = requests.get(
        f"{API}/aviasales/v3/prices_for_dates",
        headers={"X-Access-Token": os.environ["TRAVELPAYOUTS_TOKEN"]},
        params={
            "origin": origin,
            "destination": destination,
            "departure_at": month,
            "one_way": "true",
            "unique": "false",
            "currency": currency.lower(),
            "sorting": "price",
            "limit": limit,
        },
        timeout=60,
    )
    resp.raise_for_status()
    rows = resp.json().get("data", [])
    out = []
    for r in rows:
        link = r.get("link")
        full = f"https://www.aviasales.com{link}" if link else None
        out.append({
            "depart_date": (r.get("departure_at") or "")[:10],
            "price_eur": float(r["price"]),
            "airline": r.get("airline"),
            "origin_airport": r.get("origin_airport"),
            "destination_airport": r.get("destination_airport"),
            "transfers": r.get("transfers"),
            "baggage": baggage_from_link(full),
            "details": itinerary.dumps(itinerary.from_aviasales({**r, "link": full})),
            "link": full,
        })
    return out
