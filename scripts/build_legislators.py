import re
"""Builds public/data/legislators.json, district maps and member photos.

Sources, all public:
- LIS data files: Members, CommitteeMembers, Committees, Sponsors (2024 on).
- House member pages (house.vga.virginia.gov) and Senate member pages (apps.senate.virginia.gov):
  district, party, photo, occupation, years of service.
- Old LIS member pages: chief-patron bills from 2010 to 2023 (cached; past sessions don't change).
- Census cartographic boundary files: state legislative district shapes.
Runs once a day. Polite: one request at a time with short pauses.
"""
import csv, html, io, json, math, os, re, sys, time, urllib.request, zipfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from build_data import fetch  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal bill tracker)"}
LEGACY = "https://legacylis.virginia.gov/cgi-bin/legp604.exe?"
CURRENT = "20271"
LEGACY_FROM = 2010


def get(url, binary=False, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                data = r.read()
            if binary:
                return data
            text = data.decode("utf-8", "replace") if "legacylis" not in url else data.decode("latin-1", "replace")
            if "could not be completed" in text:
                time.sleep(4 * (i + 1))
                continue
            return text
        except Exception:
            time.sleep(3 * (i + 1))
    return b"" if binary else ""


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


# ---------- issue areas from bill titles ----------
TOPICS = [
    ("Health care", r"\bhealth|medic|hospital|physician|nurs|pharma|prescri|dental|mental|behavioral|patient|disease|vaccin|clinic|hospice|opioid|substance abuse|telehealth|naloxone|cannabis|therap"),
    ("Health professions", r"board of (medicine|nursing|dentistry|pharmacy|counseling|psychology|social work|optometry|physical therapy)|licens\w* .*(nurse|physician|counsel|therap|pharmac)|scope of practice|practitioner"),
    ("Insurance", r"insur|health benefit plan|carrier|premium"),
    ("Education", r"school|student|teacher|educat|college|universit|higher ed|tuition|scholar|literacy|charter|curriculum|virginia community college"),
    ("Children and families", r"child|minor|juvenile|foster|adopt|custody|family|parent|day care|early childhood"),
    ("Criminal justice", r"crime|criminal|felony|misdemeanor|sentenc|parole|prison|jail|correction|police|law-enforcement|law enforcement|offender|expung|bail|probation|prosecut"),
    ("Courts and civil law", r"court|judge|jury|civil action|liabilit|attorney|magistrate|evidence|statute of limitations|torts?\b|damages"),
    ("Firearms", r"firearm|gun|weapon|ammunition|concealed handgun"),
    ("Elections and government", r"election|voter|voting|ballot|campaign|registrar|redistrict|constitutional amendment|freedom of information|foia|conflict of interest|public meeting"),
    ("Taxes and budget", r"\btax|revenue|budget|appropriat|\bfund\b|\bfees?\b|assessment|exemption"),
    ("Transportation", r"transport|highway|road|vehicle|motor|driver|traffic|toll|rail|transit|dmv|bicycl|speed|parking|vdot"),
    ("Energy and utilities", r"energy|electric|utility|utilities|solar|wind|nuclear|natural gas|pipeline|broadband|grid|data center"),
    ("Environment and natural resources", r"environment|water|chesapeake|pollut|waste|recycl|conservation|wildlife|fish|forest|climate|stormwater|wetland|air quality|resilien|flood"),
    ("Agriculture", r"agricultur|farm|livestock|crop|hemp|food|vdacs"),
    ("Housing and land use", r"housing|landlord|tenant|\brent|zoning|land use|real estate|property owners|mortgage|homeowner|eviction|condominium"),
    ("Labor and workforce", r"employ|wage|worker|labor|workforce|apprentice|unemployment|workers' compensation|collective bargaining|paid sick"),
    ("Business and commerce", r"business|commerce|consumer|corporation|contract|procurement|small business|economic development|alcoholic beverage|\babc\b|gaming|casino|lottery|betting"),
    ("Technology and privacy", r"technolog|data|privacy|cyber|internet|artificial intelligence|software|online|social media|electronic"),
    ("Local government", r"local government|locality|localities|county|city of|town of|charter|board of supervisors"),
    ("Veterans and military", r"veteran|military|national guard|armed forces|service member"),
    ("Public safety and emergencies", r"emergency|\bfire\b|firefight|first responder|disaster|\bems\b|\b911\b|public safety"),
    ("Civil rights", r"discriminat|civil rights|human rights|equal|disabilit|accessib|immigra"),
    ("Retirement and state workforce", r"virginia retirement|vrs|state employee|retirement"),
]
TOPIC_RE = [(name, re.compile(rx, re.I)) for name, rx in TOPICS]


def topics_of(title):
    return [name for name, rx in TOPIC_RE if rx.search(title or "")]


# ---------- district shapes ----------

def simplify(pts, tol):
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]; bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy) or 1e-12
        best, idx = 0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / norm
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def simplify_ring(pts, tol):
    """Closed rings start and end on the same point, so split at the farthest point and simplify each half."""
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return pts
    x0, y0 = pts[0]
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - x0) ** 2 + (pts[i][1] - y0) ** 2)
    a = simplify(pts[:far + 1], tol)
    b = simplify(pts[far:] + [pts[0]], tol)
    return a[:-1] + b[:-1]


