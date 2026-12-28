"""District maps for every state legislature from the Census Bureau's cartographic boundary files
(public, no key). Writes public/data/districts/{state}.json in the same shape as Virginia's districts.json:
{"viewBox": [...], "H": {district: {d, box, name}}, "S": {...}, "C": {county GEOID: {name, d, at, box}}}."""
import io, json, math, os, re, sys, urllib.request, zipfile
import shapefile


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

OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data", "districts")
FIPS = {"al": "01", "ak": "02", "az": "04", "ar": "05", "ca": "06", "co": "08", "ct": "09", "de": "10", "fl": "12", "ga": "13", "hi": "15", "id": "16",
        "il": "17", "in": "18", "ia": "19", "ks": "20", "ky": "21", "la": "22", "me": "23", "md": "24", "ma": "25", "mi": "26", "mn": "27", "ms": "28",
        "mo": "29", "mt": "30", "ne": "31", "nv": "32", "nh": "33", "nj": "34", "nm": "35", "ny": "36", "nc": "37", "nd": "38", "oh": "39", "ok": "40",
        "or": "41", "pa": "42", "ri": "44", "sc": "45", "sd": "46", "tn": "47", "tx": "48", "ut": "49", "vt": "50", "wa": "53", "wv": "54", "wi": "55", "wy": "56"}
UA = {"User-Agent": "BillWonk/1.0 (bill tracker; https://billwonk.com)"}


