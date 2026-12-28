"""District profiles from the Census Bureau's American Community Survey (5-year estimates).

Writes public/data/district-profiles.json with one profile for each House (lower) and
Senate (upper) district in Virginia, plus the same measures for the state as a whole.
Uses the public Census API without a key (well under its daily limit).
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
OUT = os.path.join(ROOT, "district-profiles.json")

# Detailed-table variables (stable across ACS years).
VARS = {
    "pop": "B01003_001E", "age": "B01002_001E", "under18": "B09001_001E",
    "r_tot": "B03002_001E", "r_white": "B03002_003E", "r_black": "B03002_004E", "r_asian": "B03002_006E", "r_hisp": "B03002_012E",
    "hhinc": "B19013_001E", "pcinc": "B19301_001E",
    "pov_tot": "B17001_001E", "pov": "B17001_002E",
    "lf": "B23025_003E", "unemp": "B23025_005E",
    "ed_tot": "B15003_001E", "ed_ba": "B15003_022E", "ed_ma": "B15003_023E", "ed_pro": "B15003_024E", "ed_phd": "B15003_025E",
    "hi_tot": "B27010_001E", "hi_1": "B27010_017E", "hi_2": "B27010_033E", "hi_3": "B27010_050E", "hi_4": "B27010_066E",
    "ten_tot": "B25003_001E", "ten_own": "B25003_002E",
    "homeval": "B25077_001E", "rent": "B25064_001E",
    "rb_tot": "B25070_001E", "rb_1": "B25070_007E", "rb_2": "B25070_008E", "rb_3": "B25070_009E", "rb_4": "B25070_010E", "rb_na": "B25070_011E",
    "vac_tot": "B25002_001E", "vac": "B25002_003E",
    "bb_tot": "B28002_001E", "bb": "B28002_004E",
    "vet_tot": "B21001_001E", "vet": "B21001_002E",
    "fb_tot": "B05002_001E", "fb": "B05002_013E",
    "commute": "B08013_001E", "workers": "B08303_001E",
    "ind_tot": "C24050_001E",
}
OLD = [f"B01001_{i:03d}E" for i in list(range(20, 26)) + list(range(44, 50))]
INDUSTRIES = {
    "C24050_002E": "Farming, forestry and mining", "C24050_003E": "Construction", "C24050_004E": "Manufacturing",
    "C24050_005E": "Wholesale trade", "C24050_006E": "Retail", "C24050_007E": "Transportation and utilities",
    "C24050_008E": "Information", "C24050_009E": "Finance and real estate", "C24050_010E": "Professional and technical services",
    "C24050_011E": "Education and health care", "C24050_012E": "Arts, hotels and food service",
    "C24050_013E": "Other services", "C24050_014E": "Public administration",
}
ALL = list(VARS.values()) + OLD + list(INDUSTRIES)
GEOS = {"H": "state legislative district (lower chamber)", "S": "state legislative district (upper chamber)", "CD": "congressional district", "VA": "state"}


BULK = "https://www2.census.gov/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-{t}.dat"
KEEP = re.compile(r"^(0400000US51|61\w*US51\d{3}|62\w*US51\d{3}|500\w*US51\d{2})$")


def load_year(year):
    """Read the table-based summary files (no API key needed), keeping Virginia's state and legislative district rows."""
    tables = sorted({v.split("_")[0] for v in ALL})
    rows = {}
    for t in tables:
        url = BULK.format(y=year, t=t.lower())
        req = urllib.request.Request(url, headers={"User-Agent": "va-bill-tracker"})
        with urllib.request.urlopen(req, timeout=300) as r:
            head = None
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if head is None:
                    head = line.split("|")
                    continue
                gid = line.split("|", 1)[0]
                if not KEEP.match(gid):
                    continue
                rec = dict(zip(head, line.split("|")))
                out = rows.setdefault(gid, {})
                for k, v in rec.items():
                    m = re.match(r"^([BC]\d+[A-Z]?)_E(\d{3})$", k)
                    if m:
                        out[f"{m.group(1)}_{m.group(2)}E"] = v
        print(f"districts: read {t} for {year}")
    h = {str(int(g[-3:])): r for g, r in rows.items() if g.startswith("62")}
    s = {str(int(g[-3:])): r for g, r in rows.items() if g.startswith("61")}
    load_year.cd = {str(int(g[-2:])): r for g, r in rows.items() if g.startswith("500")}
    return h, s, rows.get("0400000US51")


