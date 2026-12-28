"""Build the tracker's bill data from the Virginia LIS public data files.

LIS publishes these CSV files without a key, hourly during session:
https://lis.virginia.gov/data-files

Writes public/data/<session>/bills.json (one row per bill) and
public/data/<session>/detail/<shard>.json (summary, history, sponsors,
fiscal impact statements), plus public/data/sessions.json.
Only rewrites a file when its content changed, so quiet hours make no commit.
"""
import csv, html, io, json, math, os, re, sys, urllib.request
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo

BASE = "https://lis.blob.core.windows.net/lisfiles/"
OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
ET = ZoneInfo("America/New_York")
# First session is the current one; later ones are past sessions kept for history and "related bills".
# LIS publishes data files for these sessions (checked Dec 22, 2026; nothing older is posted).
SESSIONS = [s.strip() for s in os.environ.get("SESSIONS", "20271,20262,20261,20251,20242,20241").split(",") if s.strip()]
RELATED_MAX = 10
RELATED_MIN = 0.22
SESSION_NAMES = {"1": "Regular Session", "2": "Special Session I", "3": "Special Session II"}


def fetch(session, name):
    """Return the rows of one LIS file as dicts, or [] if it isn't posted yet."""
    for variant in (name.upper(), name, name.lower()):
        url = f"{BASE}{session}/{variant}.CSV" if variant == name.upper() else f"{BASE}{session}/{variant}.csv"
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                raw = r.read()
        except Exception:
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return []
        head = [h.strip().strip('"').strip() for h in rows[0]]
        return [{head[i]: (row[i].strip() if i < len(row) else "") for i in range(len(head))} for row in rows[1:] if row]
    print(f"  {session} {name}: not posted", file=sys.stderr)
    return []


def fetch_raw(session, name):
    """Rows of a LIS file that has no header line (the vote file), or [] if it isn't posted."""
    for variant in (name.upper(), name.lower()):
        try:
            with urllib.request.urlopen(f"{BASE}{session}/{variant}.CSV" if variant.isupper() else f"{BASE}{session}/{variant}.csv", timeout=120) as r:
                return list(csv.reader(io.StringIO(r.read().decode("utf-8-sig", errors="replace"))))
        except Exception:
            continue
    return []


def norm_bill(b):
    """HB0009 / 'HB9   ' -> HB9."""
    m = re.match(r"^\s*([A-Z]+)0*(\d+)\s*$", b or "")
    return f"{m.group(1)}{int(m.group(2))}" if m else (b or "").strip()


def mdy(s):
    s = (s or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:19] if "T" in s else s, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def clean_html(s):
    s = re.sub(r"<br\s*/?>|</p>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s.strip()


def yes(v):
    return (v or "").strip().upper() == "Y"


def status_of(b, origin):
    """Plain status plus a category used for the dashboard counts."""
    other = "S" if origin == "H" else "H"
    passed_origin = yes(b["Passed_house"] if origin == "H" else b["Passed_senate"])
    passed_other = yes(b["Passed_senate"] if origin == "H" else b["Passed_house"])
    last = latest_action(b)
    text = last[1].lower()
    if yes(b["Approved"]) or b.get("Chapter_id"):
        return "law", "Signed into law" + (f" ({chapter_label(b['Chapter_id'])})" if b.get("Chapter_id") else ""), passed_origin, passed_other
    if yes(b["Vetoed"]):
        return "vetoed", "Vetoed by the Governor", passed_origin, passed_other
    if yes(b["Passed"]):
        return "passed", "Passed the General Assembly", True, True
    if yes(b["Failed"]):
        for key, label in (("incorporated", "Incorporated into another bill"), ("stricken", "Stricken"),
                           ("continued to", "Continued to next session"), ("left in", "Left in committee"),
                           ("failed", "Failed"), ("tabled", "Tabled"), ("passed by indefinitely", "Passed by indefinitely"),
                           ("withdrawn", "Withdrawn")):
            if key in text:
                return "dead", label, passed_origin, passed_other
        return "dead", "Failed", passed_origin, passed_other
    if yes(b["Carried_over"]) and "continued to" in text:
        return "continued", "Continued to next session", passed_origin, passed_other
    if passed_origin:
        return "crossed", f"Passed the {chamber_name(origin)}; in the {chamber_name(other)}", True, passed_other
    if "prefiled" in text or "presented" in text:
        return "filed", "Filed", False, False
    return "origin", f"In the {chamber_name(origin)}", False, False


def chamber_name(c):
    return "House" if c == "H" else "Senate"


def chapter_label(cid):
    m = re.match(r"CHAP0*(\d+)", cid or "")
    return f"Chapter {m.group(1)}" if m else cid


def latest_action(b):
    best = ("", "")
    for d, a in (("Last_house_action_date", "Last_house_action"), ("Last_senate_action_date", "Last_senate_action"),
                 ("Last_conference_action_date", "Last_conference_action"), ("Last_governor_action_date", "Last_governor_action")):
        dd = mdy(b.get(d))
        if dd and b.get(a) and dd >= best[0]:
            best = (dd, b[a])
    return best


def shard_of(bill):
    m = re.match(r"([A-Z]+)(\d+)", bill)
    return f"{m.group(1)}-{int(m.group(2)) // 100}" if m else "other"


def write_if_changed(path, obj, ignore=("generated",)):
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, sort_keys=False)
    if os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
            if {k: v for k, v in old.items() if k not in ignore} == {k: v for k, v in obj.items() if k not in ignore}:
                return False
        except Exception:
            pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)
    return True