def norm(name):
    """A district's name reduced so that "State House District Belknap 01" and "Belknap 1" agree."""
    s = re.sub(r"^(state\s+)?(house|senate|legislative|assembly|representative)?\s*(sub)?district\s+", "", str(name).strip().lower())
    s = re.sub(r"\d+", lambda m: str(int(m.group())), s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def reader(url):
    data = get(url)
    z = zipfile.ZipFile(io.BytesIO(data))
    base = [n[:-4] for n in z.namelist() if n.endswith(".shp")][0]
    r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")))
    return r, [f[0] for f in r.fields[1:]]


def first(urls):
    for u in urls:
        try:
            return reader(u)
        except Exception:
            continue
    return None, None


def rings_of(shape, lon_scale):
    pts, parts = shape.points, list(shape.parts) + [len(shape.points)]
    return [[(x * lon_scale, -y) for x, y in pts[a:b]] for a, b in zip(parts[:-1], parts[1:])]


def build(st, fips, counties_reader):
    shapes, names = {}, {}
    for ch, kind in (("H", "sldl"), ("S", "sldu")):
        r, fields = first([f"https://www2.census.gov/geo/tiger/GENZ{y}/shp/cb_{y}_{fips}_{kind}_500k.zip" for y in (2024, 2023, 2022)])
        if not r:
            continue
        key = "SLDLST" if kind == "sldl" else "SLDUST"
        for sr in r.shapeRecords():
            rec = dict(zip(fields, sr.record))
            code = str(rec.get(key, "")).strip()
            if not code or code.startswith("ZZZ"):
                continue
            dist = str(int(code)) if code.isdigit() else code.lstrip("0") or code
            shapes[(ch, dist)] = sr.shape
            names[(ch, dist)] = str(rec.get("NAMELSAD") or rec.get("NAME") or "")
    if not shapes:
        return None
    ys = [p[1] for s in shapes.values() for p in s.points]
    lat0 = math.cos(math.radians((min(ys) + max(ys)) / 2))
    if st == "ak":  # keep the Aleutians from wrapping across the date line
        for s in shapes.values():
            s.points = [(x if x < 0 else x - 360, y) for x, y in s.points]
    allr = {k: rings_of(s, lat0) for k, s in shapes.items()}
    xs = [x for rs in allr.values() for r in rs for x, _ in r]
    yy = [y for rs in allr.values() for r in rs for _, y in r]
    minx, maxx, miny, maxy = min(xs), max(xs), min(yy), max(yy)
    scale = 1000 / (maxx - minx)
    tol = 0.35
    out = {"H": {}, "S": {}}
    for (ch, dist), rings in allr.items():
        paths, b = [], [1e9, 1e9, -1e9, -1e9]
        for ring in rings:
            pr = simplify_ring([((x - minx) * scale, (y - miny) * scale) for x, y in ring], tol)
            if len(pr) < 3:
                continue
            for x, y in pr:
                b = [min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)]
            paths.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pr) + "Z")
        if paths:
            out[ch][dist] = {"d": "".join(paths), "box": [round(b[0], 1), round(b[1], 1), round(b[2] - b[0], 1), round(b[3] - b[1], 1)], "name": names[(ch, dist)]}
    counties = {}
    if counties_reader:
        cr, cf = counties_reader
        for sr in cr.shapeRecords():
            rec = dict(zip(cf, sr.record))
            if str(rec.get("STATEFP")) != fips:
                continue
            pts = [(x if not (st == "ak" and x > 0) else x - 360, y) for x, y in sr.shape.points]
            parts = list(sr.shape.parts) + [len(pts)]
            paths, b, best = [], [1e9, 1e9, -1e9, -1e9], (0, None)
            for a_, b_ in zip(parts[:-1], parts[1:]):
                pr = simplify_ring([((x * lat0 - minx) * scale, (-y - miny) * scale) for x, y in pts[a_:b_]], 0.3)
                if len(pr) < 3:
                    continue
                area = sum(pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1] for i in range(len(pr))) / 2
                if abs(area) > best[0] and area:
                    cx = sum((pr[i][0] + pr[i - 1][0]) * (pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1]) for i in range(len(pr))) / (6 * area)
                    cy = sum((pr[i][1] + pr[i - 1][1]) * (pr[i][0] * pr[i - 1][1] - pr[i - 1][0] * pr[i][1]) for i in range(len(pr))) / (6 * area)
                    best = (abs(area), [round(cx, 1), round(cy, 1)])
                for x, y in pr:
                    b = [min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)]
                paths.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pr) + "Z")
            if paths:
                counties[str(rec.get("GEOID"))] = {"name": str(rec.get("NAMELSAD") or rec.get("NAME")), "d": "".join(paths),
                                                   "at": best[1] or [b[0], b[1]], "box": [round(b[0], 1), round(b[1], 1), round(b[2] - b[0], 1), round(b[3] - b[1], 1)]}
    alias = {}
    for ch in ("H", "S"):
        for k, v in out[ch].items():
            n = norm(v["name"])
            if n and n != norm(k):
                alias[f"{ch}:{n}"] = k
    return {"state": st, "alias": alias, "viewBox": [0, 0, 1000, round((maxy - miny) * scale, 1)], "H": out["H"], "S": out["S"], "C": counties,
            "source": "U.S. Census Bureau cartographic boundary files"}


def main():
    want = [a.lower() for a in sys.argv[1:] if a.lower() in FIPS] or list(FIPS)
    os.makedirs(OUT, exist_ok=True)
    cr = first([f"https://www2.census.gov/geo/tiger/GENZ{y}/shp/cb_{y}_us_county_500k.zip" for y in (2024, 2023, 2022)])
    idx_path = os.path.join(OUT, "index.json")
    index = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    for st in want:
        try:
            d = build(st, FIPS[st], cr if cr[0] else None)
        except Exception as e:
            print(f"{st}: failed {e}", file=sys.stderr)
            continue
        if not d:
            print(f"{st}: no district files", file=sys.stderr)
            continue
        with open(os.path.join(OUT, f"{st}.json"), "w") as f:
            json.dump(d, f, separators=(",", ":"))
        index[st] = {"H": len(d["H"]), "S": len(d["S"]), "C": len(d["C"])}
        print(st, index[st], flush=True)
    json.dump(index, open(idx_path, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
