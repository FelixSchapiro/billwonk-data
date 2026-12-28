"""Ohio: the Legislative Service Commission's monthly list of agency reports submitted to the General Assembly, with LSC's annotations."""
import re
from common import get, report, clean, absurl, slug, today, tcase, cap

NAME = "Ohio"
BASE = "https://lsc.ohio.gov"
SOURCES = [("Ohio Legislative Service Commission: Monthly Agency Reports", f"{BASE}/publications/monthly-agency-reports/{today().year}")]
FIRST_YEAR = 2019


def read(old, log):
    rows, seen = [], set()
    years = list(range(FIRST_YEAR, today().year + 1))
    if old:
        years = years[-2:]
    for y in years:
        try:
            idx = get(f"{BASE}/publications/monthly-agency-reports/{y}")
        except Exception as e:
            log(f"oh: {y}: {e}")
            continue
        pages = sorted(set(re.findall(r'href="((?:/publications/monthly-agency-reports/)?%d/monthly-agency-report-[a-z0-9-]+)"' % y, idx)))
        if old:
            pages = pages[-3:] if y == years[-1] else pages[-1:]
        for p in pages:
            url = absurl(f"{BASE}/publications/monthly-agency-reports/", p)
            try:
                s = get(url)
            except Exception as e:
                log(f"oh: {url}: {e}")
                continue
            n = 0
            for e in s.split('class="div-entry"')[1:]:
                ent = re.search(r'class="entity-name">(.*?)</div>', e, re.S)
                ps = [clean(x) for x in re.findall(r"<p>(.*?)</p>", e, re.S)]
                a = re.search(r'<a href="([^"]+)"[^>]*>\s*View Report', e)
                if not ps:
                    continue
                head = ps[0]
                head = re.sub(r",\s*[\d,]+ pages?\s*$", "", head)
                m = re.match(r"(.*?),\s*((?:[A-Z][a-z]+\.? (?:\d{1,2}, )?)?\d{4})$", head)
                title, when = (m.group(1), m.group(2)) if m else (head, "")
                desc = " ".join(ps[1:])
                req = re.match(r"Report required by ([^;]+);", desc)
                f = absurl(BASE, a.group(1)) if a else ""
                rid = f"oh/{slug(f.rsplit('/', 1)[-1], 80) if f else slug(title + when, 80)}"
                if rid in seen:
                    continue
                seen.add(rid)
                rows.append(report(rid, tcase(title) if title.isupper() else title, when, tcase(ent.group(1).rstrip(". ")) if ent else "", url=url, file=f,
                                   authority=req.group(1) if req else "", summary=cap(desc[len(req.group(0)):].strip()) if req else desc,
                                   year=re.search(r"\d{4}", when).group(0) if re.search(r"\d{4}", when) else str(y)))
                n += 1
            log(f"oh: {p.rsplit('/', 1)[-1]}: {n}")
    return rows
