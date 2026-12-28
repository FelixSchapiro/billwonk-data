"""New Jersey: the Legislature's public database (Microsoft Access file), read with mdbtools."""
import csv, io, os, re, shutil, subprocess, tempfile, datetime as dt
from common import fetch, classify, clean, day
NAME = "New Jersey"
URL = "https://pub.njleg.gov/leg-databases/{y}data/DB{y}.zip"


def table(mdb, name):
    try:
        out = subprocess.run(["mdb-export", mdb, name], capture_output=True, timeout=600, check=True).stdout.decode("latin-1")
    except Exception:
        return []
    rows = list(csv.DictReader(io.StringIO(out)))
    if rows:
        print(f"  nj {name}: {len(rows)} rows, columns {list(rows[0].keys())[:14]}", flush=True)
    return rows


def g(r, *names):
    for n in names:
        for k in r:
            if k.lower() == n.lower():
                return (r[k] or "").strip()
    return ""


def one(y):
    if not shutil.which("mdb-export"):
        print("  nj: mdbtools is not installed", flush=True)
        return None
    import zipfile
    try:
        raw = fetch(URL.format(y=y), timeout=1800)
    except Exception:
        return None
    tmp = tempfile.mkdtemp()
    z = zipfile.ZipFile(io.BytesIO(raw))
    name = next(n for n in z.namelist() if n.lower().endswith(".mdb"))
    z.extract(name, tmp)
    del raw, z
    mdb = os.path.join(tmp, name)
    main = table(mdb, "MainBill")
    hist, spon, people = {}, {}, {}
    for r in table(mdb, "BillHist"):
        hist.setdefault(f"{g(r, 'BillType')}{g(r, 'BillNumber')}", []).append(r)
    for r in table(mdb, "Roster"):
        people[g(r, "RosterKey", "Roster Key")] = clean(f"{g(r, 'FirstName')} {g(r, 'LastName')}")
    for r in table(mdb, "BillSpon"):
        spon.setdefault(f"{g(r, 'BillType')}{g(r, 'BillNumber')}", []).append(r)
    shutil.rmtree(tmp, ignore_errors=True)
    bills = []
    for r in main:
        typ, num = g(r, "BillType"), g(r, "BillNumber")
        if not typ or not num.isdigit():
            continue
        key = f"{typ}{num}"
        bid = f"{typ}{int(num)}"
        hs = sorted(hist.get(key, []), key=lambda h: g(h, "DateAction", "ActionDate", "Date"), reverse=True)
        acts = [[day(g(h, "DateAction", "ActionDate", "Date")), g(h, "House")[:1], clean(g(h, "Action"))] for h in hs]
        origin = "H" if typ.startswith("A") else "S"
        texts = [a[2] for a in acts]
        cat, status = classify(texts, any(a[1] and a[1] not in (origin, "A" if origin == "H" else "S") for a in acts))
        if any(re.search(r"approved p\.?l\.|approved by the governor|chapter \d+", t, re.I) for t in texts):
            cat, status = "law", "Signed by the governor"
        sp = sorted(spon.get(key, []), key=lambda s: (g(s, "Type") not in ("Primary", "P"), int(g(s, "Sequence") or 0) if g(s, "Sequence").isdigit() else 0))
        names = [people.get(g(s, "Sponsor", "RosterKey")) or g(s, "Sponsor") for s in sp]
        names = [n for n in names if n]
        bills.append({"id": bid, "title": clean(g(r, "Synopsis") or g(r, "Abstract"), 300), "summary": clean(g(r, "Abstract"), 2000), "patron": names[0] if names else "",
                      "sponsors": names[:40], "origin": origin, "cat": cat, "status": status, "com": clean(g(r, "CurrentStatus")),
                      "last": acts[0][2] if acts else clean(g(r, "LastSessionAction")), "lastDate": acts[0][0] if acts else "", "intro": day(g(r, "IntroDate")) or (acts[-1][0] if acts else ""),
                      "actions": acts, "url": f"https://www.njleg.state.nj.us/bill-search/{y}/{typ}{int(num)}"})
    if not bills:
        return None
    return {"id": f"nj{y}", "name": f"{y}–{y + 1} Session", "ends": f"{y + 2}-01-12", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= y % 2  # sessions start in even years
    for yy in (y, y - 2):
        s = one(yy)
        if s:
            s["current"] = True
            return [s]
    return []
