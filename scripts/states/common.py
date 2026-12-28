"""Shared helpers for state bill feeds: fetching, status categories, and writing BillWonk's data files.

Each state module exposes NAME and build() -> list of sessions, each
{"id": "md2027", "name": "2027 Regular Session", "year": 2027, "source": url, "bills": [bill, ...]}.
A bill: id, title, summary, patron, sponsors, origin ("H"/"S"), cat, status, com, last, lastDate, intro, url, actions [[date, chamber, text]], subjects.
cat is one of filed, origin, crossed, passed, law, vetoed, dead (the same words as Congress).
"""
import datetime as dt
import gzip
import io
import json
import os
import re
import sys
import time
import ssl
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
DATA = os.path.join(ROOT, "public", "data")
UA = "BillWonk/1.0 (bill tracker; https://billwonk.com)"
sys.path.insert(0, os.path.join(ROOT, "scripts"))


_CTX = {}


def _ctx(extra):
    """Normal certificate checks, plus a missing intermediate certificate that a site forgets to send.
    The chain must still end at a root the system trusts."""
    if extra not in _CTX:
        c = ssl.create_default_context()
        c.load_verify_locations(os.path.join(os.path.dirname(__file__), "certs", extra))
        _CTX[extra] = c
    return _CTX[extra]


def fetch(url, timeout=120, tries=3, accept="application/json, text/xml, */*;q=0.8", intermediate=None):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout, context=_ctx(intermediate) if intermediate else None) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return body
        except urllib.error.HTTPError as e:
            if e.code in (404, 400, 401, 403):
                raise
            last = e
        except Exception as e:
            last = e
        time.sleep(3 * (i + 1))
    raise last


def fetch_json(url, **kw):
    return json.loads(fetch(url, **kw).decode("utf-8-sig"))


def exists(url):
    try:
        fetch(url, tries=1, timeout=60)
        return True
    except Exception:
        return False


def clean(s, n=None):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n] if n else s


def day(s):
    """Any common date form -> YYYY-MM-DD, or ""."""
    s = clean(s)
    if not s:
        return ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.match(r"([A-Za-z]{3,9})\.? (\d{1,2}), (\d{4})", s)
    if m:
        try:
            return dt.datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
        except ValueError:
            pass
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        y = int(m.group(3)); y += 2000 if y < 100 else 0
        return f"{y:04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return ""


def bill_id(s):
    """'H.B. 0012', 'HB 12', 'hb12' -> 'HB12'."""
    s = re.sub(r"[\s.\-]", "", str(s)).upper()
    m = re.match(r"([A-Z]+)0*(\d+)([A-Z]?)$", s)
    return f"{m.group(1)}{m.group(2)}{m.group(3)}" if m else s


LAW = re.compile(r"approved by (the )?governor|signed by (the )?governor|governor signed|became law|becomes law|without (the )?governor'?s? signature|public act|chapter(ed)? (no\.? ?)?\d|session law|enacted|act no\.|assigned (chapter|act)|filed with secretary of state|chaptered", re.I)
VETO = re.compile(r"\bveto(ed)?\b(?!.*overrid(den|e) (passed|succeeded))", re.I)
DEAD = re.compile(r"\bdied\b|\bdead\b|failed|indefinitely postponed|withdrawn|tabled|not passed|lost|killed|rejected|held in committee|sine die|no further action|deemed lost", re.I)
TOGOV = re.compile(r"to (the )?governor|enrolled|presented to governor|sent to governor|passed both|final passage|agreed to by both|concurred", re.I)
PASS = re.compile(r"\bpassed\b|third reading.*(passed|adopted)|adopted|agreed to", re.I)
COMMITTEE_OUT = re.compile(r"reported|do pass|favorabl|recommend(ed)? (passage|to pass)|second reading|placed on (the )?calendar", re.I)


def classify(texts, other_chamber_seen=False):
    """Category and plain status from action texts (newest first)."""
    low = " | ".join(texts).lower()
    newest = (texts[0] if texts else "").lower()
    if LAW.search(low):
        return "law", "Became law"
    if VETO.search(newest):
        return "vetoed", "Vetoed"
    if DEAD.search(newest):
        return "dead", "Failed"
    if TOGOV.search(newest):
        return "passed", "Sent to the governor"
    if other_chamber_seen:
        return "crossed", "Passed one chamber"
    if PASS.search(low):
        return "crossed", "Passed one chamber"
    if COMMITTEE_OUT.search(low):
        return "origin", "Reported by committee"
    return "filed", "Introduced"


