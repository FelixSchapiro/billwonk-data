"""Fiscal impact statements, read into plain facts for bill pages. LIS lists each statement's PDF (lis.blob.core.windows.net);
this reads each new one once with pdftotext and keeps: the agency, the bill version, whether a budget amendment is needed,
the estimate's status, the cost or revenue table by fiscal year, and the start of its summary.
Writes public/data/{session}/fiscal.json for the current and last regular sessions. Statements already read are kept in
cache/fiscal.json. The file host has no robots.txt (it answers 400), so under RFC 9309 it sets no limits; still one PDF a second."""
import datetime as dt, glob, json, os, re, subprocess, sys, tempfile, time, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "public", "data")
CACHE = os.path.join(ROOT, "cache", "fiscal.json")
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}
MAX_NEW = int(os.environ.get("FISCAL_MAX", "1500"))
VERSIONS = ["Introduced", "Substitute", "Engrossed", "In Committee", "Enrolled", "Chapter", "Reenrolled"]


def pdf_text(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                data = r.read()
            break
        except Exception as e:
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(4 * (i + 1))
    else:
        return None
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        r = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=120)
    return r.stdout.decode("utf-8", "replace")


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def parse(t):
    lines = t.splitlines()
    head = [l.strip() for l in lines[:6] if l.strip()]
    agency = next((h for h in head if "fiscal impact statement" not in h.lower() and not h.lower().startswith("published")), "")
    if agency.isupper():
        agency = agency.title().replace(" Of ", " of ").replace(" And ", " and ").replace(" For ", " for ")
    date = ""
    m = re.search(r"Published:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", t)
    if m:
        date = dt.datetime.strptime(m[1], "%B %d, %Y").strftime("%Y-%m-%d")
    else:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", t)
        if m:
            date = f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    ver = ""
    m = re.search(r"Version:\s*([A-Za-z ]+)", t)
    if m:
        ver = clean(m[1])
    else:
        m = re.search(r"\bX\s+(" + "|".join(VERSIONS) + r")\b", t)
        ver = m[1] if m else ""
    budget = None
    m = re.search(r"Budget amendment necessary:\s*(Yes|No)", t, re.I)
    if m:
        budget = m[1].lower() == "yes"
    elif "☒ Budget" in t:
        budget = True
    elif re.search(r"☒\s*None", t):
        budget = False
    status = ""
    if re.search(r"No Fiscal Impact", t, re.I) or re.search(r"does not anticipate a fiscal impact", t, re.I):
        status = "No fiscal impact"
    m = re.search(r"Fiscal Impact Estimates? (?:are|is):\s*(Preliminary|Final|Indeterminate)", t, re.I)
    if m:
        status = m[1].capitalize() + " estimate"
    if re.search(r"cannot be determined|indeterminate", t, re.I) and not status:
        status = "Cost can't be determined yet"
    rows, kind = [], ""
    sec7 = re.split(r"\n\s*8\.\s*Fiscal implications", t, 1)[0]
    for l in sec7.splitlines():
        if re.search(r"Expenditure Impact", l, re.I):
            kind = "cost"
        elif re.search(r"Revenue Impact", l, re.I):
            kind = "revenue"
        elif re.search(r"Savings", l, re.I) and kind:
            kind = "savings"
        m = re.match(r"^\s*(20\d\d(?:\s*-\s*\d{2,4})?)\s{2,}(.+)$", l)
        if m and kind:
            parts = [p for p in re.split(r"\s{2,}", m[2].strip()) if p]
            if parts:
                rows.append([kind, m[1].replace(" ", ""), parts[0], parts[-1] if len(parts) > 1 else ""])
    summary = ""
    m = re.search(r"Fiscal Summary\s*\n(.*?)\n\s*(Fiscal Analysis|Revenue\s*\n)", t, re.S)
    if m:
        summary = clean(m[1])
    else:
        m = re.search(r"8\.\s*Fiscal implications:?\s*\n(.*?)(\n\s*9\.\s|\Z)", t, re.S)
        if m:
            body = re.sub(r"\n.*\s-\d+-\s.*\n", "\n", m[1])  # page footers
            paras = [clean(p) for p in re.split(r"\n\s*\n", body) if clean(p)]
            paras = [p for p in paras if len(p) > 60]  # skip headings like "Administrative Costs"
            # Agencies repeat routine lines about their own systems; the paragraphs with figures say what the bill costs.
            boiler = re.compile(r"considers this bill as routine|does not require significant changes to the Department|IRMS", re.I)
            useful = [p for p in paras if not boiler.search(p)] or paras
            useful.sort(key=lambda p: 0 if re.search(r"\$|million|impact|estimate", p, re.I) else 1)
            summary = " ".join(useful[:2])
    if len(summary) > 520:
        summary = summary[:500].rsplit(" ", 1)[0] + "…"
    return {"agency": agency[:90], "date": date, "ver": ver, "budget": budget, "status": status, "rows": rows[:12], "summary": summary}


def main():
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    cur = json.load(open(os.path.join(DATA, "sessions.json")))["current"]
    sessions = [cur, f"{int(cur[:4]) - 1}1"]
    new = 0
    for sid in sessions:
        urls = {}
        for f in glob.glob(os.path.join(DATA, sid, "detail", "*.json")):
            for bid, b in (json.load(open(f)).get("bills") or {}).items():
                if b.get("fiscal"):
                    urls[bid] = b["fiscal"]
        out = {}
        for bid, lst in sorted(urls.items()):
            for u in lst:
                if u not in cache and new < MAX_NEW:
                    t = pdf_text(u)
                    new += 1
                    if t:
                        try:
                            cache[u] = parse(t)
                        except Exception as e:
                            print(f"  parse {u}: {e}", file=sys.stderr)
                    time.sleep(1)
                if u in cache:
                    out.setdefault(bid, []).append({"u": u, **cache[u]})
        for bid in out:
            out[bid].sort(key=lambda s: s.get("date") or "")
        path = os.path.join(DATA, sid, "fiscal.json")
        doc = {"bills": out, "generated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ")}
        old = json.load(open(path)) if os.path.exists(path) else {}
        if old.get("bills") != out:
            json.dump(doc, open(path, "w"), separators=(",", ":"))
        print(f"{sid}: {len(out)} bills with statements", file=sys.stderr)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w"), separators=(",", ":"))
    print(f"read {new} new statements", file=sys.stderr)


if __name__ == "__main__":
    main()
