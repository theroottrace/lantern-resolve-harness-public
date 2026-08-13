#!/bin/bash
# ─────────────────────────────────────────────────────────────
# Lantern Resolve — Stop Server
# ─────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$SCRIPT_DIR/lantern_server.pid"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    kill "$(cat "$PID_FILE")"
    rm "$PID_FILE"
    echo "✅ Lantern server stopped"
else
    echo "ℹ️  Server not running"
    rm -f "$PID_FILE"
fi
