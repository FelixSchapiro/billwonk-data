#!/usr/bin/env bash
# Usage: ci/publish.sh "Commit message" path [path ...]
# Publishes the listed data paths to BillWonk in one commit (one site update). cache/ paths are copied back first.
set -euo pipefail
msg="$1"; shift
for p in "$@"; do
  case "$p" in
    cache/*) for f in $p; do [ -e "$f" ] && mkdir -p ".billwonk/$(dirname "$f")" && cp -a "$f" ".billwonk/$f"; done ;;
  esac
done
cd .billwonk
for p in "$@"; do git add --sparse -A -- "$p" 2>/dev/null || true; done
if git diff --cached --quiet; then echo "No changes"; exit 0; fi
git commit -q -m "$msg"
for i in 1 2 3 4; do
  if git pull -q --rebase -X theirs origin main && git push -q origin HEAD:main; then echo "Published: $msg"; exit 0; fi
  git rebase --abort 2>/dev/null || true
  sleep $((i * 15))
done
echo "Could not publish after 4 tries" >&2
exit 1
