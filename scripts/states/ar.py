"""Arkansas: the Bureau of Legislative Research's session files (pipe-separated text, current session)."""
import re
from common import fetch, classify, clean, day
NAME = "Arkansas"
BASE = "https://arkleg.state.ar.us/Home/FTPDocument?path=%2FSessionInformation%2F"


def table(name):
    raw = fetch(BASE + name, timeout=180)
    txt = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
    return [[c.replace("\x00", "").strip() for c in line.split("|")] for line in txt.splitlines() if line.strip()]


def build():
    ms = table("LegislativeMeasures.txt")
    acts = {}
    for r in table("ChamberActions.txt"):
        if len(r) >= 10:
            acts.setdefault(r[9], []).append([day(r[5]), r[7] or r[1], clean(r[6])])
    sess = next((r[-1] for r in ms if r and re.match(r"\d{4}[A-Z]", r[-1])), "")
    year = int(sess[:4]) if sess else 0
    bills = []
    for r in ms:
        if len(r) < 17:
            continue
        bid = r[16] or f"{r[0]}{r[1]}{int(r[2])}"
        a = sorted(acts.get(bid, []), key=lambda x: x[0], reverse=True)
        origin = r[0]
        cat, status = classify([x[2] for x in a], any(x[1] and x[1] != origin for x in a))
        if any(re.search(r"\bact \d+|notification that .* is now act", x[2], re.I) for x in a):
            cat, status = "law", "Became law"
        bills.append({"id": bid, "title": clean(r[3], 300).capitalize(), "patron": clean(r[11] or r[15]), "origin": origin, "cat": cat, "status": status,
                      "com": "", "last": a[0][2] if a else "Filed", "lastDate": a[0][0] if a else day(r[13]), "intro": day(r[13]), "actions": a,
                      "url": f"https://arkleg.state.ar.us/Bills/Detail?id={bid}&ddBienniumSession={year}%2F{sess}"})
    return [{"id": f"ar{year}", "name": f"{year} Regular Session" if sess.endswith("R") else f"{year} Session", "ends": f"{year}-05-31", "year": year,
             "source": BASE + "LegislativeMeasures.txt", "bills": bills, "current": True}] if bills else []
