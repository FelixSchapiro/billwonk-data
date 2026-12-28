"""One-off survey: fetch candidate report-list pages for each state (honoring robots.txt) and save them for reading.
Usage: probe_reports.py urls.json outdir"""
import json, os, sys, time, urllib.parse, urllib.request, urllib.robotparser, gzip, ssl

UA = "BillWonk/1.0 (bill tracker; https://billwonk.com)"
urls = json.load(open(sys.argv[1]))
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
robots = {}


def allowed(url):
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse([] if e.code in (404, 410) else ["User-agent: *", "Disallow: /"]) if e.code != 404 else rp.parse([])
        except Exception:
            rp.parse([])
        robots[base] = rp
    return robots[base].can_fetch(UA, url)


rows = []
for key, spec in urls.items():
    url, data, tmo = (spec, None, 60) if isinstance(spec, str) else (spec["url"], spec.get("data"), spec.get("timeout", 60))
    ok = allowed(url)
    status, ctype, size, final, err = "", "", 0, "", ""
    if ok:
        try:
            hdr = {"User-Agent": UA, "Accept": "text/html,application/json,*/*;q=0.8", "Accept-Encoding": "gzip"}
            if data is not None:
                hdr["Content-Type"] = "application/x-www-form-urlencoded"
                hdr["X-Requested-With"] = "XMLHttpRequest"
            req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data is not None else None, headers=hdr)
            with urllib.request.urlopen(req, timeout=tmo) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                status, ctype, final = r.status, r.headers.get("Content-Type", ""), r.geturl()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read() or b""
        except Exception as e:
            err, body = repr(e)[:200], b""
        size = len(body)
        open(os.path.join(out, key + ".html"), "wb").write(body[:600000])
    rows.append([key, url, "robots-ok" if ok else "ROBOTS-NO", status, ctype, size, final if final != url else "", err])
    time.sleep(1)
with open(os.path.join(out, "summary.tsv"), "w") as f:
    for r in rows:
        f.write("\t".join(map(str, r)) + "\n")
print(open(os.path.join(out, "summary.tsv")).read())
