"""Congressional Record debate for each bill in the current Congress: every speech, debate or statement in the
daily Record that names the bill, with a link to that passage on govinfo.gov (public, no key).
Reads one day's Record package at a time and keeps what it found in a cache, so each run only reads new days.
Writes public/data/record/us{congress}/{TYPE}-{n // 100}.json."""
import datetime as dt, html, io, json, os, re, sys, time, urllib.error, urllib.request, zipfile

ROOT = os.path.join(os.path.dirname(__file__), "..")
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}
PKG = "https://www.govinfo.gov/content/pkg/CREC-{d}.zip"
HTML = "https://www.govinfo.gov/content/pkg/CREC-{d}/html/{g}.htm"
BUDGET = int(os.environ.get("RECORD_BUDGET_SECS", "1500"))
KINDS = [(r"H\.\s?Con\.\s?Res\.", "HCONRES"), (r"S\.\s?Con\.\s?Res\.", "SCONRES"), (r"H\.\s?J\.\s?Res\.", "HJRES"), (r"S\.\s?J\.\s?Res\.", "SJRES"),
         (r"H\.\s?Res\.", "HRES"), (r"S\.\s?Res\.", "SRES"), (r"H\.\s?R\.", "HR"), (r"S\.", "S")]
MENTION = re.compile(r"(?<![A-Za-z.])(" + "|".join(k for k, _ in KINDS) + r")\s?(\d{1,5})\b")
CHAMBER = {"H": "House", "S": "Senate", "E": "Extensions of Remarks"}


def kind_of(tok):
    for pat, k in KINDS:
        if re.fullmatch(pat, tok):
            return k
    return None


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


MODS = "https://www.govinfo.gov/metadata/pkg/CREC-{d}/mods.xml"


def headings(d):
    """Each passage's heading from the day's index (searchTitle), keyed by its id."""
    try:
        x = get(MODS.format(d=d)).decode("utf-8", "replace")
    except Exception:
        return {}
    out = {}
    for blk in x.split("<relatedItem")[1:]:
        a = re.search(r"<accessId>(.*?)</accessId>", blk)
        t = re.search(r"<searchTitle>(.*?)</searchTitle>", blk, re.S)
        if a and t:
            out[a.group(1)] = re.sub(r";\s*Congressional Record Vol\..*$", "", html.unescape(re.sub(r"\s+", " ", t.group(1)))).strip()
    return out


def read_day(d, known):
    try:
        z = zipfile.ZipFile(io.BytesIO(get(PKG.format(d=d))))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # no Record that day (yet)
        raise
    out = []
    for n in z.namelist():
        m = re.search(r"(CREC-\d{4}-\d{2}-\d{2}-pt\d-Pg([HSE])[\w-]*)\.htm$", n)
        if not m:
            continue  # the Daily Digest and front matter are skipped
        raw = z.read(n).decode("utf-8", "replace")
        body = html.unescape(re.sub(r"<[^>]+>", " ", raw))
        # The heading is the first line of text after the Government Publishing Office notice.
        after = body.split("[www.gpo.gov]", 1)[-1]
        title = next((ln.strip() for ln in after.splitlines() if ln.strip() and not ln.strip().startswith("[")), "")
        title = re.sub(r"\s+", " ", title).strip()
        counts = {}
        for tok, num in MENTION.findall(body):
            k = kind_of(re.sub(r"\s", " ", tok))
            if k:
                bid = f"{k}{int(num)}"
                if bid in known:
                    counts[bid] = counts.get(bid, 0) + 1
        in_title = {f"{kind_of(re.sub(r'\s', ' ', t))}{int(n)}" for t, n in MENTION.findall(title)}
        bills = sorted(b for b, c in counts.items() if c >= 2 or b in in_title)
        if bills:
            out.append([m.group(1), m.group(2), title[:200], bills])
    if out:
        heads = headings(d)
        for row in out:
            row[2] = heads.get(row[0], row[2])[:200]
    return out


def main():
    today = dt.date.today()
    congress = 119 + ((today - dt.timedelta(days=2)).year - 2025) // 2  # a new Congress starts on January 3 of odd years
    start = dt.date(2025 + (congress - 119) * 2, 1, 3)
    sid = f"us{congress}"
    lst = json.load(open(os.path.join(ROOT, "public", "data", sid, "list.json")))
    known = {r[0] for r in lst["rows"]}
    cpath = os.path.join(ROOT, "cache", f"crec-v2-{congress}.json")
    cache = json.load(open(cpath)) if os.path.exists(cpath) else {}
    from concurrent.futures import ThreadPoolExecutor
    deadline = time.time() + BUDGET
    todo, d = [], start
    while d <= today:
        k = d.isoformat()
        recent = (today - d).days <= 10
        if k not in cache or (cache[k] is None and recent):
            todo.append(k)
        d += dt.timedelta(days=1)
    todo.sort(key=lambda k: (k not in cache, k), reverse=True)  # days never read first, newest first
    read = 0

    def one(k):
        if time.time() > deadline:
            return k, "skip"
        try:
            return k, read_day(k, known)
        except Exception as e:
            print(f"{k}: {e}", file=sys.stderr)
            return k, "skip"
    with ThreadPoolExecutor(4) as ex:
        for k, v in ex.map(one, todo):
            if v != "skip":
                cache[k] = v
                read += 1
        # Days read before headings came from the index: fill them in from the small index file.
        stale = [k for k, v in cache.items() if v and any(r[2].startswith("Congressional Record") or not r[2] for r in v)]

        def fix(k):
            if time.time() > deadline + 300:
                return k, None
            return k, headings(k)
        for k, heads in ex.map(fix, stale):
            if heads:
                for r in cache[k]:
                    r[2] = heads.get(r[0], r[2])[:200]
    os.makedirs(os.path.dirname(cpath), exist_ok=True)
    json.dump(cache, open(cpath, "w"), separators=(",", ":"))
    by = {}
    for day, items in cache.items():
        for g, ch, title, bills in items or []:
            for b in bills:
                by.setdefault(b, []).append([day, ch, title, HTML.format(d=day, g=g)])
    chunks = {}
    for b, rows in by.items():
        rows.sort(key=lambda x: x[0], reverse=True)
        pre = re.match(r"[A-Z]+", b).group(0)
        chunks.setdefault(f"{pre}-{int(re.search(r'\d+', b).group(0)) // 100}", {})[b] = rows[:60]
    out = os.path.join(ROOT, "public", "data", "record", sid)
    os.makedirs(out, exist_ok=True)
    for key, items in chunks.items():
        txt = json.dumps({"bills": items}, separators=(",", ":"), ensure_ascii=False)
        p = os.path.join(out, f"{key}.json")
        if not os.path.exists(p) or open(p).read() != txt:
            open(p, "w").write(txt)
    done = sum(1 for v in cache.values() if v is not None)
    print(f"{sid}: read {read} days this run; {done} Record days so far; {len(by)} bills with debate")


if __name__ == "__main__":
    main()
