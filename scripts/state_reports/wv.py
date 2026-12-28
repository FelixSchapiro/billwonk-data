"""West Virginia: state agency reports to the Legislature for the current year, including reports not yet submitted (wvlegislature.gov)."""
import re
from common import get, report, clean, absurl

NAME = "West Virginia"
URL = "https://www.wvlegislature.gov/Reports/Agency_Reports/agencylist_all.cfm"
SOURCES = [("West Virginia Legislature: State Agency Reports", URL)]
ROW = re.compile(r'<tr>\s*<td class="tdborder"><b>(.*?)</b></td>\s*<td class="tdborder">(.*?)</td>\s*<td class="tdborder">(.*?)</td>\s*<td class="tdborder">(.*?)</td>\s*</tr>', re.S)


def read(old, log):
    s = get(URL, timeout=150)
    rows = []
    for agency, title, period, cell in ROW.findall(s):
        href = re.search(r'(?:href|data-url)="([^"]+)"', cell)
        if not href:
            continue
        f = absurl(URL, href.group(1))
        num = re.search(r"_(\d+)\.pdf", f)
        missing = "Not Submitted" in cell
        yr = re.search(r"\d{4}", period)
        rows.append(report(f"wv/{num.group(1) if num else f.rsplit('/', 1)[-1]}", title, "", agency, file="" if missing else f,
                           status="overdue" if missing else "published", due=clean(period) if missing else "",
                           summary=clean(period), year=yr.group(0) if yr else ""))
    log(f"wv: {len(rows)} reports ({sum(r['status'] == 'overdue' for r in rows)} not yet submitted)")
    return rows