def build(session):
    bills = fetch(session, "Bills")
    if not bills:
        print(f"{session}: no bills file; leaving data as is", file=sys.stderr)
        return None
    history = fetch(session, "History")
    summaries = fetch(session, "Summaries")
    sponsors = fetch(session, "Sponsors")
    committees = fetch(session, "Committees")
    members = fetch(session, "Members")
    docket = fetch(session, "Docket")
    subdocket = fetch(session, "Subdocket")
    fiscal = fetch(session, "FiscalImpactStatements")
    amendments = fetch(session, "Amendments")
    vote_rows = fetch_raw(session, "Vote")

    today = datetime.now(ET).date().isoformat()
    member_ids = sorted({m["MBR_MBRNO"].strip() for m in members if m.get("MBR_MBRNO", "").strip()})
    com = {c["COM_COMNO"].strip(): c["COM_NAME"].strip() for c in committees if c.get("COM_COMNO")}
    mem = {m["MBR_MBRNO"].strip(): re.sub(r"\s+", " ", m["MBR_NAME"]).strip() for m in members if m.get("MBR_MBRNO")}

    hist, summ, spons, fis, amd, nxt, refs = {}, {}, {}, {}, {}, {}, {}
    for h in history:
        hist.setdefault(norm_bill(h["Bill_id"]), []).append([mdy(h["History_date"]), h["History_description"].strip()])
        ref = (h.get("History_refid") or "").strip()
        if ref:
            refs.setdefault(ref, []).append((norm_bill(h["Bill_id"]), mdy(h["History_date"]), h["History_description"].strip()))
    for s in summaries:
        summ[norm_bill(s["SUM_BILNO"])] = [s["SUMMARY_TYPE"].strip().title(), clean_html(s["SUMMARY_TEXT"])]
    for s in sponsors:
        kind = re.sub(r"^\d+\s*-\s*", "", s["PATRON_TYPE"]).strip()
        spons.setdefault(norm_bill(s["BILL_NUMBER"]), []).append([re.sub(r"\s+", " ", s["MEMBER_NAME"]).strip(), kind, (s.get("MEMBER_ID") or "").strip()])
    # Each recorded vote is one line: the vote's id, then member id and vote pairs (Y, N, A = abstain, X = not voting).
    # Stored per bill as [date, action, votes], votes being one letter per member in member_ids order ("." = not in it).
    pos = {m: i for i, m in enumerate(member_ids)}
    votes = {}
    for row in vote_rows:
        if len(row) < 3 or not row[0].strip().isdigit() and not re.match(r"^[\w-]+$", row[0].strip()):
            continue
        ref = row[0].strip()
        if ref not in refs:
            continue
        line = ["."] * len(member_ids)
        cast = 0
        for i in range(1, len(row) - 1, 2):
            mid, v = row[i].strip(), row[i + 1].strip().upper()[:1]
            if mid in pos and v in "YNAX":
                line[pos[mid]] = v
                cast += 1
        if not cast:
            continue
        for bid, d, desc in refs[ref]:
            votes.setdefault(bid, []).append([d, desc, "".join(line)])
    for f in fiscal:
        url = (f.get("HST_URL") or "").strip().strip('"')
        if url.startswith("https://lis.blob.core.windows.net/"):
            lst = fis.setdefault(norm_bill(f.get("HST_BILNO", "")), [])
            if url not in lst:
                lst.append(url)
    for a in amendments:
        b = norm_bill(a["BILL_NUMBER"])
        amd[b] = amd.get(b, 0) + 1
    every = set()
    for d in docket:
        if mdy(d["Doc_date"]):
            every.add((mdy(d["Doc_date"]), d["Com_no"].strip(), "", norm_bill(d["Bill_no"])))
    for d in subdocket:
        if mdy(d["Doc_date"]):
            every.add((mdy(d["Doc_date"]), d["Com_no"].strip(), d["Sub_no"].strip(), norm_bill(d["Bill_no"])))
    for d in docket:
        dd = mdy(d["Doc_date"])
        if dd >= today:
            b = norm_bill(d["Bill_no"])
            item = [dd, d["Com_no"].strip(), ""]
            if b not in nxt or item < nxt[b]:
                nxt[b] = item
    for d in subdocket:
        dd = mdy(d["Doc_date"])
        if dd >= today:
            b = norm_bill(d["Bill_no"])
            item = [dd, d["Com_no"].strip(), d["Sub_no"].strip()]
            if b not in nxt or item < nxt[b]:
                nxt[b] = item

    rows, details = [], {}
    for b in bills:
        bid = norm_bill(b["Bill_id"])
        origin = "S" if bid.startswith("S") else "H"
        cat, status, p_origin, p_other = status_of(b, origin)
        cur = "S" if (origin == "H") == p_origin else "H"
        com_id = (b["Last_senate_committee_id"] if cur == "S" else b["Last_house_committee_id"]).strip()
        if not com_id:
            com_id = (b["Last_house_committee_id"] if origin == "H" else b["Last_senate_committee_id"]).strip()
        last = latest_action(b)
        if cat in ("origin", "crossed", "filed"):
            where = chamber_name(cur)
            if com.get(com_id) and "referral pending" not in last[1].lower():
                status = f"In {where} committee" if cat != "crossed" else f"Passed the {chamber_name(origin)}; in {where} committee"
            elif "referral pending" in last[1].lower():
                status = f"Waiting for {where} committee referral" if cat != "crossed" else f"Passed the {chamber_name(origin)}; waiting for {where} referral"
                com_id = ""
        gov = b["Last_governor_action"].strip()
        n = nxt.get(bid)
        rows.append({
            "id": bid,
            "title": b["Bill_description"].strip(),
            "patron": b["Patron_name"].strip(),
            "pid": b.get("Patron_id", "").strip(),
            "origin": origin,
            "cat": cat,
            "status": status,
            "com": com_id,
            "loc": com.get(com_id, ""),
            "last": last[1],
            "lastDate": last[0],
            "po": p_origin,
            "pt": p_other,
            "emerg": yes(b["Emergency"]),
            "gov": gov,
            "ch": chapter_label(b["Chapter_id"]) if b["Chapter_id"].strip() else "",
            "intro": mdy(b["Introduction_date"]),
            "fis": bool(fis.get(bid)),
            "next": n or None,
        })
        details.setdefault(shard_of(bid), {})[bid] = {
            "summary": summ.get(bid),
            "history": hist.get(bid, []),
            "sponsors": spons.get(bid, []),
            "fiscal": fis.get(bid, []),
            "amendments": amd.get(bid, 0),
            "votes": votes.get(bid, []),
        }

    def sort_key(r):
        m = re.match(r"([A-Z]+)(\d+)", r["id"])
        order = {"HB": 0, "SB": 1, "HJ": 2, "SJ": 3, "HR": 4, "SR": 5}
        return (order.get(m.group(1), 9), int(m.group(2))) if m else (9, 0)

    rows.sort(key=sort_key)
    texts = {r["id"]: r["title"] + " " + r["title"] + " " + ((summ.get(r["id"]) or ["", ""])[1][:1500]) for r in rows}
    print(f"{session}: {len(rows)} bills, {len(history)} history rows")
    return {"session": session, "committees": com, "rows": rows, "details": details, "texts": texts,
            "dockets": sorted(every), "members": [[m, mem.get(m, m)] for m in member_ids]}


