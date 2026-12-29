"""Kentucky: agency reports filed with the Legislative Research Commission, filed by committee and agency (apps.legislature.ky.gov/AgencyReports)."""
import json
import os
import re
from common import get, report, clean, absurl, slug, OutOfTime

NAME = "Kentucky"
BASE = "https://apps.legislature.ky.gov/AgencyReports/"
SOURCES = [("Kentucky Legislative Research Commission: Agency Reports", BASE)]
ITEM = re.compile(r'<li>\s*<a href="([^"]+)">(.*?)</a>\s*</li>', re.S)
MAX_PAGES = 2500
# The site asks for a slow pace, so the folder tree is read across several runs: where a run stops is saved and the next run picks up there.
STATE = os.path.join(os.path.dirname(__file__), "..", "..", "cache", "streports-ky-crawl.json")


def read(old, log):
    saved = {}
    try:
        saved = json.load(open(STATE)) if old else {}
    except Exception:
        saved = {}
    todo = [tuple(x) for x in saved.get("todo", [])] or [(BASE + "index.html", [])]
    done = set(saved.get("done", [])) if saved.get("todo") else set()
    rows, seen = [], set()
    pages = 0
    while todo and pages < MAX_PAGES:
        url, trail = todo[-1]
        if url in done:
            todo.pop()
            continue
        try:
            s = get(url)
        except OutOfTime:
            break
        except Exception as e:
            log(f"ky: {url}: {e}")
            todo.pop()
            done.add(url)
            continue
        todo.pop()
        done.add(url)
        pages += 1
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
    json.dump({"todo": todo, "done": sorted(done) if todo else []}, open(STATE, "w"))
    log(f"ky: {len(rows)} reports from {pages} pages this run; {len(todo)} folders left for the next run")
    return rows
