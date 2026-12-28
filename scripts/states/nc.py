"""North Carolina: the General Assembly's last-action feed for every bill in a two-year session."""
import re, datetime as dt, email.utils
import xml.etree.ElementTree as ET
from common import fetch, classify, clean, bill_id, day
NAME = "North Carolina"
URL = "https://www.ncleg.gov/Legislation/Bills/LastActionByYear/{y}/All/RSS"


TRANSCRIPT = "https://www.ncleg.gov/Legislation/Votes/RollCallVoteTranscript/{y}/{ch}/{n}"
VOTE_BUDGET = 840  # seconds of roll-call reading per run; the site asks for 2 seconds between requests


def roll_calls(y, deadline):
    """Floor roll calls, read one transcript at a time in number order and kept in a cache, so each run only reads new ones."""
    import json, os, time
    from common import ROOT
    from html_util import text
    path = os.path.join(ROOT, "cache", f"nc-votes-{y}.json")
    cache = json.load(open(path)) if os.path.exists(path) else {"H": {}, "S": {}}
    for ch in ("H", "S"):
        got = cache.setdefault(ch, {})
        n = max([int(k) for k in got] + [0]) + 1
        misses = 0
        while misses < 3 and time.time() < deadline:
            time.sleep(2)
            try:
                t = text(fetch(TRANSCRIPT.format(y=y, ch=ch, n=n), timeout=60, tries=2).decode("utf-8", "replace"))
            except Exception:
                t = ""
            m = re.search(r"Roll Call #\d+ \d{4}-\d{4} Session (.+?) : (.*?) Vote: (.*?) Roll Call #\d+ Outcome: (\w+).*?Time: (\d+/\d+/\d{4}).*?Ayes: (\d+) Noes: (\d+) Not Voting: (\d+)(?: Excused Absence: (\d+))?", t)
            if not m:
                misses += 1
                n += 1
                continue
            misses = 0
            got[str(n)] = [m.group(1), clean(m.group(3)), m.group(4), day(m.group(5)), int(m.group(6)), int(m.group(7)), int(m.group(8)) + int(m.group(9) or 0)]
            n += 1
        # a gap of three missing numbers ends the chamber for this run; the last real number is where the next run starts
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(cache, open(path, "w"), separators=(",", ":"))
    out = {}
    for ch in ("H", "S"):
        for n, (bill, motion, outcome, d_, ay, no, other) in cache.get(ch, {}).items():
            bm = re.match(r"([HS])\s*(B|R|JR|J)?\s*(\d+)", bill.replace(".", "").upper())
            if not bm:
                continue
            bid = f"{bm.group(1)}{bm.group(2) or 'B'}{int(bm.group(3))}"
            out.setdefault(bid, []).append([d_, ch, f"{'House' if ch == 'H' else 'Senate'} floor: {motion}", ay, no, other,
                                            "Passed" if outcome.upper() == "PASS" else "Failed" if outcome.upper() == "FAIL" else outcome.title(),
                                            TRANSCRIPT.format(y=y, ch=ch, n=n)])
    return out


def one(y, deadline=None):
    try:
        root = ET.fromstring(fetch(URL.format(y=y), timeout=300))
    except Exception:
        return None
    bills = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        m = re.match(r"([A-Z]+)\s*(\d+)\s*-\s*(.*)", title)
        if not m:
            continue
        link = clean(it.findtext("link"))
        lm = re.search(r"/(\d{4})/([HS])(\d+)$", link)
        if not lm or int(lm.group(1)) != y:
            continue  # the feed answers an unopened session with the previous one
        chamber, num = lm.group(2), int(lm.group(3))
        kind = m.group(1)  # HB, SB, HR, SR, HJR, SJR
        bid = f"{kind}{num}"
        desc = clean(it.findtext("description")).replace("Last action: ", "")
        side = re.search(r"\((House|Senate) action\)", desc)
        text = re.sub(r"\s*\((House|Senate) action\)\s*$", "", desc)
        ch = side and ("H" if side.group(1) == "House" else "S")
        try:
            date = email.utils.parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except Exception:
            date = ""
        cat, status = classify([text], bool(ch) and ch != chamber)
        if re.search(r"ch\.? ?(SL|sl) ?\d|session law|became law|ratified", text, re.I):
            cat, status = "law", "Became law"
        bills.append({"id": bid, "title": clean(m.group(3), 300), "patron": "", "origin": chamber, "cat": cat, "status": status, "com": "",
                      "last": text, "lastDate": date, "intro": "", "url": link})
    if not bills:
        return None
    if deadline:
        votes = roll_calls(y, deadline)
        for b in bills:
            b["votes"] = sorted(votes.get(b["id"], []), key=lambda x: x[0], reverse=True)[:60]
    return {"id": f"nc{y}", "name": f"{y}–{y + 1} Session", "ends": f"{y + 1}-12-31", "year": y, "source": URL.format(y=y), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    import time
    deadline = time.time() + VOTE_BUDGET
    out = []
    while len(out) < 2 and y >= 2019:
        s = one(y, deadline=deadline if not out and y >= 2025 else None)
        if s:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
