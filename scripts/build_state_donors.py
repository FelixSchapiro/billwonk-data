"""Top donors for other states' legislators, from the Follow the Money state sites (follow-the-money-states.pages.dev).

For each state there, reads committees.json to find each current legislator's campaign committee (people/{st}.json),
then the yearly transaction files from FIRST_YEAR on. Writes public/data/donors/{st}.json (same shape as donors.json)
and public/data/donors/index.json with each state's coverage. Names and cities only; no street addresses.
Usage: build_state_donors.py [state codes]  (blank for every state the site has).
"""
import json, os, re, sys, tempfile, urllib.request
from datetime import datetime, timezone

import duckdb

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
FTM = "https://follow-the-money-states.pages.dev/{st}/"
STATES = ["ca", "co", "hi", "il", "in", "mn", "ne", "nm", "ok", "pa", "tx", "wa"]
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal bill tracker)"}
FIRST_YEAR = 2023
TOP = 10
MIN_SHARE = 0.5  # publish a state only when at least this share of its legislators match a committee

NOT_LEGISLATIVE = re.compile(r"governor|mayor|council|judge|justice|court|sheriff|attorney|attygen|treasurer|comptroller|controller|"
                             r"secretary|auditor|commission|board|trustee|alder|clerk|assessor|coroner|school|education|regent|oha|"
                             r"committeeman|precinct|president|congress|u\.?s\.? |county|city|township|borough|district attorney|railroad|"
                             r"superintendent|insurance|labor|land|public|recorder|prothonotary|constable|magistrate", re.I)
NOT_LEG_NAME = re.compile(r"\b(gov|governor|atty gen|attorney general|mayor|lt\.? gov|secretary of state|auditor|treasurer|for congress|for judge)\b", re.I)


