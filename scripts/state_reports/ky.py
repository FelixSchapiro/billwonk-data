"""Kentucky: agency reports filed with the Legislative Research Commission, filed by committee and agency (apps.legislature.ky.gov/AgencyReports)."""
import re
from common import get, report, clean, absurl, slug

NAME = "Kentucky"
BASE = "https://apps.legislature.ky.gov/AgencyReports/"
SOURCES = [("Kentucky Legislative Research Commission: Agency Reports", BASE)]
ITEM = re.compile(r'<li>\s*<a href="([^"]+)">(.*?)</a>\s*</li>', re.S)
MAX_PAGES = 2500


def read(old, log):
    rows, seen = [], set()
    todo, done = [(BASE + "index.html", [])], set()
    while todo and len(done) < MAX_PAGES:
        url, trail = todo.pop()
        if url in done:
            continue
        done.add(url)
        try:
            s = get(url)
        except Exception as e:
            log(f"ky: {url}: {e}")
            continue
        nav = s[s.find('class="kar-nav-list"'):]
        nav = nav[:nav.find("</nav>")]
        for href, inner in ITEM.findall(nav):
            name = clean(re.search(r'class="kar-name[^"]*">(.*?)</span>', inner, re.S).group(1)) if 'kar-name' in inner else clean(inner)
            link = absurl(url, href)
            if href.endswith("index.html"):
                todo.append((link, trail + [name]))
                continue
            upd = re.search(r"Last Updated:\s*([\d/]+)", inner)
            f = link[:-5] if link.endswith(".pdf.html") or link.endswith(".PDF.html") else link
            rid = f"ky/{slug(link.replace(BASE, ''), 120)}"
            if rid in seen:
                continue
            seen.add(rid)
            # trail: committee group, committee, agency, report series...
            agency = trail[2] if len(trail) > 2 else (trail[-1] if trail else "")
            series = trail[3:] if len(trail) > 3 else []
            title = f"{' / '.join(series)}: {name}" if series else name
            rows.append(report(rid, title, upd.group(1) if upd else "", agency, url=link, file=f,
                               summary=f"Filed with the {trail[1]} committee." if len(trail) > 1 else ""))
    log(f"ky: {len(rows)} reports from {len(done)} pages")
    return rows
