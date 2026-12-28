"""Build public/data/schedule.json from the House of Delegates meeting schedule.

The House's public schedule (https://house.vga.virginia.gov/schedule/meetings) lists House,
Senate-room and joint meetings, commissions and press events. Each meeting carries an
"Add to Calendar" link whose query holds its title, place and start time, which is what we read.
Key session dates come from the Division of Legislative Services 2027 calendar (HJ 30, tentative).
"""
import html, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone

OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data", "schedule.json")
URL = "https://house.vga.virginia.gov/schedule/meetings"
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal bill tracker)"}

KEY_DATES = [
    ["2027-01-13", "Session convenes; prefiling ends at 10:00 AM"],
    ["2027-01-15", "Last day to submit budget amendments"],
    ["2027-01-22", "Bill cutoff for introducing bills and certain joint resolutions"],
    ["2027-02-07", "Money committees finish action on the budget bills"],
    ["2027-02-09", "Crossover"],
    ["2027-02-11", "Houses of origin finish action on the budget bills"],
    ["2027-02-17", "Last day to act on the other house's budget and revenue bills"],
    ["2027-02-22", "Last day for committee action on remaining bills"],
    ["2027-02-25", "Last day to act on remaining bills and appoint conferees"],
    ["2027-02-27", "Session adjourns sine die"],
    ["2027-03-29", "Last day for the Governor's action on legislation"],
    ["2027-04-07", "Reconvened session (April 7 or April 14)"],
    ["2027-07-01", "Enacted legislation takes effect"],
]


def kind_of(title, location):
    t = f"{title} {location}".lower()
    if "press conference" in t or "briefing room" in t:
        return "Press"
    if "caucus" in t:
        return "Caucus"
    if "convene" in t or "floor session" in t or "house chamber" in t and "session" in t:
        return "Floor"
    if title.lower().startswith("senate") or ("senate" in t and "joint" not in t and "house" not in title.lower()):
        return "Senate"
    if "joint" in t or "commission" in t or "council" in t:
        return "Joint and commissions"
    if "subcommittee" in t or "committee" in t or title.lower().startswith("house"):
        return "House"
    return "Other"


def parse(page):
    meetings = []
    for sec in re.split(r'<section[^>]+aria-labelledby="date-', page)[1:]:
        day = sec[:8]
        try:
            date = datetime.strptime(day, "%Y%m%d").date().isoformat()
        except ValueError:
            continue
        for li in re.split(r'<li role="group"', sec)[1:]:
            ics = re.search(r'href="(/schedule/meetings/invite\.ics\?[^"]+)"', li)
            if not ics:
                continue
            q = urllib.parse.parse_qs(html.unescape(ics.group(1)).split("?", 1)[1])
            title = (q.get("subject") or [""])[0].strip()
            location = (q.get("location") or [""])[0].strip().rstrip(",")
            tm = re.search(r'<p class="font-medium">\s*([^<]+?)\s*</p>', li)
            when = html.unescape(tm.group(1)).strip() if tm else ""
            agenda = re.search(r'href="(https://[^"]+)"[^>]*>\s*<span[^>]*>\s*Agenda', li)
            mid = re.search(r'id="meeting-(\d+)-details"', li)
            if not title:
                continue
            meetings.append({
                "date": date, "time": re.sub(r"\s+", " ", when), "title": html.unescape(title),
                "location": html.unescape(location), "kind": kind_of(title, location),
                "agenda": agenda.group(1) if agenda and agenda.group(1).startswith("https://") else "",
                "id": mid.group(1) if mid else "",
            })
    return meetings


# Senate meetings, caucuses and other public entries come from LIS's schedule service, which needs the free LIS key (LIS_API_KEY secret).
# Parameter names aren't published; the reader tries the likely forms and logs what came back, for the first run to confirm.
LIS = "https://lis.virginia.gov/Schedule/api/getschedulelistasync"


