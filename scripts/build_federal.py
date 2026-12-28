"""Federal bills and members for BillWonk, from official bulk data. No key needed.

Bills: the Government Publishing Office's Bill Status bulk files (one zip per bill type per Congress).
Members and committees: the public congress-legislators data set.
Writes public/data/us{congress}/bills.json, detail/{TYPE}-{n//100}.json and members.json.
Only rewrites a file when its content changed. Not listed in sessions.json yet, so the site doesn't show it.
"""
import datetime as dt
import io
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor

OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
TYPES = ["hr", "s", "hjres", "sjres", "hconres", "sconres", "hres", "sres"]
UA = {"User-Agent": "BillWonk data refresh (public bulk data)"}
LEG = "https://unitedstates.github.io/congress-legislators/"
CACHE = os.path.join(os.path.dirname(__file__), "..", "cache", "fed-votes.json")
TYPE_URL = {"hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution", "sjres": "senate-joint-resolution",
            "hconres": "house-concurrent-resolution", "sconres": "senate-concurrent-resolution", "hres": "house-resolution", "sres": "senate-resolution"}
LIST_FIELDS = ["id", "title", "patron", "pid", "party", "state", "origin", "cat", "status", "com", "loc", "last", "lastDate", "po", "pt", "law", "intro", "cos", "policy"]


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def vote_detail(url):
    """Question, result, yea and nay totals, and how each Virginia member voted, from one roll-call file."""
    raw = get(url)
    if not raw:
        return None
    root = ET.fromstring(raw)
    va = []
    if root.tag == "rollcall-vote":
        q = tx(root, "vote-metadata/vote-question")
        res = tx(root, "vote-metadata/vote-result")
        yea = tx(root, "vote-metadata/vote-totals/totals-by-vote/yea-total") or "0"
        nay = tx(root, "vote-metadata/vote-totals/totals-by-vote/nay-total") or "0"
        for rv in root.findall("vote-data/recorded-vote"):
            lg = rv.find("legislator")
            if lg is not None and lg.get("state") == "VA":
                va.append([lg.get("name-id"), (lg.text or "").strip(), tx(rv, "vote")])
    else:
        q = tx(root, "question") or tx(root, "vote_question_text")
        res = tx(root, "vote_result")
        yea, nay = tx(root, "count/yeas") or "0", tx(root, "count/nays") or "0"
        for mm in root.findall("members/member"):
            if tx(mm, "state") == "VA":
                va.append(["lis:" + tx(mm, "lis_member_id"), tx(mm, "last_name"), tx(mm, "vote_cast")])
    return {"q": q[:200], "r": res[:80], "y": int(yea or 0), "n": int(nay or 0), "va": va}


def load_votes(urls):
    cache = {}
    if os.path.exists(CACHE):
        try:
            cache = json.load(open(CACHE))
        except Exception:
            cache = {}
    todo = [u for u in urls if u and u not in cache]
    print(f"roll calls: {len(urls)} linked, {len(todo)} to fetch")
    def one(u):
        try:
            return u, vote_detail(u)
        except Exception as e:
            print(f"vote {u}: {e}")
            return u, None
    with ThreadPoolExecutor(4) as ex:
        for u, d in ex.map(one, todo):
            if d:
                cache[u] = d
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w") as f:
        json.dump(cache, f, separators=(",", ":"))
    return cache


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(5 * (i + 1))


def write_if_changed(path, obj, ignore=("generated",)):
    if os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
            if {k: v for k, v in old.items() if k not in ignore} == {k: v for k, v in obj.items() if k not in ignore}:
                return False
        except Exception:
            pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    return True


def current_congress(today=None):
    t = today or dt.date.today()
    c = (t.year - 1789) // 2 + 1
    # A new Congress starts January 3 of odd years.
    if t.year % 2 == 1 and (t.month, t.day) < (1, 3):
        c -= 1
    return c


def tx(el, path, default=""):
    x = el.find(path) if el is not None else None
    return (x.text or "").strip() if x is not None and x.text else default


def strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip()


