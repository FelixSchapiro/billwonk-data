"""New York: the Senate's Open Legislation API (v3), which covers both houses. Needs a free key, saved as the
NY_SENATE_API_KEY secret. Docs: https://legislation.nysenate.gov/static/docs/html/bills.html
The bill list's summaries carry each bill's status, milestones and actions (full bills per request were retired Dec 1, 2026),
so one session takes about 25 requests of 1,000 bills. Resolutions are left out. Limit: 10 requests a second, 4 at a time."""
import os, re, time, urllib.parse, datetime as dt
from common import fetch_json, clean, day

NAME = "New York"
API = "https://legislation.nysenate.gov/api/3/bills/{y}"
PAGE = 1000


def _ch(s):
    s = (s or "").upper()
    return "S" if s.startswith("SEN") else "H" if s.startswith("ASS") else ""


def _items(x):
    if isinstance(x, dict):
        x = x.get("items")
    if isinstance(x, dict):
        x = list(x.values())
    return x or []


def _page(y, offset, key):
    url = API.format(y=y) + "?" + urllib.parse.urlencode({"limit": PAGE, "offset": offset, "key": key})
    try:
        return fetch_json(url, timeout=300, tries=4)
    except Exception as e:  # never let the key reach a log through the address
        raise RuntimeError(f"New York API page {offset} failed: {type(e).__name__} {getattr(e, 'code', '')}".strip()) from None


def one(y, current, key):
    first = _page(y, 1, key)
    if not first or not first.get("success", True):
        return None
    total, rows, off = first.get("total") or 0, list(_items(first.get("result"))), (first.get("offsetEnd") or 0) + 1
    while off <= total:
        time.sleep(0.3)
        page = _page(y, off, key)
        got = _items(page.get("result"))
        if not got:
            break
        rows += got
        off = (page.get("offsetEnd") or off + len(got) - 1) + 1
    bills = []
    for r in rows:
        bt = r.get("billType") or {}
        num = (r.get("basePrintNo") or r.get("printNo") or "").upper()
        if bt.get("resolution") or not re.match(r"^[AS]\d{1,5}$", num):
            continue
        origin = "S" if num.startswith("S") else "H"
        st = r.get("status") or {}
        stype = (st.get("statusType") or "").upper()
        sdesc = clean(st.get("statusDesc")) or stype.replace("_", " ").title()
        miles = {(m.get("statusType") or "").upper() for m in _items(r.get("milestones"))} | {stype}
        passed = {c for c, k in (("S", "PASSED_SENATE"), ("H", "PASSED_ASSEMBLY")) if k in miles}
        acts = []
        for a in _items(r.get("actions")):
            d_ = day(a.get("date"))
            if d_:
                acts.append([d_, _ch(a.get("chamber")), clean(a.get("text"), 400)])
        acts.sort(key=lambda a: a[0], reverse=True)
        com = clean(st.get("committeeName"))
        if stype in ("SIGNED_BY_GOV", "ADOPTED", "POCKET_APPROVAL"):
            cat, status = "law", "Signed by the Governor" if stype != "ADOPTED" else "Adopted"
        elif "VETO" in stype:
            cat, status = "vetoed", "Vetoed"
        elif stype in ("STRICKEN", "LOST", "FAILED") or "STRICKEN" in stype:
            cat, status = "dead", sdesc
        elif stype == "SUBSTITUTED":
            cat, status = "dead", "Replaced by its companion bill"
        elif stype == "DELIVERED_TO_GOV":
            cat, status = "passed", "Delivered to the Governor"
        elif passed - {origin}:
            cat, status = "passed", "Passed both houses"
        elif origin in passed:
            cat, status = "crossed", f"Passed the {'Senate' if origin == 'S' else 'Assembly'}"
        elif "FLOOR" in stype:
            cat, status = "origin", sdesc
        else:
            cat, status = "filed", (f"In committee: {com}" if com else sdesc or "Introduced")
        sp = (r.get("sponsor") or {})
        mem = sp.get("member") or {}
        prime = clean(mem.get("fullName") or mem.get("shortName")) or ("Rules Committee" if sp.get("rules") else "Budget bill" if sp.get("budget") else "")
        session = r.get("session") or y
        bills.append({"id": num, "title": clean(r.get("title"), 300), "summary": clean(r.get("summary"), 3000),
                      "patron": prime, "sponsors": [prime] if prime else [], "origin": origin, "cat": cat, "status": status,
                      "com": com[:80] if cat == "filed" else "",
                      "last": acts[0][2] if acts else sdesc, "lastDate": acts[0][0] if acts else day(st.get("actionDate")) or "",
                      "intro": acts[-1][0] if acts else "", "actions": acts,
                      "url": f"https://www.nysenate.gov/legislation/bills/{session}/{num}"})
    if not bills:
        return None
    return {"id": f"ny{y}", "name": f"{y}-{str(y + 1)[2:]} Legislative Session", "ends": f"{y + 1}-12-31", "year": y,
            "source": "https://legislation.nysenate.gov", "bills": bills}


def build():
    key = os.environ.get("NY_SENATE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("NY_SENATE_API_KEY is not set")
    y = dt.date.today().year
    y -= (y - 1) % 2  # New York's two-year sessions start in odd years
    out = []
    while len(out) < 2 and y >= 2019:
        s = one(y, not out, key)
        if s and s["bills"]:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