def lis_meetings():
    key = os.environ.get("LIS_API_KEY", "").strip()
    if not key:
        return []
    from datetime import date, timedelta
    start, end = date.today() - timedelta(days=1), date.today() + timedelta(days=60)
    tries = [{"startDate": start.isoformat(), "endDate": end.isoformat()},
             {"startDate": start.strftime("%m/%d/%Y"), "endDate": end.strftime("%m/%d/%Y")},
             {"sessionCode": os.environ.get("LIS_SESSION", "20271")}]
    rows = None
    for params in tries:
        url = LIS + "?" + urllib.parse.urlencode(params)
        try:
            req = urllib.request.Request(url, headers={**UA, "WebAPIKey": key, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                body = json.loads(r.read().decode("utf-8-sig") or "{}")
        except Exception as e:
            print(f"schedule: LIS schedule with {sorted(params)} failed: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr)
            continue
        rows = body.get("Schedules") if isinstance(body, dict) else body
        print(f"schedule: LIS answered with {sorted(params)}: {len(rows or [])} items; fields {sorted(rows[0].keys()) if rows else []}")
        if rows:
            break
    out = []
    for m in rows or []:
        if m.get("IsCancelled") or m.get("IsPublic") is False:
            continue
        d = str(m.get("ScheduleDate") or "")[:10]
        if not re.match(r"\d{4}-\d{2}-\d{2}$", d):
            try:
                d = datetime.strptime(d, "%m/%d/%Y").date().isoformat()
            except ValueError:
                continue
        title = re.sub(r"\s+", " ", m.get("OwnerName") or "").strip()
        desc = str(m.get("Description") or "")
        bold = re.match(r"\s*<b>(.*?)</b>", desc, re.S)
        if bold:
            title = f"{title} {html.unescape(re.sub(r'<[^>]+>', '', bold.group(1))).strip()}" if title else html.unescape(bold.group(1)).strip()
            desc = desc[bold.end():]
        if not title:
            continue
        link = re.search(r'href=["\'](https://[^"\']+)["\']', desc)
        location = re.sub(r"\s+", " ", html.unescape(re.sub(r"<a\b.*?</a>|<[^>]+>", " ", desc, flags=re.S))).strip(" ,")
        kind = "Caucus" if str(m.get("ScheduleType") or "").lower() == "caucus" else kind_of(title, location)
        if kind in ("House", "Other") and link and "senate.virginia.gov" in link.group(1):
            kind = "Senate"
        out.append({"date": d, "time": re.sub(r"\s+", " ", str(m.get("ScheduleTime") or "")).strip(), "title": title,
                    "location": location[:120], "kind": kind, "agenda": link.group(1) if link else "",
                    "id": f"lis-{m.get('ScheduleID') or ''}", "source": "LIS"})
    print(f"schedule: {len(out)} public entries from LIS")
    return out


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in ("the", "and", "with", "for")}


def _clock(t):
    try:
        return datetime.strptime(t.strip().upper(), "%I:%M %p").strftime("%H:%M")
    except ValueError:
        return "99:99"


def merge(meetings, extra):
    """Adds LIS entries the House page doesn't already list. Same day, same or unknown time and mostly the same words counts as the same meeting."""
    def same(a, b):
        if a["date"] != b["date"] or (a.get("time") and b.get("time") and _clock(a["time"]) != _clock(b["time"])):
            return False
        x, y = _words(a["title"]), _words(b["title"])
        return bool(x and y) and len(x & y) / len(x | y) >= 0.6
    added = [m for m in extra if not any(same(m, h) for h in meetings)]
    if not added:
        return meetings
    return sorted(meetings + added, key=lambda m: (m["date"], _clock(m.get("time") or "")))


def main():
    try:
        with urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=90) as r:
            page = r.read().decode("utf-8", "replace")
    except Exception as e:
        print("schedule: couldn't read the House schedule:", e, file=sys.stderr)
        return
    meetings = parse(page)
    try:
        meetings = merge(meetings, lis_meetings())
    except Exception as e:  # the House schedule still publishes if LIS has trouble
        print("schedule: Senate meetings skipped:", type(e).__name__, file=sys.stderr)
    if not meetings:
        print("schedule: no meetings parsed; leaving file as is", file=sys.stderr)
        return
    old = {}
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding="utf-8"))
        except Exception:
            old = {}
    data = {"source": URL, "keyDates": KEY_DATES, "meetings": meetings}
    if {k: v for k, v in old.items() if k != "generated"} == data:
        print(f"schedule: {len(meetings)} meetings, unchanged")
        return
    data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, "w", encoding="utf-8"), separators=(",", ":"), ensure_ascii=False)
    print(f"schedule: {len(meetings)} meetings written")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write("changed=true\n")


if __name__ == "__main__":
    main()
