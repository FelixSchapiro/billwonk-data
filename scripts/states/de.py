"""Delaware: the General Assembly's own JSON listing of all legislation for an Assembly."""
import re, datetime as dt, json
from urllib.parse import urlencode
from common import fetch, classify, clean
NAME = "Delaware"
URL = "https://legis.delaware.gov/json/AllLegislation/GetAllLegislation"


def ms_date(s):
    m = re.search(r"\((\d+)\)", s or "")
    return dt.datetime.fromtimestamp(int(m.group(1)) / 1000, dt.timezone.utc).date().isoformat() if m else ""


def page(ga, n):
    import urllib.request
    from common import UA
    data = urlencode({"sort": "", "group": "", "filter": "", "selectedGA[0]": ga, "sponsorName": "", "fromIntroDate": "", "toIntroDate": "", "page": n, "pageSize": 500}).encode()
    req = urllib.request.Request(URL, data=data, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def one(ga):
    rows, n = [], 1
    while True:
        d = page(ga, n)
        rows += d.get("Data") or []
        if not d.get("Data") or len(rows) >= (d.get("Total") or 0) or n > 400:
            break
        n += 1
    if not rows:
        return None
    start = 2025 + (ga - 153) * 2
    bills = []
    for r in rows:
        code = re.sub(r"\s+", "", r.get("LegislationDisplayCode") or r.get("LegislationNumber") or "")
        if not code:
            continue
        st = clean(r.get("StatusName"))
        low = st.lower()
        origin = "H" if code.startswith("H") else "S"
        if low.startswith("signed") or "became law" in low or "without signature" in low:
            cat, status = "law", "Signed by the governor"
        elif "veto" in low:
            cat, status = "vetoed", "Vetoed"
        elif "passed" in low:
            other = ("senate" in low) if origin == "H" else ("house" in low)
            cat, status = ("passed" if other else "crossed"), st
        else:
            cat, status = classify([st])
            status = st or status
        bills.append({"id": code.split("w/")[0], "title": clean(r.get("ShortTitle") or r.get("LongTitle"), 300), "summary": clean(r.get("Synopsis"), 3000),
                      "patron": clean(r.get("Sponsor")), "origin": origin, "cat": cat, "status": status, "com": "", "last": st,
                      "lastDate": ms_date(r.get("LegislationStatusDateTime")), "intro": ms_date(r.get("IntroductionDateTime")),
                      "url": f"https://legis.delaware.gov/BillDetail?legislationId={r.get('LegislationId')}"})
    return {"id": f"de{start}", "name": f"{ga}rd General Assembly ({start}–{start + 1})", "ends": f"{start + 1}-06-30", "year": start, "source": URL, "bills": bills}


def build():
    ga = 153 + (dt.date.today().year + 1 - 2025) // 2
    out = []
    while len(out) < 2 and ga >= 151:
        try:
            s = one(ga)
        except Exception:
            s = None
        if s:
            out.append(s)
        ga -= 1
    if out:
        out[0]["current"] = True
    return out
