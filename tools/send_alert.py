"""Daily email via Gmail SMTP (app password): deals (if any) + recap of the
current best fares for every active watch. Sent every day, deal or not, so
silence means something broke.

MAIL_TO may hold several comma-separated addresses.
If GMAIL_ADDRESS / GMAIL_APP_PASSWORD / MAIL_TO are not set, prints a summary
and writes the HTML to .tmp/last_email.html instead of sending — the pipeline
never fails on missing mail config.
"""
import html as h
import os
import smtplib
import sys
from email.mime.text import MIMEText

sys.path.insert(0, os.path.dirname(__file__))
import itinerary  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
PREVIEW = os.path.join(ROOT, ".tmp", "last_email.html")

CELL = "padding:6px 8px;border-bottom:1px solid #eee;text-align:left"
GREEN, MUTED, AMBER = "#0a7d32", "#777", "#9a6700"
SOURCE_LABEL = {"travelpayouts": "Aviasales", "google_flights": "Google Flights (Mac)",
                "serpapi": "Google (SerpApi)", "mock": "mock"}


def eur(v):
    return f"€{v:,.0f}"


def nice_date(iso):
    import datetime as dt
    return dt.date.fromisoformat(iso).strftime("%a %b %d")


def stops(n):
    if n is None:
        return "?"
    return "direct" if n == 0 else f"{n} stop" + ("s" if n > 1 else "")


def bag(b):
    if b is None:
        return f"<span style='color:{MUTED}'>unknown</span>"
    if "fee incl" in b:
        return f"<span style='color:{GREEN}'>✓ 1 bag, fee in price</span>"
    if b == "none":
        return f"<span style='color:{AMBER}'>not incl. — add at booking</span>"
    return f"<span style='color:{GREEN}'>✓ {h.escape(b)}</span>"


def route(o):
    return f"{o.get('origin_airport') or o['origin']} → {o.get('destination_airport') or o['destination']}"


def airline_name(o):
    a = o.get("airline")
    return itinerary.airline(a) if a and len(a) == 2 else (a or "n/a")


def itinerary_html(o):
    return "".join(f"<div style='margin:2px 0'>{h.escape(l)}</div>"
                   for l in itinerary.lines(o))


def offer_card(o, n=None):
    head = f"{n}. " if n else ""
    return f"""
    <div style="border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:8px 0;font-size:14px">
      <div style="font-size:16px"><b>{head}{eur(o['price_eur'])}</b> · {nice_date(o['depart_date'])}
        · {h.escape(airline_name(o))} · {stops(o.get('transfers'))}</div>
      <div style="color:#222;margin:6px 0 4px;line-height:1.5">{itinerary_html(o)}</div>
      <div style="font-size:13px">Checked bag: {bag(o.get('baggage'))}
        <span style="color:{MUTED}"> · source {SOURCE_LABEL.get(o.get('source'), o.get('source') or '')}
        · <a href="{h.escape(o['deep_link'] or '#')}" style="color:{MUTED}">booking link</a></span></div>
    </div>"""


def offer_list(offers):
    return "".join(offer_card(o, i + 1) for i, o in enumerate(offers))


def deal_block(d):
    pct = d.get("pct_below_median")
    if not d.get("baseline_median"):
        vs = "no baseline yet"
    elif pct >= 0:
        vs = f"{pct}% below recent median ({eur(d['baseline_median'])})"
    else:
        vs = f"{-pct}% above recent median ({eur(d['baseline_median'])})"
    return f"""
    <div style="border:2px solid {GREEN};border-radius:8px;padding:14px;margin:10px 0">
      <div style="font-size:18px;font-weight:bold">🔥 {h.escape(d['watch'])}: {eur(d['price_eur'])}</div>
      <div style="color:{GREEN};margin:4px 0">{h.escape(d['reason'])} — {vs}</div>
      {offer_card(d)}
    </div>"""


def recap_block(r):
    if not r["offers"]:
        return f"""<h3 style="margin:18px 0 4px">{h.escape(r['watch'])}</h3>
        <p style="color:{MUTED}">No cached fare in the {h.escape(r['window'])} window today
        (normal while departure is still far — coverage grows as it approaches).</p>"""
    best = r["offers"][0]
    trend = []
    if r["previous"]:
        diff = best["price_eur"] - r["previous"]["price"]
        if abs(diff) < 1:
            trend.append(f"same as last scan ({r['previous']['date']})")
        else:
            arrow, col = ("▼", GREEN) if diff < 0 else ("▲", "#c0392b")
            trend.append(f"<span style='color:{col}'>{arrow} {eur(abs(diff))}</span> "
                         f"vs last scan ({r['previous']['date']})")
    if r["median"]:
        trend.append(f"30-day median {eur(r['median'])}")
    else:
        trend.append(f"baseline building ({r['history_days']} day"
                     f"{'' if r['history_days'] == 1 else 's'} so far)")
    stops_note = (f" · max {r['max_transfers']} stop" if r["max_transfers"] is not None else "")
    gv = google_block(r.get("google") or [], best)
    return f"""<h3 style="margin:18px 0 2px">{h.escape(r['watch'])}</h3>
      <div style="color:{MUTED};font-size:13px">Departures {h.escape(r['window'])}{stops_note}
        · {r['n_fares']} fares today ({', '.join(f"{SOURCE_LABEL.get(k, k)} {v}" for k, v in r.get('by_source', {}).items()) or 'none'})</div>
      <div style="font-size:26px;font-weight:bold;margin:6px 0 0">{eur(best['price_eur'])}</div>
      <div style="font-size:13px;margin-bottom:8px">{' · '.join(trend)}</div>
      {gv}
      {offer_list(r['offers'])}"""


