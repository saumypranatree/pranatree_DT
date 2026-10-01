#!/usr/bin/env bash
# Start Isaac Sim with the digital twin extension loaded from this repo.
# The extension opens <repo>/stage/Supermarket_Map.usd on startup (see scripts/get_stage.sh).
#
#   ./scripts/run.sh                         # auto-detects Isaac Sim
#   ISAACSIM_PATH=~/isaacsim ./scripts/run.sh
#   ./scripts/run.sh --/exts/hover.extension.python/stage_path=/other/Store.usd   # extra args go to Isaac Sim
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT_NAME="hover.extension.python"

# Find Isaac Sim: $ISAACSIM_PATH, else common install locations.
if [[ -z "${ISAACSIM_PATH:-}" ]]; then
    for candidate in "$HOME/isaacsim" "$HOME/isaac-sim" "$HOME/Desktop" "/isaac-sim"; do
        if [[ -x "$candidate/isaac-sim.sh" ]]; then
            ISAACSIM_PATH="$candidate"
            break
        fi
    done
fi
if [[ -z "${ISAACSIM_PATH:-}" || ! -x "$ISAACSIM_PATH/isaac-sim.sh" ]]; then
    echo "Isaac Sim not found. Set ISAACSIM_PATH to the folder that contains isaac-sim.sh, e.g.:" >&2
    echo "  ISAACSIM_PATH=~/isaacsim $0" >&2
    exit 1
fi

if [[ ! -f "$REPO/stage/Supermarket_Map.usd" ]]; then
    echo "Note: $REPO/stage/Supermarket_Map.usd not found - run ./scripts/get_stage.sh first." >&2
    echo "      (Isaac Sim still starts; the extension falls back to its stage_path setting.)" >&2
fi

echo "Isaac Sim: $ISAACSIM_PATH"
echo "Extension: $REPO/exts/$EXT_NAME"
exec "$ISAACSIM_PATH/isaac-sim.sh" --ext-folder "$REPO/exts" --enable "$EXT_NAME" "$@"
