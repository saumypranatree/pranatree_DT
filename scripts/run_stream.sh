#!/usr/bin/env bash
# Start Isaac Sim WITHOUT a window, streaming over WebRTC, with the digital twin extension loaded.
# Then view it in a browser:   cd web && npm install && npm run dev   ->  http://localhost:5173
#
#   ./scripts/run_stream.sh                    # auto-detects Isaac Sim (same as run.sh)
#   ISAACSIM_PATH=~/isaacsim ./scripts/run_stream.sh
# Ports used by the stream: 49100/tcp (signaling) and 47998/udp (video). Stop with Ctrl+C.
set -euo pipefail

# VS Code installed as a Snap points XDG_* into ~/snap/code/...: Isaac Sim would then ignore its existing
# extension cache (~/.local/share/ov) and download several GB again. Use the normal locations.
for var in XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME XDG_STATE_HOME; do
    if [[ "${!var:-}" == "$HOME/snap/"* ]]; then unset "$var"; fi
done

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT_NAME="hover.extension.python"

if [[ -z "${ISAACSIM_PATH:-}" ]]; then
    for candidate in "$HOME/isaacsim" "$HOME/isaac-sim" "$HOME/Desktop" "/isaac-sim"; do
        if [[ -x "$candidate/isaac-sim.streaming.sh" ]]; then
            ISAACSIM_PATH="$candidate"
            break
        fi
    done
fi
if [[ -z "${ISAACSIM_PATH:-}" || ! -x "$ISAACSIM_PATH/isaac-sim.streaming.sh" ]]; then
    echo "Isaac Sim streaming launcher not found. Set ISAACSIM_PATH to the folder that contains" >&2
    echo "isaac-sim.streaming.sh, e.g.:  ISAACSIM_PATH=~/isaacsim $0" >&2
    exit 1
fi
if pgrep -f "isaacsim.exp.full" >/dev/null; then
    echo "Note: another Isaac Sim is running - close it first (one laptop GPU, and the stream port must be free)." >&2
fi
if [[ ! -f "$REPO/stage/Supermarket_Map.usd" ]]; then
    echo "Note: $REPO/stage/Supermarket_Map.usd not found - run ./scripts/get_stage.sh first" >&2
    echo "      (the extension falls back to its stage_path setting)." >&2
fi

echo "Isaac Sim (streaming): $ISAACSIM_PATH"
echo "Extension: $REPO/exts/$EXT_NAME"
echo "When the log says the app is ready, open the web client: cd web && npm run dev -> http://localhost:5173"
# stream_layout: viewport fills the streamed picture, Store Insights floats top-right (see extension.py)
exec "$ISAACSIM_PATH/isaac-sim.streaming.sh" --ext-folder "$REPO/exts" --enable "$EXT_NAME" \
    --/exts/$EXT_NAME/stream_layout=true "$@"
