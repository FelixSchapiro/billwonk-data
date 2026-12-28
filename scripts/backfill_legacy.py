"""One-time backfill of older sessions (1994-2023) from the legacy LIS site.

The legacy site lists every bill and resolution of each session, 80 to a page, with its
number and title. Detailed status and history stay on LIS; the tracker links there.
Writes public/data/<year><type>/bills.json with "legacy": true. Polite: one request at a time.
"""
import html, json, os, re, sys, time, urllib.request

OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
BASE = "https://legacylis.virginia.gov/cgi-bin/legp604.exe?"
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal bill tracker backfill)"}
NAMES = {"1": "Regular Session", "2": "Special Session I", "3": "Special Session II"}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                page = r.read().decode("latin-1", "replace")
            if "could not be completed" not in page:
                return page
            time.sleep(3 * (i + 1))
        except Exception as e:
            time.sleep(3 * (i + 1))
    return ""


def bump_cursor(c):
    return f"{c[:2]}{int(c[2:]) + 1:04d}"


def session_bills(code3):
    """Walk the session's bill list. House items come first; the Senate list starts at SB0000."""
    bills, seen = [], set()
    for start in ("", "SB0000"):
        cursor, misses = start, 0
        while True:
            page = get(f"{BASE}{code3}+lst+ALL" + (f"+{cursor}" if cursor else ""))
            found = re.findall(r'\+sum\+([A-Z]{2}\d+)">[A-Z]{2} \d+</a>\s*([^<\n]*)', page)
            if not found:
                found = [(b, "") for b in re.findall(r'\+sum\+([A-Z]{2}\d+)"', page)]
            new = [(b, t) for b, t in found if b not in seen]
            if not new:
                # The old site sometimes fails on one page; wait, then step past it a few times before giving up.
                if cursor and misses < 4 and ("could not be completed" in page or not page):
                    misses += 1
                    time.sleep(10)
                    if misses > 1:
                        cursor = bump_cursor(cursor)
                    continue
                print(f"  {code3} {start or 'House'} list stops at {cursor or 'start'} after {len(bills)} items", flush=True)
                break
            misses = 0
            for bid, title in new:
                seen.add(bid)
                bills.append([bid, html.unescape(title).strip()])
            m = re.search(r'lst\+ALL\+([A-Z]{2}\d{4})"><b>More', page)
            if not m or m.group(1) == cursor:
                print(f"  {code3} {start or 'House'} list ends after {new[-1][0]}", flush=True)
                break
            cursor = m.group(1)
            time.sleep(0.6)
    return bills


def main():
    years = range(int(sys.argv[1]), int(sys.argv[2]) + 1) if len(sys.argv) > 2 else range(1994, 2024)
    for year in years:
        for kind in "123":
            code3 = f"{year % 100:02d}{kind}"
            code5 = f"{year}{kind}"
            path = os.path.join(OUT, code5, "bills.json")
            if os.path.exists(path) and os.environ.get("REDO") != "1":
                continue
            bills = session_bills(code3)
            if not bills:
                print(f"{code5}: none")
                continue
            rows = [{"id": b, "title": t, "origin": "S" if b.startswith("S") else "H"} for b, t in bills]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"session": code5, "legacy": True, "name": f"{year} {NAMES[kind]}",
                           "lisCode": code3, "bills": rows}, f, separators=(",", ":"), ensure_ascii=False)
            print(f"{code5}: {len(rows)} bills")


if __name__ == "__main__":
    main()
