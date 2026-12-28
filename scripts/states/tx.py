"""Texas: the Legislative Council's public FTP site, one XML history file per bill.

The Council asks data services to use the FTP site rather than the website. Only files whose
timestamp changed since the last run are downloaded (the cache lives in cache/tx-*.json).
"""
import ftplib, io, json, os, re, time, datetime as dt
import xml.etree.ElementTree as ET
from common import ROOT, classify, clean, day, bill_id
NAME = "Texas"
HOST = "ftp.legis.state.tx.us"
BUDGET = [9000]  # new or changed files downloaded per run; the rest come on later runs
STOP = [0.0]  # and no downloading past this time, so the run ends (and saves its cache) well inside the day's time limit
TYPES = ["house_bills", "senate_bills", "house_joint_resolutions", "senate_joint_resolutions", "house_concurrent_resolutions", "senate_concurrent_resolutions"]


def parse(raw):
    root = ET.fromstring(raw.decode("utf-8-sig", "replace").lstrip("\ufeff"))
    m = re.search(r"\)\s*([A-Z]+)\s*(\d+)", root.get("bill") or "")
    if not m:
        return None
    bid = f"{m.group(1)}{int(m.group(2))}"
    acts = []
    for a in root.iter("action"):
        num = clean(a.findtext("actionNumber"))
        acts.append([day(a.findtext("date")), num[:1] if num[:1] in "HSE" else "", clean(f"{a.findtext('description') or ''} {a.findtext('comment') or ''}")])
    acts.sort(key=lambda a: a[0], reverse=True)
    origin = bid[0]
    other = any(a[1] in ("H", "S") and a[1] != origin for a in acts)
    texts = [a[2] for a in acts]
    cat, status = classify(texts, other)
    if any(re.search(r"signed by the governor|effective (on|immediately)|filed without the governor's signature", t, re.I) for t in texts):
        cat, status = "law", "Became law"
    authors = [clean(x) for x in (root.findtext("authors") or "").split("|") if clean(x)]
    coauth = [clean(x) for x in (root.findtext("coauthors") or "").split("|") if clean(x)]
    subj = [re.sub(r"\s*\(I\d+\)$", "", clean(s.text)) for s in root.iter("subject") if s.text]
    com = ""
    c = root.find("committees")
    if c is not None:
        for ch in ("senate", "house"):
            e = c.find(ch)
            if e is not None and e.get("name"):
                com = e.get("name"); break
    caption = root.find("caption")
    return {"id": bid, "title": clean(caption.text if caption is not None else "", 300), "patron": authors[0] if authors else "", "sponsors": authors + coauth,
            "origin": origin, "cat": cat, "status": status, "com": com, "last": acts[0][2] if acts else clean(root.findtext("lastaction")),
            "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else "", "actions": acts, "subjects": subj[:10]}


def listing(ftp, path):
    rows = []
    ftp.retrlines(f"LIST {path}", rows.append)
    out = []
    for r in rows:
        m = re.match(r"(\d\d-\d\d-\d\d\s+\d\d:\d\d[AP]M)\s+(<DIR>|\d+)\s+(.+)$", r.strip())
        if m:
            out.append((m.group(3), m.group(1), m.group(2) == "<DIR>"))
    return out


def one(ftp, leg):
    base = f"/bills/{leg}R/billhistory"
    try:
        top = {n for n, _, d in listing(ftp, base) if d}
    except ftplib.error_perm:
        return None
    if not top:
        return None
    cache_path = os.path.join(ROOT, "cache", f"tx-{leg}R.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    fresh, want = {}, []
    for t in TYPES:
        if t not in top:
            continue
        for rng, _, isdir in listing(ftp, f"{base}/{t}"):
            if not isdir:
                continue
            for name, stamp, isdir2 in listing(ftp, f"{base}/{t}/{rng}"):
                if isdir2 or not name.endswith(".xml"):
                    continue
                key = f"{t}/{rng}/{name}"
                if key in cache and cache[key][0] == stamp:
                    fresh[key] = cache[key]
                    continue
                if key in cache:
                    fresh[key] = cache[key]  # keep the older copy until the new one arrives
                if BUDGET[0] > 0:
                    BUDGET[0] -= 1
                    want.append((key, stamp))
    # Download in a few parallel connections (the site is slow per file), stopping in time to save progress.
    def worker(chunk):
        got = []
        try:
            conn = ftplib.FTP(HOST, timeout=120)
            conn.login()
        except Exception:
            return got
        for key, stamp in chunk:
            if time.time() > STOP[0]:
                break
            buf = io.BytesIO()
            try:
                conn.retrbinary(f"RETR {base}/{key}", buf.write)
                b = parse(buf.getvalue())
            except Exception:
                b = None
            if b:
                got.append((key, [stamp, b]))
        try:
            conn.quit()
        except Exception:
            pass
        return got
    from concurrent.futures import ThreadPoolExecutor
    n = 4
    with ThreadPoolExecutor(n) as ex:
        for got in ex.map(worker, [want[i::n] for i in range(n)]):
            for key, v in got:
                fresh[key] = v
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    json.dump(fresh, open(cache_path, "w"), separators=(",", ":"))
    year = 2025 + (leg - 89) * 2
    bills = []
    for key, (_, b) in fresh.items():
        b = dict(b)
        pre = re.match(r"[A-Z]+", b["id"]).group(0); n = re.search(r"\d+", b["id"]).group(0)
        b["url"] = f"https://capitol.texas.gov/BillLookup/History.aspx?LegSess={leg}R&Bill={pre}{n}"
        bills.append(b)
    return {"id": f"tx{year}", "name": f"{leg}th Legislature, Regular Session ({year})", "ends": f"{year}-06-30", "year": year, "source": f"ftp://{HOST}{base}", "bills": bills}


def build():
    STOP[0] = time.time() + 1000
    ftp = ftplib.FTP(HOST, timeout=120)
    ftp.login()
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    leg = 89 + (y - 2025) // 2
    while len(out) < 2 and leg >= 88:
        s = one(ftp, leg)
        if s and s["bills"]:
            out.append(s)
        leg -= 1
    try:
        ftp.quit()
    except Exception:
        pass
    if out:
        out[0]["current"] = True
    return out
