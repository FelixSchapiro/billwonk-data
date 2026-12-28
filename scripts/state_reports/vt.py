"""Vermont: Legislative Reports submitted to the General Assembly, by biennium (JSON behind legislature.vermont.gov/reports-and-research)."""
from common import get_json, report, today

NAME = "Vermont"
BASE = "https://legislature.vermont.gov"
SOURCES = [("Vermont Legislature: Legislative Reports", f"{BASE}/reports-and-research/")]


def sessions():
    y = today().year
    cur = y + (y % 2)                       # 2025-26 is "2026"
    out = [str(s) for s in range(2010, cur + 3, 2)]
    return out + ["2018.1", "2021.1"]


def read(old, log):
    rows, seen = [], set()
    for s in sessions():
        try:
            data = get_json(f"{BASE}/reports-and-research/loadReports/{s}", timeout=180)
        except Exception as e:
            log(f"vt: session {s}: {e}")
            continue
        items = data.get("data", []) if isinstance(data, dict) else data
        for r in items:
            rid = f"vt/{r.get('ID') or r.get('ReportID')}"
            if rid in seen:
                continue
            seen.add(rid)
            fn = (r.get("Filename") or "").lstrip("/")
            f = f"{BASE}/{fn}" if fn and not fn.startswith("http") else fn
            author = r.get("AgencySubmitting") or r.get("ReportAuthors") or ""
            rows.append(report(rid, r.get("ReportName"), r.get("ReportDate") or "", author, url=f, file=f,
                               summary=(f"Prepared by {r['ReportAuthors']}." if r.get("ReportAuthors") and r.get("ReportAuthors") != author else "")))
        log(f"vt: session {s}: {len(items)} reports")
    return rows
