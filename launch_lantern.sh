#!/bin/bash
# ─────────────────────────────────────────────────────────────
# Lantern Resolve — Launcher
# ─────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HARNESS_DIR="$HOME/lantern-resolve-harness"
PORT=7433
LOG="$SCRIPT_DIR/lantern_server.log"
PID_FILE="$SCRIPT_DIR/lantern_server.pid"
URL="http://127.0.0.1:$PORT"

open_browser() {
    if command -v xdg-open &>/dev/null; then
        xdg-open "$1" &
    elif command -v sensible-browser &>/dev/null; then
        sensible-browser "$1" &
    elif command -v google-chrome &>/dev/null; then
        google-chrome "$1" &
    elif command -v chromium-browser &>/dev/null; then
        chromium-browser "$1" &
    elif command -v firefox &>/dev/null; then
        firefox "$1" &
    else
        echo "   Open manually: $1"
    fi
}

# Already running?
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "✅ Lantern server already running (PID $(cat "$PID_FILE"))"
    echo "   Opening $URL"
    open_browser "$URL"
    exit 0
fi

# Use venv python if available
if [ -f "$HARNESS_DIR/.venv/bin/python3" ]; then
    PYTHON="$HARNESS_DIR/.venv/bin/python3"
else
    PYTHON="python3"
fi

echo "🔦 Starting Lantern Resolve server..."

nohup "$PYTHON" "$SCRIPT_DIR/lantern_server.py" \
    --harness-dir "$HARNESS_DIR" \
    --port "$PORT" \
    --no-open \
    > "$LOG" 2>&1 &

echo $! > "$PID_FILE"
echo "✅ Server started (PID $!)"
echo "   Close this terminal — server keeps running."

sleep 0.8
echo "🌐 Opening $URL"
open_browser "$URL"
