"""New Jersey: reports of legislative committees, commissions and task forces posted by the Legislature (njleg.gov/legislative-reports)."""
import re
from common import get_json, report, clean, absurl, slug

NAME = "New Jersey"
BASE = "https://njleg.gov"
SOURCES = [("New Jersey Legislature: Legislative Reports", f"{BASE}/legislative-reports")]


def read(old, log):
    data = get_json(f"{BASE}/api/legislativeReports")
    sections = {s["id"]: s["title"] for s in (data[0] if data else [])}
    rows = []
    for item in [x for part in data[1:] for x in (part if isinstance(part, list) else [])]:
        link, text = item.get("link") or "", clean(item.get("linkText"))
        if not text or link in ("", "/legislative-reports") or text.endswith(":"):
            continue
        when = clean(item.get("dateText")).strip("()")
        f = absurl(BASE + "/", link)
        rows.append(report(f"nj/{slug(link, 90)}", text, when, "New Jersey Legislature", file=f,
                           summary=f"Subject: {sections.get(item.get('section'), '')}." if sections.get(item.get("section")) else "",
                           year=re.search(r"\d{4}", when).group(0) if re.search(r"\d{4}", when) else ""))
    log(f"nj: {len(rows)} reports")
    return rows