FIELDS = ["id", "title", "patron", "origin", "cat", "status", "com", "last", "lastDate", "intro"]


SIM_STOP = set("""a an and or the of to in on for by with from as at be is are was were this that these those it its shall may must such any
all each other than into under within without upon also which who whom whose not no provides provide providing requires require requiring
certain etc report reports bill bills act acts code section sections chapter chapters article title amends amend amending relating related
state board department person persons including include includes new current law laws effective date year years established establishes
establish secretary general assembly directs direct concerning regarding revise revises revising statute statutes resolution house senate
joint concurrent legislature legislative program programs""".split())
SIM_MIN, SIM_MAX = 0.3, 5


def _sim_tokens(text):
    out = []
    for w in re.findall(r"[a-z][a-z\-']+", (text or "").lower()):
        w = w.strip("-'")
        if len(w) < 3 or w in SIM_STOP:
            continue
        if w.endswith("ies") and len(w) > 5:
            w = w[:-3] + "y"
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 4:
            w = w[:-1]
        out.append(w)
    return out


def link_similar(sessions):
    """Each bill's closest bills in this state's other sessions (TF-IDF cosine on title and summary), stored as
    similar: [[session, id, title, status, cat, score]]; both directions, at most SIM_MAX each."""
    import math
    docs, info = {}, {}
    for s in sessions:
        for b in s["bills"]:
            if b.get("id"):
                docs[(s["id"], b["id"])] = _sim_tokens(f"{b.get('title', '')} {b.get('summary', '')[:600]}")
                info[(s["id"], b["id"])] = b
    if len(sessions) < 2 or not docs:
        return
    df = {}
    for toks in docs.values():
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    n = len(docs)
    vec = {}
    for k, toks in docs.items():
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        v = {t: (1 + math.log(c)) * math.log((n + 1) / (df[t] + 0.5)) for t, c in tf.items() if df[t] < n * 0.2}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vec[k] = {t: x / norm for t, x in v.items()}
    postings = {}
    for k, v in vec.items():
        for t, x in v.items():
            postings.setdefault(t, []).append((k, x))
    for k, v in vec.items():
        scores = {}
        for t, x in v.items():
            if len(postings[t]) > 400:
                continue  # a word in hundreds of bills says little about any pair
            for pk, y in postings[t]:
                if pk[0] != k[0]:
                    scores[pk] = scores.get(pk, 0.0) + x * y
        best = sorted(((sc, pk) for pk, sc in scores.items() if sc >= SIM_MIN), reverse=True)[:SIM_MAX]
        b = info[k]
        b["similar"] = [[pk[0], pk[1], clean(info[pk].get("title"), 200), info[pk].get("status", ""), info[pk].get("cat", ""), round(sc, 2)] for sc, pk in best]


