#!/usr/bin/env bash
# Re-apply the English translation. Always starts from a pristine tree, so it is
# deterministic and safe to run repeatedly.
#
#   ./i18n/sync.sh                  scan, translate anything new, apply
#   ./i18n/sync.sh --no-translate   scan and apply only; fill dict.json by hand
set -euo pipefail
cd "$(dirname "$0")"

AUTO=1
PROMPTS=1
PASS=()
for a in "$@"; do
  case "$a" in
    --no-translate) AUTO=0 ;;
    --ui-only)      PROMPTS=0 ;;     # skip the LLM-prompt pass
    *)              PASS+=("$a") ;;
  esac
done

echo "==> reverting previously translated files"
./restore.sh

echo "==> scanning for untranslated Chinese"
python3 extract.py || true
MISSING=$(python3 -c 'import json;print(len(json.load(open("missing.json",encoding="utf-8"))))')

if [ "$MISSING" -gt 0 ]; then
  if [ "$AUTO" = 1 ]; then
    echo "==> translating $MISSING new segments via claude"
    python3 translate.py ${PASS[@]+"${PASS[@]}"}
    python3 extract.py || true
  else
    echo "==> $MISSING segments have no translation; add them to i18n/dict.json"
  fi
fi

echo "==> applying dictionary"
python3 apply.py

if [ "$PROMPTS" = 1 ]; then
  echo "==> LLM prompts: scanning"
  python3 prompts.py extract || true
  PMISS=$(python3 -c 'import json;print(len(json.load(open("missing.prompts.json",encoding="utf-8"))))')
  if [ "$PMISS" -gt 0 ] && [ "$AUTO" = 1 ]; then
    echo "==> translating $PMISS new prompt units"
    python3 prompts.py translate
  fi
  python3 prompts.py apply
fi

echo "==> verifying the tree still compiles"
cd ..
if command -v go >/dev/null 2>&1; then
  # go build is the real gate. `gofmt -l` is not usable here: six files are
  # already unformatted upstream, so it reports failures that are not ours.
  go build ./... || { echo "GO BUILD FAILED - translation reverted"; ./i18n/restore.sh; exit 1; }
  echo "    go build: ok"
fi
echo "    note: TypeScript is not checked here (web/node_modules absent);"
echo "          ./build.sh runs the real Next.js build"

echo
echo "Translation applied. The compose file runs a prebuilt image, so rebuild:"
echo "    ./build.sh && docker build -t artex:local ."
echo "    # then point docker-compose.yml at  image: artex:local"