def district_maps():
    try:
        import shapefile  # pyshp
    except ImportError:
        print("districts: pyshp not installed; skipping", file=sys.stderr)
        return None
    out = {}
    lat0 = math.cos(math.radians(38.0))
    minx, miny, maxx, maxy = 1e9, 1e9, -1e9, -1e9
    shapes = {}
    for ch, kind in (("H", "sldl"), ("S", "sldu"), ("CD", "cd")):
        data = b""
        for year in (2024, 2023, 2022):
            url = (f"https://www2.census.gov/geo/tiger/GENZ{year}/shp/cb_{year}_us_cd119_500k.zip" if kind == "cd"
                   else f"https://www2.census.gov/geo/tiger/GENZ{year}/shp/cb_{year}_51_{kind}_500k.zip")
            try:
                data = get(url, binary=True)
            except Exception:
                data = b""
            if data[:2] == b"PK":
                break
        if data[:2] != b"PK":
            print(f"districts: no {kind} file", file=sys.stderr)
            if kind == "cd":
                continue
            return None
        z = zipfile.ZipFile(io.BytesIO(data))
        base = [n[:-4] for n in z.namelist() if n.endswith(".shp")][0]
        r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")))
        fields = [f[0] for f in r.fields[1:]]
        key = "SLDLST" if kind == "sldl" else "SLDUST" if kind == "sldu" else next((f for f in fields if re.fullmatch(r"CD\d+FP", f)), "CD119FP")
        for sr in r.shapeRecords():
            rec = dict(zip(fields, sr.record))
            if kind == "cd" and str(rec.get("STATEFP")) != "51":
                continue
            dist = str(int(rec[key])) if str(rec[key]).strip().isdigit() else str(rec[key]).strip()
            pts, parts = sr.shape.points, list(sr.shape.parts) + [len(sr.shape.points)]
            rings = []
            for a, b in zip(parts[:-1], parts[1:]):
                ring = [(x * lat0, -y) for x, y in pts[a:b]]
                rings.append(ring)
                for x, y in ring:
                    minx, miny, maxx, maxy = min(minx, x), min(miny, y), max(maxx, x), max(maxy, y)
            shapes[(ch, dist)] = rings
    scale = 1000 / (maxx - minx)
    for (ch, dist), rings in shapes.items():
        paths, bx0, by0, bx1, by1 = [], 1e9, 1e9, -1e9, -1e9
        for ring in rings:
            pr = [((x - minx) * scale, (y - miny) * scale) for x, y in ring]
            pr = simplify_ring(pr, 0.35)
            if len(pr) < 3:
                continue
            for x, y in pr:
                bx0, by0, bx1, by1 = min(bx0, x), min(by0, y), max(bx1, x), max(by1, y)
            paths.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pr) + "Z")
        out.setdefault(ch, {})[dist] = {"d": "".join(paths), "box": [round(bx0, 1), round(by0, 1), round(bx1 - bx0, 1), round(by1 - by0, 1)]}
    counties = {}
    try:
        for year in (2024, 2023, 2022):
            data = get(f"https://www2.census.gov/geo/tiger/GENZ{year}/shp/cb_{year}_us_county_500k.zip", binary=True)
            if data[:2] == b"PK":
                break
        z = zipfile.ZipFile(io.BytesIO(data))
        base = [n[:-4] for n in z.namelist() if n.endswith(".shp")][0]
        r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")))
        fields = [f[0] for f in r.fields[1:]]
        for sr in r.shapeRecords():
            rec = dict(zip(fields, sr.record))
            if str(rec.get("STATEFP")) != "51":
                continue
            name = str(rec.get("NAMELSAD") or rec.get("NAME"))
            name = re.sub(r"\bcity\b", "City", name) if name.endswith(" city") else name
            pts, parts = sr.shape.points, list(sr.shape.parts) + [len(sr.shape.points)]
            paths, bx0, by0, bx1, by1, best = [], 1e9, 1e9, -1e9, -1e9, (0, None)
            for a_, b_ in zip(parts[:-1], parts[1:]):
                pr = [((x * lat0 - minx) * scale, (-y - miny) * scale) for x, y in pts[a_:b_]]
                pr = simplify_ring(pr, 0.25)
                if len(pr) < 3:
                    continue
                area = sum(pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1] for i in range(len(pr))) / 2
                if abs(area) > best[0]:
                    cx = sum((pr[i][0] + pr[i - 1][0]) * (pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1]) for i in range(len(pr))) / (6 * area) if area else pr[0][0]
                    cy = sum((pr[i][1] + pr[i - 1][1]) * (pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1]) for i in range(len(pr))) / (6 * area) if area else pr[0][1]
                    best = (abs(area), (round(cx, 1), round(cy, 1)))
                for x, y in pr:
                    bx0, by0, bx1, by1 = min(bx0, x), min(by0, y), max(bx1, x), max(by1, y)
                paths.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pr) + "Z")
            if paths:
                counties[str(rec.get("GEOID"))] = {"name": name, "d": "".join(paths), "at": list(best[1] or (bx0, by0)),
                                                   "box": [round(bx0, 1), round(by0, 1), round(bx1 - bx0, 1), round(by1 - by0, 1)]}
        print(f"districts: {len(counties)} counties and cities", file=sys.stderr)
    except Exception as e:
        print(f"districts: no county layer ({e})", file=sys.stderr)
    return {"viewBox": [0, 0, 1000, round((maxy - miny) * scale, 1)], "H": out.get("H", {}), "S": out.get("S", {}), "C": counties, "CD": out.get("CD", {})}


