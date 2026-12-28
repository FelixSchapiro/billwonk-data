"""Official photos of other states' legislators, saved small (240px) beside the site so pages can show them
(the site's content rules only allow its own images). Reads public/data/people/{st}.json (image addresses from
Open States), honors each host's robots.txt and crawl delay, and keeps public/data/photos/st/index.json:
{person id: source address} so a photo is fetched again only when its address changes.
Writes "photo" (the local path) into each person in people/{st}.json."""
import io, json, os, re, sys, time, threading, urllib.parse, urllib.request, urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
OUT = os.path.join(ROOT, "photos", "st")
UA = "Mozilla/5.0 (compatible; BillWonk legislator photos)"
BUDGET = int(os.environ.get("PHOTO_SECS", "5400"))
SIZE = 240


def robots_for(host, scheme):
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(f"{scheme}://{host}/robots.txt", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            rp.parse(r.read().decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            rp.disallow_all = True  # the site refuses even its rules file: leave it alone
        else:
            rp.allow_all = True  # no rules file
    except Exception:
        rp.allow_all = True
    return rp


def fetch_one(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
    with urllib.request.urlopen(req, timeout=25) as r:
        if not (r.headers.get("Content-Type") or "").startswith("image/"):
            raise ValueError("not an image")
        data = r.read(8_000_000)
    im = Image.open(io.BytesIO(data))
    im = im.convert("RGB")
    im.thumbnail((SIZE, SIZE * 1.4))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80, optimize=True, progressive=True)
    return buf.getvalue()


def main(argv):
    deadline = time.time() + BUDGET
    os.makedirs(OUT, exist_ok=True)
    idx_path = os.path.join(OUT, "index.json")
    index = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    states = [f[:2] for f in sorted(os.listdir(os.path.join(ROOT, "people"))) if len(f) == 7 and f.endswith(".json")]
    states = [s for s in states if not argv or s in argv]
    people = {s: json.load(open(os.path.join(ROOT, "people", f"{s}.json"))) for s in states}
    todo = {}
    for s, d in people.items():
        for p in d["people"]:
            url = p.get("image") or ""
            if not url.startswith(("http://", "https://")):
                continue
            path = os.path.join(OUT, s, f"{p['id']}.jpg")
            if index.get(p["id"]) == url and os.path.exists(path):
                continue
            host = urllib.parse.urlparse(url)
            todo.setdefault((host.scheme, host.netloc), []).append((s, p["id"], url, path))
    print(f"photos: {sum(len(v) for v in todo.values())} to fetch from {len(todo)} sites", flush=True)
    lock = threading.Lock()
    stats = {"ok": 0, "blocked": 0, "failed": 0}

    def site(item):
        (scheme, host), jobs = item
        rp = robots_for(host, scheme)
        delay = max(rp.crawl_delay(UA) or rp.crawl_delay("*") or 0, 0.5)
        for s, pid, url, path in jobs:
            if time.time() > deadline:
                return
            if not rp.can_fetch(UA, url):
                with lock:
                    stats["blocked"] += 1
                continue
            try:
                jpg = fetch_one(url)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "wb").write(jpg)
                with lock:
                    index[pid] = url
                    stats["ok"] += 1
            except Exception:
                with lock:
                    stats["failed"] += 1
            time.sleep(delay)
    with ThreadPoolExecutor(24) as ex:
        list(ex.map(site, sorted(todo.items(), key=lambda kv: -len(kv[1]))))
    # Where the legislature's own photo can't be used (its site asks crawlers to stay away, or it failed), use the
    # freely licensed lead photo of the member's Wikipedia article, if it has one (pilicense=free leaves out fair-use images).
    wiki = {}
    for s, d in people.items():
        for p in d["people"]:
            path = os.path.join(OUT, s, f"{p['id']}.jpg")
            if os.path.exists(path) and index.get(p["id"]) in (p.get("image"), "wiki:" + (p.get("image") or "")):
                continue
            w = next((u for label, u in p.get("background") or [] if label == "Wikipedia"), "")
            m = re.match(r"https?://en\.wikipedia\.org/wiki/(.+)$", w)
            if m:
                wiki[urllib.parse.unquote(m.group(1)).replace("_", " ")] = (s, p, path)
    titles = list(wiki)
    got = 0
    cred_path = os.path.join(OUT, "credits.json")
    credits = json.load(open(cred_path)) if os.path.exists(cred_path) else {}
    wiki_deadline = time.time() + 1500  # its own time, after the legislature sites
    for i in range(0, len(titles), 50):
        if time.time() > wiki_deadline:
            break
        q = urllib.parse.urlencode({"action": "query", "prop": "pageimages", "piprop": "thumbnail|name", "pithumbsize": SIZE, "pilicense": "free",
                                    "redirects": 1, "format": "json", "titles": "|".join(titles[i:i + 50])})
        try:
            req = urllib.request.Request("https://en.wikipedia.org/w/api.php?" + q, headers={"User-Agent": "BillWonk/1.0 (legislator photos)"})
            data = json.loads(urllib.request.urlopen(req, timeout=60).read())
        except Exception:
            continue
        back = {}
        for r in (data.get("query") or {}).get("normalized", []) + (data.get("query") or {}).get("redirects", []):
            back[r["to"]] = back.get(r["from"], r["from"])
        for pg in ((data.get("query") or {}).get("pages") or {}).values():
            th = (pg.get("thumbnail") or {}).get("source")
            t = back.get(pg.get("title"), pg.get("title"))
            if not th or t not in wiki or not th.startswith("https://upload.wikimedia.org/"):
                continue
            s, p, path = wiki[t]
            try:
                req = urllib.request.Request(th, headers={"User-Agent": "BillWonk/1.0 (legislator photos)"})
                im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=60).read(4_000_000))).convert("RGB")
                im.thumbnail((SIZE, SIZE * 1.4))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=80, optimize=True, progressive=True)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "wb").write(buf.getvalue())
                index[p["id"]] = "wiki:" + (p.get("image") or "")
                credits[p["id"]] = pg.get("pageimage") or ""
                got += 1
            except Exception:
                pass
            time.sleep(0.2)
    stats["wikipedia"] = got
    json.dump(index, open(idx_path, "w"), separators=(",", ":"))
    json.dump(credits, open(cred_path, "w"), separators=(",", ":"))
    # point each person at their saved photo
    for s, d in people.items():
        changed = False
        for p in d["people"]:
            rel = f"/data/photos/st/{s}/{p['id']}.jpg"
            src = index.get(p["id"])
            have = os.path.exists(os.path.join(OUT, s, f"{p['id']}.jpg")) and src in (p.get("image"), "wiki:" + (p.get("image") or ""))
            want = rel if have else ""
            credit = ("https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(credits.get(p["id"], "").replace(" ", "_"))
                      if have and src.startswith("wiki:") and credits.get(p["id"]) else "")
            if p.get("photo", "") != want or p.get("photoCredit", "") != credit:
                p["photo"], p["photoCredit"] = want, credit
                changed = True
        if changed:
            json.dump(d, open(os.path.join(ROOT, "people", f"{s}.json"), "w", encoding="utf-8"), separators=(",", ":"), ensure_ascii=False, default=str)
    print(f"photos: {json.dumps(stats)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
