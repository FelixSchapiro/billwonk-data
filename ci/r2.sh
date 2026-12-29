#!/usr/bin/env bash
# Copies BillWonk's data files to Cloudflare R2, where billwonk.com reads them (so data updates need no site rebuild).
# Usage, from inside the data checkout (.billwonk):
#   ci/r2.sh changed   uploads what the last commit changed and removes what it deleted
#   ci/r2.sh all       uploads every file that R2 is missing or holds at another size
# Needs R2_ACCOUNT_ID, R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY; without them it skips.
set -euo pipefail
if [ -z "${R2_ACCOUNT_ID:-}" ] || [ -z "${R2_ACCESS_KEY_ID:-}" ] || [ -z "${R2_SECRET_ACCESS_KEY:-}" ]; then
  echo "R2 keys are not saved; skipping the upload"; exit 0
fi
export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY" AWS_DEFAULT_REGION=auto
EP="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
B="s3://${R2_BUCKET:-billwonk-data}"
case "${1:-}" in
  all)
    aws s3 sync public/data "$B/data" --endpoint-url "$EP" --size-only --no-progress --only-show-errors
    echo "R2: all data files in place"
    ;;
  changed)
    git diff -z --no-renames --name-status HEAD~1 HEAD -- public/data > /tmp/r2-changes
    python3 - "$B" "$EP" <<'PY'
import subprocess, sys
from concurrent.futures import ThreadPoolExecutor
bucket, ep = sys.argv[1], sys.argv[2]
parts = open("/tmp/r2-changes", "rb").read().decode().split("\0")
pairs = [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]
def run(p):
    status, path = p
    key = f"{bucket}/{path[len('public/'):]}"
    cmd = ["aws", "s3", "rm", key] if status == "D" else ["aws", "s3", "cp", path, key]
    for _ in range(3):
        if subprocess.run(cmd + ["--endpoint-url", ep, "--only-show-errors"]).returncode == 0:
            return True
    print("R2: could not update", path, flush=True)
    return False
with ThreadPoolExecutor(16) as ex:
    ok = list(ex.map(run, pairs))
print(f"R2: {sum(ok)} of {len(ok)} files updated")
sys.exit(0 if all(ok) else 1)
PY
    ;;
  *) echo "usage: ci/r2.sh changed|all" >&2; exit 2 ;;
esac
