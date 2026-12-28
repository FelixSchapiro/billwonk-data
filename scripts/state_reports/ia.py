"""Iowa: reports required to be filed with the General Assembly (legis.iowa.gov/publications/otherResources/reportsFiled)."""
import re
from common import get, report, clean

NAME = "Iowa"
BASE = "https://www.legis.iowa.gov"
URL = f"{BASE}/publications/otherResources/reportsFiled"
SOURCES = [("Iowa Legislature: Reports Required to be Filed with the General Assembly", URL)]
ROW = re.compile(r'<tr>\s*<td>(\d\d/\d\d/\d{4})</td>\s*<td><a href="([^"]+)"[^>]*>(.*?)</a></td>\s*<td>(?:<a [^>]*>)?(.*?)(?:</a>)?</td>\s*</tr>', re.S)


def read(old, log):
    s = get(f"{URL}?ga=all&session=0&department=all", timeout=240)
    rows, seen = [], set()
    for when, href, title, dept in ROW.findall(s):
        num = re.search(r"/(\d+)\.pdf", href)
        rid = f"ia/{num.group(1) if num else href.rsplit('/', 1)[-1]}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append(report(rid, title, when, clean(dept), file=BASE + href if href.startswith("/") else href))
    log(f"ia: {len(rows)} reports")
    return rows
