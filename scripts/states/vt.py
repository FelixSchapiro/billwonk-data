"""Vermont: the legislature's JSON list of bills introduced in a two-year session, with act numbers once enacted."""
import datetime as dt
from common import fetch_json, clean, day
NAME = "Vermont"
URL = "https://legislature.vermont.gov/bill/loadBillsIntroduced/{y}/House"


def one(end):
    try:
        data = fetch_json(URL.format(y=end), timeout=180).get("data") or []
    except Exception:
        return None
    if not data:
        return None
    bills, seen = [], set()
    for r in data:
        num = clean(r.get("BillNumber")).replace(".", "").replace(" ", "")
        if not num or num in seen:
            continue
        seen.add(num)
        act = clean(r.get("ActNo"))
        cat, status = ("law", f"Act {act}") if act else ("filed", "Introduced")
        bills.append({"id": num, "title": clean(r.get("Title"), 300), "patron": "", "origin": clean(r.get("Body"))[:1] or num[0], "cat": cat, "status": status,
                      "com": "", "last": status, "lastDate": "", "intro": day(r.get("SortMeetingDate")),
                      "url": f"https://legislature.vermont.gov/bill/status/{end}/{clean(r.get('BillNumber')).replace(' ', '')}"})
    return {"id": f"vt{end - 1}", "name": f"{end - 1}–{end} Session", "ends": f"{end}-06-30", "year": end - 1, "source": URL.format(y=end), "bills": bills}


def build():
    y = dt.date.today().year + 1
    end = y + (y % 2)  # sessions end in even years
    out = []
    while len(out) < 2 and end >= 2022:
        s = one(end)
        if s and len(s["bills"]) > 5:
            out.append(s)
        end -= 2
    if out:
        out[0]["current"] = True
    return out
