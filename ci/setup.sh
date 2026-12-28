#!/usr/bin/env bash
# Puts BillWonk's data where the scripts expect it: public/ points at the data checkout, cache/ starts from its saved files.
set -euo pipefail
test -d .billwonk/.git
ln -sfn .billwonk/public public
mkdir -p cache
if [ -d .billwonk/cache ]; then cp -a .billwonk/cache/. cache/; fi
git -C .billwonk config user.name "bill-data-bot"
git -C .billwonk config user.email "41898282+github-actions[bot]@users.noreply.github.com"
