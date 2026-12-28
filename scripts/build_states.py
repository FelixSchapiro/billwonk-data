"""Build bill data for other states from their legislatures' own feeds.

python3 scripts/build_states.py            # every state with an adapter
python3 scripts/build_states.py md ks      # some states
Each state runs on its own, so one state's outage doesn't stop the rest.
"""
import importlib, json, os, signal, subprocess, sys, time, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "states"))
from common import write

STATES = {"ak": "ak", "ar": "ar", "az": "az", "ca": "ca", "co": "co", "ct": "ct", "de": "de", "fl": "fl", "ia": "ia", "id": "id_", "ks": "ks", "ky": "ky", "ma": "ma", "md": "md", "mn": "mn", "mo": "mo", "ms": "ms", "mt": "mt", "nc": "nc", "nd": "nd", "nh": "nh", "nj": "nj", "nm": "nm", "ny": "ny", "oh": "oh", "or": "or_", "pa": "pa", "sd": "sd", "tx": "tx", "ut": "ut", "wi": "wi", "wv": "wv", "wy": "wy"}

# Not refreshed: the only bill lists these sites offer sit on paths their robots.txt asks crawlers to avoid
# (Michigan /Search/, Nebraska search_by_date.php, Vermont loadBillsIntroduced). Their 2025-26 data stays as last read;
# their 2027 sessions come from LegiScan once that key is saved.
PAUSED = {"mi", "ne", "vt"}

LIMIT = int(os.environ.get("STATE_LIMIT_SECS", "1500"))  # one state may take this long before it's skipped for the day


class TooSlow(Exception):
    pass


def _alarm(*_):
    raise TooSlow()


def save(code):
    """Commit and push one state's files right away, so a later state's trouble can't lose them."""
    if not os.environ.get("COMMIT_EACH"):
        return
    sh = lambda *a: subprocess.run(a, capture_output=True, text=True)
    sh("git", "add", "public/data")
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-qm", f"Refresh state bills: {code}")
    for _ in range(3):
        if sh("git", "pull", "-q", "--rebase", "-X", "theirs", "origin", "main").returncode == 0 and sh("git", "push", "-q", "origin", "HEAD:main").returncode == 0:
            return
        sh("git", "rebase", "--abort")
        time.sleep(10)
    print(f"{code}: could not push", flush=True)


def main(argv):
    want = [a.lower() for a in argv if a.lower() in STATES] or list(STATES)
    report, changed = {}, False
    for code in want:
        t = time.time()
        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(LIMIT)
        try:
            mod = importlib.import_module(STATES[code])
            sessions = mod.build()
            signal.alarm(0)
            out, events = write(code, mod.NAME, sessions)
            save(code)
            report[code] = {"ok": True, "sessions": [(s["id"], s["count"]) for s in out], "events": events, "secs": round(time.time() - t)}
        except (Exception, TooSlow) as e:
            signal.alarm(0)
            traceback.print_exc()
            report[code] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "secs": round(time.time() - t)}
        print(code, json.dumps(report[code]), flush=True)
    os.makedirs("cache", exist_ok=True)
    json.dump(report, open("cache/states-report.json", "w"), indent=1)
    if os.environ.get("GITHUB_OUTPUT"):
        open(os.environ["GITHUB_OUTPUT"], "a").write("done=true\n")


if __name__ == "__main__":
    main(sys.argv[1:])
