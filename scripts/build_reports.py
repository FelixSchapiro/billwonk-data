"""Reports to the General Assembly (rga.lis.virginia.gov): the full list of published, pending
and overdue reports, executive summaries for recent ones, and the reports related to each bill.

Writes public/data/reports.json and public/data/{session}/reports-related.json.
"""
import glob, html, http.cookiejar, json, math, os, re, sys, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
OUT = os.path.join(ROOT, "reports.json")
CACHE = os.path.join(os.path.dirname(__file__), "..", "cache", "reports-cache.json")  # full summaries, kept out of the site
BASE = "https://rga.lis.virginia.gov"
SUMMARY_FROM = 2014       # fetch executive summaries for reports published this year or later
MATCH_YEARS = 8           # related reports come from the 8 years before a session

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
opener.addheaders = [("User-Agent", "Mozilla/5.0 (va-bill-tracker; personal project)"), ("Accept", "application/json, text/html")]


def get(url, tries=4):
    for i in range(tries):
        try:
            with opener.open(url, timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise err


def clean(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def list_reports(kind):
    rows, start, total = [], 0, None
    while total is None or start < total:
        q = {"draw": "1", "start": str(start), "length": "1000", "fReportType": kind, "fYear": "", "fAuthor": "", "fDocType": "", "fViewType": "",
             "columns[0][data]": "", "columns[1][data]": "", "order[0][column]": "1", "order[0][dir]": "desc"}
        body = get(f"{BASE}/LoadDataTableData?" + urllib.parse.urlencode(q))
        try:
            d = json.loads(body)
        except ValueError:
            raise RuntimeError(f"reports: {kind} list is not JSON: {body[:300]!r}")
        page = d.get("data") or []
        total = int(d.get("recordsTotal") or d.get("recordsFiltered") or 0)
        if start == 0:
            print(f"reports: {kind} has {total} rows; first row keys {sorted(page[0].keys()) if page else []}")
            if page:
                print(f"reports: sample {json.dumps(page[0])[:600]}")
        if not page:
            break
        rows += page
        start += len(page)
        time.sleep(0.5)
    return rows


JLARC = "https://jlarc.virginia.gov"
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def jlarc_reports(old):
    """Every report on JLARC's Reports by Year page (back to 1975), with summaries from report landing pages."""
    page = get(f"{JLARC}/03-reports-by-year.asp")
    out, seen = [], set()
    for date, cell in re.findall(r"<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*</tr>", page, re.S):
        a = re.search(r'href="([^"]+)"[^>]*>(.*?)</a>', cell, re.S)
        if not a:
            continue
        href, title = a.group(1).strip(), clean(a.group(2))
        if not title or title.upper() == "TBD":
            continue
        dm = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", clean(date))
        year = dm.group(2) if dm else ""
        month = MONTHS.get(dm.group(1).lower(), 0) if dm else 0
        link = urllib.parse.urljoin(JLARC + "/", href)
        rid = f"jlarc/{year}/{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:70]}"
        if rid in seen:
            continue
        seen.add(rid)
        is_pdf = link.lower().endswith(".pdf")
        prev = old.get(rid)
        summary = prev[7] if prev and len(prev) > 7 else ""
        num = re.search(r"Rpt(\d+)", href, re.I)
        out.append([rid, f"JLARC {num.group(1)}" if num else "JLARC", year, title, "Joint Legislative Audit and Review Commission (JLARC)",
                    f"Published {clean(date)}", "", summary, link if not is_pdf else "", link if is_pdf else "", "published", "", not is_pdf, month])
    print(f"reports: JLARC lists {len(out)} reports, {min((r[2] for r in out if r[2]), default='?')} to {max((r[2] for r in out if r[2]), default='?')}")
    for i, r in enumerate([r for r in out if r[12] and not r[7]]):
        try:
            text = clean(re.sub(r"<script.*?</script>|<style.*?</style>|<nav.*?</nav>|<header.*?</header>", " ", get(r[8], tries=2), flags=re.S))
            m = re.search(r"(WHY WE DID THIS STUDY|In Brief|Summary)\s+(.*)", text)
            r[7] = (m.group(2) if m else text)[:700]
        except Exception:
            r[7] = ""
        time.sleep(0.25)
    return out


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def first(row, *keys):
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return str(v)
    return ""


def main():
    old = {}
    for path in (OUT, CACHE):
        if os.path.exists(path):
            for r in json.load(open(path)).get("reports", []):
                if r[0] not in old or len((r[7] or "").strip()) > len((old[r[0]][7] or "").strip()):
                    old[r[0]] = r
    get(f"{BASE}/Published/")  # sets the site's cookies
    reports = []
    for kind in ("published", "pending", "overdue"):
        try:
            rows = list_reports(kind)
        except Exception as e:
            print(f"reports: could not list {kind}: {e}")
            if kind == "published":
                return 1
            continue
        for row in rows:
            num = first(row, "ReportNum", "DocumentNumber")
            year = first(row, "PublishedDate", "PublishYear")[:4]
            desc = clean(first(row, "Description"))
            title = clean(first(row, "Title", "DocumentTitle")) or (desc[:180] + ("…" if len(desc) > 180 else ""))
            author = clean(first(row, "Author"))
            auth = clean(first(row, "EnablingAuthority"))
            auth_url = first(row, "EnablingAuthorityURL")
            due = first(row, "PendingDate", "DueDate", "Due")
            dm = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", due)
            if dm:
                due = datetime(int(dm.group(3)), int(dm.group(1)), int(dm.group(2))).strftime("%b %-d, %Y")
            if kind == "published":
                rid = f"{year}/{num}"
                url = f"{BASE}/Published/{rid}"
                ftype = first(row, "FullReportType").lower()
                file_url = f"{url}/PDF" if ftype == "pdf" else first(row, "FullReportTypeURL") if ftype == "link" else ""
                has_sum = bool(row.get("HasExecutiveSummary"))
            else:
                rid = f"{kind}/{first(row, 'ReportSeqNum', 'ID', 'Id')}"
                url = f"{BASE}/{kind.title()}/"
                file_url, has_sum = "", False
            if not title:
                continue
            prev = old.get(rid)
            summary = clean(first(row, "ExecutiveSummary"))[:700] or (desc[:700] if kind != "published" else "") or (prev[7] if prev and len(prev) > 7 else "")
            reports.append([rid, num, year, title, author, auth, auth_url, summary, url, file_url, kind, clean(due)[:40], has_sum])
    try:
        jl = jlarc_reports(old)
        rga_jlarc = {(norm_title(r[3]), r[2]) for r in reports if "joint legislative audit" in r[4].lower()}
        dupes = 0
        for r in jl:
            y = int(r[2]) if r[2].isdigit() else 0
            if any((norm_title(r[3]), str(yy)) in rga_jlarc for yy in (y - 1, y, y + 1)):
                dupes += 1
                continue
            reports.append(r[:13])
        print(f"reports: added {len(jl) - dupes} JLARC reports ({dupes} were already listed by the General Assembly)")
    except Exception as e:
        print(f"reports: could not read JLARC's list ({e})")
    print(f"reports: {len(reports)} reports listed")

    # Executive summaries for recent published reports (cached between runs).
    todo = [r for r in reports if r[10] == "published" and r[12] and not r[7] and r[2].isdigit() and int(r[2]) >= SUMMARY_FROM]
    print(f"reports: fetching {len(todo)} summaries")
    t0 = time.time()

    def one(r):
        if time.time() - t0 > 75 * 60:
            return
        try:
            page = get(r[8], tries=2)
            m = re.search(r"<span class='executive-summary'>(.*?)</span>\s*</section>", page, re.S) or re.search(r"executive-summary[^>]*>(.*?)</span>", page, re.S)
            r[7] = clean(m.group(1))[:700] if m else " "
        except Exception:
            pass
        time.sleep(0.2)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, todo))
    print(f"reports: {sum(1 for r in todo if r[7])} of {len(todo)} summaries read this run")

    built = datetime.now(timezone.utc).isoformat(timespec="seconds")
    reports.sort(key=lambda r: (r[10] != "published", -(int(r[2]) if r[2].isdigit() else 0), -int(re.sub(r"\D", "", r[1]) or 0)))
    fields = ["id", "num", "year", "title", "author", "authority", "authorityUrl", "summary", "url", "file", "status", "due", "hasSummary"]
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w") as f:
        json.dump({"built": built, "reports": reports}, f, separators=(",", ":"))
    slim = [r[:7] + [(r[7] or "").strip()[:260]] + r[8:12] for r in reports]  # what the site loads: shorter summaries
    with open(OUT, "w") as f:
        json.dump({"source": BASE, "built": built, "fields": fields[:12], "reports": slim}, f, separators=(",", ":"))
    try:
        match(reports)
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"reports: matching reports to bills failed ({e}); the report list was still saved")
    return 0


