"""Massachusetts: reports and communications filed with the General Court (malegislature.gov/Reports), newest first, 25 a page."""
import re
from common import get, report, clean, MONTHS

NAME = "Massachusetts"
BASE = "https://malegislature.gov"
SOURCES = [("Massachusetts Legislature: Reports and Communications", f"{BASE}/Reports")]
ROW = re.compile(r'<tr>\s*<td class="text-center">\s*<span class="month">(\w+)</span>\s*<span class="day">(\d+)</span>\s*<span class="time">(\d{4})</span>\s*</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td[^>]*>(.*?)</td>', re.S)


def read(old, log):
    rows, page, known_pages, total = [], 1, 0, None
    while True:
        try:
            s = get(f"{BASE}/Reports?page={page}")
        except Exception as e:
            log(f"ma: page {page}: {e}")
            if page == 1:
                raise
            break
        if total is None:
            m = re.search(r"of <em>about (\d+)", s)
            total = int(m.group(1)) if m else 0
            log(f"ma: about {total} reports listed")
        found = ROW.findall(s)
        if not found:
            break
        new = 0
        for mon, d, y, title, by, cell in found:
            a = re.search(r'href="(/Reports/(\d+)/[^"]*)"', cell)
            if not a:
                continue
            rid = f"ma/{a.group(2)}"
            new += rid not in old
            date = f"{y}-{MONTHS.get(mon[:3].lower(), 1):02d}-{int(d):02d}"
            rows.append(report(rid, title, date, clean(by), file=BASE + a.group(1).replace(" ", "%20")))
        # After the first full read, stop once three pages in a row hold nothing new.
        known_pages = known_pages + 1 if (old and not new) else 0
        if known_pages >= 3 or (total and page * 25 >= total + 25):
            break
        page += 1
    log(f"ma: read {page} pages, {len(rows)} reports")
    return rows
