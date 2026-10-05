#!/usr/bin/env bash
# Isaac Sim's python with USD (pxr), numpy and Pillow on the path - for tests and offline tools,
# without starting Isaac Sim.
#
#   ./scripts/kit_python.sh -m unittest discover -s tests -v
#   ./scripts/kit_python.sh scripts/preview_heatmap.py heatmap.png
set -euo pipefail

# VS Code installed as a Snap points XDG_* into ~/snap/code/...: Isaac Sim would then ignore its existing
# extension cache (~/.local/share/ov) and download several GB again. Use the normal locations.
for var in XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME XDG_STATE_HOME; do
    if [[ "${!var:-}" == "$HOME/snap/"* ]]; then unset "$var"; fi
done

if [[ -z "${ISAACSIM_PATH:-}" ]]; then
    for candidate in "$HOME/isaacsim" "$HOME/isaac-sim" "$HOME/Desktop" "/isaac-sim"; do
        if [[ -x "$candidate/python.sh" ]]; then
            ISAACSIM_PATH="$candidate"
            break
        fi
    done
fi
if [[ -z "${ISAACSIM_PATH:-}" || ! -x "$ISAACSIM_PATH/python.sh" ]]; then
    echo "Isaac Sim not found. Set ISAACSIM_PATH to the folder that contains python.sh" >&2
    exit 1
fi

# Kit downloads its extensions (USD libs, pip packages) to one of these caches.
find_ext() {
    for root in "${OV_EXTS:-}" "$HOME/.local/share/ov/data/exts/v2" "$ISAACSIM_PATH/extscache" "$ISAACSIM_PATH/exts"; do
        [[ -n "$root" && -d "$root" ]] || continue
        local hit
        hit="$(ls -d "$root"/$1 2>/dev/null | head -1)"
        if [[ -n "$hit" ]]; then echo "$hit"; return 0; fi
    done
    return 1
}
USD_LIBS="$(find_ext 'omni.usd.libs-*')" || { echo "omni.usd.libs not found - start Isaac Sim once first" >&2; exit 1; }
PIP="$(find_ext 'omni.kit.pip_archive-*')/pip_prebundle" || { echo "omni.kit.pip_archive not found" >&2; exit 1; }

export PYTHONPATH="$USD_LIBS:$PIP${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="$USD_LIBS/bin${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$ISAACSIM_PATH/python.sh" "$@"
