"""Itinerary details shared by all sources, stored as JSON in
observations.details, rendered in the daily email.

Schema (every key optional except dep):
  dep, arr          "YYYY-MM-DD HH:MM" local times at origin / destination
  duration_min      door-to-door minutes
  flight_no         "AC 2" (first flight)
  seller            agency selling the fare (Aviasales "gate", e.g. Trip.com)
  stops             [{"airport": "YYZ", "duration_min": 865, "overnight": bool}]
  legs              [{"from","to","dep","arr","airline","flight_no","duration_min"}]
"""
import datetime as dt
import json
import re

AIRPORTS = {
    "HND": "Tokyo Haneda", "NRT": "Tokyo Narita", "KIX": "Osaka Kansai",
    "ITM": "Osaka Itami", "NGO": "Nagoya", "FUK": "Fukuoka", "CTS": "Sapporo",
    "OKA": "Okinawa", "JFK": "New York JFK", "EWR": "Newark", "LGA": "New York LaGuardia",
    "ICN": "Seoul Incheon", "GMP": "Seoul Gimpo", "TPE": "Taipei", "HKG": "Hong Kong",
    "PEK": "Beijing", "PKX": "Beijing Daxing", "PVG": "Shanghai", "CAN": "Guangzhou",
    "MNL": "Manila", "SIN": "Singapore", "BKK": "Bangkok", "DOH": "Doha", "DXB": "Dubai",
    "IST": "Istanbul", "HEL": "Helsinki", "FRA": "Frankfurt", "MUC": "Munich",
    "CDG": "Paris CDG", "LHR": "London Heathrow", "AMS": "Amsterdam", "ZRH": "Zurich",
    "YYZ": "Toronto", "YVR": "Vancouver", "YUL": "Montreal", "YYC": "Calgary",
    "SEA": "Seattle", "SFO": "San Francisco", "LAX": "Los Angeles", "SJC": "San Jose",
    "ORD": "Chicago", "MDW": "Chicago Midway", "DTW": "Detroit", "MSP": "Minneapolis",
    "ATL": "Atlanta", "DFW": "Dallas", "IAH": "Houston", "DEN": "Denver",
    "IAD": "Washington Dulles", "BOS": "Boston", "PHL": "Philadelphia", "CLT": "Charlotte",
    "HNL": "Honolulu", "ANC": "Anchorage", "FLL": "Fort Lauderdale", "MIA": "Miami",
    "LAS": "Las Vegas", "PHX": "Phoenix", "SLC": "Salt Lake City", "GUM": "Guam",
}
AIRLINES = {
    "AC": "Air Canada", "KE": "Korean Air", "OZ": "Asiana", "YP": "Air Premia",
    "NH": "ANA", "JL": "Japan Airlines", "UA": "United", "DL": "Delta",
    "AA": "American", "BR": "EVA Air", "CI": "China Airlines", "CX": "Cathay Pacific",
    "MU": "China Eastern", "CA": "Air China", "CZ": "China Southern", "ZG": "ZIPAIR",
    "TG": "Thai", "SQ": "Singapore Airlines", "QR": "Qatar Airways", "EK": "Emirates",
    "TK": "Turkish Airlines", "AY": "Finnair", "LH": "Lufthansa", "AF": "Air France",
    "BA": "British Airways", "KL": "KLM", "LX": "Swiss", "WS": "WestJet",
    "AS": "Alaska", "HA": "Hawaiian", "B6": "JetBlue", "PR": "Philippine Airlines",
    "MM": "Peach", "GK": "Jetstar Japan", "7C": "Jeju Air", "TW": "T'way",
}


def airport(code):
    return f"{AIRPORTS[code]} ({code})" if code in AIRPORTS else (code or "?")


def airline(code):
    return AIRLINES.get(code, code) if code else None


def hm(minutes):
    if minutes is None:
        return "?"
    h, m = divmod(int(minutes), 60)
    return f"{h}h{m:02d}"


def dumps(d):
    return json.dumps(d, separators=(",", ":")) if d else None


def loads(s):
    try:
        return json.loads(s) if s else None
    except ValueError:
        return None


# ---------------------------------------------------------------- Aviasales

_T = re.compile(r"^([A-Z0-9]{2})(\d{10})(\d{10})(\d{6})((?:[A-Z]{3}){2,})$")


def from_aviasales(r):
    """Travelpayouts v3 row → details. The link's `t=` param encodes
    airline(2) + local dep ts(10) + local arr ts(10) + duration(6) + the
    airport chain (e.g. HNDYYZLGA) — undocumented, decoded 2026-12-07.
    duration - duration_to = total layover time."""
    d = {"dep": (r.get("departure_at") or "")[:16].replace("T", " ") or None,
         "duration_min": r.get("duration")}
    if r.get("airline") and r.get("flight_number"):
        d["flight_no"] = f"{r['airline']} {r['flight_number']}"
    if r.get("gate"):
        d["seller"] = r["gate"]
    m = re.search(r"[?&]t=([^_&]+)", r.get("link") or "")
    mt = _T.match(m.group(1)) if m else None
    if mt:
        arr = dt.datetime.fromtimestamp(int(mt.group(3)), dt.timezone.utc)
        d["arr"] = arr.strftime("%Y-%m-%d %H:%M")
        chain = [mt.group(5)[i:i + 3] for i in range(0, len(mt.group(5)), 3)]
        lay = (r["duration"] - r["duration_to"]) if r.get("duration") and r.get("duration_to") else None
        d["stops"] = [{"airport": a, "duration_min": lay if len(chain) == 3 else None}
                      for a in chain[1:-1]]
        if len(chain) > 3 and lay:
            d["stops_total_min"] = lay
    return d


