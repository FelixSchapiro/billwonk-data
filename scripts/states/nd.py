"""North Dakota: the Legislative Council's public JSON API (every bill with sponsors, full actions, roll calls and hearings).
Documented at https://ndlegis.gov/legislative-api-documentation."""
import re, datetime as dt
from common import fetch_json, clean, day
NAME = "North Dakota"
API = "https://ndlegis.gov/api/assembly/{n}-{y}/data/bills.json"


def _ch(s):
    return "H" if (s or "").startswith("House") else "S" if (s or "").startswith("Senate") else ""


def one(y, current):
    n = 69 + (y - 2025) // 2
    url = API.format(n=n, y=y)
    try:
        data = fetch_json(url, timeout=300)
    except Exception:
        return None
    bills, today = [], dt.date.today().isoformat()
    hearings = []
    items = data.get("bills") or []
    for r in (items.values() if isinstance(items, dict) else items):
        if "Regular" not in (r.get("session_name") or "Regular"):
            continue
        num = (r.get("name") or "").replace(" ", "")
        if not re.match(r"^[A-Z]{1,4}\d{1,5}$", num):
            continue
        origin = "H" if num.startswith("H") else "S"
        raw = [a for a in r.get("actions") or [] if day(a.get("date"))]
        acts = [[day(a.get("date")), _ch(a.get("chamber")), clean(a.get("description"), 400)] for a in raw]
        cats = [(a.get("category") or "") for a in raw]
        st = clean(r.get("current_status"))
        low = st.lower()
        resolution = not num.startswith(("HB", "SB"))
        passed_in = {a[1] for a, c in zip(acts, cats) if c == "Passed"}
        if low.startswith("governor signed"):
            cat, status = "law", st
        elif "veto" in low:
            cat, status = "vetoed", st
        elif low.startswith("failed") or low == "withdrawn":
            cat, status = "dead", st
        elif "Filed with Secretary of State" in cats:
            cat, status = ("law", "Adopted") if resolution else ("law", "Filed with the Secretary of State")
        elif passed_in - {origin, ""}:
            cat, status = "passed", "Passed both chambers"
        elif origin in passed_in:
            cat, status = "crossed", f"Passed the {'House' if origin == 'H' else 'Senate'}"
        else:
            cat, status = "filed", st or "Introduced"
        spons = r.get("sponsors") or []
        prime = next((clean(s.get("name")) for s in spons if s.get("primary")), clean(spons[0].get("name")) if spons else "")
        com = ""
        for t in reversed([a[2] for a in acts]):
            m = re.search(r"referred (?:to )?(.+?)(?: Committee)?$", t)
            if m:
                com = m.group(1)
                break
        votes = []
        for a in raw:
            rc = a.get("roll_call") or {}
            if rc.get("id"):
                votes.append([day(rc.get("date")), _ch(rc.get("chamber")), f"{rc.get('chamber') or ''} floor: {clean(rc.get('description'))}".strip(),
                              rc.get("total_yeas"), rc.get("total_nays"), rc.get("total_absent"), "Passed" if rc.get("passed") else "Failed", ""])
        hs = []
        for h in r.get("hearings") or []:
            d_ = day(h.get("date"))
            tm = (h.get("date") or "")[11:16]
            tm = "" if tm in ("23:59", "00:00") else tm
            comm = clean((h.get("committee") or {}).get("name"))
            if d_:
                hs.append([d_, comm or clean(h.get("description")), tm, ""])
                if d_ >= today:
                    hearings.append({"date": d_, "time": tm, "committee": comm, "room": "", "bills": [num]})
        acts.sort(key=lambda a: a[0], reverse=True)
        bills.append({"id": num, "title": clean(r.get("summary") or r.get("title"), 300), "summary": clean(r.get("title"), 3000) if r.get("summary") else "",
                      "patron": prime, "sponsors": [clean(s.get("name")) for s in spons if s.get("name")][:40],
                      "origin": origin, "cat": cat, "status": status, "com": com[:80] if cat == "filed" else "",
                      "last": clean(r.get("last_action")) or (acts[0][2] if acts else ""), "lastDate": acts[0][0] if acts else "",
                      "intro": acts[-1][0] if acts else "", "actions": acts, "votes": votes, "hearings": hs,
                      "url": r.get("url") or ""})
    if not bills:
        return None
    return {"id": f"nd{y}", "name": f"{y} Regular Session ({n}th Assembly)", "ends": f"{y}-05-31", "year": y, "source": url, "bills": bills,
            **({"hearings": hearings} if current else {})}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    while len(out) < 2 and y >= 2021:
        s = one(y, not out)
        if s and s["bills"]:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