def get(url, binary=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r:
        data = r.read()
    return data if binary else data.decode("utf-8")


def words(name):
    n = (name or "").lower()
    n = re.sub(r"\(.*?\)", " ", n)
    if "," in n:
        a, b = n.split(",", 1)
        n = f"{b} {a}"
    n = re.sub(r"\b(mr|mrs|ms|dr|the honorable|honorable|hon|jr|sr|ii|iii|iv|rep|sen|representative|senator|committee|for|friends|of|"
               r"the|elect|re|campaign|to|citizens|people|state|house|senate|assembly|district|gov|atty|gen)\b\.?", " ", n)
    return re.findall(r"[a-z]+", n)


def keys(name):
    p = words(name)
    if not p:
        return None, None
    return f"{p[-1]}|{p[0]}", f"{p[-1]}|{p[0][0]}"


def num(s):
    m = re.search(r"(\d+)", str(s or ""))
    return str(int(m.group(1))) if m else ""


def match(people, committees):
    full, short = {}, {}
    for c in committees:
        who = c.get("candidate") or (c.get("name") if "candidate" in (c.get("type") or "").lower() else "")
        if not who or (c.get("last_year") and c["last_year"] < FIRST_YEAR - 3):
            continue
        if c.get("office") and NOT_LEGISLATIVE.search(c["office"]) and not re.search(r"house|senate|assembly|rep|legisl|statesen", c["office"], re.I):
            continue
        if NOT_LEG_NAME.search(c.get("name") or "") or NOT_LEG_NAME.search(who):
            continue
        k1, k2 = keys(who)
        if not k1:
            continue
        full.setdefault(k1, []).append(c)
        short.setdefault(k2, []).append(c)
    out = {}
    for p in people:
        k1, k2 = keys(p["name"])
        opts = full.get(k1) or []
        if not opts:
            cands = short.get(k2) or []
            if len({tuple(words(c.get("candidate") or c.get("name"))) for c in cands}) == 1:
                opts = cands  # only one person by that last name and initial
        # a committee that names a different district is someone else's
        opts = [c for c in opts if not num(c.get("district")) or num(c.get("district")) == num(p.get("district"))]
        if not opts:
            continue
        def other_chamber(c):  # a member who moved chambers keeps an old committee; prefer the one for the seat held now
            o = (c.get("office") or "").lower()
            said = "S" if re.search(r"senat|statesen", o) else "H" if re.search(r"house|assembly|rep", o) else ""
            return bool(said) and p.get("chamber") in ("H", "S") and said != p["chamber"]
        best = sorted(opts, key=lambda c: (other_chamber(c), bool(c.get("terminated")), -(c.get("last_year") or 0), -(c.get("raised") or 0)))[0]
        out[p["id"]] = best
    return out


def one(st):
    base = FTM.format(st=st)
    meta = json.loads(get(base + "data/meta.json"))
    committees = json.loads(get(base + "data/committees.json"))
    people = json.load(open(os.path.join(ROOT, "people", f"{st}.json")))["people"]
    people = [p for p in people if p.get("chamber") in ("H", "S", "U")]
    matches = match(people, committees)
    share = len(matches) / max(1, len(people))
    print(f"{st}: {len(matches)} of {len(people)} legislators matched to a campaign committee", flush=True)
    if share < MIN_SHARE:
        return {"matched": len(matches), "members": len(people), "published": False}
    codes = sorted({str(c["code"]) for c in matches.values()})
    files = [f for f in meta["files"]["tx"] if (f.get("year") or 0) >= FIRST_YEAR
             and any(str(f["cmin"]) <= c <= str(f["cmax"]) for c in codes)]
    tmp = tempfile.mkdtemp()
    paths = []
    for f in files:
        path = os.path.join(tmp, f["file"])
        open(path, "wb").write(get(base + "data/pq/" + f["file"], binary=True))
        paths.append(path)
    con = duckdb.connect()
    con.execute("create table want (code varchar)")
    con.executemany("insert into want values (?)", [(c,) for c in codes])
    rows = con.execute(f"""
      with g as (
        select cast(committee_code as varchar) code, name_key, zip5, any_value(name order by date desc) name, any_value(city order by date desc) city,
          any_value(state order by date desc) state, bool_or(coalesce(is_individual, true)) person, sum(amount) total, count(*) gifts
        from read_parquet({json.dumps(paths)}, union_by_name = true)
        where cast(committee_code as varchar) in (select code from want) and sched in ('A', 'B') and latest and kind <> 'large'
          and year >= {FIRST_YEAR} and amount > 0 and nullif(trim(name), '') is not null
        group by all),
      r as (select *, row_number() over (partition by code order by total desc) rk, sum(total) over (partition by code) itemized from g)
      select code, name, city, state, person, round(total), gifts, round(itemized) from r where rk <= {TOP} order by code, rk""").fetchall() if paths else []
    by_code = {}
    for code, name, city, state, person, total, gifts, itemized in rows:
        e = by_code.setdefault(code, {"itemized": itemized, "donors": []})
        e["donors"].append([name, ", ".join(x for x in (city, state) if x), int(total), gifts, bool(person)])
    out = {}
    for pid, c in matches.items():
        e = by_code.get(str(c["code"]), {"itemized": 0, "donors": []})
        out[pid] = {"code": str(c["code"]), "committee": c.get("name"), "raisedAllTime": c.get("raised"), "itemized": e["itemized"], "donors": e["donors"]}
    data = {"source": base, "since": FIRST_YEAR, "built": meta.get("built"), "members": out}
    os.makedirs(os.path.join(ROOT, "donors"), exist_ok=True)
    path = os.path.join(ROOT, "donors", f"{st}.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    if {k: v for k, v in old.items() if k != "generated"} != data:
        data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        json.dump(data, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    with_d = sum(1 for v in out.values() if v["donors"])
    if with_d / max(1, len(people)) < MIN_SHARE:  # committees found, but too few itemized gifts on file to be useful
        if os.path.exists(path):
            os.remove(path)
        print(f"{st}: only {with_d} legislators have itemized gifts on file; not published", flush=True)
        return {"matched": len(matches), "members": len(people), "withDonors": with_d, "published": False}
    print(f"{st}: wrote top donors for {with_d} legislators", flush=True)
    return {"matched": len(matches), "members": len(people), "withDonors": with_d, "published": True}


def main(argv):
    want = [a.lower() for a in argv if a.lower() in STATES] or STATES
    idx_path = os.path.join(ROOT, "donors", "index.json")
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {"states": {}}
    for st in want:
        try:
            idx["states"][st] = one(st)
        except Exception as e:
            print(f"{st}: skipped: {e}", file=sys.stderr, flush=True)
    os.makedirs(os.path.dirname(idx_path), exist_ok=True)
    json.dump(idx, open(idx_path, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
