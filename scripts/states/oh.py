"""Ohio: the legislature's JSON API for a General Assembly."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from common import fetch_json, clean, bill_id, day
NAME = "Ohio"
URL = "https://search-prod.lis.state.oh.us/api/v2/general_assembly_{ga}/legislation"
VERSION_CAT = [("enrolled", "passed", "Passed the General Assembly"), ("passed by the senate", None, None), ("passed by the house", None, None),
               ("reported", "origin", "Reported by committee"), ("introduced", "filed", "Introduced")]


def actions(ga, num):
    try:
        rows = fetch_json(f"{URL.format(ga=ga)}/{num}/actions/", timeout=60)
    except Exception:
        return []
    out = []
    for a in rows:
        com = a.get("committee") or a.get("cmte_name") or ""
        out.append([day(a.get("occurred")), "H" if a.get("chamber") == "House" else "S" if a.get("chamber") == "Senate" else "",
                    clean(f"{a.get('description') or a.get('action') or ''}{' ' + com if com else ''}")])
    return sorted(out, key=lambda x: x[0], reverse=True)


def meetings(ga, num):
    try:
        rows = fetch_json(f"{URL.format(ga=ga)}/{num}/meetings/", timeout=60)
    except Exception:
        return []
    out = []
    for m in rows or []:
        if m.get("canceled"):
            continue
        tm = m.get("meeting_time") or ""
        try:
            tm = dt.datetime.strptime(tm, "%H:%M").strftime("%-I:%M %p") if tm else ("After session" if m.get("after_session") else "")
        except ValueError:
            pass
        out.append([m.get("meeting_date") or "", f"{m.get('chamber') or ''} {m.get('committee') or ''}".strip(), tm, clean(m.get("location"))])
    return sorted(out, reverse=True)


def one(ga, with_actions=False):
    try:
        data = fetch_json(URL.format(ga=ga))
    except Exception:
        return None
    if not data:
        return None
    acts, meets = {}, {}
    if with_actions:
        with ThreadPoolExecutor(6) as ex:
            acts = dict(zip([r.get("number") for r in data], ex.map(lambda r: actions(ga, r.get("number")), data)))
            meets = dict(zip([r.get("number") for r in data], ex.map(lambda r: meetings(ga, r.get("number")), data)))
    today = dt.date.today().isoformat()
    sched = {}
    start = 2025 + (ga - 136) * 2
    bills = []
    for r in data:
        bid = bill_id(r.get("number") or r.get("name"))
        origin = "H" if bid.startswith("H") else "S"
        v = clean(r.get("version"))
        lv = v.lower()
        cat, status = "filed", v or "Introduced"
        if r.get("governor_signed_date") or r.get("effective_date"):
            cat, status = "law", "Signed by the governor"
        elif "enrolled" in lv:
            cat = "passed"
        elif "passed by the" in lv:
            passed_other = ("senate" in lv) == (origin == "H")
            cat = "crossed" if not passed_other or "concur" not in lv else "passed"
        elif "reported" in lv or "substitute" in lv:
            cat = "origin"
        sp = [clean(s.get("full_name")) for s in r.get("sponsors") or []]
        co = [clean(s.get("full_name")) for s in r.get("cosponsors") or []]
        subj = sorted({clean(s.get("primary")) for s in r.get("subjects") or [] if s.get("primary")})
        al = acts.get(r.get("number")) or []
        com = next((a[2].split("Refer to Committee ", 1)[-1] for a in al if "Refer to Committee" in a[2]), "")
        hs = meets.get(r.get("number")) or []
        for h in hs:
            if h[0] >= today:
                sched.setdefault(tuple(h), []).append(bid)
        bills.append({"id": bid, "hearings": hs[:20], "title": clean(r.get("short_title"), 300), "summary": clean(r.get("long_title"), 3000),
                      "patron": sp[0] if sp else "", "sponsors": sp + co, "origin": origin, "cat": cat, "status": status, "com": com,
                      "last": al[0][2] if al else v, "lastDate": al[0][0] if al else (r.get("governor_signed_date") or "")[:10],
                      "intro": al[-1][0] if al else "", "actions": al, "subjects": subj,
                      "url": f"https://www.legislature.ohio.gov/legislation/{ga}/{r.get('number')}"})
    hearings = [{"date": d_, "time": tm, "committee": c, "room": room, "bills": sorted(b)} for (d_, c, tm, room), b in sched.items()] if with_actions else None
    return {"id": f"oh{start}", "hearings": hearings, "name": f"{ga}th General Assembly ({start}–{start + 1})", "ends": f"{start + 1}-12-31", "year": start, "source": URL.format(ga=ga), "bills": bills}


def build():
    ga = 136 + (dt.date.today().year + 1 - 2025) // 2
    out = []
    while len(out) < 2 and ga >= 135:
        s = one(ga, with_actions=not out)
        if s:
            out.append(s)
        ga -= 1
    if out:
        out[0]["current"] = True
    return out
