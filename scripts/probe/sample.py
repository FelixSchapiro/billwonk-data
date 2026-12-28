"""One-off: download raw samples of candidate state data endpoints so adapters can be written against real responses."""
import json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
UA = "Mozilla/5.0 (compatible; BillWonk data survey)"
urls = json.load(open(sys.argv[1])); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
def get(item):
    key, url = item
    data = None
    if isinstance(url, dict):
        url, data = url["url"], url["data"].encode()
    try:
        req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "application/json, text/xml, */*;q=0.8", **({"Content-Type": ("application/json" if data[:1] == b"{" else "application/x-www-form-urlencoded")} if data else {})})
        with urllib.request.urlopen(req, timeout=90) as r:
            body = r.read(int(os.environ.get("CAP", "4000000")) if not url.endswith(".zip") else 200000)
            open(f"{out}/{key}", "wb").write(body)
            if url.startswith("ftp"): pass
            return key, {"url": url, "status": r.status, "type": r.headers.get("Content-Type", ""), "bytes": len(body), "len": r.headers.get("Content-Length")}
    except urllib.error.HTTPError as e:
        try: open(f"{out}/{key}", "wb").write(e.read(20000))
        except Exception: pass
        return key, {"url": url, "status": e.code}
    except Exception as e:
        return key, {"url": url, "status": 0, "error": str(e)[:200]}
with ThreadPoolExecutor(8) as ex:
    idx = dict(ex.map(get, urls.items()))
json.dump(idx, open(f"{out}/_index.json", "w"), indent=1)
