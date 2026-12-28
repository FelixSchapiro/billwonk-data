"""California: reports agencies are required to file with the Legislature, and the reports filed (agencyreports.ca.gov)."""
import re
from common import get, report, clean, absurl

NAME = "California"
BASE = "https://agencyreports.ca.gov"
SOURCES = [("California Legislature: Agency Reports", f"{BASE}/search")]


def cells(row):
    """Each outer cell, by its column header id. Cells hold nested tables, so split on the outer cells' openings."""
    bits = re.split(r'<td headers="([^"]+)"[^>]*>', row)
    return {bits[i].replace("view-", "").replace("-table-column", ""): bits[i + 1] for i in range(1, len(bits) - 1, 2)}


def read(old, log):
    rows, seen, page, total = [], set(), 0, None
    while True:
        try:
            s = get(f"{BASE}/search_public?combine=a&page={page}", timeout=150)
        except Exception as e:
            log(f"ca: page {page}: {e}")
            if page == 0:
                raise
            break
        if total is None:
            m = re.search(r"Displaying \d+ - \d+ of (\d+)", s)
            total = int(m.group(1)) if m else 0
            log(f"ca: {total} reporting requirements")
        parts = s.split("agencyreports-outer-row")[1:]
        if not parts:
            break
        for part in parts:
            c = cells(part)
            node = re.search(r'href="/node/(\d+)"', c.get("body", ""))
            req = clean(c.get("body", ""))
            agency, authority = clean(c.get("field-agencyreport-agency", "")), clean(c.get("title-1", ""))
            recip, due = clean(c.get("field-report-recipient", "")), clean(c.get("field-report-duedatedesc", ""))
            titles = re.findall(r'views-field-field-agencyreport-title">(.*?)</td>', c.get("2", ""), re.S)
            dates = re.findall(r'<time datetime="(\d{4}-\d{2}-\d{2})', c.get("1", ""))
            for i, t in enumerate(titles):
                a = re.search(r'<a href="([^"]+)"', t)
                title = clean(t)
                if not title:
                    continue
                rid = f"ca/{node.group(1) if node else len(rows)}-{i}"
                if rid in seen:
                    continue
                seen.add(rid)
                rows.append(report(rid, title, dates[i] if i < len(dates) else "", agency,
                                   url=f"{BASE}/report/{node.group(1)}" if node else "", file=absurl(BASE, a.group(1)) if a else "",
                                   authority=authority, due=due,
                                   summary=" ".join(x for x in [f"Required: {req.rstrip('.')}." if req else "", f"Sent to {recip}." if recip else ""] if x)))
        page += 1
        if total and page * 50 >= total:
            break
    log(f"ca: {len(rows)} filed reports from {page} pages")
    return rows
