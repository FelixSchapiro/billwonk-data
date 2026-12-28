"""Oregon: the legislature's OData API (measures, sponsors and history in bulk)."""
from urllib.parse import quote
from common import fetch_json, classify, clean, day, bill_id
NAME = "Oregon"
API = "https://api.oregonlegislature.gov/odata/odataservice.svc/"


def all_rows(entity, session):
    flt = quote(f"SessionKey eq '{session}'")
    url = f"{API}{entity}?$filter={flt}&$format=json"
    out = []
    while url:
        d = fetch_json(url)
        out += d.get("value", [])
        nxt = d.get("odata.nextLink")
        url = (nxt if nxt.startswith("http") else API + nxt + "&$format=json") if nxt else None
        if len(out) > 200000:
            break
    return out


def one(key, name):
    ms = all_rows("Measures", key)
    if not ms:
        return None
    hist, spons = {}, {}
    for h in all_rows("MeasureHistoryActions", key):
        hist.setdefault(f"{h['MeasurePrefix']}{h['MeasureNumber']}", []).append(h)
    try:
        for s in all_rows("MeasureSponsors", key):
            spons.setdefault(f"{s.get('MeasurePrefix')}{s.get('MeasureNumber')}", []).append(s)
    except Exception:
        pass
    bills = []
    for m in ms:
        bid = bill_id(f"{m['MeasurePrefix']}{m['MeasureNumber']}")
        hs = sorted(hist.get(f"{m['MeasurePrefix']}{m['MeasureNumber']}", []), key=lambda h: h.get("ActionDate") or "", reverse=True)
        acts = [[day(h.get("ActionDate")), h.get("Chamber") or "", clean(h.get("ActionText"))] for h in hs]
        origin = "H" if bid.startswith("H") else "S"
        other = any(a[1] and a[1] != origin for a in acts)
        cat, status = classify([a[2] for a in acts] + [clean(m.get("CurrentLocation"))], other)
        if m.get("ChapterNumber"):
            cat, status = "law", f"Chapter {m['ChapterNumber']}"
        elif m.get("Vetoed"):
            cat, status = "vetoed", "Vetoed"
        sp = sorted(spons.get(f"{m['MeasurePrefix']}{m['MeasureNumber']}", []), key=lambda s: (s.get("SponsorLevel") != "Chief", s.get("PrintOrder") or 0))
        names = [clean(s.get("LegislatoreCode") or s.get("LegislatorCode") or s.get("CommitteeCode") or s.get("SponsorName")) for s in sp]
        names = [n for n in names if n]
        bills.append({"id": bid, "title": clean(m.get("RelatingTo") or m.get("CatchLine"), 300), "summary": clean(m.get("MeasureSummary"), 3000),
                      "patron": names[0] if names else clean(m.get("AtTheRequestOf")), "sponsors": names[:40], "origin": origin,
                      "cat": cat, "status": status, "com": clean(m.get("CurrentCommitteeCode")), "last": acts[0][2] if acts else clean(m.get("CurrentLocation")),
                      "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else day(m.get("CreatedDate")), "actions": acts,
                      "url": f"https://olis.oregonlegislature.gov/liz/{key}/Measures/Overview/{m['MeasurePrefix']}{m['MeasureNumber']}"})
    return {"id": f"or{key.lower()}", "name": name, "ends": f"{key[:4]}-08-31", "year": int(key[:4]), "source": API, "bills": bills}


def build():
    sess = fetch_json(API + "LegislativeSessions?$format=json")["value"]
    regular = sorted([s for s in sess if s["SessionKey"].endswith("R1")], key=lambda s: s["SessionKey"], reverse=True)
    out = []
    for s in regular:
        r = one(s["SessionKey"], clean(s.get("SessionName")) or s["SessionKey"])
        if r:
            out.append(r)
        if len(out) == 2:
            break
    if out:
        out[0]["current"] = True
    return out
