#!/usr/bin/env bash
# Build the app bundle for the AWS twin (run on the DEVELOPER machine, in the repo):
#   deploy/aws/scripts/package_release.sh            -> deploy/aws/dist/twin-app-<version>.tar.gz
#   deploy/aws/scripts/package_release.sh --no-build -> use the existing dashboard/dist
# Contents: exts/ (the extension), data/dt_data.json + data/cameras.json, dashboard/dist (built for the cloud),
# VERSION. NOT included: the USD stage (separate zip, scripts/get_stage.sh), node_modules, store_lights.json.
# Needs: node >= 20 + npm with access to NVIDIA's npm registry (dashboard/.npmrc), tar, git.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
OUT_DIR="$REPO/deploy/aws/dist"
BUILD=1
[[ "${1:-}" == "--no-build" ]] && BUILD=0

say() { printf '[package] %s\n' "$*"; }

# The dashboard must talk to the twin through the HTTPS proxy (wss://<host>/signal/...), not ws://<host>:49100.
# That needs the streamClient change listed in docs/deploy/AWS_DEPLOYMENT.md ("Required app-code changes").
if ! grep -q "signalingPath" "$REPO/dashboard/src/twin/streamClient.ts"; then
    say "dashboard/src/twin/streamClient.ts has no signalingPath support yet - the cloud dashboard could not"
    say "reach the stream (mixed content: ws:// from an https page). Make the change first (see the doc)."
    exit 1
fi

if (( BUILD )); then
    say "building the dashboard (cloud settings: signalling over https port 443, path /signal, 1920 x 1080 stream) ..."
    (
        cd "$REPO/dashboard"
        npm ci --no-audit --no-fund
        VITE_TWIN_SIGNALING_PORT=443 VITE_TWIN_SIGNALING_PATH=/signal VITE_TWIN_STREAM_HEIGHT=1080 npm run build
    )
fi
[[ -f "$REPO/dashboard/dist/index.html" ]] || { say "dashboard/dist/index.html missing"; exit 1; }

VERSION="$(git -C "$REPO" describe --always --dirty --tags 2>/dev/null || echo unknown)"
EXT_VERSION="$(grep -m1 '^version' "$REPO/exts/hover.extension.python/config/extension.toml" | cut -d'"' -f2)"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

mkdir -p "$STAGING/data" "$STAGING/dashboard"
tar -C "$REPO" --exclude='__pycache__' --exclude='*.pyc' -cf - exts | tar -C "$STAGING" -xf -
cp "$REPO/data/dt_data.json" "$STAGING/data/"
[[ -f "$REPO/data/cameras.json" ]] && cp "$REPO/data/cameras.json" "$STAGING/data/"
cp -r "$REPO/dashboard/dist" "$STAGING/dashboard/dist"
printf 'git %s, extension %s, built %s\n' "$VERSION" "$EXT_VERSION" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$STAGING/VERSION"

mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/twin-app-$VERSION.tar.gz"
tar -C "$STAGING" -czf "$OUT" .
say "bundle: $OUT ($(du -h "$OUT" | cut -f1))"
say "upload: deploy/aws/scripts/twin-ctl.sh upload-app $OUT"
