"""Kentucky: the Legislative Record's page for each bill (numbers are walked until they run out)."""
import json, os, re, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, fetch, classify, clean, day
from html_util import rows, text
NAME = "Kentucky"
URL = "https://apps.legislature.ky.gov/record/{s}/{b}.html"
KINDS = ["hb", "sb", "hjr", "sjr", "hcr", "scr", "hr", "sr"]


def page(s, b):
    try:
        return fetch(URL.format(s=s, b=b), timeout=60, tries=2).decode("utf-8", "replace")
    except Exception:
        return None


def parse(s, kind, n, html):
    info, acts = {}, []
    for c in rows(html):
        k = text(c[0])
        v = text(c[1]) if len(c) > 1 else ""
        if re.match(r"\d{2}/\d{2}/\d{2}$", k):
            for part in re.split(r";\s*", v):
                if part:
                    acts.append([day(k), "", part])
        elif k:
            info[k] = v
    acts.sort(key=lambda a: a[0], reverse=True)
    bid = f"{kind.upper()}{n}"
    origin = "H" if kind.startswith("h") else "S"
    last = info.get("Last Action", "")
    lm = re.match(r"(\d{2}/\d{2}/\d{2}):\s*(.*)", last)
    texts = [lm.group(2) if lm else last] + [a[2] for a in acts]
    cat, status = classify(texts, any(("(s)" in t.lower()) if origin == "H" else ("(h)" in t.lower()) for t in texts))
    if re.search(r"acts ch\.|became law", " ".join(texts), re.I):
        cat, status = "law", "Became law"
    spons = [clean(x) for x in info.get("Sponsors", "").split(",") if clean(x)]
    return {"id": bid, "title": info.get("Title", "")[:300], "summary": info.get("Summary of Enacted Version") or info.get("Summary of Original Version", ""),
            "patron": spons[0] if spons else "", "sponsors": spons, "origin": origin, "cat": cat, "status": status, "com": "",
            "last": lm.group(2) if lm else last, "lastDate": day(lm.group(1)) if lm else (acts[0][0] if acts else ""), "intro": acts[-1][0] if acts else "",
            "actions": acts, "url": URL.format(s=s, b=f"{kind}{n}")}


BUDGET = 1200  # seconds a run spends walking pages; an unfinished session resumes from the cache next run


def one(year, current, deadline):
    s = f"{str(year)[2:]}RS"
    path = os.path.join(ROOT, "cache", f"ky-{year}.json")
    cache = json.load(open(path)) if os.path.exists(path) else {"bills": {}, "done": []}
    if current:
        cache = {"bills": {}, "done": []}  # the session in progress is read fresh each run
    bills = cache["bills"]
    with ThreadPoolExecutor(8) as ex:
        for kind in KINDS:
            if kind in cache["done"]:
                continue
            n, misses = 1, 0
            while misses < 12 and n < 2000 and time.time() < deadline:
                batch = [i for i in range(n, n + 24) if f"{kind.upper()}{i}" not in bills]
                pages = list(ex.map(lambda i: page(s, f"{kind}{i}"), batch))
                got = dict(zip(batch, pages))
                for i in range(n, n + 24):
                    if f"{kind.upper()}{i}" in bills:
                        misses = 0
                        continue
                    html = got.get(i)
                    if html and "Last Action" in html:
                        bills[f"{kind.upper()}{i}"] = parse(s, kind, i, html); misses = 0
                    else:
                        misses += 1
                n += 24
            if misses >= 12 or n >= 2000:
                cache["done"].append(kind)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(cache, open(path, "w"), separators=(",", ":"))
    if not bills:
        return None
    return {"id": f"ky{year}", "name": f"{year} Regular Session", "ends": f"{year}-04-30", "year": year, "source": URL.format(s=s, b="hb1"), "bills": list(bills.values())}


def build():
    y = dt.date.today().year + 1
    deadline = time.time() + BUDGET
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y, current=not out and y >= dt.date.today().year, deadline=deadline)
        if s and len(s["bills"]) > 5:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