def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x < -1e6 else x  # the API uses large negatives for "not available"


def pct(a, b):
    return round(100 * a / b, 1) if a is not None and b else None


def profile(r):
    g = {k: num(r.get(v)) for k, v in VARS.items()}
    old = sum(num(r.get(v)) or 0 for v in OLD)
    inds = sorted(((label, num(r.get(v)) or 0) for v, label in INDUSTRIES.items()), key=lambda x: -x[1])
    rb = sum(g[k] or 0 for k in ("rb_1", "rb_2", "rb_3", "rb_4"))
    return {
        "population": g["pop"], "medianAge": g["age"],
        "under18": pct(g["under18"], g["pop"]), "over65": pct(old, g["pop"]),
        "race": {"White": pct(g["r_white"], g["r_tot"]), "Black": pct(g["r_black"], g["r_tot"]), "Hispanic or Latino": pct(g["r_hisp"], g["r_tot"]),
                 "Asian": pct(g["r_asian"], g["r_tot"]),
                 "Other or more than one": pct(g["r_tot"] - sum(g[k] or 0 for k in ("r_white", "r_black", "r_asian", "r_hisp")), g["r_tot"]) if g["r_tot"] else None},
        "foreignBorn": pct(g["fb"], g["fb_tot"]), "veterans": pct(g["vet"], g["vet_tot"]),
        "medianHouseholdIncome": g["hhinc"], "perCapitaIncome": g["pcinc"],
        "poverty": pct(g["pov"], g["pov_tot"]), "unemployment": pct(g["unemp"], g["lf"]),
        "bachelorsOrHigher": pct(sum(g[k] or 0 for k in ("ed_ba", "ed_ma", "ed_pro", "ed_phd")), g["ed_tot"]),
        "uninsured": pct(sum(g[k] or 0 for k in ("hi_1", "hi_2", "hi_3", "hi_4")), g["hi_tot"]),
        "broadband": pct(g["bb"], g["bb_tot"]),
        "commuteMinutes": round(g["commute"] / g["workers"], 1) if g["commute"] and g["workers"] else None,
        "homeownership": pct(g["ten_own"], g["ten_tot"]),
        "medianHomeValue": g["homeval"], "medianRent": g["rent"],
        "rentBurdened": pct(rb, (g["rb_tot"] or 0) - (g["rb_na"] or 0)),
        "vacancy": pct(g["vac"], g["vac_tot"]),
        "topIndustries": [[label, pct(n, g["ind_tot"])] for label, n in inds[:3]],
    }


def main():
    year = h = None
    for y in range(datetime.now().year, 2021, -1):
        try:
            h, s, va = load_year(y)
            if len(h) >= 100 and len(s) >= 40 and va:
                year = y
                break
            print(f"districts: {y} has {len(h)} House and {len(s)} Senate districts, trying an earlier year")
        except Exception as e:
            print(f"districts: {y} not available ({e})")
    if not year:
        print("districts: no ACS year with district data")
        return 1
    data = {
        "source": f"U.S. Census Bureau, American Community Survey {year - 4}-{year} 5-year estimates",
        "sourceUrl": "https://data.census.gov/",
        "year": year, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "state": profile(va),
        "H": {k: profile(v) for k, v in sorted(h.items(), key=lambda x: int(x[0])) if k.isdigit() and int(k) <= 100},
        "S": {k: profile(v) for k, v in sorted(s.items(), key=lambda x: int(x[0])) if k.isdigit() and int(k) <= 40},
        "CD": {k: profile(v) for k, v in sorted(getattr(load_year, "cd", {}).items(), key=lambda x: int(x[0])) if k.isdigit()},
    }
    print(f"districts: ACS {year}, {len(data['H'])} House and {len(data['S'])} Senate districts; median income VA {data['state']['medianHouseholdIncome']}, HD1 {data['H'].get('1', {}).get('medianHouseholdIncome')}")
    with open(OUT, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
