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
from email.mime.text import MIMEText

ROOT = os.path.join(os.path.dirname(__file__), "..")
PREVIEW = os.path.join(ROOT, ".tmp", "last_email.html")

CELL = "padding:6px 8px;border-bottom:1px solid #eee;text-align:left"
GREEN, MUTED, AMBER = "#0a7d32", "#777", "#9a6700"
SOURCE_LABEL = {"travelpayouts": "Aviasales", "google_flights": "Google Flights",
                "serpapi": "Google (SerpApi)", "duffel": "Duffel", "mock": "mock"}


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


def offer_table(offers):
    head = "".join(f"<th style='{CELL};color:{MUTED};font-weight:normal'>{c}</th>"
                   for c in ("Depart", "Route", "Airline", "Stops", "Checked bag", "Price", "Source", ""))
    rows = "".join(f"""<tr>
      <td style='{CELL}'>{nice_date(o['depart_date'])}</td>
      <td style='{CELL}'>{route(o)}</td>
      <td style='{CELL}'>{h.escape(o.get('airline') or 'n/a')}</td>
      <td style='{CELL}'>{stops(o.get('transfers'))}</td>
      <td style='{CELL}'>{bag(o.get('baggage'))}</td>
      <td style='{CELL}'><b>{eur(o['price_eur'])}</b></td>
      <td style='{CELL};color:{MUTED};font-size:12px'>{SOURCE_LABEL.get(o.get('source'), o.get('source') or '')}</td>
      <td style='{CELL}'><a href="{h.escape(o['deep_link'] or '#')}">open →</a></td>
    </tr>""" for o in offers)
    return (f"<table style='border-collapse:collapse;font-size:14px;width:100%'>"
            f"<tr>{head}</tr>{rows}</table>")


def deal_block(d):
    vs = (f"{d['pct_below_median']}% below recent median ({eur(d['baseline_median'])})"
          if d.get("baseline_median") else "no baseline yet")
    return f"""
    <div style="border:2px solid {GREEN};border-radius:8px;padding:14px;margin:10px 0">
      <div style="font-size:18px;font-weight:bold">🔥 {h.escape(d['watch'])}: {eur(d['price_eur'])}</div>
      <div style="color:#333;margin:4px 0">{nice_date(d['depart_date'])} · {route(d)}
        · {h.escape(d.get('airline') or 'n/a')} · {stops(d.get('transfers'))}
        · checked bag: {bag(d.get('baggage'))}</div>
      <div style="color:{GREEN};margin:4px 0">{h.escape(d['reason'])} — {vs}</div>
      <a href="{h.escape(d['deep_link'] or '#')}">Open offer ({SOURCE_LABEL.get(d.get('source'), d.get('source'))}) →</a>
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
        trend.append(f"baseline building ({r['history_days']} days so far)")
    stops_note = (f" · max {r['max_transfers']} stop" if r["max_transfers"] is not None else "")
    return f"""<h3 style="margin:18px 0 2px">{h.escape(r['watch'])}</h3>
      <div style="color:{MUTED};font-size:13px">Departures {h.escape(r['window'])}{stops_note}
        · {r['n_fares']} fares today ({', '.join(f"{SOURCE_LABEL.get(k, k)} {v}" for k, v in r.get('by_source', {}).items()) or 'none'})</div>
      <div style="font-size:26px;font-weight:bold;margin:6px 0 0">{eur(best['price_eur'])}</div>
      <div style="font-size:13px;margin-bottom:8px">{' · '.join(trend)}</div>
      {offer_table(r['offers'])}"""


def render(deals, recaps, today, dashboard_url=None, errors=()):
    parts = ["<html><body style='font-family:sans-serif;max-width:760px'>"]
    if deals:
        parts.append("<h2>✈️ Flight deal alert</h2>")
        parts += [deal_block(d) for d in deals]
    parts.append(f"<h2 style='margin-top:22px'>Daily recap — {today}</h2>")
    parts += [recap_block(r) for r in recaps] or [
        f"<p style='color:{MUTED}'>No active watches (all windows passed).</p>"]
    if errors:
        parts.append(f"<p style='color:#c0392b'>⚠️ {len(errors)} API error(s) during the "
                     f"scan: {h.escape('; '.join(errors)[:600])}</p>")
    foot = ("flight-price-scanning · prices in EUR from Aviasales (cache ~48h), Google Flights "
            "(live, incl. 1 checked-bag fee), SerpApi, Duffel — verify before booking")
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


def send(deals, recaps, today, dashboard_url=None, errors=()):
    """Returns True when the email was actually sent."""
    subj = subject(deals, recaps)
    body = render(deals, recaps, today, dashboard_url, errors)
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
