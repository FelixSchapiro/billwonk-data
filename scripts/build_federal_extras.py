"""Extra federal data for BillWonk, built daily and not shown on the site yet.

- crs.json: Congressional Research Service reports (list from EveryCRSReport.com, links to Congress.gov).
- us{c}/crs-related.json: CRS reports whose titles match each federal bill.
- us-hearings.json: upcoming Senate committee hearings (Senate XML) and House committee meetings (House docs site).
- us{c}/va-related.json and {va session}/fed-related.json: Virginia and federal bills on the same subject.
No key needed. Only rewrites a file when its content changed.
"""
import csv
import datetime as dt
import glob
import io
import json
import math
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from build_federal import OUT, current_congress, get, write_if_changed  # noqa: E402

STOP = set("""a an and are as at be by for from has have in into is it its of on or that the this to was were will with
act acts bill bills amend amends amended amending provide provides providing purposes other certain relating related
code section sections title titles united states state states federal virginia commonwealth law laws require requires
requirement requirements establish establishes establishing program programs year years fiscal government report reports
congress congressional resolution resolutions joint concurrent house senate member members national secretary department
through under including include includes such any all new use used also may shall""".split())


def words(t):
    return [w for w in re.findall(r"[a-z][a-z\-]{2,}", (t or "").lower()) if w not in STOP]


class Index:
    """A small TF-IDF index over short documents."""

    def __init__(self, docs):
        self.docs = [Counter(words(d)) for d in docs]
        self.df = Counter(w for d in self.docs for w in d)
        self.n = len(self.docs)
        self.idf = {w: math.log((self.n + 1) / (c + 1)) + 1 for w, c in self.df.items()}
        self.post = defaultdict(list)
        for i, d in enumerate(self.docs):
            v = {w: (1 + math.log(c)) * self.idf[w] for w, c in d.items()}
            norm = math.sqrt(sum(x * x for x in v.values())) or 1
            for w, x in v.items():
                self.post[w].append((i, x / norm))

    def search(self, text, k=5, floor=0.2, keep=lambda i: True, shared=2):
        q = Counter(words(text))
        qv = {w: (1 + math.log(c)) * self.idf[w] for w, c in q.items() if w in self.idf and self.df[w] <= max(self.n * 0.04, 2)}
        qn = math.sqrt(sum(x * x for x in qv.values())) or 1
        scores, hits = defaultdict(float), Counter()
        for w, x in qv.items():
            for i, y in self.post[w]:
                scores[i] += x / qn * y
                hits[i] += 1
        out = []
        for i, s in sorted(scores.items(), key=lambda t: -t[1]):
            if s < floor:
                break
            if hits[i] >= shared and keep(i):
                out.append((i, round(s, 2)))
            if len(out) >= k:
                break
        return out


def fed_bills(c):
    path = os.path.join(OUT, f"us{c}", "list.json")
    if not os.path.exists(path):
        return []
    d = json.load(open(path))
    return [dict(zip(d["fields"], r)) for r in d["rows"]]


def fed_text(c):
    """Title plus the start of the CRS summary for each federal bill, for matching."""
    out = {}
    for path in glob.glob(os.path.join(OUT, f"us{c}", "detail", "*.json")):
        for bid, d in json.load(open(path))["bills"].items():
            sm = d.get("summary") or ["", ""]
            out[bid] = f"{d.get('title', '')} {d.get('title', '')} {(sm[1] or '')[:500]}"
    return out


def build_crs(c):
    raw = get("https://www.everycrsreport.com/reports.csv")
    if not raw:
        print("crs: no list")
        return False
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))))
    reports = []
    for r in rows:
        num, title, date = (r.get("number") or "").strip(), (r.get("title") or "").strip(), (r.get("latestPubDate") or "")[:10]
        if not num or not title:
            continue
        reports.append([num, date, title])
    reports.sort(key=lambda r: r[1], reverse=True)
    changed = write_if_changed(os.path.join(OUT, "crs.json"), {
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00"),
        "source": "Congressional Research Service reports, as listed by EveryCRSReport.com",
        "sourceUrl": "https://www.everycrsreport.com/", "link": "https://www.congress.gov/crs-product/",
        "reports": reports,
    })
    print(f"crs: {len(reports)} reports")
    # Match each federal bill to CRS reports from the years around its Congress.
    start = 1789 + 2 * (c - 1)
    idx = Index([r[2] for r in reports])
    keep = lambda i: reports[i][1][:4].isdigit() and start - 4 <= int(reports[i][1][:4]) <= start + 2
    related = {}
    texts = fed_text(c)
    for b in fed_bills(c):
        if re.match(r"^[HS]RES", b["id"]) and re.search(r"honoring|recogniz|commemorat|congratulat|designat|expressing", b["title"], re.I):
            continue
        hits = idx.search(texts.get(b["id"], b["title"]), k=4, floor=0.3, keep=keep)
        if hits:
            related[b["id"]] = [[reports[i][0], reports[i][1], reports[i][2], s] for i, s in hits]
    changed |= write_if_changed(os.path.join(OUT, f"us{c}", "crs-related.json"), {"bills": related})
    print(f"crs: matched {len(related)} bills in the {c}th Congress")
    return changed


