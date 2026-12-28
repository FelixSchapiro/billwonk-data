"""Legislators and committees for every state, from the Open States people project
(github.com/openstates/people, public domain under CC0). Writes public/data/people/{state}.json."""
import glob, json, os, sys, datetime as dt
import yaml

SRC = sys.argv[1]          # a checkout of openstates/people
OUT = os.path.join(os.path.dirname(__file__), "..", "public", "data", "people")
CH = {"upper": "S", "lower": "H", "legislature": "U"}


def load(p):
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# Background facts some states publish (Open States keeps them under "extras"), shown with these labels.
# Home addresses, birthdays, family and similar personal details are left out on purpose.
EXTRAS = {
    "occupation": "Occupation", "education": "Education", "hometown": "Hometown", "home city": "Hometown", "city": "Hometown",
    "counties represented": "Counties represented", "counties": "Counties represented", "represented counties": "Counties represented",
    "county": "County", "representing parishes": "Parishes represented", "city/town represented": "Cities and towns represented",
    "seniority": "Seniority", "veteran": "Veteran", "terms in senate": "Terms served", "terms in house": "Terms served",
    "title": "Title", "legislative assistant": "Legislative assistant", "staff": "Staff", "staff1": "Staff", "press": "Press contact",
}
BACKGROUND = (("ballotpedia.org", "Ballotpedia"), ("wikipedia.org", "Wikipedia"), ("votesmart.org", "Vote Smart"))


def _clean(v):
    return " ".join(str(v).split())[:300] if v not in (None, "") else ""


def person(d, st):
    today = dt.date.today().isoformat()
    roles = [r for r in d.get("roles", []) if r.get("type") in CH]
    role = next((r for r in roles if not r.get("end_date") or str(r["end_date"]) >= today), None)
    if not role:
        return None
    party = next((p.get("name") for p in d.get("party", []) if not p.get("end_date")), "")
    offices = d.get("offices") or []
    office = next((o for o in offices if o.get("classification") == "capitol"), None) or (offices or [{}])[0]
    starts = sorted(str(r["start_date"]) for r in roles if r.get("start_date"))
    facts = []
    for k, v in (d.get("extras") or {}).items():
        label = EXTRAS.get(str(k).lower())
        v = ", ".join(map(str, v)) if isinstance(v, list) else v
        if label and _clean(v) and not any(f[0] == label for f in facts):
            facts.append([label, _clean(v)])
    background = []
    for src in d.get("sources", []) + d.get("links", []):
        u = src.get("url") or ""
        for host, label in BACKGROUND:
            if host in u and not any(b[0] == label for b in background):
                background.append([label, u])
    social = {k: _clean(v) for k, v in (d.get("ids") or {}).items() if k in ("twitter", "facebook", "instagram", "youtube") and _clean(v)}
    return {"id": d.get("id", "").split("/")[-1], "name": d.get("name", ""), "last": d.get("family_name", ""), "party": party,
            "chamber": CH[role["type"]], "district": str(role.get("district", "")), "email": d.get("email", ""),
            "phone": (office or {}).get("voice", ""), "address": (office or {}).get("address", ""), "image": d.get("image", ""),
            "links": [l.get("url") for l in d.get("links", []) if l.get("url")][:3],
            "since": starts[0] if starts else "",
            "roles": [[CH[r["type"]], str(r.get("district", "")), str(r.get("start_date") or ""), str(r.get("end_date") or "")] for r in
                      sorted(roles, key=lambda r: str(r.get("start_date") or r.get("end_date") or ""), reverse=True)],
            "offices": [{"kind": o.get("classification", ""), "address": _clean(o.get("address")), "phone": _clean(o.get("voice")), "fax": _clean(o.get("fax"))}
                        for o in offices if o.get("address") or o.get("voice")][:4],
            "facts": facts[:8], "background": background, "social": social}


def main():
    os.makedirs(OUT, exist_ok=True)
    index = {}
    for sd in sorted(glob.glob(os.path.join(SRC, "data", "*"))):
        st = os.path.basename(sd)
        if len(st) != 2 or st == "dc" or st == "pr":
            continue
        people = [p for p in (person(load(f), st) for f in glob.glob(os.path.join(sd, "legislature", "*.yml"))) if p]
        coms = []
        for f in glob.glob(os.path.join(sd, "committees", "*.yml")):
            c = load(f)
            coms.append({"id": c.get("id", "").split("/")[-1], "name": c.get("name", ""), "chamber": CH.get(c.get("chamber"), "U"),
                         "parent": c.get("parent", ""), "members": [{"name": m.get("name", ""), "role": m.get("role", "member"),
                         "id": (m.get("person_id") or "").split("/")[-1]} for m in c.get("members", [])]})
        people.sort(key=lambda p: (p["chamber"], p["last"] or p["name"]))
        coms.sort(key=lambda c: (c["chamber"], c["name"]))
        body = {"state": st, "updated": dt.date.today().isoformat(), "source": "Open States (openstates.org), public domain",
                "people": people, "committees": coms}
        with open(os.path.join(OUT, f"{st}.json"), "w", encoding="utf-8") as f:
            json.dump(body, f, separators=(",", ":"), ensure_ascii=False, default=str)
        index[st] = {"people": len(people), "committees": len(coms)}
    with open(os.path.join(OUT, "index.json"), "w") as f:
        json.dump(index, f, separators=(",", ":"))
    print(json.dumps(index))


if __name__ == "__main__":
    main()