def status_of(kind, acts, laws, origin):
    """Category, plain status, passed origin chamber, passed the other chamber."""
    texts = [a[1] for a in acts]
    low = " | ".join(texts).lower()
    in_h = "passed/agreed to in house" in low or "passed house" in low
    in_s = "passed/agreed to in senate" in low or "passed senate" in low
    po, pt = (in_h, in_s) if origin == "H" else (in_s, in_h)
    if laws or "became public law" in low or "became private law" in low:
        return "law", "Became law", po, pt
    if "vetoed by president" in low and "passed over veto" not in low.replace("veto override", ""):
        return "vetoed", "Vetoed", po, pt
    if kind in ("hres", "sres"):
        return ("passed", "Agreed to", True, False) if po else ("origin", "Introduced", False, False)
    if "presented to president" in low:
        return "passed", "Sent to the President", po, pt
    if po and pt:
        return "passed", "Passed both chambers", po, pt
    if po:
        return "crossed", f"Passed the {'House' if origin == 'H' else 'Senate'}", po, pt
    if "failed of passage" in low or "motion to proceed rejected" in low:
        return "dead", "Failed", po, pt
    if any(w in low for w in ("reported by", "ordered to be reported", "placed on the union calendar", "placed on senate legislative calendar", "placed on the house calendar")):
        return "origin", "Reported by committee", po, pt
    return "filed", "Introduced", po, pt


def parse_bill(raw, final=False):
    root = ET.fromstring(raw)
    b = root.find("bill")
    kind = (tx(b, "type") or tx(b, "billType")).lower()
    num = tx(b, "number") or tx(b, "billNumber")
    if not kind or not num:
        return None
    bid = f"{kind.upper()}{int(num)}"
    origin = tx(b, "originChamberCode") or ("H" if kind.startswith("h") else "S")
    sp = b.find("sponsors/item")
    spon = None
    if sp is not None:
        spon = {"name": tx(sp, "fullName"), "last": tx(sp, "lastName"), "id": tx(sp, "bioguideId"),
                "party": tx(sp, "party"), "state": tx(sp, "state"), "district": tx(sp, "district")}
    cos = b.findall("cosponsors/item")
    acts, seen = [], set()
    for a in b.findall("actions/item"):
        d, t = tx(a, "actionDate"), tx(a, "text")
        k = (d, t)
        if not d or not t or k in seen:
            continue
        seen.add(k)
        acts.append([d, t])
    acts.reverse()  # the files list newest first; keep same-day steps in order
    acts.sort(key=lambda x: x[0])
    laws = [f"{'Public' if 'ublic' in tx(l, 'type') else 'Private'} Law {tx(l, 'number')}" for l in b.findall("laws/item")]
    cat, status, po, pt = status_of(kind, acts, laws, origin)
    if final and cat in ("filed", "origin", "crossed") or final and cat == "passed" and status != "Agreed to" and kind not in ("hres", "sres", "hconres", "sconres"):
        cat, status = "dead", "Died when the Congress ended"
    coms = []
    for c in b.findall("committees/item"):
        code = tx(c, "systemCode").upper()
        if code:
            coms.append([code, tx(c, "name"), tx(c, "chamber")])
    summ = None
    sums = b.findall("summaries/summary") or b.findall("summaries/billSummaries/item")
    if sums:
        s = max(sums, key=lambda x: (tx(x, "actionDate"), tx(x, "updateDate")))
        summ = [tx(s, "actionDesc") or "Summary", strip_html(tx(s, "text"))]
    rel = []
    for r in b.findall("relatedBills/item"):
        rk, rn = tx(r, "type"), tx(r, "number")
        if rk and rn:
            why = [tx(x, "type") for x in r.findall("relationshipDetails/item")]
            rel.append([tx(r, "congress"), f"{rk.upper()}{rn}", tx(r, "title"), "; ".join(dict.fromkeys(w for w in why if w))])
    votes = []
    for v in b.iter("recordedVote"):
        row_v = [tx(v, "date")[:10], tx(v, "chamber"), tx(v, "rollNumber"), tx(v, "sessionNumber"), tx(v, "fullActionName") or "", tx(v, "url")]
        if row_v not in votes:
            votes.append(row_v)
    votes.sort(key=lambda x: x[0])
    cbo = [[tx(c, "pubDate")[:10], tx(c, "title"), tx(c, "url")] for c in b.findall("cboCostEstimates/item")]
    texts = []
    for t in b.findall("textVersions/item"):
        urls = [tx(f, "url") for f in t.findall("formats/item")]
        pdf = next((u for u in urls if u.endswith(".pdf")), urls[0] if urls else "")
        texts.append([tx(t, "date")[:10], tx(t, "type"), pdf])
    subjects = [tx(s, "name") for s in b.findall("subjects/legislativeSubjects/item") or b.findall("subjects/billSubjects/legislativeSubjects/item")]
    policy = tx(b, "policyArea/name") or tx(b, "subjects/billSubjects/policyArea/name")
    last = acts[-1] if acts else [tx(b, "latestAction/actionDate"), tx(b, "latestAction/text")]
    loc = ""
    if cat in ("filed", "origin") and coms:
        loc = coms[0][1]
    elif cat == "crossed":
        other = [c for c in coms if c[2] and c[2][0] != origin]
        loc = other[0][1] if other else ("Senate" if origin == "H" else "House")
    row = {
        "id": bid, "title": tx(b, "title")[:400], "patron": spon["last"] if spon else "", "pid": spon["id"] if spon else "",
        "party": spon["party"] if spon else "", "state": spon["state"] if spon else "",
        "origin": origin, "cat": cat, "status": status, "com": coms[0][0] if coms else "", "loc": loc,
        "last": last[1][:300], "lastDate": last[0], "po": po, "pt": pt, "law": laws[0] if laws else "",
        "intro": tx(b, "introducedDate"), "cos": len(cos), "policy": policy, "next": None,
    }
    detail = {
        "title": tx(b, "title"), "summary": summ, "history": acts,
        "sponsors": ([[spon["name"], "Sponsor", spon["id"]]] if spon else []) + [[tx(c, "fullName"), "Original cosponsor" if tx(c, "isOriginalCosponsor") == "True" else "Cosponsor", tx(c, "bioguideId")] for c in cos],
        "committees": coms, "subjects": subjects, "related": rel, "votes": votes, "cbo": cbo, "text": texts, "laws": laws,
    }
    return row, detail, {c[0]: c[1] for c in coms}