def write_session(data):
    session = data["session"]
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    folder = os.path.join(OUT, session)
    if session == SESSIONS[0]:
        # Log what moved since the last refresh, for phone and computer notifications.
        try:
            from changes import record
            old = json.load(open(os.path.join(folder, "bills.json"))).get("bills", []) if os.path.exists(os.path.join(folder, "bills.json")) else []
            coms = data["committees"]
            label = lambda b: f"{b['next'][0]} · {coms.get(b['next'][1], b['next'][1])}" if b.get("next") else ""
            n = record(os.path.join(OUT, "changes.json"), session, old, data["rows"], label)
            print(f"{session}: {n} changes logged for notifications")
        except Exception as e:
            print(f"{session}: change log skipped ({e})")
    changed = write_if_changed(os.path.join(folder, "bills.json"), {
        "generated": now,
        "session": session,
        "committees": data["committees"],
        "members": data.get("members", []),
        "bills": data["rows"],
    })
    for key, obj in data["details"].items():
        changed |= write_if_changed(os.path.join(folder, "detail", f"{key}.json"), {"bills": obj})
    changed |= write_if_changed(os.path.join(folder, "dockets.json"), {"items": [list(x) for x in data["dockets"]]})
    print(f"{session}: changed={changed}")
    return changed


STOP = set("""a an and or the of to in on for by with from as at be is are was were this that these those it its
shall may must such any all each other than into under within without upon also which who whom whose not no
provides provide providing requires require requiring certain etc report reports bill bills act acts code virginia
commonwealth section sections chapter chapters article title amends amend amending relating related state board
department person persons including include includes new current law laws effective date july january 1 2026 2027
2028 2025 year years established establishes establish secretary general assembly directs direct""".split())


