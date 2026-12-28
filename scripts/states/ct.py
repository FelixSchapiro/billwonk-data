"""Connecticut: the General Assembly's CSV files (current year)."""
import csv, io
from common import fetch, classify, clean, day, bill_id
NAME = "Connecticut"
BASE = "https://www.cga.ct.gov/ftp/pub/data/"


def rows(name):
    return list(csv.DictReader(io.StringIO(fetch(BASE + name).decode("utf-8-sig", "replace"))))


def build():
    info = rows("bill_info.csv")
    hist = {}
    for h in rows("bill_history.csv"):
        hist.setdefault(h["bill_num"], []).append(h)
    year = int(info[0]["sess_year"]) if info else 0
    bills = []
    for r in info:
        num = r["bill_num"]
        bid = bill_id(num)
        hs = sorted(hist.get(num, []), key=lambda h: (h.get("act_date") or "", int(h.get("sort_order") or 0)), reverse=True)
        acts = [[day(h["act_date"]), "", clean(f"{h['act_desc']} {h.get('qual1', '')} {h.get('qual2', '')}")] for h in hs]
        texts = [a[2] for a in acts]
        cat, status = classify(texts)
        if any("PUBLIC ACT" in t.upper() or "SPECIAL ACT" in t.upper() for t in texts):
            cat, status = "law", "Became law"
        com = next((clean(h.get("qual1")) for h in hs if "COMM" in (h.get("act_desc") or "").upper() and h.get("qual1")), "")
        n = int(''.join(c for c in num if c.isdigit()) or 0)
        bills.append({"id": bid, "title": clean(r.get("bill_title"), 300), "summary": clean(r.get("stmt_purp"), 3000),
                      "patron": "", "origin": "H" if bid.startswith("H") else "S", "cat": cat, "status": status, "com": com,
                      "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "", "intro": day(r.get("filed_date")) or (acts[-1][0] if acts else ""),
                      "actions": acts,
                      "url": f"https://www.cga.ct.gov/asp/cgabillstatus/cgabillstatus.asp?selBillType=Bill&which_year={year}&bill_num={n}"})
    return [{"id": f"ct{year}", "name": f"{year} Session", "ends": f"{year}-07-15", "year": year, "source": BASE + "bill_info.csv", "bills": bills, "current": True}]
