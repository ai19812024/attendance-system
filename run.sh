#!/usr/bin/env bash
# run.sh — Smart Attendance System v2.7 zero-config launcher
# ----------------------------------------------------------
# One command boot:
#
#   bash run.sh              # bootstrap + run BOTH (Flask + Next.js)
#   bash run.sh backend      # only Flask  (Python required)
#   bash run.sh frontend     # only Next.js (Node required)
#   bash run.sh stop         # kill anything we started under .run/
#   bash run.sh health       # probe both endpoints, no boot
#
# What it does:
#   1. Creates .venv/ if missing, installs requirements.txt.
#   2. Installs apps/web/node_modules if missing (npm ci preferred).
#   3. Starts Flask on $ATTENDANCE_PORT (default 5000).
#   4. Starts Next.js on $WEB_PORT (default 3000) which proxies /api/v1/* to Flask.
#   5. Waits for both health checks, then prints the URL the operator opens.
#   6. PIDs and logs land in .run/  — `bash run.sh stop` cleans them up.
#
# Manual setup needed: NONE. Default admin is admin@school.local / change-me
# (auto-seeded on first boot; warning in the log).
# ----------------------------------------------------------

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

ATTENDANCE_HOST="${ATTENDANCE_HOST:-127.0.0.1}"
ATTENDANCE_PORT="${ATTENDANCE_PORT:-5000}"
WEB_HOST="${WEB_HOST:-127.0.0.1}"
WEB_PORT="${WEB_PORT:-3000}"

RUN_DIR="$PROJECT_DIR/.run"
mkdir -p "$RUN_DIR"
BACK_PID="$RUN_DIR/backend.pid"
FRONT_PID="$RUN_DIR/frontend.pid"
BACK_LOG="$RUN_DIR/backend.log"
FRONT_LOG="$RUN_DIR/frontend.log"

# ---- helpers ---------------------------------------------------------------

c_blue()  { printf "\033[1;34m%s\033[0m\n" "$*"; }
c_green() { printf "\033[1;32m%s\033[0m\n" "$*"; }
c_red()   { printf "\033[1;31m%s\033[0m\n" "$*"; }
c_dim()   { printf "\033[2m%s\033[0m\n"  "$*"; }

require() {
  command -v "$1" >/dev/null 2>&1 || { c_red "missing: $1"; exit 2; }
}

