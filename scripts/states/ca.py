"""California: the Legislative Counsel's public database download (pubinfo_<year>.zip, refreshed daily)."""
import io, re, zipfile, datetime as dt
from common import fetch, classify, clean, day
NAME = "California"
URL = "https://downloads.leginfo.legislature.ca.gov/pubinfo_{y}.zip"
ASSEMBLY = ("AB", "ACA", "ACR", "AJR", "HR")


def rows(z, name):
    n = next((x for x in z.namelist() if x.upper().endswith(name)), None)
    if not n:
        return []
    out = []
    for line in z.read(n).decode("utf-8", "replace").splitlines():
        out.append([("" if v == "NULL" else v.strip("`")) for v in line.split("\t")])
    return out


def one(y):
    try:
        z = zipfile.ZipFile(io.BytesIO(fetch(URL.format(y=y), timeout=900)))
    except Exception:
        return None
    bills_raw = [r for r in rows(z, "BILL_TBL.DAT") if len(r) >= 18 and r[2] == "0"]  # regular session only
    if not bills_raw:
        return None
    versions = {r[0]: r for r in rows(z, "BILL_VERSION_TBL.DAT") if len(r) >= 7}
    authors = {}
    for r in rows(z, "BILL_VERSION_AUTHORS_TBL.DAT"):
        if len(r) >= 10 and r[1] == "Legislator":
            authors.setdefault(r[0], []).append((r[9] != "Y", r[4] != "LEAD_AUTHOR", r[3]))
    hist = {}
    for r in rows(z, "BILL_HISTORY_TBL.DAT"):
        if len(r) >= 7:
            hist.setdefault(r[0], []).append(r)
    # Votes: committee and floor tallies. Hearings: which committee hears which bill on which day.
    loc = {r[1]: clean(r[4]) for r in rows(z, "LOCATION_CODE_TBL.DAT") if len(r) >= 5}
    motions = {r[0]: clean(r[1]) for r in rows(z, "BILL_MOTION_TBL.DAT") if len(r) >= 2}
    votes = {}
    for r in rows(z, "BILL_SUMMARY_VOTE_TBL.DAT"):
        if len(r) < 9:
            continue
        where = "Assembly floor" if r[1] == "AFLOOR" else "Senate floor" if r[1] == "SFLOOR" else loc.get(r[1], r[1])
        ch = "H" if r[1].startswith("A") or where.startswith("Asm") or where.startswith("Assembly") else "S"
        try:
            y_, n_, o_ = int(r[5] or 0), int(r[6] or 0), int(r[7] or 0)
        except ValueError:
            continue
        result = "Passed" if "PASS" in r[8].upper() else "Failed" if "FAIL" in r[8].upper() else clean(r[8]).strip("()").title()
        votes.setdefault(r[0], []).append([day(r[2]), ch, f"{where}: {motions.get(r[4], '')}".rstrip(": "), y_, n_, o_, result])
    agenda = {}
    for r in rows(z, "COMMITTEE_AGENDA_TBL.DAT"):
        if len(r) >= 9:
            agenda[(r[0], day(r[2]))] = (clean(r[1]), re.sub(r"\s+", " ", r[3]).strip(), clean(f"{r[7]} {r[8]}"))
    today = dt.date.today().isoformat()
    hear, sched = {}, {}
    for r in rows(z, "COMMITTEE_HEARING_TBL.DAT"):
        if len(r) < 5:
            continue
        d_ = day(r[3])
        com, tm, room = agenda.get((r[4], d_), (loc.get(r[4], r[4]), "", ""))
        com = loc.get(r[4], com) or com
        hear.setdefault(r[0], []).append([d_, com, tm, room])
        if d_ >= today:
            sched.setdefault((d_, tm, com, room), set()).add(r[0])
    keymap = {}
    bills = []
    for r in bills_raw:
        bill_key, mtype, num, state, chap = r[0], r[3], r[4], r[5], r[9]
        bid = f"{mtype}{int(num)}"
        origin = "H" if mtype in ASSEMBLY else "S"
        hs = sorted(hist.get(bill_key, []), key=lambda h: (h[2], int(h[6] or 0)), reverse=True)
        acts = [[day(h[2]), "H" if h[9] == "Assembly" else "S" if h[9] == "Senate" else "", clean(h[3])] for h in hs]
        v = versions.get(r[10]) or []
        names = [n for *_, n in sorted(authors.get(r[10], []))]
        texts = [a[2] for a in acts]
        if chap:
            cat, status = "law", f"Chapter {chap}, Statutes of {r[6]}"
        elif "veto" in state.lower():
            cat, status = "vetoed", "Vetoed"
        else:
            cat, status = classify(texts, any(a[1] and a[1] != origin for a in acts))
            if state.lower().startswith("enrolled"):
                cat, status = "passed", "Sent to the governor"
            elif state.lower().startswith("amended") and cat == "filed":
                status = state
        com = clean(r[15]) if r[15] and r[15] not in ("Desk",) else ""
        keymap[bill_key] = bid
        bills.append({"id": bid, "votes": sorted(votes.get(bill_key, []), key=lambda x: x[0], reverse=True)[:60],
                      "hearings": sorted(hear.get(bill_key, []), key=lambda x: x[0], reverse=True)[:20],
                      "title": clean(v[6] if len(v) > 6 else "", 300), "patron": names[0] if names else "", "sponsors": names[:40],
                      "origin": origin, "cat": cat, "status": status, "com": com, "last": acts[0][2] if acts else clean(r[17]),
                      "lastDate": acts[0][0] if acts else "", "intro": acts[-1][0] if acts else "", "actions": acts,
                      "url": f"https://leginfo.legislature.ca.gov/faces/billNavClient.xhtml?bill_id={bill_key}"})
    hearings = [{"date": d_, "time": tm, "committee": com, "room": room, "bills": sorted(keymap[k] for k in ks if k in keymap)}
                for (d_, tm, com, room), ks in sched.items()]
    return {"id": f"ca{y}", "hearings": [h for h in hearings if h["bills"]], "name": f"{y}–{y + 1} Regular Session", "ends": f"{y + 1}-09-30", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    while len(out) < 2 and y >= 2021:
        s = one(y)
        if s:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
