"""Reports filed with other states' legislatures, read from each legislature's own public list.

Usage: build_state_reports.py [state codes...]   (no codes = every state with a reader)
Writes public/data/reports/{st}.json (the list the site loads), public/data/reports/index.json,
public/data/{session}/reports-related.json for each state's recent bill sessions, and keeps the full
records in cache/streports-{st}.json so later runs only read what is new.
"""
import glob, importlib, json, math, os, re, sys, time, traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "state_reports"))
import common  # noqa: E402

ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "public", "data")
OUT = os.path.join(DATA, "reports")
CACHE = os.path.join(ROOT, "cache")
FIELDS = ["id", "num", "year", "title", "author", "authority", "authorityUrl", "summary", "url", "file", "status", "due", "date"]
READERS = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(HERE, "state_reports", "*.py")) if not p.endswith("common.py"))
PER_STATE = int(os.environ.get("REPORT_SECS", "1500"))   # time cap per state per run
MATCH_YEARS = 8


def log(msg):
    print(msg, flush=True)


def load(path):
    try:
        return json.load(open(path))
    except Exception:
        return None


def row(r):
    return [r.get(k, "") for k in FIELDS[:12]] + [r.get("date", "")]


def build_state(st):
    mod = importlib.import_module(st)
    cpath = os.path.join(CACHE, f"streports-{st}.json")
    cached = load(cpath) or {}
    old = {r["id"]: r for r in cached.get("reports", [])}
    common.DEADLINE[0] = time.time() + PER_STATE
    t0 = time.time()
    try:
        fresh = mod.read({} if os.environ.get("FULL") == "1" else old, log)   # FULL=1 rereads everything
    except Exception as e:
        traceback.print_exc()
        log(f"{st}: could not read ({e}); keeping the last list")
        fresh = None
    finally:
        common.DEADLINE[0] = None
    if fresh is None:
        return None
    merged = {} if os.environ.get("FULL") == "1" else dict(old)   # a full reread replaces the old list
    for r in fresh:
        if r.get("title") and r.get("id"):
            merged[r["id"]] = r
    # Pending or overdue requirements that are no longer listed have been filed or dropped.
    seen = {r["id"] for r in fresh}
    for rid in [k for k, r in merged.items() if r.get("status") != "published" and k not in seen]:
        del merged[rid]
    reports = sorted(merged.values(), key=lambda r: r.get("date") or (r.get("year") or "0000") + "-00-00", reverse=True)
    reports.sort(key=lambda r: r.get("status") != "published")   # stable: published first, newest first within each
    built = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs(CACHE, exist_ok=True)
    json.dump({"built": built, "reports": reports}, open(cpath, "w"), separators=(",", ":"))
    os.makedirs(OUT, exist_ok=True)
    slim = []
    for r in reports:
        x = row(r)
        x[7] = (x[7] or "").strip()[:260]
        slim.append(x)
    doc = {"state": st, "name": mod.NAME, "sources": [{"name": n, "url": u} for n, u in mod.SOURCES], "built": built,
           "fields": FIELDS, "reports": slim}
    json.dump(doc, open(os.path.join(OUT, f"{st}.json"), "w"), separators=(",", ":"))
    log(f"{st}: {len(reports)} reports saved ({len(fresh)} read this run, {len(reports) - len(old)} new) in {time.time() - t0:.0f}s")
    try:
        match(st, reports)
    except Exception as e:
        traceback.print_exc()
        log(f"{st}: matching reports to bills failed ({e})")
    return len(reports)


STOP = set("""a an and or the of to in for on by with from at as is are be this that these those its it into other such any all
certain report reports study studies state department board commission office council secretary act acts code annual
section chapter item plan program programs provide provides providing require requires required requirement requirements
establish establishes established establishment etc relating related use used including include includes new review make
general assembly legislature fy fiscal year years each per under shall may within plus also not no one two three
bill bills house senate resolution concerning regarding various revises revise amend amends""".split())


def words(s):
    return [w for w in re.findall(r"[a-z][a-z\-]{2,}", (s or "").lower()) if w not in STOP]


