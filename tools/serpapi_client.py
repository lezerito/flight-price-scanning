"""SerpApi Google Flights engine (official paid API, free tier 250
searches/month, key in SERPAPI_KEY).

One search per exact date; `departure_id`/`arrival_id` accept comma-
separated airport lists, so a single search covers every Japanese airport →
every NYC airport. Quota is enforced by the caller (searches_per_day in
config, rotating through the window's dates).

Docs: https://serpapi.com/google-flights-api
"""
import os

import requests

API = "https://serpapi.com/search"


def baggage_from_extensions(exts):
    """Best-effort checked-bag status from Google's fare extensions text."""
    text = " ".join(exts or []).lower()
    if "checked bag" not in text and "checked baggage" not in text:
        return None
    if "for a fee" in text or "not included" in text:
        return "none"
    if "free" in text or "included" in text:
        return "1 pc"
    return None


def one_way_prices(origins, destinations, date, currency="EUR", max_stops=1):
    """origins/destinations: lists of airport codes."""
    stops = {0: 1, 1: 2, 2: 3}.get(max_stops, 0)  # SerpApi's encoding
    resp = requests.get(API, params={
        "engine": "google_flights",
        "api_key": os.environ["SERPAPI_KEY"],
        "type": 2,  # one-way
        "departure_id": ",".join(origins),
        "arrival_id": ",".join(destinations),
        "outbound_date": date,
        "currency": currency,
        "hl": "en",
        "stops": stops,
    }, timeout=90)
    resp.raise_for_status()
    data = resp.json()
    if data.get("error") and not (data.get("best_flights") or data.get("other_flights")):
        # "no results" is reported as an error by SerpApi; treat as empty.
        if "hasn't returned any results" in data["error"]:
            print(f"  serpapi {date}: no results")
            return []
        raise RuntimeError(data["error"])
    link = (data.get("search_metadata") or {}).get("google_flights_url")
    trips = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    exts = sorted({e for f in trips for e in (f.get("extensions") or [])}
                  | {e for f in trips for l in f.get("flights") or []
                     for e in (l.get("extensions") or []) if "bag" in e.lower()})
    print(f"  serpapi {date}: {len(trips)} raw results"
          f"{' (' + data['error'] + ')' if data.get('error') else ''}; "
          f"bag texts: {exts[:6]}")
    out = []
    for f in (data.get("best_flights") or []) + (data.get("other_flights") or []):
        legs = f.get("flights") or []
        if not legs or not f.get("price"):
            continue
        exts = list(f.get("extensions") or [])
        for leg in legs:
            exts += leg.get("extensions") or []
        out.append({
            "depart_date": legs[0]["departure_airport"]["time"][:10],
            "price_eur": float(f["price"]),
            "airline": " + ".join(dict.fromkeys(l.get("airline") for l in legs
                                                if l.get("airline"))) or None,
            "origin_airport": legs[0]["departure_airport"]["id"],
            "destination_airport": legs[-1]["arrival_airport"]["id"],
            "transfers": len(legs) - 1,
            "baggage": baggage_from_extensions(exts),
            "link": link,
        })
    return out
