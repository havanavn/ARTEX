#!/usr/bin/env bash
# Revert ONLY the files the translator rewrote, back to the committed version.
# Deliberately not `git checkout -- .`: your own edits to other tracked files
# (docker-compose.yml port bindings, for instance) must survive an update.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 i18n/prompts.py restore 2>/dev/null || true
[ -f i18n/applied.json ] || { echo "nothing applied yet"; exit 0; }
mapfile -t FILES < <(python3 -c 'import json;print("\n".join(json.load(open("i18n/applied.json"))))')
[ ${#FILES[@]} -eq 0 ] && { echo "nothing applied yet"; exit 0; }
git checkout -- "${FILES[@]}" 2>/dev/null || true
echo "reverted ${#FILES[@]} translated files to pristine upstream"
