"""Michigan: the legislature's search results for every House and Senate bill in a two-year session."""
import re, datetime as dt
from common import fetch, classify, clean
from html_util import rows, text
NAME = "Michigan"
URL = "https://www.legislature.mi.gov/Search/ExecuteSearch?chamber=&docTypesList={t}&sessions={s}"


def one(start):
    sess = f"{start}-{start + 1}"
    bills = []
    for t in ("HB", "SB"):
        try:
            page = fetch(URL.format(t=t, s=sess), timeout=300).decode("utf-8", "replace")
        except Exception:
            continue
        for c in rows(page, "<tbody"):
            if len(c) < 3:
                continue
            m = re.search(r"objectName=(\d{4})-([A-Z]+)-(\d+)", c[0])
            if not m:
                continue
            bid = f"{m.group(2)}{int(m.group(3))}"
            desc = text(c[2])
            last = desc.split("Last Action:", 1)[1].strip() if "Last Action:" in desc else ""
            title = desc.split("Last Action:", 1)[0].strip()
            pa = re.search(r"\(PA (\d+) of (\d{4})\)", text(c[0]))
            if pa:
                cat, status = "law", f"Public Act {pa.group(1)} of {pa.group(2)}"
            else:
                cat, status = classify([last])
                if cat == "filed" and "referred to committee" in last.lower():
                    status = "In committee"
            com = re.sub(r"^REFERRED TO COMMITTEE ON ", "", last).title() if last.upper().startswith("REFERRED TO COMMITTEE ON") else ""
            bills.append({"id": bid, "title": title[:300], "patron": "", "origin": "H" if t == "HB" else "S", "cat": cat, "status": status, "com": com,
                          "last": last.capitalize(), "lastDate": "", "intro": "",
                          "url": f"https://www.legislature.mi.gov/Bills/Bill?ObjectName={m.group(1)}-{m.group(2)}-{m.group(3)}"})
    if not bills:
        return None
    return {"id": f"mi{start}", "name": f"{start}–{start + 1} Session", "ends": f"{start + 1}-12-31", "year": start, "source": URL.format(t="HB", s=sess), "bills": bills}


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
