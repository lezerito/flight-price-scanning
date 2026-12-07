"""Google Flights via the unofficial `fast-flights` library (free, no key).

Live prices (not a cache), one query per (origin, exact date). City codes
work on both ends (TYO, OSA, SPK, NYC...). With `checked_bags=1` Google adds
its estimated checked-bag fee into the displayed price, so every fare from
this source is a "with 1 checked bag" price.

Unofficial scraper of google.com: may break on a Google change or get
blocked from datacenter IPs. Verified live 2026-12-06 (fast-flights 3.1.0):
~1.3s/query, ~5-10 results per query, first request occasionally returns an
unparseable page → retried.
"""
import time

import itinerary
from fast_flights import FlightQuery, create_query, get_flights


def one_way_prices(origin, destination, date, currency="EUR", max_stops=1,
                   checked_bags=1, retries=3):
    q = create_query(
        flights=[FlightQuery(date=date, from_airport=origin, to_airport=destination)],
        seat="economy", trip="one-way", currency=currency, language="en",
        max_stops=max_stops, checked_bags=checked_bags)
    last = None
    for attempt in range(retries):
        try:
            results = get_flights(q)
            break
        except Exception as e:  # unparseable/consent page, network blip
            last = e
            time.sleep(2 * (attempt + 1))
    else:
        raise RuntimeError(f"google flights failed after {retries} tries: {last}")
    link = q.url()
    bag = f"{checked_bags} pc, fee incl. in price" if checked_bags else None
    out = []
    for f in results:
        if not f.flights or not f.price:
            continue
        first, last_leg = f.flights[0], f.flights[-1]
        y, m, d = first.departure.date
        out.append({
            "depart_date": f"{y:04d}-{m:02d}-{d:02d}",
            "price_eur": float(f.price),
            "airline": " + ".join(dict.fromkeys(f.airlines)) or None,
            "origin_airport": first.from_airport.code,
            "destination_airport": last_leg.to_airport.code,
            "transfers": len(f.flights) - 1,
            "baggage": bag,
            "details": itinerary.dumps(itinerary.from_fast_flights(f)),
            "link": link,
        })
    return out
