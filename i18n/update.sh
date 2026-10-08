#!/usr/bin/env bash
# Pull a new upstream release and re-apply the translation in one go.
set -euo pipefail
cd "$(dirname "$0")"
./restore.sh          # so git pull sees a clean tree
cd ..
git pull
exec ./i18n/sync.sh "$@"
