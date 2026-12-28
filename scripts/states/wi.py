"""Wisconsin: the Legislature's document site lists every bill in a session with its status."""
import re, datetime as dt
from common import fetch, classify, clean
from html_util import text
NAME = "Wisconsin"
URL = "https://docs.legis.wisconsin.gov/{y}/proposals/reg/{h}/{k}/"
KINDS = [("asm", "bill", "AB"), ("sen", "bill", "SB"), ("asm", "joint_resolution", "AJR"), ("sen", "joint_resolution", "SJR")]


def one(y):
    bills = []
    for h, k, pre in KINDS:
        try:
            page = fetch(URL.format(y=y, h=h, k=k), timeout=180).decode("utf-8", "replace")
        except Exception:
            continue
        for m in re.finditer(r'<div class="span3"><a href="(/\d{4}/proposals/reg/[a-z]+/[a-z_]+/([a-z]+)(\d+))">.*?</a></div>\s*<div class="span3">(.*?)</div>\s*<div class="span6">(.*?)</div>', page, re.S):
            st = text(m.group(4))
            ch, _, what = st.partition(" - ")
            low = what.lower()
            origin = "H" if pre.startswith("A") else "S"
            if "enacted" in low or "act " in low and "veto" not in low:
                cat, status = "law", "Enacted into law"
            elif "veto" in low:
                cat, status = "vetoed", what
            elif "failed" in low or "indefinitely postponed" in low or "withdrawn" in low:
                cat, status = "dead", what
            elif "enrolled" in low or "to governor" in low or "presented" in low:
                cat, status = "passed", what
            elif (ch == "S") == (origin == "H") and ch in ("A", "S"):
                cat, status = "crossed", f"In the {'Senate' if ch == 'S' else 'Assembly'}: {what}"
            elif "scheduling" in low or "calendar" in low:
                cat, status = "origin", what
            else:
                cat, status = "filed", f"In committee: {what}" if what else "Introduced"
            title = text(m.group(5)).replace("Relating to:", "").strip()
            bills.append({"id": f"{pre}{int(m.group(3))}", "title": title[:300], "patron": "", "origin": origin, "cat": cat, "status": status,
                          "com": what if cat == "filed" else "", "last": st, "lastDate": "", "intro": "",
                          "url": f"https://docs.legis.wisconsin.gov{m.group(1)}"})
    if not bills:
        return None
    return {"id": f"wi{y}", "name": f"{y}–{y + 1} Session", "ends": f"{y + 1}-05-31", "year": y, "source": URL.format(y=y, h="asm", k="bill"), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    while len(out) < 2 and y >= 2021:
        s = one(y)
        if s and len(s["bills"]) > 5:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
