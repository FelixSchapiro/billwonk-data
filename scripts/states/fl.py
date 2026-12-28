"""Florida: the Senate's bill list for a session, which covers House and Senate bills (50 to a page)."""
import re, time, datetime as dt
from common import fetch, classify, clean, day
from html_util import rows, text
NAME = "Florida"
URL = "https://www.flsenate.gov/Session/Bills/{y}?chamber=both&searchOnlyCurrentVersion=True&isIncludeAmendments=False&isFirstReference=True&citationType=FL%20Statutes&pageNumber={p}"


def one(y):
    bills, seen = [], set()
    for p in range(1, 200):
        try:
            page = fetch(URL.format(y=y, p=p), timeout=120).decode("utf-8", "replace")
        except Exception:
            break
        got = 0
        for c in rows(page, "<tbody"):
            if len(c) < 4:
                continue
            m = re.search(rf'/Session/Bill/{y}/(\d+[A-Z]?)">\s*([A-Z]+)\s*(\d+)', c[0])
            if not m:
                continue
            bid = f"{m.group(2)}{int(m.group(3))}"
            if bid in seen:
                continue
            seen.add(bid); got += 1
            la = text(c[3]).replace("Last Action:", "").strip()
            dm = re.match(r"(\d{1,2}/\d{1,2}/\d{4})\s+([HS])?\s*(.*)", la)
            date, ch, what = (day(dm.group(1)), dm.group(2) or "", dm.group(3)) if dm else ("", "", la)
            origin = "H" if bid.startswith("H") else "S"
            cat, status = classify([what], bool(ch) and ch != origin)
            if re.search(r"chapter no\.|approved by governor", what, re.I):
                cat, status = "law", "Became law"
            bills.append({"id": bid, "title": text(c[1]), "patron": text(c[2]), "origin": origin, "cat": cat, "status": status, "com": "",
                          "last": what, "lastDate": date, "intro": "", "url": f"https://www.flsenate.gov/Session/Bill/{y}/{m.group(1)}"})
        if not got:
            break
        time.sleep(0.5)
    if not bills:
        return None
    return {"id": f"fl{y}", "name": f"{y} Regular Session", "ends": f"{y}-06-30", "year": y, "source": URL.format(y=y, p=1), "bills": bills}


def build():
    y = dt.date.today().year + 1
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y)
        if s and len(s["bills"]) > 20:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