# ---------- members ----------

def house_pages(members):
    info = {}
    page = get("https://house.vga.virginia.gov/members")
    for chunk in page.split('class="delegate-card')[1:]:
        m = re.search(r'href="/members/(H\d{4})"', chunk)
        if not m:
            continue
        mid = m.group(1)
        d = re.search(r'District:</span>\s*(\d+)', chunk)
        desc = re.search(r'Description:</span>\s*([^<]+)', chunk)
        search = re.search(r'data-search="([^"]*)"', chunk)
        party = re.search(r"\s([dri])\s+\(\d{3}\)", " " + (search.group(1) if search else ""))
        office = re.search(r'Capitol Office:</span>\s*([^<]+)', chunk)
        email = re.search(r'mailto:([^"\s]+@house\.virginia\.gov)', chunk)
        phones = [[clean(k), clean(v)] for k, v in re.findall(r'((?:District|Capitol) Phone):</span>\s*([^<]+)', chunk)]
        info[mid] = {"district": d.group(1) if d else "", "area": clean(desc.group(1)) if desc else "",
                     "party": party.group(1).upper() if party else "",
                     "contact": {"office": f"Room {clean(office.group(1))}, General Assembly Building" if office and clean(office.group(1)) else "",
                                 "email": email.group(1) if email else "", "phones": [x for x in phones if x[1]], "staff": ""}}
    for mid in [m for m in members if m.startswith("H")]:
        p = get(f"https://house.vga.virginia.gov/members/{mid}")
        time.sleep(0.4)
        if not p:
            continue
        x = info.setdefault(mid, {})
        occ = re.search(r'Occupation/Profession:</span>\s*([^<]*)', p)
        since = re.search(r'Member Since:\s*(\d{4})', p)
        party = re.search(r'\b(Democrat|Republican|Independent)\b', clean(p))
        x["occupation"] = clean(occ.group(1)) if occ else ""
        x["service"] = f"Member of the House since {since.group(1)}" if since else ""
        if not x.get("party") and party:
            x["party"] = party.group(1)[0]
        x["photoUrl"] = f"https://house.vga.virginia.gov/delegate_photos/{mid}.jpg"
        chairs = {}
        comblock = p[p.find('id="committees-content"'):p.find('id="committees-content"') + 20000] if 'id="committees-content"' in p else ""
        for cid, after in re.findall(r'href="/committees/([HS]\d+)"[^>]*>[^<]*</a>(.{0,400})', comblock, re.S):
            seg = clean(re.split(r"<a\b|<li\b|ubcommittee", after)[0])[:60]
            role = re.search(r"\b(Vice Chair|Chair)\b", seg)
            if role:
                chairs[f"{cid[0]}{int(cid[1:]):02d}"] = role.group(1)
        x["roles"] = chairs
        x["url"] = f"https://house.vga.virginia.gov/members/{mid}"
    return info


