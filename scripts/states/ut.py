"""Utah: the Legislature's developer API (glen.le.utah.gov), which needs a free developer token saved as the
UT_LEGISLATURE_TOKEN secret. Docs: https://le.utah.gov/data/developer.htm (bill list, then one file per bill).
The Legislature asks for no more than hourly checks and for callers to cache, so a bill is downloaded again only when
the list shows a newer update time (cache/ut-*.json). The bill fields aren't documented, so the reader accepts the
usual spellings and logs the field names it saw, for the first run to confirm."""
import json, os, re, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, fetch_json, classify, clean, day

NAME = "Utah"
BASE = "https://glen.le.utah.gov/bills/{s}/"


def _get(url, token):
    try:
        return fetch_json(url + token, timeout=120, tries=3)
    except Exception as e:  # keep the token out of any log line
        raise RuntimeError(f"Utah API failed: {type(e).__name__} {getattr(e, 'code', '')}".strip()) from None


def _first(d, *names):
    for n in names:
        for k in (n, n[:1].upper() + n[1:], n.lower()):
            if isinstance(d, dict) and d.get(k) not in (None, "", []):
                return d[k]
    return None


def _num(s):
    m = re.match(r"^([A-Z]{2,4})0*(\d{1,4})$", (s or "").upper().replace(" ", ""))
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def one(session, year, current, token):
    try:
        lst = _get(BASE.format(s=session) + "billlist/", token)
    except RuntimeError as e:
        print(f"ut {session}: {e}", flush=True)
        return None
    items = lst.get("bills") if isinstance(lst, dict) else lst
    items = items or (next((v for v in lst.values() if isinstance(v, list)), []) if isinstance(lst, dict) else [])
    if not items:
        return None
    print(f"ut {session}: {len(items)} in the list; list fields {sorted(items[0].keys()) if isinstance(items[0], dict) else type(items[0])}", flush=True)
    path = os.path.join(ROOT, "cache", f"ut-{session}.json")
    cache = json.load(open(path)) if os.path.exists(path) else {}
    want = []
    for it in items:
        raw = _first(it, "number", "bill", "billNumber", "billNum") if isinstance(it, dict) else it
        stamp = str(_first(it, "updatetime", "updateTime", "lastUpdate") or "") if isinstance(it, dict) else ""
        if not _num(str(raw or "")):
            continue
        if raw not in cache or not stamp or cache[raw][0] != stamp:
            want.append((raw, stamp))
    t0 = time.time()

    def fetch_one(x):
        raw, stamp = x
        if time.time() - t0 > 900:  # leave the rest for the next run
            return raw, None
        try:
            return raw, [stamp, _get(BASE.format(s=session) + f"{raw}/", token)]
        except RuntimeError:
            return raw, None
    with ThreadPoolExecutor(3) as ex:
        for raw, got in ex.map(fetch_one, want):
            if got:
                cache[raw] = got
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(cache, open(path, "w"), separators=(",", ":"))
    shown = False
    bills = []
    for raw, (_, b) in cache.items():
        num = _num(raw)
        if not num or not isinstance(b, dict):
            continue
        if not shown:
            print(f"ut {session}: bill fields {sorted(b.keys())}", flush=True)
            shown = True
        hist = _first(b, "actionHistoryList", "actionHistory", "actions") or []
        acts = []
        for a in hist if isinstance(hist, list) else []:
            d_ = day(_first(a, "actionDate", "date"))
            text = clean(_first(a, "description", "action", "text"), 400)
            owner = str(_first(a, "owner", "location", "chamber") or "")
            ch = "H" if re.search(r"house", owner, re.I) else "S" if re.search(r"senate", owner, re.I) else ""
            if d_ and text:
                acts.append([d_, ch, f"{text} ({owner})" if owner and not ch else text])
        acts.sort(key=lambda a: a[0], reverse=True)
        origin = "S" if num.startswith("S") else "H"
        texts = [a[2] for a in acts]
        cat, status = classify(texts)
        if re.search(r"governor signed|became law without", " ".join(texts), re.I):
            cat, status = "law", "Signed by the Governor"
        last = clean(_first(b, "lastAction")) or (acts[0][2] if acts else "")
        sponsor = clean(_first(b, "sponsor", "primeSponsorName", "primeSponsor"))
        floor = clean(_first(b, "floorSponsor", "floorSponsorName"))
        bills.append({"id": num, "title": clean(_first(b, "shortTitle", "title"), 300),
                      "summary": clean(_first(b, "generalProvisions", "summary", "highlightedProvisions"), 3000),
                      "patron": sponsor, "sponsors": [s for s in (sponsor, floor) if s], "origin": origin, "cat": cat, "status": status,
                      "last": last, "lastDate": day(_first(b, "lastActionDate")) or (acts[0][0] if acts else ""),
                      "intro": acts[-1][0] if acts else "", "actions": acts,
                      "url": f"https://le.utah.gov/~{year}/bills/static/{raw}.html"})
    if not bills:
        return None
    return {"id": f"ut{year}", "name": f"{year} General Session", "ends": f"{year}-03-31", "year": year,
            "source": "https://le.utah.gov", "bills": bills}


def build():
    token = os.environ.get("UT_LEGISLATURE_TOKEN", "").strip()
    if not token:
        raise RuntimeError("UT_LEGISLATURE_TOKEN is not set")
    y = dt.date.today().year + 1
    out = []
    while len(out) < 2 and y >= 2023:
        s = one(f"{y}GS", y, not out, token)
        if s and s["bills"]:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
