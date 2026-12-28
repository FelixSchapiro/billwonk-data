"""South Dakota: the legislature's JSON API (bill list per session, then sponsors and actions per bill)."""
from concurrent.futures import ThreadPoolExecutor
from common import fetch_json, classify, clean, day
NAME = "South Dakota"
API = "https://sdlegislature.gov/api/"


def detail(bid):
    out = {}
    try:
        out["bill"] = fetch_json(f"{API}Bills/{bid}", timeout=60)
    except Exception:
        pass
    try:
        out["log"] = fetch_json(f"{API}Bills/ActionLog/{bid}", timeout=60)
    except Exception:
        pass
    return out


def one(s):
    items = fetch_json(f"{API}Bills/Session/{s['SessionId']}", timeout=120)
    if not items:
        return None
    with ThreadPoolExecutor(6) as ex:
        dets = dict(zip([r["BillId"] for r in items], ex.map(detail, [r["BillId"] for r in items])))
    year = int(s["Year"])
    bills = []
    for r in items:
        d = dets.get(r["BillId"]) or {}
        bid = f"{r['BillType']}{int(r.get('BillNumberOnly') or r['BillNumber'])}"
        origin = "H" if r["BillType"].startswith("H") else "S"
        log = sorted(d.get("log") or [], key=lambda a: a.get("ActionDate") or "", reverse=True)
        acts = []
        for a in log:
            com = (a.get("AssignedCommittee") or {}).get("FullName") or ""
            txt = clean(f"{a.get('StatusText') or a.get('Description') or ''} {com}")
            if a.get("Vote"):
                v = a["Vote"]
                txt += f" ({v.get('Yeas', '')}-{v.get('Nays', '')})" if isinstance(v, dict) and v.get("Yeas") is not None else ""
            acts.append([day(a.get("ActionDate")), ((a.get("ActionCommittee") or {}).get("Body") or ""), txt])
        texts = [a[2] for a in acts]
        cat, status = classify(texts, any(a[1] and a[1] != origin for a in acts))
        if any("signed by the governor" in t.lower() or "delivered to the secretary of state" in t.lower() for t in texts):
            cat, status = "law", "Became law"
        sp = sorted((d.get("bill") or {}).get("BillSponsor") or [], key=lambda x: x.get("SponsorType") != "P")
        names = [clean(f"{(x.get('Member') or {}).get('FirstName', '')} {(x.get('Member') or {}).get('LastName', '')}") for x in sp]
        com = next((a[2] for a in acts if "referred" in a[2].lower()), "")
        bills.append({"id": bid, "title": clean(r.get("Title"), 300).capitalize(), "patron": names[0] if names else "", "sponsors": names[:40], "origin": origin,
                      "cat": cat, "status": status, "com": "", "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "",
                      "intro": day(r.get("Introduced")), "actions": acts,
                      "subjects": [clean(k.get("Keyword")) for k in (d.get("bill") or {}).get("Keywords") or []][:10],
                      "url": f"https://sdlegislature.gov/Session/Bill/{r['BillId']}"})
    return {"id": f"sd{year}", "name": f"{year} Session", "ends": f"{year}-04-15", "year": year, "source": f"{API}Bills/Session/{s['SessionId']}", "bills": bills}


def build():
    sessions = [s for s in fetch_json(API + "Sessions") if not s.get("SpecialSession")]
    sessions.sort(key=lambda s: int(s["Year"]), reverse=True)
    out = []
    for s in sessions[:3]:
        r = one(s)
        if r:
            out.append(r)
        if len(out) == 2:
            break
    if out:
        out[0]["current"] = True
    return out
