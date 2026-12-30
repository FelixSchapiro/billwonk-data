"""Budget amendments from the General Assembly's State Budget site (budget.lis.virginia.gov), by member.
Reads each member's amendment page for the current and last session and writes public/data/{session}/budget.json:
every amendment a member requested, with its budget item, title, amounts, the bills its title names, and a link.
The budget site has no robots.txt and its web service returns nothing for amendments, so this reads the public pages,
one every 2 seconds."""
import datetime as dt, html, json, os, re, sys, time, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "public", "data")
BASE = "https://budget.lis.virginia.gov"
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}
STAGES = {"MR": "Member request", "FR": "Floor request", "CA": "Committee approved", "FA": "Floor approved",
          "SF": "Senate committee approved", "CR": "Conference report", "GR": "Governor's amendment", "GV": "Governor's veto"}
BILL_RE = re.compile(r"\b(HB|SB|HJ|SJ|HR|SR)\s?(\d{1,4})\b")


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(5 * (i + 1))
    return ""


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def money(s):
    s = s.replace("$", "").replace(",", "").strip()
    neg = s.startswith("(") or s.startswith("-")
    s = s.strip("()-")
    try:
        v = int(float(s))
    except ValueError:
        return None
    return -v if neg else v


def member_id(code):
    m = re.match(r"^([HS])(\d+)$", code)
    return f"{m[1]}{int(m[2]):04d}" if m else code


def read_session(year, stype):
    sid = f"{year}{stype}"
    index = get(f"{BASE}/mbramendments/{year}/{stype}/")
    names = {member_id(c): text(n) for c, n in re.findall(rf'href="/mbramendment/{year}/{stype}/([HS]\d+)"[^>]*>(.*?)</a>', index, re.S)}
    codes = sorted(set(re.findall(rf'href="/mbramendment/{year}/{stype}/([HS]\d+)"', index)))
    print(f"{sid}: {len(codes)} members with amendments", file=sys.stderr)
    out = []
    for code in codes:
        time.sleep(2)
        page = get(f"{BASE}/mbramendment/{year}/{stype}/{code}")
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
            m = re.search(rf'href="(/amendment/{year}/{stype}/([A-Z]+\d+)/([^/"]+)/([A-Z]+)/([^/"]+)/([^/"]+)/)"', row)
            if not m:
                continue
            cells = [text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            cells = [c for c in cells if c != ""]
            # item, #num, title, year-1 amount, year-2 amount (amounts are missing for language-only amendments)
            title = next((c for c in cells if not re.fullmatch(r"#?[\w.\-]+|\(?\$[\d,().\-]+\)?", c)), "")
            amts = [money(c) for c in cells if re.fullmatch(r"\(?-?\$[\d,]+\)?", c)]
            refs = sorted({f"{a}{int(n)}" for a, n in BILL_RE.findall(title)})
            out.append({"m": member_id(code), "bill": m[2], "ver": m[3], "stage": m[4], "item": m[5], "num": m[6], "title": title[:300],
                        "y1": amts[0] if len(amts) > 0 else None, "y2": amts[1] if len(amts) > 1 else None, "refs": refs, "url": BASE + m[1]})
    seen, uniq = set(), []
    for a in out:
        k = (a["bill"], a["ver"], a["stage"], a["item"], a["num"])
        if k not in seen:
            seen.add(k)
            uniq.append(a)
    return sid, uniq, names


def main():
    year = dt.date.today().year
    if dt.date.today().month == 12:
        year += 1  # the coming session's amendments start posting in January
    sessions = [(year, 1), (year - 1, 1)]
    for y, t in sessions:
        sid, rows, names = read_session(y, t)
        if not rows:
            print(f"{sid}: none posted yet", file=sys.stderr)
            continue
        d = os.path.join(DATA, sid)
        if not os.path.isdir(d):
            continue
        keys = ["m", "bill", "ver", "stage", "item", "num", "title", "y1", "y2", "refs", "url"]
        doc = {"source": f"{BASE}/amendments/{y}/{t}/", "stages": STAGES, "fields": keys, "members": names,
               "rows": [[r[k] for k in keys] for r in rows], "generated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ")}
        path = os.path.join(d, "budget.json")
        old = json.load(open(path)) if os.path.exists(path) else {}
        if old.get("rows") == doc["rows"] and old.get("members") == names:
            print(f"{sid}: unchanged ({len(rows)})", file=sys.stderr)
            continue
        json.dump(doc, open(path, "w"), separators=(",", ":"))
        print(f"{sid}: wrote {len(rows)} amendments", file=sys.stderr)


if __name__ == "__main__":
    main()
