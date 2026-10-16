#!/usr/bin/env bash
# Download the supermarket USD stage (Supermarket_Map.usd + Assets/) from the GitHub release
# and unzip it into <repo>/stage/. The stage is not stored in git (~825 MB).
#
#   ./scripts/get_stage.sh            # default release tag
#   ./scripts/get_stage.sh stage-v2   # a newer stage release
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GH_REPO="${GH_REPO:-saumypranatree/pranatree_DT}"
TAG="${1:-stage-v1}"
ZIP="supermarket_stage_${TAG#stage-}.zip"
DEST="$REPO/stage"

if [[ -f "$DEST/Supermarket_Map.usd" ]]; then
    echo "Stage already present: $DEST/Supermarket_Map.usd (delete $DEST to download again)"
    exit 0
fi

mkdir -p "$DEST"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# The repo is private, so the download needs the GitHub CLI logged in with access to it.
if ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
    echo "Needs the GitHub CLI with access to $GH_REPO: install 'gh', then run 'gh auth login'." >&2
    echo "Or download $ZIP from the repo's Releases page and unzip it into $DEST" >&2
    exit 1
fi
echo "Downloading $ZIP ($TAG) from $GH_REPO ..."
gh release download "$TAG" --repo "$GH_REPO" --pattern "$ZIP" --dir "$TMP"

echo "Unzipping into $DEST ..."
unzip -q "$TMP/$ZIP" -d "$DEST"
echo "Done: $DEST/Supermarket_Map.usd"
