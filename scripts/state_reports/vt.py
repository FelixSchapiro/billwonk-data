"""Vermont: Legislative Reports submitted to the General Assembly, by biennium (JSON behind legislature.vermont.gov/reports-and-research)."""
from common import get_json, report, today

NAME = "Vermont"
BASE = "https://legislature.vermont.gov"
SOURCES = [("Vermont Legislature: Legislative Reports", f"{BASE}/reports-and-research/")]


def read(old, log):
    # The endpoint returns every report back to 2009, whichever session is named.
    y = today().year
    data = get_json(f"{BASE}/reports-and-research/loadReports/{y + (y % 2)}", timeout=240)
    items = data.get("data", []) if isinstance(data, dict) else data
    rows, seen = [], set()
    for r in items:
        rid = f"vt/{r.get('ID') or r.get('ReportID')}"
        if rid in seen:
            continue
        seen.add(rid)
        fn = (r.get("Filename") or "").lstrip("/")
        f = f"{BASE}/{fn}" if fn and not fn.startswith("http") else fn
        author = r.get("AgencySubmitting") or r.get("ReportAuthors") or ""
        rows.append(report(rid, r.get("ReportName"), r.get("ReportDate") or "", author, file=f,
                           summary=(f"Prepared by {r['ReportAuthors']}." if r.get("ReportAuthors") and r.get("ReportAuthors") != author else "")))
    log(f"vt: {len(rows)} reports")
    return rows
