"""Wyoming: the Legislative Service Office's JSON bill list."""
import datetime as dt
from common import fetch_json, classify, clean, day, bill_id
NAME = "Wyoming"
URL = "https://web.wyoleg.gov/LsoService/api/BillInformation/{y}"


def one(y):
    try:
        data = fetch_json(URL.format(y=y))
    except Exception:
        return None
    if not data:
        return None
    bills = []
    for r in data:
        bid = bill_id(r.get("bill"))
        last = clean(r.get("lastAction"))
        cat, status = classify([last])
        if r.get("enrolledAct") or r.get("signedDate"):
            cat, status = "law", f"Enrolled act {clean(r.get('enrolledNumber') or r.get('enrolledAct'))}".strip()
        elif r.get("veto"):
            cat, status = "vetoed", "Vetoed"
        bills.append({"id": bid, "title": clean(r.get("catchTitle"), 300), "summary": clean(r.get("billTitle"), 3000), "patron": clean(r.get("sponsor")),
                      "origin": "H" if bid.startswith("H") else "S", "cat": cat, "status": status, "com": "",
                      "last": last, "lastDate": day(r.get("lastActionDate")), "intro": day(r.get("introduced")) if day(r.get("introduced")) else "",
                      "url": f"https://wyoleg.gov/Legislation/{y}/{r.get('bill')}"})
    return {"id": f"wy{y}", "name": f"{y} Session", "ends": f"{y}-04-30", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    out = []
    while len(out) < 2 and y >= 2024:
        s = one(y)
        if s:
            out.append(s)
        y -= 1
    if out:
        out[0]["current"] = True
    return out
