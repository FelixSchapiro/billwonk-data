"""Maryland: the General Assembly's bulk JSON of every bill in a session."""
from common import fetch_json, classify, clean, day, bill_id
NAME = "Maryland"
URL = "https://mgaleg.maryland.gov/{y}RS/misc/billsmasterlist/legislation.json"


def one(y):
    try:
        data = fetch_json(URL.format(y=y))
    except Exception:
        return None
    if not data:
        return None
    import datetime as dt
    today = dt.date.today().isoformat()
    bills, sched = [], {}
    for r in data:
        bid = bill_id(r.get("BillNumber"))
        origin = "H" if bid.startswith("H") else "S"
        acts = []
        def add(date, ch, text):
            if date and text:
                acts.append([day(date), ch, clean(text)])
        opp = "S" if origin == "H" else "H"
        for side, ch in (("HouseOfOrigin", origin), ("OppositeHouse", opp)):
            add(r.get(f"FirstReadingDate{side}"), ch, f"First reading, {r.get('CommitteePrimaryOrigin' if side == 'HouseOfOrigin' else 'CommitteePrimaryOpposite') or ''}".strip(", "))
            add(r.get(f"HearingDateTimePrimary{side}"), ch, "Hearing")
            add(r.get(f"ReportDate{side}"), ch, f"Committee report: {r.get(f'ReportAction{side}') or ''}")
            add(r.get(f"SecondReadingDate{side}"), ch, f"Second reading: {r.get(f'SecondReadingAction{side}') or ''}")
            add(r.get(f"ThirdReadingDate{side}"), ch, f"Third reading: {r.get(f'ThirdReadingAction{side}') or ''}")
        acts.sort(key=lambda a: a[0], reverse=True)
        st = clean(r.get("Status"))
        texts = [st] + [a[2] for a in acts]
        if clean(r.get("ChapterNumber")):
            cat, status = "law", f"Chapter {clean(r.get('ChapterNumber'))}"
        elif "veto" in st.lower():
            cat, status = "vetoed", "Vetoed"
        elif r.get("PassedByMGA"):
            cat, status = "passed", "Passed the General Assembly"
        else:
            cat, status = classify(texts, bool(r.get("FirstReadingDateOppositeHouse")))
            if r.get("FirstReadingDateOppositeHouse"):
                cat, status = "crossed", "Passed one chamber"
        com = r.get("CommitteePrimaryOpposite") if r.get("FirstReadingDateOppositeHouse") else r.get("CommitteePrimaryOrigin")
        hearings = []
        for side, ch in (("HouseOfOrigin", origin), ("OppositeHouse", "S" if origin == "H" else "H")):
            for kind, cfield in (("Primary", f"CommitteePrimary{'Origin' if side == 'HouseOfOrigin' else 'Opposite'}"), ("Secondary", f"CommitteeSecondary{'Origin' if side == 'HouseOfOrigin' else 'Opposite'}")):
                when = r.get(f"HearingDateTime{kind}{side}")
                cname = clean(r.get(cfield))
                if when and cname:
                    d_, tm = when[:10], when[11:16]
                    tm12 = dt.datetime.strptime(tm, "%H:%M").strftime("%-I:%M %p") if tm and tm != "00:00" else ""
                    full = f"{'House' if ch == 'H' else 'Senate'} {cname}"
                    hearings.append([d_, full, tm12, ""])
                    if d_ >= today:
                        sched.setdefault((d_, tm12, full), []).append(bid)
        bills.append({"id": bid, "hearings": sorted(hearings, reverse=True), "title": clean(r.get("Title"), 300), "summary": clean(r.get("Synopsis"), 3000),
                      "patron": clean(r.get("SponsorPrimary")), "sponsors": [clean(s.get("Name")) for s in r.get("Sponsors") or []][:60],
                      "origin": origin, "cat": cat, "status": status, "com": clean(com), "last": st,
                      "lastDate": acts[0][0] if acts else "", "intro": day(r.get("FirstReadingDateHouseOfOrigin")), "actions": acts,
                      "subjects": [clean(x.get("Name") if isinstance(x, dict) else x) for x in (r.get("BroadSubjects") or [])][:12],
                      "related": [bill_id(r["CrossfileBillNumber"])] if r.get("CrossfileBillNumber") else [],
                      "url": f"https://mgaleg.maryland.gov/mgawebsite/Legislation/Details/{r.get('BillNumber', '').lower()}?ys={y}RS"})
    return {"id": f"md{y}", "hearings": [{"date": d_, "time": tm, "committee": c, "room": "", "bills": sorted(b)} for (d_, tm, c), b in sched.items()],
            "name": f"{y} Regular Session", "ends": f"{y}-05-31", "year": y, "source": URL.format(y=y), "bills": bills}


def build(now=None):
    import datetime as dt
    y = (now or dt.date.today()).year + 1
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y)
        if s:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
