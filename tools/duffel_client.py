"""Duffel Flights API (airline NDC/GDS offers; key in DUFFEL_ACCESS_TOKEN).

NOT free for a search-only use: Duffel allows 1500 searches per confirmed
order, beyond that each search costs $0.005 (pricing page, 2026-12-06). With
zero bookings every search is billable → the caller caps searches_per_day.
A `duffel_test_` token returns fictional "Duffel Airways" offers — those are
dropped here so test data never pollutes the history.

Prices come in the airline's currency → converted to EUR with the ECB daily
rates (frankfurter.app, free, no key).
Docs: https://duffel.com/docs/api/v2/offer-requests/create-offer-request
"""
import os

import requests

API = "https://api.duffel.com/air/offer_requests"
_fx_cache = {}


def to_eur(amount, currency):
    if currency == "EUR":
        return amount
    if currency not in _fx_cache:
        r = requests.get("https://api.frankfurter.app/latest",
                         params={"from": currency, "to": "EUR"}, timeout=30)
        r.raise_for_status()
        _fx_cache[currency] = r.json()["rates"]["EUR"]
    return amount * _fx_cache[currency]


def checked_bags(offer):
    """Checked bags included on the first segment, e.g. '1 pc' / 'none'."""
    try:
        seg = offer["slices"][0]["segments"][0]
        bags = seg["passengers"][0].get("baggages") or []
    except (KeyError, IndexError):
        return None
    n = sum(b.get("quantity", 0) for b in bags if b.get("type") == "checked")
    return f"{n} pc" if n else "none"


def one_way_prices(origin, destination, date, max_stops=1):
    resp = requests.post(
        API, params={"return_offers": "true", "supplier_timeout": 20000},
        headers={"Authorization": f"Bearer {os.environ['DUFFEL_ACCESS_TOKEN']}",
                 "Duffel-Version": "v2", "Accept": "application/json",
                 "Content-Type": "application/json"},
        json={"data": {
            "slices": [{"origin": origin, "destination": destination,
                        "departure_date": date}],
            "passengers": [{"type": "adult"}],
            "cabin_class": "economy",
            "max_connections": max_stops,
        }}, timeout=90)
    resp.raise_for_status()
    out = []
    for o in resp.json()["data"].get("offers", []):
        segs = o["slices"][0]["segments"]
        owner = o.get("owner") or {}
        if owner.get("iata_code") == "ZZ":  # Duffel Airways = test data
            continue
        out.append({
            "depart_date": segs[0]["departing_at"][:10],
            "price_eur": round(to_eur(float(o["total_amount"]), o["total_currency"]), 2),
            "airline": owner.get("name"),
            "origin_airport": segs[0]["origin"]["iata_code"],
            "destination_airport": segs[-1]["destination"]["iata_code"],
            "transfers": len(segs) - 1,
            "baggage": checked_bags(o),
            "link": None,  # Duffel isn't a booking site; caller adds a search link
        })
    return out
