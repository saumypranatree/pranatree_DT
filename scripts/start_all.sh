#!/usr/bin/env bash
# ONE command for the whole demo: Isaac Sim twin (streaming, no window) + web dashboard + browser.
#
#   ./scripts/start_all.sh            # start everything, open the dashboard when the twin is ready
#   ./scripts/start_all.sh --no-open  # same, but do not open a browser
#   ./scripts/stop_all.sh             # stop everything again
#
# Logs: <repo>/logs/twin.log and <repo>/logs/dashboard.log. Works from any terminal (also VS Code's).
# Restarts cleanly: a twin / dashboard that is already running is stopped first.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$REPO/logs"
URL="http://localhost:5174/"
TWIN_TIMEOUT_S=420
OPEN_BROWSER=1
[[ "${1:-}" == "--no-open" ]] && OPEN_BROWSER=0
mkdir -p "$LOGS"

say() { printf '\033[1;33m[digital twin]\033[0m %s\n' "$*"; }

# 1. stop old instances (only ours: the streaming Isaac Sim and the dashboard dev server on port 5174)
"$REPO/scripts/stop_all.sh" --quiet || true

# 2. dashboard dependencies (first run only)
if [[ ! -d "$REPO/dashboard/node_modules" ]]; then
    say "installing dashboard packages (first run only) ..."
    (cd "$REPO/dashboard" && npm install --no-audit --no-fund) >> "$LOGS/dashboard.log" 2>&1
fi

# 3. the twin: Isaac Sim streaming in the background
say "starting the Isaac Sim twin (no window opens; ~30 s - 2 min) ..."
: > "$LOGS/twin.log"
setsid nohup "$REPO/scripts/run_stream.sh" >> "$LOGS/twin.log" 2>&1 < /dev/null &

# 4. the dashboard web server in the background
: > "$LOGS/dashboard.log"
# detached (setsid, no terminal input/output): keeps running when the terminal is closed
setsid nohup bash -c "cd '$REPO/dashboard' && exec npx vite --port 5174" >> "$LOGS/dashboard.log" 2>&1 < /dev/null &

# 5. wait until the twin has opened the store and filled the heatmap
start=$SECONDS
until grep -q "placeholder data:" "$LOGS/twin.log" 2>/dev/null; do
    if ! pgrep -f '^[^ ]*/kit/kit [^ ]*isaacsim\.exp\.full\.streaming\.kit' >/dev/null && (( SECONDS - start > 20 )); then
        if grep -q "Crash detected" "$LOGS/twin.log"; then
            say "Isaac Sim crashed while starting (happens rarely) - trying once more ..."
            : > "$LOGS/twin.log"
            setsid nohup "$REPO/scripts/run_stream.sh" >> "$LOGS/twin.log" 2>&1 < /dev/null &
            start=$SECONDS
            sleep 5
            continue
        fi
        say "Isaac Sim stopped unexpectedly - see $LOGS/twin.log"; tail -n 15 "$LOGS/twin.log"; exit 1
    fi
    if (( SECONDS - start > TWIN_TIMEOUT_S )); then
        say "the twin did not get ready within ${TWIN_TIMEOUT_S}s - see $LOGS/twin.log"; exit 1
    fi
    printf '\r  waiting for the twin ... %3ds' $((SECONDS - start))
    sleep 2
done
printf '\r'
say "twin ready after $((SECONDS - start)) s"

# 6. dashboard reachable?
for _ in $(seq 1 30); do
    curl -s -o /dev/null "$URL" && break
    sleep 1
done
curl -s -o /dev/null "$URL" || { say "dashboard did not start - see $LOGS/dashboard.log"; exit 1; }

say "dashboard: $URL   (demo data without the twin: ${URL}?demo)"
say "only ONE browser tab can watch the twin at a time. Stop everything with: ./scripts/stop_all.sh"
if (( OPEN_BROWSER )); then
    xdg-open "$URL" >/dev/null 2>&1 || true
fi
