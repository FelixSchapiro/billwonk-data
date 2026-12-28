"""Idaho: the legislature's one-page list of every bill in a session, with where each one stands."""
import re, datetime as dt
from common import fetch, classify, clean
from html_util import text
NAME = "Idaho"
URL = "https://legislature.idaho.gov/sessioninfo/{y}/legislation/"


def one(y):
    try:
        page = fetch(URL.format(y=y), timeout=180).decode("utf-8", "replace")
    except Exception:
        return None
    bills = []
    for m in re.finditer(r'<tr id="bill([A-Z]+)(\d+)"[^>]*>(.*?)</tr>', page, re.S):
        pre, num, row = m.group(1), int(m.group(2)), m.group(3)
        cells = [text(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 4:
            continue
        bid = f"{pre}{num}"
        title, loc = cells[1], cells[3].replace("+", "").strip()
        origin = "H" if pre.startswith("H") else "S"
        low = loc.lower()
        if low.startswith("law"):
            cat, status = "law", "Became law"
        elif "veto" in low:
            cat, status = "vetoed", "Vetoed"
        elif low.startswith("adopted"):
            cat, status = "passed", "Adopted"
        else:
            other = loc.startswith("S ") if origin == "H" else loc.startswith("H ")
            cat, status = classify([loc], other)
            if cat == "filed" and loc:
                status = f"In committee ({loc})" if re.match(r"[HS] [A-Za-z/&]+$", loc) else loc
        bills.append({"id": bid, "title": title, "patron": "", "origin": origin, "cat": cat, "status": status, "com": loc if cat == "filed" else "",
                      "last": loc, "lastDate": "", "intro": "", "url": f"https://legislature.idaho.gov/sessioninfo/{y}/legislation/{pre}{num:04d}"})
    if not bills:
        return None
    return {"id": f"id{y}", "name": f"{y} Regular Session", "ends": f"{y}-05-15", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y)
        if s and len(s["bills"]) > 5:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
