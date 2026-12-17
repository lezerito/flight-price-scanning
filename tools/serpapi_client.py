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

import itinerary

API = "https://serpapi.com/search"


def baggage_from_extensions(exts):
    """Best-effort checked-bag status from Google's fare extensions text.
    Probe 2026-12-07: one-way JP→NYC results carry no bag text at all (only
    legroom/CO2), so this usually returns None ("unknown")."""
    text = " ".join(exts or []).lower()
    if "checked bag" not in text and "checked baggage" not in text:
        return None
    if "for a fee" in text or "not included" in text:
        return "none"
    if "free" in text or "included" in text:
        return "1 pc"
    return None


def parse_insights(data, date):
    """Google's price verdict for the searched date, or None.
    price_insights = {lowest_price, price_level, typical_price_range: [lo, hi],
    price_history: [[ts, price], ...]} (missing when Google has no opinion)."""
    pi = data.get("price_insights") or {}
    rng = pi.get("typical_price_range") or [None, None]
    if not (pi.get("price_level") or pi.get("lowest_price") or rng[0]):
        return None
    return {"depart_date": date, "lowest_price": pi.get("lowest_price"),
            "price_level": pi.get("price_level"),
            "typical_low": rng[0] if len(rng) > 0 else None,
            "typical_high": rng[1] if len(rng) > 1 else None}


def one_way_prices(origins, destinations, date, currency="EUR", max_stops=1,
                   insights=None):
    """origins/destinations: lists of airport codes. If `insights` is a list,
    Google's price verdict for the date is appended to it."""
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
    ins = parse_insights(data, date)
    if ins and insights is not None:
        insights.append(ins)
    print(f"  serpapi {date}: price insights {ins}")
    link = (data.get("search_metadata") or {}).get("google_flights_url")
    trips = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    print(f"  serpapi {date}: {len(trips)} raw results")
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
            "details": itinerary.dumps(itinerary.from_serpapi(f)),
            "link": link,
        })
    return out