def senate_pages(members):
    info = {}
    page = get("https://apps.senate.virginia.gov/Senator/index.php")
    for chunk in re.split(r'(?=<div class="card)', page):
        m = re.search(r'memberpage\.php\?id=S(\d+)', chunk)
        if not m:
            continue
        mid = f"S{int(m.group(1)):04d}"
        d = re.search(r'District\s+(\d+)', chunk)
        party = re.search(r'Party:</strong>\s*(\w+)', chunk)
        photo = re.search(r'src="(https://apps\.senate\.virginia\.gov/Senator/images/member_photos/[^"]+)"', chunk)
        x = info.setdefault(mid, {})
        if d: x["district"] = d.group(1)
        if party: x["party"] = party.group(1)[0]
        if photo: x["photoUrl"] = photo.group(1).replace(" ", "%20")
    for mid in [m for m in members if m.startswith("S")]:
        num = int(mid[1:])
        p = get(f"https://apps.senate.virginia.gov/Senator/memberpage.php?id=S{num}")
        time.sleep(0.4)
        if not p:
            continue
        x = info.setdefault(mid, {})
        bio = clean(p[p.find("Biography"):p.find("Biography") + 1500]) if "Biography" in p else ""
        occ = re.search(r"Occupation:\s*([^;]+)", bio)
        serv = re.findall(r"(Member of the (?:House|Senate):\s*[\d\-–, ]+)", bio)
        area = re.search(r'District \d+ Description</h4>\s*<div[^>]*>\s*([^<]+)', p)
        photo = re.search(r'src="(https://apps\.senate\.virginia\.gov/Senator/images/member_photos/[^"]+)"', p)
        x["occupation"] = occ.group(1).strip() if occ else ""
        x["service"] = "; ".join(s.strip().rstrip("-– ").replace(":", " since" if s.strip().endswith("-") else ":") for s in serv)
        if area: x["area"] = clean(area.group(1))
        if photo and not x.get("photoUrl"): x["photoUrl"] = photo.group(1).replace(" ", "%20")
        x["url"] = f"https://apps.senate.virginia.gov/Senator/memberpage.php?id=S{num}"
        txt = clean(p[p.find("Contact Information"):p.find("Contact Information") + 4000]) if "Contact Information" in p else ""
        staff = re.search(r"Legislative Staff\s+(.+?)\s+Session Office", txt)
        room = re.search(r"Room No:\s*(\w+)", txt)
        email = re.search(r"([\w.]+@senate\.virginia\.gov)", txt)
        sphone = re.search(r"Session Office.*?Phone:\s*(\(\d{3}\)\s*[\d-]+)", txt)
        dphone = re.search(r"District Office.*?Phone:\s*(\(\d{3}\)\s*[\d-]+)", txt)
        x["contact"] = {"office": f"Room {room.group(1)}, General Assembly Building" if room else "",
                        "email": email.group(1) if email else "",
                        "phones": [p_ for p_ in [["Session phone", sphone.group(1)] if sphone else None, ["District phone", dphone.group(1)] if dphone else None] if p_],
                        "staff": staff.group(1).strip() if staff else ""}
        roles = {}
        for cid, after in re.findall(r'committee-information/(S\d+)/committee-details">[^<]*</a>(.{0,200})', p, re.S):
            role = re.search(r"\((Vice Chair|Chair)\)", after)
            if role:
                roles[cid] = role.group(1)
        if not roles:
            for name, role in re.findall(r"([A-Z][A-Za-z ,]+?)\s*\|?\s*\((Chair|Vice Chair)\)", clean(p[p.find("Committees"):])):
                roles[name.strip()] = role
        x["roles"] = roles
    return info


def save_photo(mid, url):
    if not url:
        return ""
    folder = os.path.join(ROOT, "photos")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{mid}.jpg")
    if os.path.exists(path) and os.path.getmtime(path) > time.time() - 30 * 86400:
        return f"/data/photos/{mid}.jpg"
    data = get(url, binary=True)
    time.sleep(0.3)
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
        old = open(path, "rb").read() if os.path.exists(path) else b""
        if old != data:
            open(path, "wb").write(data)
        else:
            os.utime(path)
        return f"/data/photos/{mid}.jpg"
    return f"/data/photos/{mid}.jpg" if os.path.exists(path) else ""


