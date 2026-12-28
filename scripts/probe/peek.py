"""One-off: shapes of Wyoming roll calls, Montana votes, Maryland hearing and reading fields, Ohio meetings."""
import json, sys, os, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "states"))
from common import fetch_json
out = []
try:
    wy = fetch_json("https://web.wyoleg.gov/LsoService/api/BillInformation/2026", timeout=300)
    rc = next((b for b in wy if b.get("rollCalls")), None)
    out.append("WY rollCalls: " + json.dumps(rc["rollCalls"][:2])[:1800] if rc else "WY no rollCalls")
    sa = next((b for b in wy if b.get("scheduledActions")), None)
    out.append("WY scheduledActions: " + json.dumps(sa["scheduledActions"][:3])[:1200] if sa else "WY no scheduledActions")
    out.append(f"WY bills with rollCalls: {sum(1 for b in wy if b.get('rollCalls'))} of {len(wy)}")
except Exception as e:
    out.append(f"WY ERR {e}")
try:
    mt = fetch_json("https://api.legmt.gov/bills/v1/bills?sessionId=2", timeout=300)
    n = 0
    for b in mt:
        for s in (b.get("draft") or {}).get("billStatuses", []) + b.get("billStatuses", []) if isinstance(b.get("billStatuses"), list) else (b.get("draft") or {}).get("billStatuses", []):
            if s.get("vote") and n < 2:
                out.append("MT vote: " + json.dumps(s)[:1500]); n += 1
    out.append(f"MT keys: {list(mt[0].keys())}; draft keys: {list((mt[0].get('draft') or {}).keys())}")
    hb = next((s for b in mt for s in (b.get('draft') or {}).get('billStatuses', []) if s.get('scheduledBillHearingId')), None)
    out.append("MT hearing status: " + json.dumps(hb)[:800])
except Exception as e:
    out.append(f"MT ERR {e}")
try:
    md = fetch_json("https://mgaleg.maryland.gov/2026RS/misc/billsmasterlist/legislation.json", timeout=300)
    b = next(x for x in md if x.get("ThirdReadingActionHouseOfOrigin"))
    out.append("MD sample: " + json.dumps({k: v for k, v in b.items() if "Hearing" in k or "Reading" in k or "Report" in k or "Committee" in k})[:1500])
    out.append("MD third reading actions: " + json.dumps(collections.Counter(x.get("ThirdReadingActionHouseOfOrigin") for x in md).most_common(8)))
except Exception as e:
    out.append(f"MD ERR {e}")
try:
    out.append("OH meetings: " + json.dumps(fetch_json("https://search-prod.lis.state.oh.us/api/v2/general_assembly_136/legislation/hb1/meetings/"))[:1500])
except Exception as e:
    out.append(f"OH ERR {e}")
open(sys.argv[1], "w").write("\n".join(out))