LEVEL = {"low": ("low", GREEN), "typical": ("typical", MUTED), "high": ("high", "#c0392b")}


def google_block(verdicts, best):
    """Google's own opinion (SerpApi price_insights) for the dates searched
    today: is the price low / typical / high, and what is the usual range."""
    if not verdicts:
        return ""
    rows = []
    for v in verdicts:
        lvl, col = LEVEL.get(v.get("price_level"), (v.get("price_level") or "?", MUTED))
        rng = (f"usual {eur(v['typical_low'])}–{eur(v['typical_high'])}"
               if v.get("typical_low") and v.get("typical_high") else "")
        low = f"cheapest {eur(v['lowest_price'])}" if v.get("lowest_price") else ""
        mark = " ◀ today's best" if v["depart_date"] == best["depart_date"] else ""
        rows.append(f"<div>{nice_date(v['depart_date'])}: <b style='color:{col}'>{h.escape(lvl)}</b>"
                    f" <span style='color:{MUTED}'>{' · '.join(x for x in (low, rng) if x)}{mark}</span></div>")
    return (f"<div style='font-size:13px;background:#f6f8fa;border-radius:6px;padding:8px 10px;"
            f"margin:4px 0 8px'><b>Google's price verdict</b> (dates searched today)"
            f"{''.join(rows)}</div>")


def health_block(hl):
    """Which source delivered what today — so an empty source is visible."""
    if not hl:
        return ""
    items = "".join(
        f"<li>{'✅' if x['ok'] else '⚠️'} <b>{SOURCE_LABEL.get(x['source'], x['source'])}</b>: "
        f"{h.escape(x['text'])}</li>" for x in hl)
    return (f"<h3 style='margin:22px 0 4px'>Sources today</h3>"
            f"<ul style='font-size:13px;padding-left:18px;margin:4px 0'>{items}</ul>")


def render(deals, recaps, today, dashboard_url=None, errors=(), hl=()):
    parts = ["<html><body style='font-family:sans-serif;max-width:760px'>"]
    if deals:
        parts.append("<h2>✈️ Flight deal alert</h2>")
        parts += [deal_block(d) for d in deals]
    parts.append(f"<h2 style='margin-top:22px'>Daily recap — {today}</h2>")
    parts += [recap_block(r) for r in recaps] or [
        f"<p style='color:{MUTED}'>No active watches (all windows passed).</p>"]
    parts.append(health_block(hl))
    if errors:
        parts.append(f"<p style='color:#c0392b'>⚠️ {len(errors)} API error(s) during the "
                     f"scan: {h.escape('; '.join(errors)[:600])}</p>")
    foot = ("flight-price-scanning · prices in EUR from Aviasales (cache ~48h), Google Flights "
            "(scanned from the Mac, incl. 1 checked-bag fee), SerpApi — verify before booking")
    if dashboard_url:
        foot += f" · <a href='{dashboard_url}'>dashboard</a>"
    parts.append(f"<p style='color:#999;font-size:12px;margin-top:20px'>{foot}</p></body></html>")
    return "".join(parts)


def subject(deals, recaps):
    if deals:
        d = deals[0]
        return (f"🔥 Flight deal: {d['watch']} {eur(d['price_eur'])} "
                f"({nice_date(d['depart_date'])})")
    bits = [f"{r['watch']} best {eur(r['offers'][0]['price_eur'])}"
            for r in recaps if r["offers"]]
    return "✈️ Daily flights: " + (" | ".join(bits) if bits else "no fares cached yet")


def recipients():
    raw = os.environ.get("MAIL_TO") or os.environ.get("GMAIL_ADDRESS") or ""
    return [a.strip() for a in raw.split(",") if a.strip()]


def send(deals, recaps, today, dashboard_url=None, errors=(), hl=()):
    """Returns True when the email was actually sent."""
    subj = subject(deals, recaps)
    body = render(deals, recaps, today, dashboard_url, errors, hl)
    addr = os.environ.get("GMAIL_ADDRESS")
    # Google shows app passwords with spaces; SMTP wants them without.
    pwd = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    to = recipients()
    if not (addr and pwd and to):
        os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
        with open(PREVIEW, "w") as f:
            f.write(body)
        print(f"mail not configured — would have sent: {subj}")
        print(f"  preview: {os.path.abspath(PREVIEW)}")
        return False
    msg = MIMEText(body, "html")
    msg["Subject"] = subj
    msg["From"] = addr
    msg["To"] = ", ".join(to)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(addr, pwd)
        s.sendmail(addr, to, msg.as_string())
    print(f"email sent to {len(to)} recipient(s): {subj}")
    return True