# ---------------------------------------------------------------- SerpApi

def from_serpapi(f):
    legs = f.get("flights") or []
    d = {"dep": legs[0]["departure_airport"].get("time"),
         "arr": legs[-1]["arrival_airport"].get("time"),
         "duration_min": f.get("total_duration"),
         "legs": [{"from": l["departure_airport"].get("id"), "to": l["arrival_airport"].get("id"),
                   "dep": l["departure_airport"].get("time"), "arr": l["arrival_airport"].get("time"),
                   "airline": l.get("airline"), "flight_no": l.get("flight_number"),
                   "duration_min": l.get("duration")} for l in legs],
         "stops": [{"airport": s.get("id"), "duration_min": s.get("duration"),
                    "overnight": bool(s.get("overnight"))} for s in f.get("layovers") or []]}
    if legs and legs[0].get("flight_number"):
        d["flight_no"] = legs[0]["flight_number"]
    return d


# ---------------------------------------------------------------- fast-flights

def from_fast_flights(f):
    def ts(x):
        (y, mo, da), (h, mi) = x.date, x.time
        return f"{y:04d}-{mo:02d}-{da:02d} {h:02d}:{mi:02d}"
    legs = [{"from": s.from_airport.code, "to": s.to_airport.code,
             "dep": ts(s.departure), "arr": ts(s.arrival), "duration_min": s.duration}
            for s in f.flights]
    stops = []
    for a, b in zip(legs, legs[1:]):
        # both times are local to the connection airport (unless it changes)
        gap = (dt.datetime.fromisoformat(b["dep"]) - dt.datetime.fromisoformat(a["arr"]))
        stops.append({"airport": a["to"] if a["to"] == b["from"] else f"{a['to']}→{b['from']}",
                      "duration_min": int(gap.total_seconds() // 60),
                      "overnight": a["arr"][:10] != b["dep"][:10]})
    return {"dep": legs[0]["dep"], "arr": legs[-1]["arr"], "legs": legs, "stops": stops,
            "duration_min": sum(l["duration_min"] for l in legs) + sum(
                s["duration_min"] for s in stops if s["duration_min"] and s["duration_min"] > 0)}


# ---------------------------------------------------------------- rendering

def _time(ts):
    return ts[11:16] if ts and len(ts) >= 16 else "?"


def _day_shift(dep, arr):
    try:
        n = (dt.date.fromisoformat(arr[:10]) - dt.date.fromisoformat(dep[:10])).days
    except (TypeError, ValueError):
        return ""
    return f" (+{n} day{'s' if n > 1 else ''})" if n > 0 else ""


def lines(o):
    """Plain-text lines describing an offer's itinerary (no HTML)."""
    d = loads(o.get("details")) or {}
    org = o.get("origin_airport") or o.get("origin")
    dst = o.get("destination_airport") or o.get("destination")
    out = []
    if d.get("legs"):
        for i, leg in enumerate(d["legs"]):
            al = " · ".join(x for x in (leg.get("airline"), leg.get("flight_no")) if x)
            out.append(f"✈ {_time(leg['dep'])} {airport(leg['from'])} → "
                       f"{_time(leg['arr'])} {airport(leg['to'])}"
                       f"{_day_shift(leg['dep'], leg['arr'])} · {hm(leg.get('duration_min'))}"
                       + (f" · {al}" if al else ""))
            if i < len(d.get("stops") or []):
                s = d["stops"][i]
                out.append(f"⏸ Layover {airport(s['airport'])}: {hm(s.get('duration_min'))}"
                           + (" (overnight)" if s.get("overnight") else ""))
    else:
        dep, arr = d.get("dep"), d.get("arr")
        out.append(f"✈ Depart {_time(dep)} {airport(org)}"
                   + (f" → arrive {_time(arr)} {airport(dst)}{_day_shift(dep, arr)}" if arr
                      else f" → {airport(dst)}"))
        stops = d.get("stops") or []
        if stops:
            for s in stops:
                dur = s.get("duration_min")
                out.append(f"⏸ Stop {airport(s['airport'])}"
                           + (f": {hm(dur)} layover" if dur else ""))
            if d.get("stops_total_min"):
                out.append(f"⏸ Total layover time: {hm(d['stops_total_min'])}")
        elif o.get("transfers"):
            out.append(f"⏸ {o['transfers']} stop (airport not given by the source)")
        else:
            out.append("Direct flight")
    tail = []
    if d.get("duration_min"):
        tail.append(f"Total travel time {hm(d['duration_min'])}")
    if d.get("flight_no") and not d.get("legs"):
        tail.append(f"flight {d['flight_no']}")
    if d.get("seller"):
        tail.append(f"sold by {d['seller']}")
    if tail:
        out.append(" · ".join(tail))
    return out
