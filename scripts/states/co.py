"""Colorado: the General Assembly's bill search, one regular session at a time (25 to a page)."""
import re, time, datetime as dt
from urllib.parse import quote
from common import fetch, classify, clean, day
from html_util import text
NAME = "Colorado"
URL = "https://leg.colorado.gov/bills/bill-search?sessions%5B%5D={s}&page={p}"


def one(y):
    sname = quote(f"{y} Regular Session")
    bills, seen = [], set()
    for p in range(1, 120):
        try:
            page = fetch(URL.format(s=sname, p=p), timeout=120).decode("utf-8", "replace")
        except Exception:
            break
        blocks = page.split('<div class="bill-result">')[1:]
        got = 0
        for b in blocks:
            m = re.search(r'href="/bills/([A-Z]+)(\d{2})-(\d+)"[^>]*>(.*?)</a>', b, re.S)
            if not m or not b.count(f"{y} Regular Session"):
                continue
            bid = f"{m.group(1)}{int(m.group(3))}"
            if bid in seen:
                continue
            seen.add(bid); got += 1
            la = re.search(r'LAST ACTION:\s*</span>(.*?)</div>', b, re.S)
            la = text(la.group(1)) if la else ""
            date, what = (la.split("|", 1) + [""])[:2] if "|" in la else ("", la)
            lt = re.search(r'LONG TITLE:\s*</span>(.*?)</p>', b, re.S)
            spons = [text(x) for x in re.findall(r'href="/legislators/[^"]+">(.*?)</a>', b)]
            subj = [text(x) for x in re.findall(r'<li class="p-0 border-0">(.*?)</li>', b)]
            origin = "H" if m.group(1).startswith("H") else "S"
            cat, status = classify([what.strip()])
            if re.search(r"governor signed|became law", what, re.I):
                cat, status = "law", "Became law"
            bills.append({"id": bid, "title": text(m.group(4)), "summary": text(lt.group(1)) if lt else "", "patron": spons[0] if spons else "", "sponsors": spons,
                          "origin": origin, "cat": cat, "status": status, "com": "", "last": what.strip(), "lastDate": day(date), "intro": "",
                          "subjects": subj, "url": f"https://leg.colorado.gov/bills/{m.group(1)}{m.group(2)}-{m.group(3)}"})
        if not got:
            break
        time.sleep(0.5)
    if not bills:
        return None
    return {"id": f"co{y}", "name": f"{y} Regular Session", "ends": f"{y}-06-15", "year": y, "source": URL.format(s=sname, p=1), "bills": bills}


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
