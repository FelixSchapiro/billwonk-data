"""Nebraska: the Unicameral's bill lists by year, joined into the two-year Legislature."""
import re, datetime as dt
from common import fetch, classify, clean
from html_util import rows, text
NAME = "Nebraska"
URL = "https://nebraskalegislature.gov/bills/search_by_date.php?SessionDay={y}"


def year_rows(y):
    try:
        page = fetch(URL.format(y=y), timeout=180).decode("utf-8", "replace")
    except Exception:
        return []
    out = []
    for c in rows(page, "<tbody"):
        if len(c) < 4:
            continue
        m = re.search(r"DocumentID=(\d+)[^>]*>\s*([A-Z]+)(\d+)([A-Z]?)", c[0])
        if m:
            out.append((m, c))
    return out


def one(start):
    found = {}
    for y in (start, start + 1):
        for m, c in year_rows(y):
            bid = f"{m.group(2)}{int(m.group(3))}{m.group(4)}"
            st = text(c[2])
            low = st.lower()
            if "approved by governor" in low or "became law" in low or low == "passed" and not bid.startswith("LR"):
                cat, status = "law", "Became law" if low != "passed" else "Passed"
                if low == "passed":
                    cat, status = "passed", "Passed"
            elif "veto" in low:
                cat, status = "vetoed", st
            elif "indefinitely postponed" in low or "withdrawn" in low:
                cat, status = "dead", st
            elif "final reading" in low or "select file" in low or "general file" in low:
                cat, status = "origin", st
            elif "adopted" in low:
                cat, status = "passed", st
            else:
                cat, status = "filed", st or "Introduced"
            found[bid] = {"id": bid, "title": text(c[3]), "patron": text(c[1]), "origin": "U", "cat": cat, "status": status, "com": "", "last": st,
                          "lastDate": "", "intro": "", "url": f"https://nebraskalegislature.gov/bills/view_bill.php?DocumentID={m.group(1)}"}
    if not found:
        return None
    leg = 109 + (start - 2025) // 2
    return {"id": f"ne{start}", "name": f"{leg}th Legislature ({start}–{start + 1})", "ends": f"{start + 1}-05-31", "year": start, "source": URL.format(y=start), "bills": list(found.values())}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    while len(out) < 2 and y >= 2021:
        s = one(y)
        if s:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