def bill_sort(bid):
    m = re.match(r"([A-Z]+)(\d+)$", bid)
    return (TYPES.index(m.group(1).lower()), int(m.group(2)))


def build_congress(c):
    rows, details, committees = [], {}, {}
    final = c < current_congress()
    for kind in TYPES:
        raw = get(f"https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{kind}/BILLSTATUS-{c}-{kind}.zip")
        if not raw:
            print(f"{c} {kind}: no file yet")
            continue
        z = zipfile.ZipFile(io.BytesIO(raw))
        n = 0
        for name in z.namelist():
            if not name.endswith(".xml"):
                continue
            try:
                got = parse_bill(z.read(name), final)
            except Exception as e:
                print(f"skip {name}: {e}")
                continue
            if not got:
                continue
            row, det, coms = got
            rows.append(row)
            details[row["id"]] = det
            committees.update(coms)
            n += 1
        print(f"{c} {kind}: {n} measures, {len(raw) / 1e6:.1f} MB download")
    if not rows:
        return False
    rows.sort(key=lambda r: bill_sort(r["id"]))
    votes = load_votes(sorted({v[5] for d in details.values() for v in d["votes"]}))
    lis = {}
    try:
        for m in json.loads(get(LEG + "legislators-current.json")):
            if m["id"].get("lis"):
                lis["lis:" + m["id"]["lis"]] = m["id"]["bioguide"]
    except Exception as e:
        print(f"lis ids: {e}")
    for d in details.values():
        out = []
        for v in d["votes"]:
            x = votes.get(v[5])
            if x:
                v = v[:6] + [x["q"], x["r"], x["y"], x["n"], [[lis.get(a, a), name, how] for a, name, how in x["va"]]]
            out.append(v)
        d["votes"] = out
    folder = os.path.join(OUT, f"us{c}")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00")
    slim = []
    for r in rows:
        x = dict(r)
        x["title"] = x["title"][:160]
        x["last"] = x["last"][:140]
        slim.append([x[k] for k in LIST_FIELDS])
    if not final:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from changes import record
            lp = os.path.join(folder, "list.json")
            old = []
            if os.path.exists(lp):
                od = json.load(open(lp))
                old = [dict(zip(od["fields"], r)) for r in od["rows"]]
            n = record(os.path.join(OUT, "us-changes.json"), f"us{c}", old, rows)
            print(f"us{c}: {n} changes logged for notifications")
        except Exception as e:
            print(f"us{c}: change log skipped ({e})")
    changed = write_if_changed(os.path.join(folder, "list.json"), {
        "generated": stamp, "session": f"us{c}", "congress": c,
        "source": "Government Publishing Office, Bill Status bulk data", "sourceUrl": f"https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}",
        "committees": dict(sorted(committees.items())), "fields": LIST_FIELDS, "rows": slim,
    })
    old_full = os.path.join(folder, "bills.json")
    if os.path.exists(old_full):
        os.remove(old_full)
        changed = True
    shards = {}
    for bid, det in details.items():
        m = re.match(r"([A-Z]+)(\d+)$", bid)
        shards.setdefault(f"{m.group(1)}-{int(m.group(2)) // 100}", {})[bid] = det
    for key, obj in shards.items():
        changed |= write_if_changed(os.path.join(folder, "detail", f"{key}.json"), {"bills": obj})
    print(f"us{c}: {len(rows)} measures, {len(shards)} detail files, changed={changed}")
    return changed


