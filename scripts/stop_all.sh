#!/usr/bin/env bash
# Stop the digital twin demo: the streaming Isaac Sim and the dashboard dev server (port 5174).
# Other Isaac Sim instances (e.g. the normal windowed one from run.sh) and other web servers are left alone.
#   ./scripts/stop_all.sh [--quiet]
set -uo pipefail
QUIET=0
[[ "${1:-}" == "--quiet" ]] && QUIET=1
say() { (( QUIET )) || printf '\033[1;33m[digital twin]\033[0m %s\n' "$*"; }

stop_pids() {   # stop_pids <description> <pid...>: TERM, wait up to 25 s, then KILL
    local what="$1"; shift
    [[ $# -eq 0 ]] && return 0
    say "stopping $what ($*)"
    kill "$@" 2>/dev/null
    for _ in $(seq 1 25); do
        kill -0 "$@" 2>/dev/null || return 0
        sleep 1
    done
    kill -9 "$@" 2>/dev/null
}

# Patterns are anchored to the start of the command line, so they never match this script's own shell.
mapfile -t TWIN < <(pgrep -f '^[^ ]*/kit/kit [^ ]*isaacsim\.exp\.full\.streaming\.kit')
stop_pids "the Isaac Sim twin" "${TWIN[@]}"

mapfile -t DASH < <(ss -ltnpH 'sport = :5174' 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u)
stop_pids "the dashboard server" "${DASH[@]}"

say "stopped"
