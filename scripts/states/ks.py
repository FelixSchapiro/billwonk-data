"""Kansas: the legislature's own JSON API (current two-year session)."""
from common import fetch_json, classify, clean, day, bill_id
NAME = "Kansas"
API = "https://www.kslegislature.gov/li/api/v13/rev-1/bill_status/"


def build():
    data = fetch_json(API)["content"]
    bills = []
    years = []
    for r in data:
        hist = sorted(r.get("HISTORY") or [], key=lambda h: h.get("occurred_datetime") or "", reverse=True)
        texts = [clean(h.get("status")) for h in hist]
        acts = [[day(h.get("session_date") or h.get("occurred_datetime")), "H" if h.get("chamber") == "House" else "S",
                 clean(f"{h.get('status', '')} {', '.join(h.get('committee_names') or [])}")] for h in hist]
        bid = bill_id(r.get("BILLNO"))
        origin = "H" if bid.startswith("H") else "S"
        other = any(h.get("chamber") and (h["chamber"] == "Senate") == (origin == "H") for h in hist)
        cat, status = classify(texts, other)
        if r.get("STATUS") == "dead" and cat not in ("law", "vetoed"):
            cat, status = "dead", "Died"
        com = next((h["committee_names"][-1] for h in hist if h.get("committee_names")), "")
        intro = acts[-1][0] if acts else ""
        if intro:
            years.append(int(intro[:4]))
        spons = r.get("SPONSOR_NAMES") or r.get("ORIGINAL_SPONSOR") or []
        bills.append({"id": bid, "title": clean(r.get("SHORTTITLE") or r.get("LONGTITLE"), 300), "summary": clean(r.get("LONGTITLE"), 3000),
                      "patron": clean(spons[0]).replace("Representative ", "Rep. ").replace("Senator ", "Sen.") if spons else "",
                      "sponsors": spons, "origin": origin, "cat": cat, "status": status, "com": com,
                      "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "", "intro": intro, "actions": acts})
    start = min(years) if years else 2025
    start -= (start - 1) % 2  # Kansas sessions run odd year to even year
    for b in bills:
        b["url"] = f"https://www.kslegislature.gov/li_{start + 1}/b{start}_{str(start + 1)[2:]}/measures/{b['id'].lower()}/"
    return [{"id": f"ks{start}", "name": f"{start}–{start + 1} Session", "ends": f"{start + 1}-06-30", "year": start, "source": API, "bills": bills, "current": True}]