def write(code, name, sessions, extra=None):
    """Write each session's list and detail files, the change log, and this state's entry in states.json."""
    from changes import record
    out_sessions = []
    events = 0
    try:
        link_similar([s for s in sessions if s.get("bills")])
    except Exception as e:
        print(f"{code}: similar bills not linked: {e}", flush=True)
    for s in sessions:
        bills = [b for b in s["bills"] if b.get("id")]
        if not bills:
            continue
        sid = s["id"]
        d = os.path.join(DATA, sid)
        os.makedirs(os.path.join(d, "detail"), exist_ok=True)
        bills.sort(key=lambda b: (re.match(r"[A-Z]+", b["id"]).group(0) if re.match(r"[A-Z]+", b["id"]) else "", int(re.search(r"\d+", b["id"]).group(0)) if re.search(r"\d+", b["id"]) else 0, b["id"]))
        # A session is over once it is no longer the newest, or past its end date ("ends", YYYY-MM-DD).
        ended = not s.get("current") or (s.get("ends") and dt.date.today().isoformat() > s["ends"])
        try:
            import history
            history.apply(code, sid, bills)  # full histories read separately for states whose list has only the latest action
        except Exception as e:
            print(f"{sid}: history not folded in: {e}", flush=True)
        for b in bills:
            b.setdefault("lastDate", "")
            if ended and b.get("cat") in ("filed", "origin", "crossed"):
                b["cat"], b["status"] = "dead", "Died when the session ended"
            b["actions"] = sorted(b.get("actions") or [], key=lambda a: a[0] or "", reverse=True)[:150]
        list_path = os.path.join(d, "list.json")
        old = []
        if os.path.exists(list_path):
            try:
                prev = json.load(open(list_path))
                old = [dict(zip(prev["fields"], r)) for r in prev["rows"]]
            except Exception:
                pass
        rows = [[clean(b.get(f, ""), 400) if isinstance(b.get(f, ""), str) else b.get(f, "") for f in FIELDS] for b in bills]
        meta = {k: s[k] for k in ("id", "name", "year", "source", "ends") if k in s}
        meta["ended"] = bool(ended)
        meta.update({"state": code, "stateName": name, "fields": FIELDS, "rows": rows, "count": len(rows)})
        body = json.dumps(meta, separators=(",", ":"), ensure_ascii=False)
        if not os.path.exists(list_path) or json.loads(open(list_path).read())["rows"] != rows:
            open(list_path, "w", encoding="utf-8").write(body)
        chunks = {}
        for b in bills:
            pre = re.match(r"[A-Z]+", b["id"]).group(0) if re.match(r"[A-Z]+", b["id"]) else "X"
            n = int(re.search(r"\d+", b["id"]).group(0)) if re.search(r"\d+", b["id"]) else 0
            det = {k: b[k] for k in ("title", "summary", "sponsors", "url", "actions", "subjects", "votes", "hearings", "texts", "related", "similar") if b.get(k)}
            chunks.setdefault(f"{pre}-{n // 100}", {})[b["id"]] = det
        keep = set()
        for key, items in chunks.items():
            p = os.path.join(d, "detail", f"{key}.json")
            keep.add(f"{key}.json")
            txt = json.dumps({"bills": items}, separators=(",", ":"), ensure_ascii=False)
            if not os.path.exists(p) or open(p, encoding="utf-8").read() != txt:
                open(p, "w", encoding="utf-8").write(txt)
        for f in os.listdir(os.path.join(d, "detail")):
            if f not in keep:
                os.remove(os.path.join(d, "detail", f))
        # Committee hearings for the session: [{date, time, committee, room, bills: [ids]}], newest last
        sched_path = os.path.join(d, "hearings.json")
        if s.get("hearings") is not None:
            txt = json.dumps({"hearings": sorted(s["hearings"], key=lambda h: (h.get("date", ""), h.get("time", "")))}, separators=(",", ":"), ensure_ascii=False)
            if not os.path.exists(sched_path) or open(sched_path, encoding="utf-8").read() != txt:
                open(sched_path, "w", encoding="utf-8").write(txt)
        if s.get("current"):
            events += record(os.path.join(DATA, "state-changes.json"), sid, old, [dict(zip(FIELDS, r)) for r in rows])
        out_sessions.append({k: s[k] for k in ("id", "name", "year", "source") if k in s} | {"count": len(rows), "current": bool(s.get("current")), "ended": bool(ended)}
                            | ({"hearings": True} if s.get("hearings") is not None else {}) | ({"votes": True} if any(b.get("votes") for b in bills) else {}))
    idx_path = os.path.join(DATA, "states.json")
    idx = {"states": {}}
    if os.path.exists(idx_path):
        idx = json.load(open(idx_path))
    if out_sessions:
        entry = {"name": name, "sessions": out_sessions, "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
        if extra:
            entry.update(extra)
        old_entry = idx["states"].get(code, {})
        if {k: v for k, v in old_entry.items() if k != "updated"} != {k: v for k, v in entry.items() if k != "updated"}:
            idx["states"][code] = entry
            idx["states"] = dict(sorted(idx["states"].items()))
            open(idx_path, "w", encoding="utf-8").write(json.dumps(idx, separators=(",", ":"), ensure_ascii=False))
    return out_sessions, events
