#!/bin/sh
# Runs INSIDE the official Isaac Sim 5.0.0 container (mounted by docker-compose.yml).
# Same as scripts/run_stream.sh, through the container's own launcher /isaac-sim/runheadless.sh, which runs
# license.sh + privacy.sh and then isaac-sim.streaming.sh with --allow-root and the given arguments.
# publicEndpointAddress: the Elastic IP that the browser sends its WebRTC media to (the instance itself only
# knows its private address). Flags as in NVIDIA's Isaac Sim 5.0 AWS deployment docs.
set -eu
: "${TWIN_PUBLIC_IP:?TWIN_PUBLIC_IP is not set}"

echo "[twin] public endpoint $TWIN_PUBLIC_IP, extension folder /twin/exts, extra args: ${TWIN_KIT_EXTRA_ARGS:-none}"
# TWIN_KIT_EXTRA_ARGS is split on spaces on purpose (several --/setting=value arguments)
# shellcheck disable=SC2086
exec /isaac-sim/runheadless.sh \
    --ext-folder /twin/exts \
    --enable hover.extension.python \
    --/exts/hover.extension.python/stream_layout=true \
    --/app/livestream/publicEndpointAddress="$TWIN_PUBLIC_IP" \
    --/app/livestream/port=49100 \
    ${TWIN_KIT_EXTRA_ARGS:-}
