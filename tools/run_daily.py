"""Daily orchestrator: scan -> detect deals -> daily email -> rebuild dashboard.

This is what GitHub Actions runs. Each step is fault-isolated: a mail failure
never loses scan data.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import db
import detect_deals
import scan
import send_alert


def main():
    cfg = scan.load_config()
    today = dt.date.today().isoformat()
    mock = os.environ.get("MOCK_SCAN") == "1" or "--mock" in sys.argv
    if not mock and not os.environ.get("TRAVELPAYOUTS_TOKEN"):
        print("TRAVELPAYOUTS_TOKEN not set — add the Travelpayouts secret "
              "(see README) or run with --mock. Nothing scanned.")
        return

    errors = []
    conn = db.connect()
    with conn:
        if mock:
            print(f"[1/4] mock scan: {scan.scan_mock(conn, cfg, today)} observations")
        else:
            counts, errors = scan.scan_all(conn, cfg, today)
            print(f"[1/4] scan: {counts}, {len(errors)} errors")

    with conn:
        deals = detect_deals.detect(conn, cfg, today)
        recaps = detect_deals.recap(conn, cfg, today)
    print(f"[2/4] deals detected: {len(deals)}")
    if deals:
        print(json.dumps(deals, indent=2))

    try:
        if os.environ.get("SKIP_EMAIL") == "true":
            raise RuntimeError("SKIP_EMAIL=true (manual test run), not sending")
        sent = send_alert.send(deals, recaps, today, cfg.get("dashboard_url"), errors)
        if sent and deals:
            with conn:
                conn.executemany("UPDATE deals SET emailed=1 WHERE id=?",
                                 [(d["deal_id"],) for d in deals])
        print("[3/4] daily email done")
    except Exception as e:
        print(f"[3/4] email failed (non-fatal): {e}")
    conn.close()

    import build_dashboard
    build_dashboard.main()
    print("[4/4] dashboard rebuilt")


if __name__ == "__main__":
    main()
