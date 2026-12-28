"""One-off check of each state legislature's data sources: what answers, in what format, and what robots.txt says."""
import json, re, sys, time, urllib.request, urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
UA = "Mozilla/5.0 (compatible; BillWonk data survey)"
SRC = json.load(open(sys.argv[1]))

def fetch(url):
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/xml, text/html;q=0.9, */*;q=0.8"})
        with urllib.request.urlopen(req, timeout=45) as r:
            body = r.read(3_000_000)
            return {"status": r.status, "type": r.headers.get("Content-Type", ""), "bytes": len(body), "secs": round(time.time() - t, 1), "body": body}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "type": e.headers.get("Content-Type", "") if e.headers else "", "bytes": 0, "secs": round(time.time() - t, 1), "body": b""}
    except Exception as e:
        return {"status": 0, "error": str(e)[:160], "bytes": 0, "secs": round(time.time() - t, 1), "body": b""}

def describe(res):
    b = res.pop("body", b"")
    text = b[:400000].decode("utf-8", "replace")
    kind = "empty"
    s = text.lstrip()[:1]
    if s in "{[":
        try: json.loads(b.decode("utf-8", "replace")); kind = "json"
        except Exception: kind = "json?"
    elif s == "<" and (text.lstrip().startswith("<?xml") or re.match(r"\s*<(?!html|!DOCTYPE)", text, re.I)): kind = "xml"
    elif "<html" in text[:3000].lower() or "<!doctype" in text[:300].lower(): kind = "html"
    elif b[:2] == b"PK": kind = "zip"
    elif b: kind = "other"
    res["kind"] = kind
    res["needs_js"] = bool(re.search(r"enable javascript|requires javascript|you need to enable javascript|<app-root|ng-version|id=\"root\"></div>|__NEXT_DATA__", text, re.I))
    res["data_links"] = len(re.findall(r'href="[^"]+\.(?:zip|xml|json|csv|xlsx?|mdb|txt)"', text, re.I))
    res["mentions_api"] = bool(re.search(r"\bAPI\b|web ?service|odata|swagger|bulk data|data download|ftp", text))
    res["title"] = (re.search(r"<title>(.*?)</title>", text, re.S | re.I).group(1).strip()[:100] if re.search(r"<title>(.*?)</title>", text, re.S | re.I) else "")
    res["sample"] = re.sub(r"\s+", " ", text[:240])
    return res

robots_cache = {}
def robots(url):
    p = urlparse(url)
    if p.scheme not in ("http", "https"): return None
    host = f"{p.scheme}://{p.netloc}"
    if host not in robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            with urllib.request.urlopen(urllib.request.Request(host + "/robots.txt", headers={"User-Agent": UA}), timeout=20) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
            robots_cache[host] = rp
        except Exception:
            robots_cache[host] = None
    rp = robots_cache[host]
    return None if rp is None else rp.can_fetch(UA, url)

jobs = [(st, label, url) for st, items in SRC.items() for label, url in items]
def run(job):
    st, label, url = job
    if url.startswith("ftp://"):
        r = fetch(url)
    else:
        r = fetch(url)
    r = describe(r)
    r.update({"state": st, "label": label, "url": url, "robots_ok": robots(url)})
    return r
with ThreadPoolExecutor(6) as ex:
    out = list(ex.map(run, jobs))
json.dump(out, open(sys.argv[2], "w"), indent=1)
for r in out:
    print(r["state"], r["label"], r["status"], r["kind"], r["bytes"], "js" if r["needs_js"] else "", r.get("error", ""))
