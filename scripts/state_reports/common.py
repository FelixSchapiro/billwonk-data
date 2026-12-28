"""Shared helpers for the state report readers: polite fetching (robots.txt, crawl delays) and tidy fields.

Each reader module (vt.py, ma.py, ...) has:
  NAME     the state's name
  SOURCES  [(label, url)] shown on BillWonk as where the list comes from
  read(old, log) -> list of report dicts. `old` maps report id -> the dict saved last run, so readers can stop early.
A report dict: id (unique within the state), num, date (YYYY-MM-DD or ""), year, title, author, authority,
authorityUrl, summary, url (landing page), file (the document), status (published | pending | overdue), due.
"""
import datetime as dt
import gzip
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

UA = "BillWonk/1.0 (bill tracker; https://billwonk.com)"
MIN_DELAY = 1.0          # seconds between requests to one host, unless robots.txt asks for more
DEADLINE = [None]        # set by the builder: readers stop starting new requests after this time


class Blocked(Exception):
    """robots.txt asks bots not to fetch this address."""


class OutOfTime(Exception):
    pass


_robots, _last, _lock = {}, {}, threading.Lock()


def _robot(url):
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse(["User-agent: *", "Disallow: /"] if e.code in (401, 403) else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return base, _robots[base]


def get(url, data=None, timeout=90, tries=3, raw=False, headers=None):
    """GET (or POST when data is given) one address, honoring robots.txt and a polite delay per host."""
    if DEADLINE[0] and time.time() > DEADLINE[0]:
        raise OutOfTime(url)
    base, rp = _robot(url)
    if not rp.can_fetch(UA, url):
        raise Blocked(url)
    delay = max(MIN_DELAY, float(rp.crawl_delay(UA) or 0))
    last = None
    for i in range(tries):
        with _lock:
            wait = _last.get(base, 0) + delay - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[base] = time.time()
        try:
            hdr = {"User-Agent": UA, "Accept": "text/html,application/json,*/*;q=0.8", "Accept-Encoding": "gzip"}
            body = None
            if data is not None:
                body = urllib.parse.urlencode(data).encode()
                hdr["Content-Type"] = "application/x-www-form-urlencoded"
            hdr.update(headers or {})
            req = urllib.request.Request(url, data=body, headers=hdr)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    out = gzip.decompress(out)
                return out if raw else out.decode(r.headers.get_content_charset() or "utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410):
                raise
            last = e
        except Exception as e:
            last = e
        time.sleep(3 * (i + 1))
    raise last


def get_json(url, **kw):
    return json.loads(get(url, **kw).lstrip("\ufeff"))


def clean(s, n=None):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = re.sub(r"\s+", " ", html.unescape(s)).strip()
    return s[:n] if n else s


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def day(s):
    """Common date forms -> YYYY-MM-DD ('' if none)."""
    s = clean(s)
    if not s:
        return ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(3)}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", s)
    if m and m.group(2).lower() in MONTHS:
        return f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"\b([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})\b", s)
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}-01"
    return ""


def year_of(s):
    m = re.search(r"(19|20)\d{2}", s or "")
    return m.group(0) if m else ""


def slug(s, n=60):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:n]


def report(id, title, date="", author="", url="", file="", num="", authority="", authorityUrl="", summary="", status="published", due="", year=""):
    date = day(date) if date and not re.match(r"^\d{4}-\d{2}-\d{2}$", date) else date
    return {"id": id, "num": clean(num), "date": date, "year": year or (date[:4] if date else ""), "title": clean(title), "author": clean(author),
            "authority": clean(authority), "authorityUrl": authorityUrl or "", "summary": clean(summary)[:700], "url": url or "", "file": file or "",
            "status": status, "due": clean(due)[:40]}


def absurl(base, href):
    return urllib.parse.urljoin(base, html.unescape(href.strip())) if href else ""


def today():
    return dt.date.today()


SMALL = {"of", "and", "the", "for", "on", "in", "to", "a", "an", "at", "by", "or"}


def tcase(s):
    """ALL CAPS -> Title Case with small words kept small."""
    words = clean(s).lower().split(" ")
    out = [w if (i and w in SMALL) else (w[:1].upper() + w[1:]) for i, w in enumerate(words)]
    return re.sub(r"(['’])S\b", r"\1s", " ".join(out))


def cap(s):
    s = clean(s)
    return s[:1].upper() + s[1:]
