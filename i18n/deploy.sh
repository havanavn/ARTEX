#!/usr/bin/env bash
# Build the English image and (re)start it locally. Repeatable: run again after
# ./i18n/sync.sh to pick up new translations.
#
# It overlays the freshly built binary + skills onto the prebuilt upstream image
# (i18n/Dockerfile.local) instead of rebuilding from scratch. The translation
# only changes the Go binary (frontend is embedded via -tags embedui) and
# skills/, so the heavy runtime layers (apt, Node, Playwright, chromium) are
# reused verbatim -- fast, and no network needed. A clean `docker build .` from
# the full Dockerfile also works but re-runs the NodeSource install, which needs
# outbound TLS to deb.nodesource.com.
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="$(go env GOARCH)"
BIN="dist/${ARCH}/artex"
BASE="${ARTEX_BASE_IMAGE:-autumn27/artex:latest}"

echo "==> building frontend + binary ($ARCH)"
ARTEX_OUTPUT="$BIN" ARTEX_TARGET_OS=linux ARTEX_TARGET_ARCH="$ARCH" ./build.sh
[ -f "$BIN" ] || { echo "build produced no binary at $BIN"; exit 1; }

echo "==> building image artex:local (overlay on $BASE)"
docker build -f i18n/Dockerfile.local \
  --build-arg "BASE=$BASE" --build-arg "TARGETARCH=$ARCH" -t artex:local .

echo "==> restarting the stack (postgres untouched)"
docker compose up -d

echo "==> done"
docker compose ps