def tokens(text):
    words = re.findall(r"[a-z][a-z\-']+", text.lower())
    out = []
    for w in words:
        w = w.strip("-'")
        if len(w) < 3 or w in STOP:
            continue
        if w.endswith("ies") and len(w) > 5:
            w = w[:-3] + "y"
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 4:
            w = w[:-1]
        out.append(w)
    return out


def link_related(current, past_list):
    """TF-IDF cosine similarity between this session's bills and past sessions' bills."""
    docs = {}
    for data in [current] + past_list:
        for bid, text in data["texts"].items():
            docs[(data["session"], bid)] = tokens(text)
    df = {}
    for toks in docs.values():
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    n = len(docs)
    vec = {}
    for key, toks in docs.items():
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        v = {t: (1 + math.log(c)) * math.log((n + 1) / (df[t] + 0.5)) for t, c in tf.items() if n < 50 or df[t] < n * 0.2}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vec[key] = {t: x / norm for t, x in v.items()}
    info = {}
    for data in [current] + past_list:
        for r in data["rows"]:
            info[(data["session"], r["id"])] = r
    cur_keys = [k for k in vec if k[0] == current["session"]]
    past_keys = [k for k in vec if k[0] != current["session"]]
    postings = {}
    for k in past_keys:
        for t, x in vec[k].items():
            postings.setdefault(t, []).append((k, x))
    forward, backward = {}, {}
    for ck in cur_keys:
        scores = {}
        for t, x in vec[ck].items():
            for pk, y in postings.get(t, ()):
                scores[pk] = scores.get(pk, 0.0) + x * y
        best = sorted(((sc, pk) for pk, sc in scores.items() if sc >= RELATED_MIN), reverse=True)[:RELATED_MAX]
        forward[ck] = best
        for sc, pk in best:
            backward.setdefault(pk, []).append((sc, ck))

    def entry(key, sc):
        r = info[key]
        return [key[0], r["id"], r["title"], r.get("status", ""), r.get("cat", ""), round(sc, 2)]

    def put(data, key, items):
        shard = shard_of(key[1])
        d = data["details"].get(shard, {}).get(key[1])
        if d is not None:
            d["related"] = [entry(k, sc) for sc, k in items]

    by_session = {d["session"]: d for d in [current] + past_list}
    for ck, items in forward.items():
        put(current, ck, items)
    for pk, items in backward.items():
        put(by_session[pk[0]], pk, sorted(items, reverse=True)[:RELATED_MAX])
    linked = sum(1 for v in forward.values() if v)
    print(f"related: {linked} of {len(cur_keys)} current bills have a match in past sessions")
    for probe in ("SB844", "SB877", "HB1551", "HB1537"):
        k = (current["session"], probe)
        if k in forward:
            print(f"  {probe}: " + "; ".join(f"{pk[1]} {info[pk]['title'][:50]} ({sc:.2f})" for sc, pk in forward[k][:4]))


def load_legacy():
    """Older sessions (1994-2023) saved by scripts/backfill_legacy.py: number and title only."""
    out = []
    if not os.path.isdir(OUT):
        return out
    for name in sorted(os.listdir(OUT), reverse=True):
        path = os.path.join(OUT, name, "bills.json")
        if not (re.fullmatch(r"\d{5}", name) and os.path.exists(path)) or name in SESSIONS:
            continue
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        if not d.get("legacy"):
            continue
        rows = [dict(r, status="Older session: details on LIS", cat="legacy") for r in d["bills"]]
        out.append({"session": name, "rows": rows, "details": {}, "legacy": d,
                    "texts": {r["id"]: r["title"] + " " + r["title"] for r in d["bills"]}})
    return out


def main():
    changed = False
    built = [d for d in (build(s) for s in SESSIONS) if d]
    legacy = load_legacy()
    if built and built[0]["session"] == SESSIONS[0] and len(built) + len(legacy) > 1:
        link_related(built[0], built[1:] + legacy)
    for d in built:
        changed |= write_session(d)
    have = [d["session"] for d in built] or SESSIONS
    meta = {"sessions": [{"id": s, "name": f"{s[:4]} {SESSION_NAMES.get(s[4:], 'Session')}"} for s in SESSIONS if s in have]
                        + [{"id": d["session"], "name": d["legacy"]["name"], "legacy": True, "lis": d["legacy"]["lisCode"]} for d in legacy],
            "current": SESSIONS[0]}
    changed |= write_if_changed(os.path.join(OUT, "sessions.json"), meta)
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"changed={'true' if changed else 'false'}\n")


if __name__ == "__main__":
    main()
