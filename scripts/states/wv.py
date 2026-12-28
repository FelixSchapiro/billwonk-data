"""West Virginia: the legislature's All Bills status page for a regular session (one page, server rendered)."""
import re, datetime as dt
from common import fetch, classify, clean, day
from html_util import rows, text
NAME = "West Virginia"
URL = "https://www.wvlegislature.gov/Bill_Status/Bills_all_bills.cfm?year={y}&sessiontype=RS&btype=bill"


VOTES = "https://www.wvlegislature.gov/Bill_Status/votes.cfm?year={y}&sessiontype=RS&btype=bill"


def roll_calls(y):
    """Every floor roll call of the session from one page: bill, date, outcome and a link to the tally."""
    try:
        page = fetch(VOTES.format(y=y), timeout=180).decode("utf-8", "replace")
    except Exception:
        return {}
    out = {}
    for c in rows(page):
        if len(c) < 4:
            continue
        m = re.search(r">\s*([HS]B)\s*(\d+)\s*<", c[0])
        v = re.search(r'href="([^"]+\.pdf)"[^>]*>(.*?)</a>', c[3], re.S)
        if not m or not v:
            continue
        what = text(v.group(2))
        res = re.sub(r"\s*\(Roll No\. \d+\)", "", what)
        ch = "H" if "/house/" in v.group(1) else "S"
        out.setdefault(f"{m.group(1)}{int(m.group(2))}", []).append(
            [day(text(c[2])), ch, f"{'House' if ch == 'H' else 'Senate'} floor: {res}", None, None, None,
             "Passed" if re.search(r"pass|adopt|concur", res, re.I) and not re.search(r"reject|fail", res, re.I) else "Failed" if re.search(r"reject|fail", res, re.I) else "",
             "https://www.wvlegislature.gov" + v.group(1) if v.group(1).startswith("/") else v.group(1)])
    return out


def one(y):
    try:
        page = fetch(URL.format(y=y), timeout=180).decode("utf-8", "replace")
    except Exception:
        return None
    votes = roll_calls(y)
    bills = []
    for c in rows(page):
        if len(c) < 6:
            continue
        m = re.search(r"Bills_history\.cfm\?input=(\d+)[^>]*>\s*([HS]B)\s*(\d+)", c[0])
        if not m:
            continue
        bid = f"{m.group(2)}{int(m.group(3))}"
        st, com, step = text(c[2]), text(c[3]), text(c[4])
        origin = bid[0]
        low = f"{st} {step}".lower()
        if "signed" in low or "became law" in low or "chapter" in low:
            cat, status = "law", "Signed by the governor"
        elif "veto" in low:
            cat, status = "vetoed", "Vetoed"
        elif "to governor" in low or "awaiting" in low:
            cat, status = "passed", "Sent to the governor"
        elif "completed" in low:
            cat, status = "passed", "Passed both chambers"
        else:
            other = ("house" in com.lower()) if origin == "S" else ("senate" in com.lower())
            cat, status = ("crossed", "Passed one chamber") if other else ("filed", f"{st} {step}".strip() or "Introduced")
        bills.append({"id": bid, "votes": sorted(votes.get(bid, []), key=lambda x: x[0], reverse=True)[:60], "title": text(c[1]), "patron": "", "origin": origin, "cat": cat, "status": status, "com": com,
                      "last": " ".join(x for x in (st, step, com) if x), "lastDate": day(text(c[5])), "intro": "",
                      "url": f"https://www.wvlegislature.gov/Bill_Status/Bills_history.cfm?input={m.group(1)}&year={y}&sessiontype=RS&btype=bill"})
    if not bills:
        return None
    return {"id": f"wv{y}", "name": f"{y} Regular Session", "ends": f"{y}-05-15", "year": y, "source": URL.format(y=y), "bills": bills}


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
