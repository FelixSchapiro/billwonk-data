"""District profiles for every other state's legislative districts, from the Census Bureau's American Community Survey
5-year table files (no key needed): the same measures as Virginia's district-profiles.json (see build_districts.py).
Writes public/data/profiles/{st}.json: {source, sourceUrl, year, stateName, state: profile, H: {district: profile}, S: {...}}.
District keys match public/data/districts/{st}.json (Census SLDL/SLDU codes, leading zeros dropped)."""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(__file__))
from build_districts import ALL, BULK, profile

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
FIPS = {"01": "al", "02": "ak", "04": "az", "05": "ar", "06": "ca", "08": "co", "09": "ct", "10": "de", "12": "fl", "13": "ga", "15": "hi",
        "16": "id", "17": "il", "18": "in", "19": "ia", "20": "ks", "21": "ky", "22": "la", "23": "me", "24": "md", "25": "ma", "26": "mi",
        "27": "mn", "28": "ms", "29": "mo", "30": "mt", "31": "ne", "32": "nv", "33": "nh", "34": "nj", "35": "nm", "36": "ny", "37": "nc",
        "38": "nd", "39": "oh", "40": "ok", "41": "or", "42": "pa", "44": "ri", "45": "sc", "46": "sd", "47": "tn", "48": "tx", "49": "ut",
        "50": "vt", "53": "wa", "54": "wv", "55": "wi", "56": "wy"}
NAMES = {}
KEEP = re.compile(r"^(0400000US(\d\d)|6([12])\w*US(\d\d)(\w{3}))$")


def key(code):
    return str(int(code)) if code.isdigit() else code.lstrip("0") or code


def load_year(year):
    tables = sorted({v.split("_")[0] for v in ALL})
    rows = {}
    for t in tables:
        req = urllib.request.Request(BULK.format(y=year, t=t.lower()), headers={"User-Agent": "va-bill-tracker"})
        with urllib.request.urlopen(req, timeout=600) as r:
            head = None
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if head is None:
                    head = line.split("|")
                    continue
                gid = line.split("|", 1)[0]
                m = KEEP.match(gid)
                if not m:
                    continue
                st = FIPS.get(m.group(2) or m.group(4))
                if not st:
                    continue
                where = ("state", "") if m.group(2) else ("H" if m.group(3) == "2" else "S", key(m.group(5)))
                if where[1].upper().startswith("ZZ"):
                    continue
                out = rows.setdefault(st, {}).setdefault(where, {})
                for k, v in zip(head, line.split("|")):
                    mm = re.match(r"^([BC]\d+[A-Z]?)_E(\d{3})$", k)
                    if mm:
                        out[f"{mm.group(1)}_{mm.group(2)}E"] = v
        print(f"profiles: read {t} for {year}", flush=True)
    return rows


def main():
    rows = year = None
    for y in range(datetime.now().year, 2021, -1):
        try:
            rows = load_year(y)
            if sum(1 for s in rows.values() for w in s if w[0] == "H") > 3000:
                year = y
                break
        except Exception as e:
            print(f"profiles: {y} not available ({e})", flush=True)
    if not year:
        return 1
    idx = json.load(open(os.path.join(ROOT, "states.json")))["states"]
    os.makedirs(os.path.join(ROOT, "profiles"), exist_ok=True)
    for st, geo in sorted(rows.items()):
        data = {"source": f"U.S. Census Bureau, American Community Survey {year - 4}-{year} 5-year estimates", "sourceUrl": "https://data.census.gov/",
                "year": year, "stateName": (idx.get(st) or {}).get("name") or st.upper(), "state": profile(geo.get(("state", ""), {})), "H": {}, "S": {}}
        for (ch, d), r in sorted(geo.items(), key=lambda x: (x[0][0], x[0][1].zfill(6))):
            if ch in ("H", "S"):
                data[ch][d] = profile(r)
        json.dump(data, open(os.path.join(ROOT, "profiles", f"{st}.json"), "w"), separators=(",", ":"))
        print(f"profiles: {st} {len(data['H'])} lower, {len(data['S'])} upper districts", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
