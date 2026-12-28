"""Montana: the legislature's JSON API (bills and legislators)."""
from common import fetch_json, classify, clean, day
NAME = "Montana"
API = "https://api.legmt.gov/"


def one(sess, people):
    data = fetch_json(f"{API}bills/v1/bills?sessionId={sess['id']}", timeout=300)
    year = int(str(sess["ordinals"])[:4])
    bills = []
    for r in data:
        if not r.get("billNumber") or not r.get("billType") or (r.get("sessionId") not in (None, sess["id"])):
            continue
        code = r["billType"].get("code") or ""
        bid = f"{code}{r['billNumber']}"
        d = r.get("draft") or {}
        sts = sorted(d.get("billStatuses") or [], key=lambda s: s.get("timeStamp") or "", reverse=True)
        acts = [[day(s.get("timeStamp")), "H" if (s.get("billStatusCode") or {}).get("chamber") == "HOUSE" else "S",
                 clean((s.get("billStatusCode") or {}).get("name"))] for s in sts]
        prog = clean(((sts[0].get("billProgressCategory") or {}).get("description")) if sts else "")
        origin = "H" if code.startswith("H") else "S"
        texts = [a[2] for a in acts]
        cat, status = classify(texts, any(a[1] != origin for a in acts if "(LC)" not in a[2]))
        if r.get("sessionLawChapterNumber") or r.get("sessionLawChapter"):
            cat, status = "law", f"Chapter {clean(r.get('sessionLawChapterNumber') or '')}".strip()
        elif prog:
            status = prog if cat in ("filed", "origin") else status
        spon = people.get(r.get("sponsorId")) or ""
        subj = [clean((s.get("subjectCode") or {}).get("description")) for s in d.get("subjects") or []]
        bills.append({"id": bid, "title": clean(d.get("shortTitle"), 300), "patron": spon, "sponsors": [spon] if spon else [], "origin": origin,
                      "cat": cat, "status": status, "com": "", "last": acts[0][2] if acts else "", "lastDate": acts[0][0] if acts else "",
                      "intro": "", "actions": [a for a in acts if "(LC)" not in a[2]] or acts[:3], "subjects": subj[:8],
                      "url": f"https://bills.legmt.gov/#/laws/bill/{sess['ordinals']}/{d.get('draftNumber') or ''}"})
    return {"id": f"mt{year}", "name": f"{year} Regular Session", "ends": f"{year}-06-30", "year": year, "source": f"{API}bills/v1/bills?sessionId={sess['id']}", "bills": bills}


def build():
    sessions = sorted(fetch_json(API + "legislators/v1/sessions"), key=lambda s: str(s.get("ordinals")), reverse=True)
    people = {}
    try:
        for p in fetch_json(API + "legislators/v1/legislators", timeout=300):
            people[p.get("id")] = clean(f"{p.get('firstName') or ''} {p.get('lastName') or ''}")
    except Exception:
        pass
    out = []
    for s in sessions:
        if str(s.get("type")) != "REGULAR":
            continue
        r = one(s, people)
        if r and r["bills"]:
            out.append(r)
        if len(out) == 2:
            break
    if out:
        out[0]["current"] = True
    return out