pid_alive() { [ -f "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }

wait_for() {
  # wait_for URL TIMEOUT_SECS LABEL
  local url="$1" timeout="$2" label="$3"
  local i=0
  while [ "$i" -lt "$timeout" ]; do
    if command -v curl >/dev/null 2>&1; then
      if curl -fsS -m 2 "$url" >/dev/null 2>&1; then return 0; fi
    elif command -v wget >/dev/null 2>&1; then
      if wget -q --tries=1 --timeout=2 -O /dev/null "$url"; then return 0; fi
    else
      python3 - "$url" <<'PY' >/dev/null 2>&1 && return 0 || true
import sys, urllib.request, socket
try:
    socket.setdefaulttimeout(2)
    urllib.request.urlopen(sys.argv[1])
except Exception:
    sys.exit(1)
PY
    fi
    i=$((i+1)); sleep 1
  done
  c_red "  ✗ $label did not respond in ${timeout}s"
  return 1
}

# ---- bootstrap: Python venv -----------------------------------------------

bootstrap_backend() {
  require python3
  if [ ! -d .venv ]; then
    c_blue "→ creating .venv/"
    python3 -m venv .venv
  fi
  # shellcheck disable=SC1091
  source .venv/bin/activate
  # Cheap fingerprint so we don't reinstall every boot.
  local hash_file=".venv/.req.sha"
  local cur="$(sha1sum requirements.txt 2>/dev/null | awk '{print $1}')"
  if [ ! -f "$hash_file" ] || [ "$cur" != "$(cat "$hash_file" 2>/dev/null || true)" ]; then
    c_blue "→ installing Python requirements"
    python3 -m pip install --upgrade pip >/dev/null 2>&1 || true
    python3 -m pip install -r requirements.txt
    echo "$cur" >"$hash_file"
  else
    c_dim "  python deps up to date"
  fi
}

# ---- bootstrap: Node deps --------------------------------------------------

bootstrap_frontend() {
  if [ ! -d apps/web ]; then
    c_red "  apps/web missing — skipping frontend"
    return 1
  fi
  if ! command -v node >/dev/null 2>&1; then
    c_red "  node missing — install Node 18+ then re-run (or use 'backend' mode)"
    return 1
  fi
  if [ ! -d apps/web/node_modules ]; then
    c_blue "→ installing Node deps"
    (cd apps/web && (npm ci 2>/dev/null || npm install))
  else
    c_dim "  node deps present"
  fi
}

# ---- start backend ---------------------------------------------------------

start_backend() {
  if pid_alive "$BACK_PID"; then
    c_dim "  backend already running (pid $(cat "$BACK_PID"))"
    return 0
  fi
  bootstrap_backend
  c_blue "→ starting Flask on http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}"
  # shellcheck disable=SC1091
  source .venv/bin/activate
  ATTENDANCE_HOST="$ATTENDANCE_HOST" \
  ATTENDANCE_PORT="$ATTENDANCE_PORT" \
  ATTENDANCE_DEBUG="${ATTENDANCE_DEBUG:-0}" \
    nohup python3 app.py >"$BACK_LOG" 2>&1 &
  echo $! >"$BACK_PID"
  wait_for "http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}/" 30 "Flask"
  c_green "  ✓ Flask up (pid $(cat "$BACK_PID")) — log: .run/backend.log"
}

# ---- start frontend --------------------------------------------------------

start_frontend() {
  if pid_alive "$FRONT_PID"; then
    c_dim "  frontend already running (pid $(cat "$FRONT_PID"))"
    return 0
  fi
  bootstrap_frontend || return 0   # legitimate skip (no Node)
  c_blue "→ starting Next.js on http://${WEB_HOST}:${WEB_PORT}"
  (cd apps/web && \
    FLASK_ORIGIN="http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}" \
    PORT="$WEB_PORT" \
    HOSTNAME="$WEB_HOST" \
    nohup npm run dev >"$FRONT_LOG" 2>&1 &
    echo $! >"$FRONT_PID")
  wait_for "http://${WEB_HOST}:${WEB_PORT}/" 60 "Next.js"
  c_green "  ✓ Next.js up (pid $(cat "$FRONT_PID")) — log: .run/frontend.log"
}

# ---- stop ------------------------------------------------------------------

stop_all() {
  local stopped=0
  for f in "$BACK_PID" "$FRONT_PID"; do
    if [ -f "$f" ]; then
      pid="$(cat "$f")"
      if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        sleep 1
        kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
        stopped=$((stopped+1))
      fi
      rm -f "$f"
    fi
  done
  c_green "  ✓ stopped ${stopped} process(es)"
}

# ---- health ----------------------------------------------------------------

health() {
  python3 "$PROJECT_DIR/.dashboard/health-check.py" \
    --backend "http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}" \
    --frontend "http://${WEB_HOST}:${WEB_PORT}"
}

# ---- main ------------------------------------------------------------------

cmd="${1:-all}"
case "$cmd" in
  all)
    start_backend
    start_frontend
    echo
    c_green "════════════════════════════════════════════════════════"
    c_green "  Attendance System ready"
    c_green "════════════════════════════════════════════════════════"
    echo "  Open:     http://${WEB_HOST}:${WEB_PORT}"
    echo "  API:      http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}/api/v1"
    echo "  Login:    admin@school.local / change-me   (auto-seeded)"
    echo "  Stop:     bash run.sh stop"
    echo "  Health:   bash run.sh health"
    echo
    ;;
  backend)
    start_backend
    echo "Open: http://${ATTENDANCE_HOST}:${ATTENDANCE_PORT}"
    ;;
  frontend)
    start_frontend
    echo "Open: http://${WEB_HOST}:${WEB_PORT}"
    ;;
  stop)        stop_all ;;
  health)      health ;;
  -h|--help|help)
    sed -n '1,30p' "$0"
    ;;
  *)
    c_red "unknown command: $cmd"
    echo "Usage: bash run.sh [all|backend|frontend|stop|health]"
    exit 2
    ;;
esac
