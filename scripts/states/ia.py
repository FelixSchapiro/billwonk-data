"""Iowa: the General Assembly's list of all bills, then each bill's history page (study bills and resolutions list only)."""
import re, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from common import fetch, classify, clean, day
from html_util import rows, text
NAME = "Iowa"
LIST = "https://www.legis.iowa.gov/legislation/findLegislation/allbills?ga={ga}"
HIST = "https://www.legis.iowa.gov/legislation/billTracking/billHistory?billName={b}&ga={ga}"


def history(ga, name):
    try:
        page = fetch(HIST.format(b=quote(name), ga=ga), timeout=60).decode("utf-8", "replace")
    except Exception:
        return []
    out = []
    for c in rows(page, "billActionTable"):
        if len(c) >= 3 and text(c[0]):
            out.append([day(text(c[0])), "", re.sub(r"\s*[HS]\.J\.\s*\d+\s*\.?\s*$", "", text(c[2]))])
    return sorted(out, key=lambda a: a[0], reverse=True)


def one(ga):
    try:
        page = fetch(LIST.format(ga=ga), timeout=300).decode("utf-8", "replace")
    except Exception:
        return None
    items = []
    for c in rows(page, "sortableTable"):
        if len(c) < 6:
            continue
        name = text(c[1])
        m = re.match(r"([A-Z]+)\s*(\d+)$", name)
        if m:
            items.append((name, m.group(1), int(m.group(2)), c))
    if not items:
        return None
    want = [x[0] for x in items if x[1] in ("HF", "SF", "HJR", "SJR")]
    with ThreadPoolExecutor(5) as ex:
        hist = dict(zip(want, ex.map(lambda n: history(ga, n), want)))
    start = 2025 + (ga - 91) * 2
    bills = []
    for name, pre, num, c in items:
        acts = hist.get(name, [])
        origin = "H" if pre.startswith("H") else "S"
        texts = [a[2] for a in acts]
        cat, status = classify(texts, any(("senate" in t.lower()) if origin == "H" else ("house" in t.lower()) for t in texts[:-1]) if texts else False)
        if any(re.search(r"signed by governor|chapter \d+|became law", t, re.I) for t in texts):
            cat, status = "law", "Became law"
        if pre in ("HSB", "SSB") and not acts:
            status = "Study bill"
        bills.append({"id": f"{pre}{num}", "title": text(c[2])[:300], "patron": text(c[5]).title(), "origin": origin, "cat": cat, "status": status, "com": "",
                      "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else "", "actions": acts,
                      "url": f"https://www.legis.iowa.gov/legislation/BillBook?ga={ga}&ba={quote(name)}"})
    return {"id": f"ia{start}", "name": f"{ga}st General Assembly ({start}–{start + 1})" if ga % 10 == 1 else f"{ga}nd General Assembly ({start}–{start + 1})" if ga % 10 == 2 else f"{ga}th General Assembly ({start}–{start + 1})",
            "ends": f"{start + 1}-06-30", "year": start, "source": LIST.format(ga=ga), "bills": bills}


def build():
    ga = 91 + (dt.date.today().year - 2025) // 2  # a new Assembly only once its January arrives; the list ignores unknown numbers
    out = []
    while len(out) < 1 and ga >= 90:
        s = one(ga)
        if s and len(s["bills"]) > 20:
            out.append(s)
        ga -= 1
    if out:
        out[0]["current"] = True
    return out