def first_year(service):
    years = [int(y) for y in re.findall(r"(?:19|20)\d\d", service or "")]
    return min(years) if years else 2020


def old_house_ids():
    """Names to House member ids from the old LIS member files, for senators who used to be delegates."""
    out = {}
    for ses in ("231", "221", "211", "201", "191", "181"):
        text = get(f"https://legacylis.virginia.gov/SiteInformation/csv/{ses}/Members.csv")
        if not text or "," not in text[:200]:
            continue
        for row in csv.reader(io.StringIO(text)):
            ids = [v.strip() for v in row if re.fullmatch(r"H\d{1,4}", v.strip())]
            names = [v.strip() for v in row if re.search(r"[a-z]{2}", v) and not re.fullmatch(r"[HS]\d+", v.strip())]
            if ids and names:
                out.setdefault(name_key(names[0]), f"H{int(ids[0][1:]):04d}")
        time.sleep(0.5)
    print(f"legislators: {len(out)} older House ids found", flush=True)
    return out


def name_key(name):
    """Last name and first initial, for matching the same person across lists."""
    n = re.sub(r",?\s*\b(jr|sr|ii|iii|iv)\b\.?", "", name, flags=re.I).strip()
    if "," in n:  # "Last, First M."
        last, first = n.split(",", 1)
    else:
        bits = n.split()
        last, first = (bits[-1] if bits else ""), " ".join(bits[:-1])
    lp, fp = re.findall(r"[a-z]+", last.lower()), re.findall(r"[a-z]+", first.lower())
    return f"{''.join(lp)}|{fp[0][0] if fp else ''}"


def legacy_bills(mid, cache, service="", alt=""):
    """Chief-patron bills from the old LIS site, from when they took office (2010 at the earliest) to 2023, cached."""
    short = f"{mid[0]}{int(mid[1:])}"
    start = max(LEGACY_FROM, first_year(service))
    sessions = [f"{y % 100:02d}{k}" for y in range(start, 2024) for k in "123"
                if k == "1" or os.path.exists(os.path.join(ROOT, f"{y}{k}"))]
    mine = cache.setdefault(mid, {})
    alt_short = f"{alt[0]}{int(alt[1:])}" if alt else ""
    for ses in sessions:
        if ses not in mine:
            p = get(f"{LEGACY}{ses}+mbr+{short}C")
            time.sleep(0.5)
            if not p:
                continue  # try again next run
            mine[ses] = [[b, html.unescape(t).strip()] for b, t in re.findall(r'\+sum\+([A-Z]{2}\d+)">[A-Z]{2} \d+\s*([^<]*)</a>', p)]
        if alt_short and not mine[ses] and f"{ses}:alt" not in mine:
            p = get(f"{LEGACY}{ses}+mbr+{alt_short}C")
            time.sleep(0.5)
            if not p:
                continue
            mine[f"{ses}:alt"] = True
            mine[ses] = [[b, html.unescape(t).strip()] for b, t in re.findall(r'\+sum\+([A-Z]{2}\d+)">[A-Z]{2} \d+\s*([^<]*)</a>', p)]
    return {k: v for k, v in mine.items() if ":" not in k}


def norm_roles(roles, coms, chamber):
    """Committee roles keyed by committee id, whether the page gave ids or names."""
    out = {}
    for k, v in roles.items():
        if k in coms:
            out[k] = v
            continue
        hits = [cid for cid, name in coms.items() if cid.startswith(chamber) and k.lower().endswith(name.lower())]
        if hits:
            out[max(hits, key=lambda c: len(coms[c]))] = v
    return out


