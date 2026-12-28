"""New Hampshire: the General Court's dynamic data dump (pipe-separated text files, current year)."""
import csv, io, re
from common import fetch, classify, clean, day, bill_id
NAME = "New Hampshire"
BASE = "https://gc.nh.gov/dynamicdatadump/"


def table(name):
    txt = fetch(BASE + name).decode("utf-8-sig", "replace")
    return [r for r in csv.reader(io.StringIO(txt), delimiter="|") if r]


def build():
    lsrs = table("LSRs.txt")
    people = {}
    for r in table("legislators.txt"):
        if len(r) > 2:
            people[r[0]] = clean(f"{r[2]} {r[1]}")
    spons = {}
    for r in table("LsrSponsors.txt"):
        if len(r) >= 3:
            spons.setdefault((r[0], r[1].lstrip("0")), []).append((r[-1] == "1", people.get(r[2], "")))
    dock = {}
    for r in table("Docket.txt"):
        if len(r) >= 6:
            dock.setdefault((r[0], r[1].lstrip("0")), []).append(r)
    year = int(lsrs[0][0]) if lsrs else 0
    bills = []
    for r in lsrs:
        if len(r) < 12 or not r[10].strip():
            continue  # not yet a numbered bill
        key = (r[0], r[1].lstrip("0"))
        bid = bill_id(r[10])
        acts = []
        for d in dock.get(key, []):
            acts.append([day(d[2]), d[4], clean(d[5])])
        acts.sort(key=lambda a: a[0], reverse=True)
        origin = "H" if bid.startswith("H") else "S"
        cat, status = classify([a[2] for a in acts], any(a[1] and a[1] != origin for a in acts))
        sp = [n for prime, n in sorted(spons.get(key, []), key=lambda x: not x[0]) if n]
        m = re.match(r"([A-Z]+)(\d+)", bid)
        bills.append({"id": bid, "title": clean(r[2], 300), "patron": sp[0] if sp else "", "sponsors": sp[:40], "origin": origin,
                      "cat": cat, "status": status, "com": "", "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "",
                      "intro": day(r[22]) if len(r) > 22 else "", "actions": acts,
                      "url": f"https://gc.nh.gov/bill_status/billinfo.aspx?id=&txtFormat=html&sy={year}&b={bid}" if m else ""})
    return [{"id": f"nh{year}", "name": f"{year} Session", "ends": f"{year}-07-31", "year": year, "source": BASE, "bills": bills, "current": True}]
