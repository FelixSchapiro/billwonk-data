#!/usr/bin/env bash
# Usage: ci/publish.sh "Commit message" path [path ...]
# Saves the listed data paths to the data branch in one commit, then copies the changed files to R2. cache/ paths are copied back first.
set -euo pipefail
msg="$1"; shift
ROOT="$(pwd)"
BRANCH="$(git -C .billwonk rev-parse --abbrev-ref HEAD)"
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
  if git pull -q --rebase -X theirs origin "$BRANCH" && git push -q origin "HEAD:$BRANCH"; then
    echo "Published: $msg"
    bash "$ROOT/ci/r2.sh" changed
    exit 0
  fi
  git rebase --abort 2>/dev/null || true
  sleep $((i * 15))
done
echo "Could not publish after 4 tries" >&2
exit 1
