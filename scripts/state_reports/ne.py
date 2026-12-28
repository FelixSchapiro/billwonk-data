"""Nebraska: agency reports electronically filed with the Clerk of the Legislature, by year (nebraskalegislature.gov/agencies/view.php)."""
import re
from common import get, report, clean, today

NAME = "Nebraska"
BASE = "https://nebraskalegislature.gov"
SOURCES = [("Nebraska Legislature: Agency Reports", f"{BASE}/agencies/view.php")]
FIRST_YEAR = 2010
ROW = re.compile(r"<tr>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*</tr>", re.S)


def read(old, log):
    rows = []
    years = range(FIRST_YEAR, today().year + 1)
    if old:
        years = [y for y in years if y >= today().year - 1]
    for y in years:
        try:
            s = get(f"{BASE}/agencies/list_agency_reports.php", data={"AgencyID": "1", "Year": str(y)}, timeout=180)
        except Exception as e:
            log(f"ne: {y}: {e}")
            continue
        n = 0
        for stat, cell, filed in ROW.findall(s):
            a = re.search(r'<a href="([^"]+\.pdf)"[^>]*>(.*?)</a>', cell, re.S)
            if not a:
                continue
            href = a.group(1)
            sa = re.search(r'href="([^"]+)"[^>]*>(?:<span[^>]*>.*?</span>)?\s*([^<]+)</a>', stat, re.S)
            to = re.search(r"Report to</strong>:\s*(.*?)</small>", cell, re.S)
            freq = re.search(r"Filing Frequency</strong>:\s*(.*?)</small>", cell, re.S)
            ag = re.search(r"/Agencies/([^/]+)/", href)
            agency = ag.group(1).replace("__", ", ").replace("_", " ").strip() if ag else ""
            parts = [f"Report to: {clean(to.group(1))}." if to and clean(to.group(1)) else "", f"Filed: {clean(freq.group(1))}." if freq and clean(freq.group(1)) else ""]
            num = re.search(r"/(\d+_\d{8}-\d+)\.pdf", href)
            rows.append(report(f"ne/{num.group(1) if num else href.rsplit('/', 1)[-1]}", a.group(2), clean(filed), agency, file=BASE + href if href.startswith("/") else href,
                               authority=f"Neb. Rev. Stat. {clean(sa.group(2))}" if sa else "", authorityUrl=sa.group(1).strip() if sa else "",
                               summary=" ".join(p for p in parts if p)))
            n += 1
        log(f"ne: {y}: {n}")
    return rows
