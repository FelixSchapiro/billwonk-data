"""Pennsylvania: the General Assembly's bill history XML export (zipped, one per session)."""
import io, re, zipfile, datetime as dt
import xml.etree.ElementTree as ET
from common import fetch, classify, clean, day, bill_id
NAME = "Pennsylvania"
URL = "https://www.palegis.us/data/file?documentType=BillHistoryData&session={y}_0"


def one(y):
    try:
        raw = fetch(URL.format(y=y), timeout=300)
        z = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        return None
    root = ET.fromstring(z.read(z.namelist()[0]))
    bills = []
    for b in root.iter("bill"):
        body = b.findtext("body") or ""
        typ = (b.find("type").text if b.find("type") is not None else "") or ""
        num = int(b.findtext("number") or 0)
        bid = f"{body}{'B' if typ == 'B' else 'R' if typ == 'R' else typ}{num}"
        if typ == "B":
            bid = f"{body}B{num}"
        elif typ == "R":
            bid = f"{body}R{num}"
        spons = [clean(s.text).title() for s in b.iter("sponsor") if s.text]
        acts = []
        for a in b.iter("action"):
            full = clean(a.findtext("fullAction") or f"{a.findtext('verb') or ''} {a.findtext('committee') or ''}")
            acts.append([day(a.findtext("date")), a.get("actionChamber") or "", full])
        acts.sort(key=lambda a: a[0], reverse=True)
        origin = body if body in ("H", "S") else ""
        other = any(a[1] and a[1] != origin for a in acts)
        cat, status = classify([a[2] for a in acts], other)
        if any(re.search(r"act no\.|approved by the governor", a[2], re.I) for a in acts):
            cat, status = "law", "Signed by the governor"
        com = next((clean(a.findtext("committee")) for a in sorted(b.iter("action"), key=lambda a: int(a.get("sequence") or 0), reverse=True) if a.findtext("committee")), "")
        btype = {"B": "bill", "R": "resolution"}.get(typ, "bill")
        bills.append({"id": bid, "title": clean(b.findtext("shortTitle"), 300), "summary": clean(b.findtext("shortTitle"), 3000),
                      "patron": spons[0] if spons else "", "sponsors": spons[:60], "origin": origin, "cat": cat, "status": status, "com": com.title(),
                      "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else "", "actions": acts,
                      "url": f"https://www.palegis.us/legislation/bills/{y}/{body.lower()}{typ.lower()}{num}"})
    return {"id": f"pa{y}", "name": f"{y}–{y + 1} Regular Session", "ends": f"{y + 1}-11-30", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2  # sessions start in odd years
    out = []
    while len(out) < 2 and y >= 2019:
        s = one(y)
        if s:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
