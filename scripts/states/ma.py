"""Massachusetts: the Legislature's public API (document list per General Court; each bill's history,
refreshed a share at a time and cached between runs)."""
import json, os, re, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, fetch_json, classify, clean, day
NAME = "Massachusetts"
API = "https://malegislature.gov/api/GeneralCourts/{gc}/"
PER_RUN = 2500


def history(gc, num):
    try:
        rows = fetch_json(API.format(gc=gc) + f"Documents/{num}/DocumentHistoryActions", timeout=60, tries=2)
    except Exception:
        return None
    return sorted([[day(r.get("Date")), (r.get("Branch") or "")[:1], clean(r.get("Action"))] for r in rows or []], key=lambda a: a[0], reverse=True)


def one(gc, current):
    try:
        docs = fetch_json(API.format(gc=gc) + "Documents", timeout=600)
    except Exception:
        return None
    docs = [d for d in docs if re.match(r"^[HS]\d+$", d.get("BillNumber") or "") and not d.get("IsDocketBookOnly")]
    if not docs:
        return None
    path = os.path.join(ROOT, "cache", f"ma-{gc}.json")
    cache = json.load(open(path)) if os.path.exists(path) else {}
    today = dt.date.today().isoformat()
    order = sorted(docs, key=lambda d: cache.get(d["BillNumber"], ["0000"])[0])  # never fetched first, then oldest
    todo = [d["BillNumber"] for d in order][: PER_RUN if current else PER_RUN // 2]
    with ThreadPoolExecutor(4) as ex:
        for num, acts in zip(todo, ex.map(lambda n: history(gc, n), todo)):
            if acts is not None:
                cache[num] = [today, acts]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(cache, open(path, "w"), separators=(",", ":"))
    start = 2025 + (gc - 194) * 2
    bills = []
    for d in docs:
        num = d["BillNumber"]
        acts = (cache.get(num) or [None, []])[1]
        origin = num[0]
        texts = [a[2] for a in acts]
        cat, status = classify(texts, any(a[1] in ("H", "S") and a[1] != origin for a in acts))
        if any(re.search(r"signed by the governor|chapter \d+ of the acts", t, re.I) for t in texts):
            cat, status = "law", "Signed by the governor"
        elif cat == "dead" and texts and "study" in texts[0].lower():
            status = "Sent to study"
        sp = d.get("PrimarySponsor") or {}
        cos = [clean(c.get("Name")) for c in d.get("Cosponsors") or [] if c.get("Name")]
        com = next((re.sub(r".*referred to the (joint )?committee on ", "", t, flags=re.I) for t in reversed(texts) if "referred to the" in t.lower()), "")
        bills.append({"id": num, "title": clean(d.get("Title"), 300), "patron": clean(sp.get("Name")), "sponsors": cos[:40], "origin": origin,
                      "cat": cat, "status": status if acts else "Filed", "com": com[:80], "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "",
                      "intro": acts[-1][0] if acts else "", "actions": acts, "url": f"https://malegislature.gov/Bills/{gc}/{num}"})
    return {"id": f"ma{start}", "name": f"{gc}th General Court ({start}–{start + 1})", "ends": f"{start + 1}-12-31", "year": start, "source": API.format(gc=gc) + "Documents", "bills": bills}


def build():
    gc = 194 + (dt.date.today().year + 1 - 2025) // 2
    out = []
    while len(out) < 2 and gc >= 193:
        s = one(gc, current=not out)
        if s and len(s["bills"]) > 5:
            out.append(s)
        gc -= 1
    if out:
        out[0]["current"] = True
    return out