def main():
    members_rows = fetch(CURRENT, "Members")
    if not members_rows:
        print("legislators: no member file", file=sys.stderr)
        return
    members = {m["MBR_MBRNO"].strip(): {"name": re.sub(r"\s+", " ", m["MBR_NAME"]).strip(), "chamber": m["MBR_HOU"].strip()}
               for m in members_rows if m.get("MBR_MBRNO", "").strip()[:1] in ("H", "S")}
    coms = {c["COM_COMNO"].strip(): c["COM_NAME"].strip() for c in fetch(CURRENT, "Committees")}
    assign = {}
    for r in fetch(CURRENT, "CommitteeMembers"):
        assign.setdefault(r["CMB_MBRNO"].strip(), []).append(r["CMB_COMNO"].strip())

    # Bills each member carried as chief patron, by session, from the sessions the tracker holds in full.
    sessions = json.load(open(os.path.join(ROOT, "sessions.json")))["sessions"]
    full = [s for s in sessions if not s.get("legacy")]
    carried = {}
    for s in full:
        sid = s["id"]
        try:
            rows = {b["id"]: b for b in json.load(open(os.path.join(ROOT, sid, "bills.json")))["bills"]}
        except Exception:
            continue
        for sp in fetch(sid, "Sponsors"):
            if "chief patron" not in sp.get("PATRON_TYPE", "").lower() or "co" in sp.get("PATRON_TYPE", "").lower().split("chief")[0]:
                continue
            mid, bid = sp.get("MEMBER_ID", "").strip(), re.sub(r"\s+", "", sp.get("BILL_NUMBER", "")).upper()
            if mid in members and bid in rows:
                lst = carried.setdefault(mid, {}).setdefault(sid, [])
                if bid not in lst:
                    lst.append(bid)

    print(f"legislators: {len(members)} members; reading House and Senate pages", flush=True)
    hinfo, sinfo = house_pages(members), senate_pages(members)

    cache_path = os.path.join(ROOT, "legislators-legacy.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    out, rows_cache = [], {}
    old_ids = old_house_ids()
    for mid, m in sorted(members.items(), key=lambda kv: kv[1]["name"].split()[-1]):
        x = (hinfo if mid.startswith("H") else sinfo).get(mid, {})
        alt = old_ids.get(name_key(m["name"]), "") if mid.startswith("S") and "House" in x.get("service", "") else ""
        old = legacy_bills(mid, cache, x.get("service", ""), alt)
        titles, recent = [], {}
        for sid, ids in sorted(carried.get(mid, {}).items(), reverse=True):
            rows = rows_cache.get(sid) or rows_cache.setdefault(sid, {b["id"]: b for b in json.load(open(os.path.join(ROOT, sid, "bills.json")))["bills"]})
            recent[sid] = [[b, rows[b]["title"], rows[b].get("status", ""), rows[b].get("cat", "")] for b in ids if b in rows]
            titles += [rows[b]["title"] for b in ids if b in rows]
        for lst in old.values():
            titles += [t for _, t in lst]
        counts = {}
        for t in titles:
            for name in topics_of(t):
                counts[name] = counts.get(name, 0) + 1
        tags = sorted(counts.items(), key=lambda kv: -kv[1])
        tags = [[k, v] for k, v in tags if v >= 3][:6] or [[k, v] for k, v in tags[:2]]
        out.append({
            "id": mid, "name": m["name"], "chamber": m["chamber"], "party": x.get("party", ""),
            "district": x.get("district", ""), "area": x.get("area", ""), "occupation": x.get("occupation", ""),
            "service": x.get("service", ""), "url": x.get("url", ""), "contact": x.get("contact", {}), "roles": norm_roles(x.get("roles", {}), coms, m["chamber"]), "photo": save_photo(mid, x.get("photoUrl", "")),
            "committees": sorted(set(assign.get(mid, [])), key=lambda c: coms.get(c, c)),
            "tags": tags, "bills": recent,
            "older": {f"20{ses[:2]}{ses[2]}": lst for ses, lst in sorted(old.items(), reverse=True) if lst},
        })
        print(f"  {mid} {m['name']}: district {x.get('district', '?')}, {sum(len(v) for v in recent.values())} recent bills, {sum(len(v) for v in old.values())} older", flush=True)
        json.dump(cache, open(cache_path, "w"), separators=(",", ":"))

    data = {"session": CURRENT, "committees": coms, "members": out, "legacyFrom": LEGACY_FROM,
            "topicsNote": "Issue areas come from the titles of the bills each member carried as chief patron."}
    path = os.path.join(ROOT, "legislators.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    changed = {k: v for k, v in old.items() if k != "generated"} != data
    if changed:
        data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        json.dump(data, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    dpath = os.path.join(ROOT, "districts.json")
    if not os.path.exists(dpath) or os.environ.get("MAPS") == "1":
        maps = district_maps()
        if maps:
            json.dump(maps, open(dpath, "w"), separators=(",", ":"))
            print(f"districts: {len(maps['H'])} House, {len(maps['S'])} Senate", flush=True)


if __name__ == "__main__":
    main()