STOP = set("""a an and or the of to in for on by with from at as is are be this that these those its it into other such any all
certain report reports study studies virginia commonwealth state department board commission office council secretary act acts code
section chapter item annual plan program programs provide provides providing require requires required requirement requirements
establish establishes established establishment etc relating related use used including include includes new review make
report's general assembly fy fiscal year years each per under shall may within plus also not no one two three
""".split())


def words(s):
    return [w for w in re.findall(r"[a-z][a-z\-]{2,}", s.lower()) if w not in STOP]


def match(reports):
    pub = [r for r in reports if r[10] == "published" and r[2].isdigit()]
    docs = [Counter(words(f"{r[3]} {r[3]} {r[7]} {r[4]}")) for r in pub]
    df = Counter(w for d in docs for w in d)
    n = len(docs)
    idf = {w: math.log((n + 1) / (c + 1)) + 1 for w, c in df.items()}
    vecs, index = [], defaultdict(list)
    for i, d in enumerate(docs):
        v = {w: (1 + math.log(c)) * idf[w] for w, c in d.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        v = {w: x / norm for w, x in v.items()}
        vecs.append(v)
        for w, x in v.items():
            index[w].append((i, x))
    for path in glob.glob(os.path.join(ROOT, "*", "bills.json")):
        sid = os.path.basename(os.path.dirname(path))
        year = int(sid[:4])
        if year < 2010:
            continue
        bills = [b if isinstance(b, dict) else {"id": b[0], "title": b[1] if len(b) > 1 else ""} for b in json.load(open(path)).get("bills", [])]
        summaries = {}
        for dpath in glob.glob(os.path.join(os.path.dirname(path), "detail", "*.json")):
            for bid, d in json.load(open(dpath)).get("bills", {}).items():
                sm = d.get("summary") or ""
                summaries[bid] = clean(" ".join(map(str, sm)) if isinstance(sm, list) else str(sm))[:800]
        out = {}
        for b in bills:
            bid = b["id"]
            if re.match(r"^[HS][RJ]\d", bid) and re.search(r"commend|celebrat|memorial|life of", b.get("title", ""), re.I):
                continue
            q = Counter(words(f"{b.get('title', '')} {b.get('title', '')} {summaries.get(bid, '')}"))
            qv = {w: (1 + math.log(c)) * idf[w] for w, c in q.items() if w in idf}
            qn = math.sqrt(sum(x * x for x in qv.values())) or 1
            scores = defaultdict(float)
            for w, x in qv.items():
                if df[w] > n * 0.05:
                    continue
                for i, y in index[w]:
                    scores[i] += x / qn * y
            ranked = []
            for i, s in sorted(scores.items(), key=lambda t: -t[1]):
                ry = int(pub[i][2])
                if ry > year or ry < year - MATCH_YEARS:
                    continue
                if s < 0.18:
                    break
                r = pub[i]
                ranked.append([r[0], round(s, 3), r[1], r[2], r[3], r[4], r[8], r[9]])
                if len(ranked) == 5:
                    break
            if ranked:
                out[bid] = ranked
        with open(os.path.join(os.path.dirname(path), "reports-related.json"), "w") as f:
            json.dump(out, f, separators=(",", ":"))
        print(f"reports: {sid}: related reports for {len(out)} of {len(bills)} bills")


if __name__ == "__main__":
    sys.exit(main())
