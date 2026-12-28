"""House of Delegates floor record for each bill: every day a bill came up on the House floor, what happened,
and links to that day's minutes and session video (house.vga.virginia.gov/minutes). Virginia publishes no
floor transcripts; the minutes and video are the record. Writes public/data/floor/{session}.json."""
import html, json, os, re, sys, time, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "public", "data", "floor")
CACHE = os.path.join(ROOT, "cache", "va-floor.json")
BASE = "https://house.vga.virginia.gov"
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            time.sleep(3 * (i + 1))
    return ""


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def sessions_to_read():
    """The last few sessions, as LIS codes like 261 (2026 regular) and 262 (2026 special I)."""
    import datetime as dt
    y = dt.date.today().year % 100
    return [f"{yy:02d}{n}" for yy in (y + 1, y, y - 1) for n in (1, 2, 3)]


def main():
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    for ses in sessions_to_read():
        page = get(f"{BASE}/minutes?ses={ses}")
        if not page or "/minutes/" not in page:
            continue
        entries = re.split(r'(?=<h3 id="minutes-\d+-title")', page)[1:]
        newest = []
        for e in entries:
            m = re.search(r'href="/minutes/(\d+)">([^<]+)</a>', e)
            if not m:
                continue
            mid, label = m.group(1), text(m.group(2))
            vids = [[html.unescape(u), text(t).split(" - ", 1)[-1]] for u, t in dict.fromkeys(re.findall(r'href="(https://video\.house\.virginia\.gov/[^"]+)"[^>]*>(.*?)</a>', e, re.S))]
            newest.append(mid)
            old = cache.get(mid)
            if old and old.get("videos") == vids and len(newest) > 3:
                continue  # minutes are final once a few days have passed
            time.sleep(1)
            mp = get(f"{BASE}/minutes/{mid}")
            if not mp:
                continue
            dm = re.search(r"(\w+day), (\w+ \d{1,2}, \d{4})", text(mp[:20000]) if "day," in mp[:20000] else label)
            import datetime as dt
            try:
                date = dt.datetime.strptime((dm.group(2) if dm else label.split(", ", 1)[-1]), "%B %d, %Y").date().isoformat()
            except ValueError:
                date = ""
            items = []
            for sess, bill, act in re.findall(r'href="https://lis\.virginia\.gov/bill-details/(\d{5})/([A-Z]+\d+)"[^>]*>[^<]*</a>\s*-?\s*(.*?)</p>', mp, re.S):
                items.append([sess, bill, text(act)[:300]])
            cache[mid] = {"date": date, "label": label, "videos": vids, "items": items}
            print(f"minutes {mid} {date}: {len(items)} bill actions", flush=True)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w"), separators=(",", ":"))
    known = {}

    def ids(sess):
        if sess not in known:
            try:
                b = json.load(open(os.path.join(ROOT, "public", "data", sess, "bills.json")))
                known[sess] = {x["id"] if isinstance(x, dict) else x[0] for x in b.get("bills", b)}
            except Exception:
                known[sess] = set()
        return known[sess]

    by_sess = {}
    for mid, d in cache.items():
        for sess, bill, act in d["items"]:
            # The minutes sometimes link a regular-session bill under the special session of the same year (the
            # reconvened session in April), so file each bill under the session of that year that actually has it.
            if bill not in ids(sess):
                sess = next((f"{sess[:4]}{n}" for n in "1234" if bill in ids(f"{sess[:4]}{n}")), sess)
            by_sess.setdefault(sess, {}).setdefault(bill, []).append([d["date"], "H", act, f"{BASE}/minutes/{mid}", d["videos"][:4]])
    os.makedirs(OUT, exist_ok=True)
    for sess, bills in by_sess.items():
        for b in bills.values():
            b.sort(key=lambda x: x[0], reverse=True)
        txt = json.dumps({"session": sess, "source": f"{BASE}/minutes", "bills": bills}, separators=(",", ":"), ensure_ascii=False)
        p = os.path.join(OUT, f"{sess}.json")
        if not os.path.exists(p) or open(p).read() != txt:
            open(p, "w").write(txt)
        print(sess, len(bills), "bills")


if __name__ == "__main__":
    main()
