"""South Carolina: reports submitted to the General Assembly, by agency (scstatehouse.gov/reports/reports.php)."""
import re
from common import get, report, clean, absurl, slug, tcase

NAME = "South Carolina"
URL = "https://www.scstatehouse.gov/reports/reports.php"
SOURCES = [("South Carolina Legislature: Reports", URL)]


def read(old, log):
    s = get(URL, timeout=150)
    rows, seen = [], set()
    for block in s.split('class="agencyblocks"')[1:]:
        t = re.search(r'class="agencyTitle"[^>]*>(.*?)</span>', block, re.S)
        agency = tcase(t.group(1)) if t else ""
        for href, title, tail in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>([^<]*)', block, re.S):
            title = clean(title)
            if not title or not re.search(r"\.pdf|\.docx?|\.xlsx?", href, re.I) and not href.startswith("http"):
                continue
            m = re.match(r"\s*-\s*(.*?)\s*(?:\(PDF format\))?\s*$", clean(tail))
            when = m.group(1) if m else ""
            f = absurl(URL, href).replace(" ", "%20")
            rid = f"sc/{slug(f.split('/reports/')[-1], 90)}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append(report(rid, title, when, agency, file=f, year=re.search(r"\d{4}", when).group(0) if re.search(r"\d{4}", when) else ""))
    log(f"sc: {len(rows)} reports")
    return rows
