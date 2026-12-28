"""Minnesota: reports mandated by law and received by the Legislative Reference Library, listed by month (lrl.mn.gov/mndocs/newreports)."""
import re
from common import get, report, clean, today

NAME = "Minnesota"
BASE = "https://www.lrl.mn.gov"
SOURCES = [("Minnesota Legislative Reference Library: New Mandated Reports", f"{BASE}/mndocs/newreports")]
FIRST_YEAR = 2010


def months(old):
    t = today()
    ms = [(y, m) for y in range(FIRST_YEAR, t.year + 1) for m in range(1, 13) if (y, m) <= (t.year, t.month)]
    if old:
        ms = ms[-4:]                    # later runs: the last few months catch late listings
    return ms


def read(old, log):
    rows = []
    for y, m in months(old):
        try:
            s = get(f"{BASE}/mndocs/newreports?month={m}&year={y}")
        except Exception as e:
            log(f"mn: {y}-{m:02d}: {e}")
            continue
        main = s[s.find("<h4"):] if "<h4" in s else s
        n = 0
        for block in re.split(r"<h4[^>]*>", main)[1:]:
            agency = clean(block[:block.find("</h4>")])
            for p in re.findall(r"<p>(.*?)</p>", block, re.S):
                a = re.search(r"<a href='([^']+)'>(.*?)</a>", p, re.S) or re.search(r'<a href="([^"]+)">(.*?)</a>', p, re.S)
                if not a:
                    continue
                href, title = a.group(1), clean(a.group(2))
                author = clean(p[:a.start()]).rstrip(". ")
                pub = re.search(r"Publication Date:\s*(?:&nbsp;)?([^<.]+\d{4})", p)
                mand = re.search(r"Mandated by:\s*(?:&nbsp;)?(.*?)(?:</p>|$)", p, re.S)
                num = re.search(r"/(\d{5,})\.pdf", href)
                rid = f"mn/{num.group(1)}" if num else f"mn/{y}-{m}-{re.sub(r'[^a-z0-9]+', '-', title.lower())[:50]}"
                rows.append(report(rid, title, clean(pub.group(1)) if pub else f"{y}-{m:02d}-01", agency or author,
                                   file=href if href.startswith("http") else BASE + href, authority=clean(mand.group(1)) if mand else "",
                                   summary=f"Author: {author}." if author and agency else ""))
                n += 1
        log(f"mn: {y}-{m:02d}: {n}")
    return rows
