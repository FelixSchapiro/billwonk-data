"""New Mexico: the legislature's list of all legislation for a session, with each bill's action string."""
import re, datetime as dt
from common import fetch, classify, clean
from html_util import rows, text
NAME = "New Mexico"
LIST = "https://www.nmlegis.gov/Legislation/Legislation_List"


def sessions():
    page = fetch(LIST, timeout=120).decode("utf-8", "replace")
    return [(int(v), n.strip()) for v, n in re.findall(r'<option[^>]*value="(\d+)"[^>]*>([^<]*)</option>', page) if "Regular" in n]


def one(sid, name):
    try:
        page = fetch(f"{LIST}?Session={sid}", timeout=300).decode("utf-8", "replace")
    except Exception:
        return None
    year = int(name[:4])
    bills = []
    for c in rows(page, "MainContent_gridViewLegislation"):
        if len(c) < 5:
            continue
        m = re.search(r'Legislation\?chamber=([HS])&amp;legType=([A-Z]+)&amp;legNo=(\d+)&amp;year=(\d+)', c[0])
        if not m:
            continue
        bid = f"{m.group(1)}{m.group(2)}{int(m.group(3))}"
        acts = text(c[3])
        origin = m.group(1)
        last = re.split(r"\[\d+\]", acts)[-1].strip() if acts else ""
        low = acts.lower()
        if re.search(r"sgnd|signed|ch\. ?\d+|chaptered", low):
            cat, status = "law", "Became law"
        elif "veto" in low:
            cat, status = "vetoed", "Vetoed"
        elif "passed/h" in low and "passed/s" in low or low.count("passed") >= 2:
            cat, status = "passed", "Passed both chambers"
        elif "passed" in low:
            cat, status = "crossed", "Passed one chamber"
        elif re.search(r"\bdp\b", low):
            cat, status = "origin", "Reported by committee"
        else:
            cat, status = "filed", "Introduced"
        bills.append({"id": bid, "title": text(c[1]).capitalize(), "patron": text(c[2]), "origin": origin, "cat": cat, "status": status, "com": "",
                      "last": last, "lastDate": "", "intro": "", "summary": f"Actions: {acts}" if acts else "",
                      "url": f"https://www.nmlegis.gov/Legislation/Legislation?chamber={m.group(1)}&legType={m.group(2)}&legNo={m.group(3)}&year={m.group(4)}"})
    if not bills:
        return None
    return {"id": f"nm{year}", "name": name, "ends": f"{year}-04-15", "year": year, "source": f"{LIST}?Session={sid}", "bills": bills}


def build():
    out, seen = [], set()
    for sid, name in sorted(set(sessions()), reverse=True)[:6]:
        if sid in seen:
            continue
        seen.add(sid)
        s = one(sid, f"{name} Session")
        if s and len(s["bills"]) > 20 and s["id"] not in {o["id"] for o in out}:
            out.append(s)
        if len(out) == 2:
            break
    if out:
        out[0]["current"] = True
    return out
