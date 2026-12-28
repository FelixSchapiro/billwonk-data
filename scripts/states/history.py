"""Full action histories (and sponsors where the page lists them) for states whose bill list gives only the latest action.

Each bill's own page on the legislature's site is read, a share at a time, and kept in cache/hist-{session}.json between runs:
{bill id: [date read, list lastDate when read, {"actions": [[date, chamber, text]], "sponsors": [...]}]}.
build_history.py does the reading; common.write() folds the cache into each day's rebuild so nothing flickers.
"""
import json, os, re, time, html, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, fetch, clean, day
from html_util import text, rows

CACHE = os.path.join(ROOT, "cache")


def _mdy(s, year=None):
    s = clean(s)
    m = re.match(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$", s)
    if not m:
        return day(s)
    y = m.group(3)
    y = int(y) + 2000 if y and len(y) == 2 else int(y) if y else year
    try:
        return dt.date(int(y), int(m.group(1)), int(m.group(2))).isoformat()
    except Exception:
        return ""


def _ch(s):
    s = (s or "").strip().lower()
    return "H" if s.startswith(("h", "asm", "assembly")) else "S" if s.startswith("s") else ""


# ---- one reader per state: page text in, {"actions": [...], "sponsors": [...]} out ----

def wv(page, b, year):
    i = page.find("action-table")
    acts = []
    for c in rows(page[i:] if i >= 0 else "", None):
        if len(c) >= 3 and re.match(r"\s*\d\d/\d\d/\d\d\s*$", text(c[2])):
            acts.append([_mdy(text(c[2])), _ch(text(c[0])), text(c[1])])
    spons = []
    for label in ("LEAD SPONSOR:", "SPONSORS:"):
        m = re.search(re.escape(label) + r"</strong></td>\s*<td>(.*?)</td>", page, re.S)
        if m:
            spons += [text(a) for a in re.findall(r"<a[^>]*>(.*?)</a>", m.group(1)) if text(a)]
    return {"actions": acts, "sponsors": spons}


def wi(page, b, year):
    acts, spons = [], []
    tables = re.findall(r'<table class="history".*?</table>', page, re.S)
    page = max(tables, key=len) if tables else ""  # the page shows a short "key actions" table before the full one
    for d_, h, entry in re.findall(r'<tr class="historyRow"><td class="date">\s*([\d/]+)\s*<abbr[^>]*>([^<]*)</abbr></td><td class="entry">(.*?)</td>', page, re.S):
        t = text(entry)
        if not spons and t.startswith("Introduced by"):
            spons = [text(a) for a in re.findall(r'<a rel="legislator[^"]*"[^>]*>(.*?)</a>', entry)]
        acts.append([_mdy(d_), _ch(h), t[:400]])
    return {"actions": acts, "sponsors": spons}


def nc(page, b, year):
    acts = []
    for d_, ch, act in re.findall(r"Date:</div>\s*<div[^>]*>\s*(\d+/\d+/\d{4})\s*</div>.*?Chamber:</div>\s*<div[^>]*>([^<]*)</div>.*?Action:</div>\s*<div[^>]*>(.*?)</div>", page, re.S):
        acts.append([_mdy(d_), _ch(ch), text(act)])
    spons = []
    m = re.search(r"Sponsors:\s*</div>(.*?)</div>\s*</div>", page, re.S)
    if m:
        spons = [text(a) for a in re.findall(r"<a[^>]*>(.*?)</a>", m.group(1)) if text(a)]
    return {"actions": acts, "sponsors": spons}


def mn(page, b, year):
    i = page.find('<th class="house">House Actions</th>')
    acts, cur = [], ""
    if i < 0:
        return {"actions": []}
    body = page[i:page.find("</table>", i)]
    for tag, cls, inner in re.findall(r"<(th|td)([^>]*)>(.*?)</\1>", body, re.S):
        if tag == "th" and "colspan" in cls:
            cur = _mdy(text(inner))
        elif tag == "td" and cur:
            ch = "H" if "house" in cls else "S" if "senate" in cls else ""
            for item in re.findall(r'<div class="col">(.*?)</div>', inner, re.S):
                t = text(item)
                if t:
                    acts.append([cur, ch, t[:400]])
    return {"actions": acts}


def id_(page, b, year):
    acts = []
    for c in rows(page):
        cells = [text(x) for x in c]
        cells = [x for x in cells if x]
        if len(cells) >= 2 and re.match(r"\d\d/\d\d$", cells[0]):
            t = cells[1]
            acts.append([_mdy(cells[0], year), "H" if re.search(r"\bHouse\b", t) else "S" if re.search(r"\bSenate\b", t) else "", t[:400]])
    m = re.search(r"nowrap=\"true\">\s*by ([^<]+)</td>", page)
    who = clean(m.group(1)) if m else ""
    spons = [who.title().replace(" And ", " and ") if who.isupper() else who] if who else []  # Idaho bills are mostly introduced by a committee
    return {"actions": acts, "sponsors": [x for x in spons if x]}


def ak(page, b, year):
    acts = []
    for d_, t in re.findall(r'<tr class="floorAction".*?datetime="(\d{4}-\d\d-\d\d)".*?data-label="Text"[^>]*>(.*?)</span>', page, re.S):
        t = text(t)
        m = re.match(r"\(([HS])\)\s*(.*)", t)
        acts.append([d_, m.group(1) if m else "", (m.group(2) if m else t)[:400]])
    return {"actions": acts}


def nm(page, b, year):
    acts = []
    for d_, t in re.findall(r"Calendar Day:\s*(\d\d/\d\d/\d{4})\s*</br>\s*<strong>(.*?)</strong>", page, re.S):
        t = text(t)
        acts.append([_mdy(d_), "H" if "House" in t else "S" if "Senate" in t else "", t[:400]])
    return {"actions": acts}


def fl(page, b, year):
    i = page.find("<h4>Bill History</h4>")
    acts = []
    if i < 0:
        return {"actions": []}
    for c in rows(page[i:page.find("</table>", i)]):
        if len(c) >= 3 and re.match(r"\d+/\d+/\d{4}$", text(c[0])):
            for part in re.split(r"<br\s*/?>", c[2]):
                t = text(part).lstrip("• ").strip()
                if t:
                    acts.append([_mdy(text(c[0])), _ch(text(c[1])), t[:400]])
    return {"actions": acts}


def ms(page, b, year):
    acts = []
    for t in re.findall(r"<ACT_DESC>(.*?)</ACT_DESC>", page, re.S):
        t = html.unescape(t).strip()
        m = re.match(r"(\d\d/\d\d)\s*\(([HS])\)\s*(.*)", t)
        if m:
            acts.append([_mdy(m.group(1), year), m.group(2), clean(m.group(3), 400)])
    spons = [clean(html.unescape(x)) for x in re.findall(r"<P_NAME>(.*?)</P_NAME>", page)] + [clean(html.unescape(x)) for x in re.findall(r"<C_NAME>(.*?)</C_NAME>", page)]
    return {"actions": acts, "sponsors": [s for s in spons if s]}


def wy(page, b, year):
    try:
        d = json.loads(page)
    except Exception:
        return None
    acts = [[day(a.get("statusDate")), _ch(a.get("location")), clean(a.get("statusMessage"), 400)] for a in d.get("billActions") or []]
    return {"actions": acts}


def co(page, b, year):
    acts, votes = [], []
    for m in re.finditer(r"<table[^>]*>.*?</table>", page, re.S):
        t = m.group(0)
        if "Calendar" not in t or "Motion" not in t:
            continue
        before = page[max(0, m.start() - 600):m.start()]
        ch = "H" if "House Votes" in before else "S" if "Senate Votes" in before else ""
        for c in rows(t):
            if len(c) >= 4 and re.match(r"\d\d/\d\d/\d{4}$", text(c[0])):
                n = [int(x) for x in re.findall(r"bill-votes-count-\w+[^>]*>(\d+)<", c[3])]
                link = re.search(r'href="(https://leg\.colorado\.gov/bill_votes/\d+)"', c[4] if len(c) > 4 else "")
                if len(n) == 3 and n[0] + n[1] > 0:
                    votes.append([_mdy(text(c[0])), ch, f"{'House' if ch == 'H' else 'Senate'} {text(c[1])}: {text(c[2])}", n[0], n[1], n[2], "", link.group(1) if link else ""])
    for t in re.findall(r"<table[^>]*>.*?</table>", page, re.S):
        if ">\n          Location\n" not in t and "Location" not in t[:600]:
            continue
        for c in rows(t):
            if len(c) >= 3 and re.match(r"\d\d/\d\d/\d{4}$", text(c[0])):
                acts.append([_mdy(text(c[0])), _ch(text(c[1])), (text(c[2]) + ("" if text(c[1]) in ("House", "Senate") else f" ({text(c[1])})"))[:400]])
    return {"actions": acts, "votes": votes}


def sd(page, b, year):
    try:
        rows_ = json.loads(page)
    except Exception:
        return None
    acts = []
    for a in rows_ or []:
        t = clean(a.get("StatusText") or a.get("Description"))
        com = clean((a.get("AssignedCommittee") or {}).get("FullName"))
        if com and t.rstrip().endswith(("to", "referred")):
            t = f"{t} {com}"
        ch = ((a.get("ActionCommittee") or {}).get("Body") or "")[:1]
        acts.append([day(a.get("ActionDate")), ch, t[:400]])
        v = a.get("Vote") or {}
        if v.get("Yeas") is not None:
            other = sum(v.get(k) or 0 for k in ("Excused", "Absent", "Present"))
            acts[-1].append([v.get("Yeas"), v.get("Nays"), other])
    return {"actions": [x[:3] for x in acts], "votes": [[x[0], x[1], x[2][:120], *x[3], _result(x[2]), ""] for x in acts if len(x) > 3]}


def _sd_url(b):
    m = re.search(r"/Session/Bill/(\d+)", b.get("url") or "")
    return f"https://sdlegislature.gov/api/Bills/ActionLog/{m.group(1)}" if m else ""


VOTE_RES = [r"Ayes (\d+),? Noes (\d+)", r"YEAS (\d+),? NAYS (\d+)", r"\bY:?\s?(\d+)(?:\s+N:?\s?(\d+))?\b"]


def _result(t):
    low = t.lower()
    if re.search(r"fail|lost|not concur|indefinitely postponed|defeated", low):
        return "Failed"
    if re.search(r"pass|adopt|concur|recommend|do pass|carried|agreed", low):
        return "Passed"
    return ""


def votes_from(acts):
    """Vote counts written into action text (Wisconsin "Ayes 54, Noes 44", Alaska "PASSED Y19 N1", New Mexico "Y:54 N:2", Florida "YEAS 116 NAYS 0")."""
    out = []
    for d_, ch, t in acts:
        for i, pat in enumerate(VOTE_RES):
            m = re.search(pat, t, re.I if i < 2 else 0)
            if m and (i < 2 or re.search(r"PASS|FAIL|ADOPT|Passed|Failed|Adopted", t)):
                out.append([d_, ch, t[:120], int(m.group(1)), int(m.group(2) or 0), None, _result(t), ""])
                break
    return out


def _wy_url(b):
    m = re.search(r"/Legislation/(\d{4})/(\w+)", b.get("url") or "")
    return f"https://web.wyoleg.gov/LsoService/api/BillInformation/{m.group(1)}/{m.group(2)}" if m else ""


# state code: (reader, how to get the page address from a bill, worker threads, seconds between requests per worker)
READERS = {
    "wv": (wv, None, 3, 0.3),
    "wi": (wi, None, 6, 0.3),
    "nc": (nc, None, 1, 2.0),   # robots.txt asks for 2 seconds between requests
    "mn": (mn, None, 3, 0.3),
    "id": (id_, None, 3, 0.3),
    "ak": (ak, None, 3, 0.3),
    "nm": (nm, None, 2, 0.5),
    "fl": (fl, None, 5, 0.3),
    "ms": (ms, None, 3, 0.3),
    "wy": (wy, _wy_url, 3, 0.3),
    "co": (co, None, 3, 0.3),
    "sd": (sd, _sd_url, 3, 0.3),
}


# Bump a state's number when its reader learns to pick up more, so pages read before are read again (after new ones).
VERSION = {"wv": 2, "id": 2, "co": 2}


def _path(sid):
    return os.path.join(CACHE, f"hist-{sid}.json")


def load(sid):
    p = _path(sid)
    try:
        return json.load(open(p)) if os.path.exists(p) else {}
    except Exception:
        return {}


def apply(code, sid, bills):
    """Fold cached histories into this session's bills (in place). Used by common.write() and build_history.py."""
    if code not in READERS:
        return 0
    cache = load(sid)
    n = 0
    for b in bills:
        got = cache.get(b.get("id"))
        if not got or not got[2]:
            continue
        data = got[2]
        acts = sorted([a for a in data.get("actions") or [] if a[0]], key=lambda a: a[0], reverse=True)
        if acts and not b.get("actions"):
            b["actions"] = acts
            if not b.get("intro"):
                b["intro"] = acts[-1][0]
            if not b.get("lastDate"):
                b["lastDate"] = acts[0][0]
            if not b.get("last"):
                b["last"] = acts[0][2]
            n += 1
        if not b.get("votes"):
            v = data.get("votes") or votes_from(acts)
            if v:
                b["votes"] = sorted(v, key=lambda x: x[0], reverse=True)
        if data.get("sponsors") and not b.get("sponsors"):
            b["sponsors"] = data["sponsors"][:40]
            if not b.get("patron"):
                b["patron"] = data["sponsors"][0]
    return n


def read(code, sid, bills, year, current, deadline):
    """Read pages for the bills most in need, until the deadline. Returns how many were read."""
    reader, url_of, threads, gap = READERS[code]
    cache = load(sid)
    today = dt.date.today().isoformat()
    week_ago = (dt.date.today() - dt.timedelta(days=7)).isoformat()

    def need(b):
        got = cache.get(b["id"])
        if not got:
            return 0
        if current and (b.get("lastDate") or "") > (got[1] or ""):
            return 1
        if current and got[0] < week_ago:
            return 2
        if (got[3] if len(got) > 3 else 1) < VERSION.get(code, 1):
            return 3  # read with an older reader that missed something (sponsors, say)
        return None
    todo = [(need(b), (cache.get(b["id"]) or ["0000"])[0], b) for b in bills if (url_of(b) if url_of else b.get("url"))]
    todo = [t[2] for t in sorted([t for t in todo if t[0] is not None], key=lambda t: (t[0], t[1]))]

    def one(b):
        if time.time() > deadline:
            return b, "skip"
        time.sleep(gap)
        try:
            page = fetch(url_of(b) if url_of else b["url"], timeout=60, tries=2, accept="text/html, application/json, text/xml, */*;q=0.8").decode("utf-8", "replace")
        except Exception:
            return b, None
        try:
            return b, reader(page, b, year)
        except Exception:
            return b, None
    read_n = 0
    with ThreadPoolExecutor(threads) as ex:
        for b, data in ex.map(one, todo):
            if data == "skip":
                continue
            if data is not None:
                cache[b["id"]] = [today, b.get("lastDate") or "", data, VERSION.get(code, 1)]
                read_n += 1
    os.makedirs(CACHE, exist_ok=True)
    json.dump(cache, open(_path(sid), "w"), separators=(",", ":"), ensure_ascii=False)
    return read_n
