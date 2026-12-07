"""One-off diagnostic: which departure/arrival formats return results."""
import os, requests
V = [("full", "HND,NRT,KIX,ITM,NGO,FUK,CTS,OKA", "JFK,EWR,LGA"),
     ("main5", "HND,NRT,KIX,FUK,CTS", "JFK,EWR,LGA"),
     ("tokyo2", "HND,NRT", "JFK,EWR"),
     ("kgmid", "/m/07dfk", "/m/02_286")]
for name, dep, arr in V:
    d = requests.get("https://serpapi.com/search", params={
        "engine": "google_flights", "api_key": os.environ["SERPAPI_KEY"], "type": 2,
        "departure_id": dep, "arrival_id": arr, "outbound_date": "2027-02-17",
        "currency": "EUR", "hl": "en", "stops": 2}, timeout=90).json()
    trips = (d.get("best_flights") or []) + (d.get("other_flights") or [])
    ext = sorted({e for t in trips for e in t.get("extensions") or []} |
                 {e for t in trips for l in t.get("flights") or [] for e in l.get("extensions") or []})
    print(name, len(trips), "err:", d.get("error"), "min:", min([t["price"] for t in trips if t.get("price")], default=None))
    print("   ext:", ext[:15])