def write_index():
    have = sorted((int(n[2:]) for n in os.listdir(OUT) if re.fullmatch(r"us\d{3}", n) and os.path.exists(os.path.join(OUT, n, "list.json"))), reverse=True)
    if not have:
        return False
    sessions = []
    for c in have:
        y = 1789 + 2 * (c - 1)
        sessions.append({"id": f"us{c}", "name": f"{ordinal(c)} Congress ({y}–{y + 1})", "congress": c, "fed": True,
                         "urlBase": f"https://www.congress.gov/bill/{ordinal(c)}-congress/"})
    return write_if_changed(os.path.join(OUT, "us-sessions.json"), {"current": f"us{have[0]}", "sessions": sessions, "types": TYPE_URL})


PHOTOS = os.path.join(OUT, "photos", "us")


def save_photo(bid):
    """A copy of the member's official portrait, kept on this site so pages don't load images from elsewhere."""
    path = os.path.join(PHOTOS, f"{bid}.jpg")
    if os.path.exists(path):
        return f"/data/photos/us/{bid}.jpg"
    for url in (f"https://unitedstates.github.io/images/congress/225x275/{bid}.jpg",
                f"https://bioguide.congress.gov/bioguide/photo/{bid[0]}/{bid}.jpg",
                f"https://www.congress.gov/img/member/{bid.lower()}_200.jpg"):
        try:
            raw = get(url, tries=1)
        except Exception:
            raw = None
        if raw and raw[:3] == b"\xff\xd8\xff" and len(raw) < 400_000:
            os.makedirs(PHOTOS, exist_ok=True)
            with open(path, "wb") as f:
                f.write(raw)
            return f"/data/photos/us/{bid}.jpg"
    return ""


def build_members(c):
    leg = json.loads(get(LEG + "legislators-current.json"))
    coms = json.loads(get(LEG + "committees-current.json"))
    memb = json.loads(get(LEG + "committee-membership-current.json"))
    names = {}
    for cm in coms:
        names[cm["thomas_id"]] = {"name": cm["name"], "chamber": cm.get("type", "")}
        for sc in cm.get("subcommittees", []):
            names[cm["thomas_id"] + sc["thomas_id"]] = {"name": f"{cm['name']}: {sc['name']}", "chamber": cm.get("type", ""), "sub": True}
    roles = {}
    for code, people in memb.items():
        for p in people:
            roles.setdefault(p.get("bioguide"), []).append([code, p.get("title", ""), p.get("rank")])
    members = []
    ids = [m["id"]["bioguide"] for m in leg]
    with ThreadPoolExecutor(4) as ex:
        photos = dict(zip(ids, ex.map(save_photo, ids)))
    print(f"member photos: {sum(1 for v in photos.values() if v)} of {len(ids)}")
    for m in leg:
        t = m["terms"][-1]
        bid = m["id"]["bioguide"]
        members.append({
            "id": bid, "lis": m["id"].get("lis", ""), "name": m["name"].get("official_full") or f"{m['name']['first']} {m['name']['last']}", "last": m["name"]["last"],
            "chamber": "H" if t["type"] == "rep" else "S", "state": t["state"], "district": t.get("district"),
            "party": t.get("party", ""), "since": m["terms"][0]["start"], "url": t.get("url", ""), "phone": t.get("phone", ""),
            "office": t.get("address", ""), "contact": t.get("contact_form", ""), "photo": photos.get(bid, ""),
            "committees": sorted(roles.get(bid, []), key=lambda r: (len(r[0]), r[0])),
        })
    members.sort(key=lambda x: (x["state"], x["chamber"] != "S", x["district"] or 0, x["last"]))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00")
    return write_if_changed(os.path.join(OUT, f"us{c}", "members.json"), {
        "generated": stamp, "congress": c, "source": "congress-legislators (public data set)", "sourceUrl": "https://github.com/unitedstates/congress-legislators",
        "committees": names, "members": members,
    })


def main():
    c = current_congress()
    wanted = [c]
    # Early in a new Congress, finish the last one too (its final actions land in January).
    start = dt.date(1789 + 2 * (c - 1), 1, 3)
    if (dt.date.today() - start).days < 60:
        wanted.append(c - 1)
    if len(sys.argv) > 1:
        wanted = [int(x) for x in sys.argv[1:]]
    changed = False
    for x in wanted:
        changed |= build_congress(x)
    changed |= write_index()
    try:
        changed |= build_members(c)
    except Exception as e:
        print(f"members: {e}")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"changed={'true' if changed else 'false'}\n")


if __name__ == "__main__":
    main()
