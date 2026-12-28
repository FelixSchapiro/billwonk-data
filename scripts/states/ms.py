"""Mississippi: the legislature's XML report of all measures."""
import xml.etree.ElementTree as ET, re, datetime as dt
from common import fetch, classify, clean, bill_id
NAME = "Mississippi"
URL = "https://billstatus.ls.state.ms.us/{y}/pdf/all_measures/allmsrs.xml"


def one(y):
    try:
        raw = fetch(URL.format(y=y))
    except Exception:
        return None
    raw = re.sub(rb"<!DOCTYPE[^>]*>", b"", raw)
    root = ET.fromstring(raw)
    bills = []
    for g in root.iter("MSRGROUP"):
        m = clean(g.findtext("MEASURE"))
        if not m:
            continue
        bid = bill_id(m)
        act = clean(g.findtext("ACTION"))
        mm = re.match(r"(\d{2})/(\d{2})\s+(.*)", act)
        date, text = (f"{y}-{mm.group(1)}-{mm.group(2)}", mm.group(3)) if mm else ("", act)
        ch = "H" if text.startswith("(H)") else "S" if text.startswith("(S)") else ""
        origin = "H" if bid.startswith("H") else "S"
        cat, status = classify([text], bool(ch) and ch != origin)
        hist = g.findtext("ACTIONLINK") or ""
        bills.append({"id": bid, "title": clean(g.findtext("SHORTTITLE"), 300), "patron": clean(g.findtext("AUTHOR")),
                      "origin": origin, "cat": cat, "status": status, "com": "", "last": text, "lastDate": date, "intro": "",
                      "url": f"https://billstatus.ls.state.ms.us/{y}/pdf/history/{hist.split('/history/')[-1]}" if "/history/" in hist else ""})
    return {"id": f"ms{y}", "name": f"{y} Regular Session", "ends": f"{y}-05-31", "year": y, "source": URL.format(y=y), "bills": bills}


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
