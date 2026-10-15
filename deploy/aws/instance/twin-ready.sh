#!/bin/bash
# Is the twin ready for a viewer? Same signal as scripts/start_all.sh: the extension logs "placeholder data:"
# once the store is open and the heatmap is filled. Exit 0 = ready, 1 = starting, 2 = not running.
# Used by twin-ctl.sh status (through SSM Run Command).
if ! docker inspect -f '{{.State.Running}}' twin-isaac 2>/dev/null | grep -q true; then
    echo "isaac: not running ($(systemctl is-active twin.service 2>/dev/null) twin.service)"
    exit 2
fi
if docker logs twin-isaac 2>&1 | grep -q "placeholder data:"; then
    echo "isaac: READY"
    exit 0
fi
if docker logs twin-isaac 2>&1 | grep -q "Crash detected"; then
    echo "isaac: crashed while starting (docker restarts it once) - see the logs"
fi
echo "isaac: starting (first start after a new instance: image pull + shader cache, can take 10-30 min)"
exit 1
