"""Regulations that put bills into effect, from the Virginia Regulatory Town Hall (townhall.virginia.gov).
Reads the list of regulatory actions underway, then each action's page for its "Associated Mandates": the bills that
required it. Writes public/data/townhall.json with each action and an index from bill to actions. Actions that leave
the underway list are kept, marked finished. Town Hall's robots.txt asks for 5 seconds between requests; this waits 6.
An action's page is read again only when its stage or status changes, or after 30 days."""
import datetime as dt, html, json, os, re, sys, time, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "public", "data", "townhall.json")
BASE = "https://townhall.virginia.gov/L/"
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}
DELAY = 6


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(10 * (i + 1))
    return ""


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def underway():
    page = get(BASE + "NowInProgress.cfm")
    rows = {}
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        m = re.search(r"viewaction\.cfm\?actionid=(\d+)", row, re.I)
        if len(tds) < 6 or not m:
            continue
        sid = re.search(r"viewstage\.cfm\?stageid=(\d+)", row, re.I)
        title = text(re.sub(r"<span.*", "", tds[3], flags=re.S))
        rows[m[1]] = {"board": text(tds[0]), "vac": text(tds[1]), "ch": text(tds[2]), "t": title,
                      "stage": text(re.sub(r"<span.*", "", tds[4], flags=re.S)), "stageId": sid[1] if sid else "",
                      "status": text(tds[5])}
    return rows


def mandates(page):
    bills = set()
    m = re.search(r"Associated Mandates(.*?)</tr>", page, re.S | re.I)
    cell = m[1] if m else ""
    for sid, bill in re.findall(r"bill-details/(\d{5})/([A-Z]+\d+)", cell):
        bills.add((sid, bill))
    for bill, year in re.findall(r"Bill:\s*([A-Z]+\d+)\s*\((\d{4})\)", text(cell)):
        if not any(b == bill and s.startswith(year) for s, b in bills):
            bills.add((f"{year}1", bill))
    summ = re.search(r"Action Summary.*?<td[^>]*>(.*?)</td>", page, re.S | re.I)
    return sorted(bills), (text(summ[1])[:400] if summ else "")


def main():
    old = json.load(open(OUT)) if os.path.exists(OUT) else {"actions": {}}
    acts = old.get("actions", {})
    now = dt.datetime.utcnow()
    live = underway()
    if not live:
        print("Town Hall list was empty; keeping the old file", file=sys.stderr)
        return
    for aid in acts:
        if aid not in live:
            acts[aid]["done"] = True
    read = 0
    for aid, row in live.items():
        prev = acts.get(aid, {})
        stale = not prev.get("seen") or (now - dt.datetime.fromisoformat(prev["seen"])).days >= 30
        changed = prev.get("stageId") != row["stageId"] or prev.get("status") != row["status"]
        info = {**prev, **row, "done": False}
        if stale or changed or "bills" not in prev:
            time.sleep(DELAY)
            page = get(f"{BASE}viewaction.cfm?actionid={aid}")
            if page:
                info["bills"], info["sum"] = mandates(page)
                info["seen"] = now.strftime("%Y-%m-%dT%H:%M")
                read += 1
        acts[aid] = info
    by = {}
    for aid, a in acts.items():
        for sid, bill in a.get("bills", []):
            by.setdefault(f"{sid}/{bill}", []).append(aid)
    doc = {"source": BASE + "NowInProgress.cfm", "actions": acts, "byBill": by, "generated": now.strftime("%Y-%m-%dT%H:%MZ")}
    json.dump(doc, open(OUT, "w"), separators=(",", ":"))
    print(f"{len(live)} actions underway, {read} pages read, {len(by)} bills linked", file=sys.stderr)


if __name__ == "__main__":
    main()
