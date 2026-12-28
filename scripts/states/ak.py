"""Alaska: the legislature's BASIS bill list for a two-year Legislature (one page, server rendered)."""
import re, datetime as dt
from common import fetch, classify, clean, day
from html_util import rows, text
NAME = "Alaska"
URL = "https://www.akleg.gov/basis/Bill/Range/{leg}"


def one(leg):
    try:
        page = fetch(URL.format(leg=leg), timeout=180).decode("utf-8", "replace")
    except Exception:
        return None
    start = 2025 + (leg - 34) * 2
    bills = []
    for c in rows(page, "<table"):
        if len(c) < 6:
            continue
        m = re.search(rf"Detail/{leg}\?Root=([A-Z]+)\s*(\d+)", c[0])
        if not m:
            continue
        bid = f"{m.group(1)}{int(m.group(2))}"
        st = text(c[4])
        origin = "H" if bid.startswith("H") else "S"
        if re.search(r"\bCHAPTER\b|\bSLA\b|LEGIS RESOLVE", st):
            cat, status = "law", st.title()
        elif "VETO" in st:
            cat, status = "vetoed", "Vetoed"
        else:
            other = st.startswith("(S)") if origin == "H" else st.startswith("(H)")
            cat, status = classify([st], other)
            if cat == "filed" and re.match(r"\([HS]\)\s+[A-Z&,\s]+$", st):
                status = f"In committee ({st})"
        bills.append({"id": bid, "title": text(c[1]).capitalize(), "patron": text(c[2]).title(), "origin": origin, "cat": cat, "status": status,
                      "com": "", "last": st, "lastDate": day(text(c[5])), "intro": "",
                      "url": f"https://www.akleg.gov/basis/Bill/Detail/{leg}?Root={m.group(1)}%20{m.group(2)}"})
    if not bills:
        return None
    return {"id": f"ak{start}", "name": f"{leg}th Legislature ({start}–{start + 1})", "ends": f"{start + 1}-06-30", "year": start, "source": URL.format(leg=leg), "bills": bills}


def build():
    leg = 34 + (dt.date.today().year + 1 - 2025) // 2
    out = []
    while len(out) < 2 and leg >= 32:
        s = one(leg)
        if s:
            out.append(s)
        leg -= 1
    if out:
        out[0]["current"] = True
    return out
