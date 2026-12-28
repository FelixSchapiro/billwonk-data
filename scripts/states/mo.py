"""Missouri: the House's XML bill list and per-bill XML (House bills only for now)."""
import re, datetime as dt
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from common import fetch, classify, clean, day, bill_id
NAME = "Missouri"
LIST = "https://documents.house.mo.gov/xml/{c}-BillList.xml"


def get(url):
    try:
        return ET.fromstring(fetch(url, timeout=60))
    except Exception:
        return None


def one(y):
    code = f"{str(y)[2:]}1"
    root = get(LIST.format(c=code))
    if root is None:
        return None
    links = [clean(b.findtext("BillXMLLink")) for b in root.iter("BillXML") if b.findtext("BillXMLLink")]
    if not links:
        return None
    with ThreadPoolExecutor(6) as ex:
        docs = list(ex.map(get, links))
    bills = []
    for doc in docs:
        if doc is None:
            continue
        b = doc.find("BillInformation")
        if b is None:
            continue
        bid = bill_id(b.findtext("BillNumber"))
        acts = []
        for a in b.iter("Action"):
            d = clean(a.findtext("Description"))
            ch = "H" if d.endswith("(H)") else "S" if d.endswith("(S)") else ""
            acts.append([day(a.findtext("PubDate")), ch, re.sub(r"\s*\([HS]\)$", "", d)])
        acts.sort(key=lambda a: a[0], reverse=True)
        lastraw = clean(b.findtext("LastAction"))
        cat, status = classify([a[2] for a in acts] or [lastraw], any(a[1] == "S" for a in acts))
        spons = [clean(s.findtext("FullName")) for s in b.iter("Sponsor") if s.findtext("FullName")]
        subj = [clean(s.findtext("SubjectName")).title() for s in b.iter("SubjectIndex")]
        bills.append({"id": bid, "title": clean(b.findtext("Title/ShortTitle"), 300).capitalize(), "summary": clean(b.findtext("Title/LongTitle"), 3000),
                      "patron": spons[0] if spons else "", "sponsors": spons, "origin": "H", "cat": cat, "status": status, "com": "",
                      "last": acts[0][2] if acts else lastraw, "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else "",
                      "actions": acts, "subjects": subj[:8], "url": f"https://house.mo.gov/bill.aspx?bill={bid}&year={y}&code=R"})
    return {"id": f"mo{y}", "name": f"{y} Regular Session (House bills)", "ends": f"{y}-07-15", "year": y, "source": LIST.format(c=code), "bills": bills}


def build():
    y = dt.date.today().year + 1
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y)
        if s:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