def match(st, reports):
    """Reports that look related to each bill in the state's two most recent sessions, by the words in titles and summaries."""
    states = (load(os.path.join(DATA, "states.json")) or {}).get("states", {})
    sessions = [s["id"] for s in (states.get(st) or {}).get("sessions", [])][:2]
    pub = [r for r in reports if r.get("status") == "published" and (r.get("year") or "").isdigit()]
    if not pub or not sessions:
        return
    stop_here = set(words(states.get(st, {}).get("name", "")))
    docs = [Counter(w for w in words(f"{r['title']} {r['title']} {r.get('summary', '')} {r.get('author', '')}") if w not in stop_here) for r in pub]
    df = Counter(w for d in docs for w in d)
    n = len(docs)
    idf = {w: math.log((n + 1) / (c + 1)) + 1 for w, c in df.items()}
    index = defaultdict(list)
    for i, d in enumerate(docs):
        v = {w: (1 + math.log(c)) * idf[w] for w, c in d.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        for w, x in v.items():
            index[w].append((i, x / norm))
    for sid in sessions:
        lst = load(os.path.join(DATA, sid, "list.json"))
        if not lst:
            continue
        year = int(lst.get("year") or re.sub(r"\D", "", sid)[:4] or 0)
        f = lst["fields"]
        bills = [dict(zip(f, r)) for r in lst["rows"]]
        summaries = {}
        for dpath in glob.glob(os.path.join(DATA, sid, "detail", "*.json")):
            for bid, d in (load(dpath) or {}).get("bills", {}).items():
                summaries[bid] = common.clean(d.get("summary") or "")[:800]
        out = {}
        for b in bills:
            bid = b["id"]
            if re.search(r"commend|celebrat|memorial|life of|congratulat|honoring|recogniz", b.get("title") or "", re.I):
                continue
            q = Counter(w for w in words(f"{b.get('title', '')} {b.get('title', '')} {summaries.get(bid, '')}") if w not in stop_here)
            qv = {w: (1 + math.log(c)) * idf[w] for w, c in q.items() if w in idf}
            qn = math.sqrt(sum(x * x for x in qv.values())) or 1
            scores = defaultdict(float)
            for w, x in qv.items():
                if df[w] > n * 0.05:
                    continue
                for i, y in index[w]:
                    scores[i] += x / qn * y
            ranked, seen_titles = [], set()
            for i, s in sorted(scores.items(), key=lambda t: (-round(t[1], 3), -int(pub[t[0]]["year"]))):
                ry = int(pub[i]["year"])
                if ry > year + 1 or ry < year - MATCH_YEARS:
                    continue
                if s < 0.2:
                    break
                r = pub[i]
                tkey = re.sub(r"[^a-z]+", " ", r["title"].lower()).strip()
                if tkey in seen_titles:          # a yearly report: show only its newest match
                    continue
                seen_titles.add(tkey)
                ranked.append([r["id"], round(s, 3), r.get("num", ""), r["year"], r["title"], r.get("author", ""), r.get("url", ""), r.get("file", "")])
                if len(ranked) == 5:
                    break
            if ranked:
                out[bid] = ranked
        json.dump(out, open(os.path.join(DATA, sid, "reports-related.json"), "w"), separators=(",", ":"))
        log(f"{st}: {sid}: related reports for {len(out)} of {len(bills)} bills")


def write_index():
    states = {}
    for p in sorted(glob.glob(os.path.join(OUT, "*.json"))):
        st = os.path.basename(p)[:-5]
        if st == "index":
            continue
        d = load(p) or {}
        reps = d.get("reports") or []
        dates = [r[12] for r in reps if len(r) > 12 and r[12]]
        states[st] = {"name": d.get("name", st.upper()), "count": len(reps), "built": d.get("built", ""), "newest": max(dates) if dates else "",
                      "sources": d.get("sources", [])}
    json.dump({"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "states": states}, open(os.path.join(OUT, "index.json"), "w"), separators=(",", ":"))
    log(f"index: {len(states)} states, {sum(s['count'] for s in states.values())} reports")


def main():
    want = [a.lower() for a in sys.argv[1:] if a.strip()] or READERS
    bad = [s for s in want if s not in READERS]
    if bad:
        log(f"No reader for: {' '.join(bad)}")
    ok = 0
    for st in [s for s in want if s in READERS]:
        log(f"--- {st}")
        if build_state(st) is not None:
            ok += 1
    os.makedirs(OUT, exist_ok=True)
    write_index()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
