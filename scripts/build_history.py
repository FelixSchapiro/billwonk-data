"""Read full bill histories for states whose daily list gives only the latest action (see scripts/states/history.py),
then fold them into the published detail files. Usage: build_history.py [state codes]  (blank for all)."""
import json, os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "states"))
import history
from common import DATA, FIELDS

NATIVE_VOTES = {"wv", "nc"}  # their daily lists already carry roll calls
BUDGET = int(os.environ.get("HIST_SECS", "600"))  # seconds of page reading per state per run


def sessions(code):
    idx = json.load(open(os.path.join(DATA, "states.json")))["states"].get(code) or {}
    return idx.get("sessions") or []


def bills_of(sid):
    d = os.path.join(DATA, sid)
    lst = json.load(open(os.path.join(d, "list.json")))
    bills = {r[0]: dict(zip(lst["fields"], r)) for r in lst["rows"]}
    for f in os.listdir(os.path.join(d, "detail")):
        for bid, det in json.load(open(os.path.join(d, "detail", f)))["bills"].items():
            if bid in bills:
                bills[bid].update(det)
    return lst, list(bills.values())


def publish(code, sid, lst, bills):
    """Write the cached histories into this session's detail files (and fill empty list dates)."""
    d = os.path.join(DATA, sid)
    for b in bills:
        b.pop("actions", None)  # in these states every action list comes from the history cache
        if code not in NATIVE_VOTES:
            b.pop("votes", None)
    n = history.apply(code, sid, bills)
    byid = {b["id"]: b for b in bills}
    rows = [[byid[r[0]].get(f, r[i]) if f in ("intro", "lastDate", "last", "patron") and not r[i] else r[i] for i, f in enumerate(lst["fields"])] for r in lst["rows"]]
    if rows != lst["rows"]:
        lst["rows"] = rows
        open(os.path.join(d, "list.json"), "w", encoding="utf-8").write(json.dumps(lst, separators=(",", ":"), ensure_ascii=False))
    for f in os.listdir(os.path.join(d, "detail")):
        p = os.path.join(d, "detail", f)
        chunk = json.load(open(p))
        for bid, det in chunk["bills"].items():
            b = byid.get(bid) or {}
            if b.get("actions"):
                det["actions"] = sorted(b["actions"], key=lambda a: a[0], reverse=True)[:150]
            if b.get("votes") and (code not in NATIVE_VOTES or not det.get("votes")):
                det["votes"] = b["votes"]
            if b.get("sponsors") and not det.get("sponsors"):
                det["sponsors"] = b["sponsors"][:40]
        txt = json.dumps(chunk, separators=(",", ":"), ensure_ascii=False)
        if open(p, encoding="utf-8").read() != txt:
            open(p, "w", encoding="utf-8").write(txt)
    return n


def main(argv):
    want = [a.lower() for a in argv if a.lower() in history.READERS] or list(history.READERS)
    report = {}
    for code in want:
        t0 = time.time()
        deadline = t0 + BUDGET
        out = []
        for i, s in enumerate(sessions(code)):
            sid = s["id"]
            if not os.path.isdir(os.path.join(DATA, sid)):
                continue
            lst, bills = bills_of(sid)
            year = s.get("year") or int(re.search(r"\d{4}", sid).group(0))
            got = history.read(code, sid, bills, year, bool(s.get("current")) and not s.get("ended"), deadline) if time.time() < deadline else 0
            n = publish(code, sid, lst, bills)
            have = len(history.load(sid))
            out.append([sid, len(bills), have, got, n])
        report[code] = {"sessions": out, "secs": round(time.time() - t0)}
        print(code, json.dumps(report[code]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
