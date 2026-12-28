"""Arizona: the legislature's JSON API (bill list per session, sponsors per bill)."""
import re
from concurrent.futures import ThreadPoolExecutor
from common import fetch_json, clean, day, bill_id
NAME = "Arizona"
API = "https://apps.azleg.gov/api/"


def sponsor(bid):
    try:
        rows = fetch_json(f"{API}BillSponsor/?id={bid}", timeout=60)
        rows.sort(key=lambda r: (r.get("SponsorType") != "Prime", r.get("DisplayOrder") or 99))
        return [clean((r.get("Legislator") or {}).get("FullName")) for r in rows if (r.get("Legislator") or {}).get("FullName")]
    except Exception:
        return []


def one(s):
    data = fetch_json(f"{API}Bill/?sessionId={s['SessionId']}", timeout=600)
    items = data.get("ListItems", data) if isinstance(data, dict) else data
    if not items:
        return None
    with ThreadPoolExecutor(6) as ex:
        spons = dict(zip([r["BillId"] for r in items], ex.map(sponsor, [r["BillId"] for r in items])))
    year = int(s["Name"][:4])
    bills = []
    for r in items:
        bid = bill_id(r.get("Number"))
        origin = "H" if bid.startswith("H") else "S"
        dates = []
        for k, v in r.items():
            if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}T", v) and k not in ("PreFileDate",):
                dates.append((v[:10], k))
        dates.sort(reverse=True)
        disp = clean(r.get("FinalDisposition"))
        gov = clean(r.get("GovernorAction"))
        other_read = r.get("Senate1stRead") if origin == "H" else r.get("House1stRead")
        if r.get("ChapterNumber") or gov.lower().startswith("signed") or "chapter" in disp.lower():
            cat, status = "law", f"Chapter {clean(r.get('ChapterNumber'))}" if r.get("ChapterNumber") else "Signed by the governor"
        elif "veto" in (gov + disp).lower():
            cat, status = "vetoed", "Vetoed"
        elif disp:
            cat, status = "dead", disp
        elif r.get("TransmitToGovernor") or r.get("TransmittedToGovernor"):
            cat, status = "passed", "Sent to the governor"
        elif other_read:
            cat, status = "crossed", "Passed one chamber"
        elif r.get("House2ndRead") or r.get("Senate2ndRead"):
            cat, status = "filed", "In committee"
        else:
            cat, status = "filed", "Introduced"
        last = re.sub(r"([a-z])([A-Z0-9])", r"\1 \2", dates[0][1]).replace("1st", "first").replace("2nd", "second").replace("3rd", "third") if dates else ""
        sp = spons.get(r["BillId"]) or []
        bills.append({"id": bid, "title": clean(r.get("ShortTitle"), 300), "summary": clean(r.get("NOWTitle") or r.get("Description"), 2000),
                      "patron": sp[0] if sp else "", "sponsors": sp[:40], "origin": origin, "cat": cat, "status": status, "com": "",
                      "last": disp or gov or last, "lastDate": dates[0][0] if dates else "", "intro": day(r.get("DateIntroduced")) or day(r.get("PreFileDate")),
                      "url": f"https://apps.azleg.gov/BillStatus/BillOverview/{r['BillId']}"})
    return {"id": f"az{year}", "name": clean(s["Name"]), "ends": f"{year}-07-31", "year": year, "source": f"{API}Bill/?sessionId={s['SessionId']}", "bills": bills}


def build():
    sessions = [s for s in fetch_json(API + "Session/") if s.get("Code", "").endswith("R")]
    sessions.sort(key=lambda s: s["SessionId"], reverse=True)
    out = []
    for s in sessions[:3]:
        r = one(s)
        if r:
            out.append(r)
        if len(out) == 2:
            break
    if out:
        out[0]["current"] = True
    return out