def build_hearings():
    items = []
    raw = get("https://www.senate.gov/general/committee_schedules/hearings.xml")
    if raw:
        root = ET.fromstring(raw)
        for m in root.findall("meeting"):
            date = (m.findtext("date_iso_8601") or "").strip()
            com = (m.findtext("committee") or "").strip()
            if not date or not com:
                continue
            items.append({"chamber": "S", "date": date, "time": (m.findtext("time") or "")[:5], "committee": com,
                          "code": (m.findtext("cmte_code") or "").strip(), "title": re.sub(r"\s+", " ", (m.findtext("matter") or "")).strip()[:400],
                          "room": (m.findtext("room") or "").strip(), "video": (m.findtext("video_url") or "").strip()})
    today = dt.date.today()
    # House committee meetings come from the Congress.gov API once a free key is saved (CONGRESS_API_KEY).
    key = os.environ.get("CONGRESS_API_KEY", "")
    if key:
        try:
            got = json.loads(get(f"https://api.congress.gov/v3/committee-meeting/{current_congress()}/house?format=json&limit=60&api_key={key}") or b"{}")
            for m in got.get("committeeMeetings", [])[:60]:
                d = json.loads(get(f"{m['url']}&api_key={key}") or b"{}").get("committeeMeeting", {})
                when = (d.get("date") or "")[:16]
                if not when or when[:10] < today.isoformat() or d.get("meetingStatus") == "Cancelled":
                    continue
                items.append({"chamber": "H", "date": when[:10], "time": when[11:16], "committee": "; ".join(c.get("name", "") for c in d.get("committees", [])),
                              "title": (d.get("title") or "")[:400], "event": str(d.get("eventId", "")),
                              "url": f"https://docs.house.gov/Committee/Calendar/ByEvent.aspx?EventID={d.get('eventId', '')}"})
        except Exception as e:
            print(f"hearings: House meetings not read ({e})")
    items = [x for x in items if not x["date"] or x["date"] >= today.isoformat()]
    items.sort(key=lambda x: (x["date"] or "9999", x["time"], x["chamber"]))
    print(f"hearings: {sum(1 for x in items if x['chamber'] == 'S')} Senate, {sum(1 for x in items if x['chamber'] == 'H')} House")
    return write_if_changed(os.path.join(OUT, "us-hearings.json"), {
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00"),
        "sources": ["https://www.senate.gov/committees/hearings_meetings.htm", "https://docs.house.gov/Committee/Calendar/ByWeek.aspx"],
        "items": items,
    })


def build_cross(c):
    """Virginia bills and federal bills on the same subject, both ways."""
    fed = [b for b in fed_bills(c) if not re.match(r"^[HS]RES", b["id"])]
    if not fed:
        return False
    sessions = json.load(open(os.path.join(OUT, "sessions.json")))
    va_ids = [s["id"] for s in sessions["sessions"] if not s.get("legacy") and s["id"].endswith("1")][:2]
    va = []
    for sid in va_ids:
        p = os.path.join(OUT, sid, "bills.json")
        if os.path.exists(p):
            for b in json.load(open(p))["bills"]:
                if re.match(r"^[HS][RJ]\d", b["id"]):
                    continue
                va.append((sid, b))
    texts = fed_text(c)
    fidx = Index([texts.get(b["id"], b["title"]) for b in fed])
    vidx = Index([b["title"] for _, b in va])
    to_fed, to_va = defaultdict(list), defaultdict(list)
    for sid, b in va:
        for i, s in fidx.search(b["title"], k=4, floor=0.45):
            f = fed[i]
            to_fed[(sid, b["id"])].append([f"us{c}", f["id"], f["title"], f["status"], f["cat"], s])
    for f in fed:
        for i, s in vidx.search(texts.get(f["id"], f["title"]), k=4, floor=0.45):
            sid, b = va[i]
            to_va[f["id"]].append([sid, b["id"], b["title"], b.get("status", ""), b.get("cat", ""), s])
    changed = write_if_changed(os.path.join(OUT, f"us{c}", "va-related.json"), {"bills": dict(to_va)})
    for sid in va_ids:
        part = {bid: v for (s, bid), v in to_fed.items() if s == sid}
        changed |= write_if_changed(os.path.join(OUT, sid, "fed-related.json"), {"bills": part})
    print(f"cross: {len(to_va)} federal bills with Virginia matches, {len(to_fed)} Virginia bills with federal matches")
    return changed


def main():
    c = current_congress()
    changed = False
    for name, fn in (("crs", lambda: build_crs(c)), ("hearings", build_hearings), ("cross", lambda: build_cross(c))):
        try:
            changed |= fn()
        except Exception as e:
            print(f"{name}: failed ({e})")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"changed={'true' if changed else 'false'}\n")


if __name__ == "__main__":
    main()
