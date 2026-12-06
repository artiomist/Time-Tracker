#!/usr/bin/env bash
# Time Tracker — macOS / Linux launcher
# ─────────────────────────────────────────────────────────────────────────────
# Usage:
#   ./start.sh                  set everything up (first run) and start the app
#   ./start.sh KEY=VALUE        override a setting for this run
#   ./start.sh --check          run every setup step, then stop WITHOUT starting the app
#   ./start.sh --no-browser     do not open a browser / window
#   ./start.sh --reset-venv     delete the virtual environment and rebuild it
#   ./start.sh --no-update      do not look for a GitHub update on this start
#
# Settings (as KEY=VALUE arguments):
#   TT_PORT            port to listen on                                (default: 8432)
#   TT_DB_PATH           full path to the SQLite file                      (default: data/database/timetracker.db)
#   TT_IDLE_MINUTES      stop the timer after this many minutes without keyboard/mouse input (default: 5, 0 = off)
#   TT_PYTHON       use this Python interpreter                       (default: first 3.10+ found)
#   TT_VENV         use another virtual-environment folder             (default: <root>/runtime/venv)
#   TT_OFFLINE      1 = never touch the network (skip pip and the update check)   (default: 0)
#   TT_AUTO_UPDATE       0 = never update on start (the check in Settings still works)   (default: 1)
#   TT_GITHUB_REPO       "owner/repo" to update from (default: the git "origin" remote, else Settings)
#   TT_GITHUB_TOKEN      token with read access, only for a private repository
#
# Started by the AK App Launcher, AK_PORT (the port to listen on; it wins over every other
# port setting) and AK_LAUNCHER=1 (the launcher opens its own window, so no browser) are set.
# ─────────────────────────────────────────────────────────────────────────────
# Written for bash 3.2 (the macOS default): no associative arrays, no ${var,,}, no empty-array expansion.
set -Eeuo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")"

# ── Per-app constants ────────────────────────────────────────────────────────
APP_NAME="Time Tracker"
APP_SLUG="time-tracker"
ENV_PREFIX="TT"
PORT_VAR="TT_PORT"             # '' = this app's port is not set here
DEFAULT_PORT="8432"
MIN_PY_MAJOR=3; MIN_PY_MINOR=10
CHECK_MODULES="fastapi uvicorn openpyxl reportlab"   # modules that must import after installation
VERSION_FILE="VERSION.md"

ROOT_DIR="$(pwd)"
LOG_PREFIX="[$(printf '%s' "$APP_SLUG" | tr 'a-z' 'A-Z')]"
RULE="════════════════════════════════════════"
say()   { printf '%s %s\n' "$LOG_PREFIX" "$*"; }
blank() { printf '\n'; }
ok()    { say "  ✅ $*"; }
note()  { say "  ○  $*"; }
warn()  { say "  ⚠  $*"; }
die()   { printf '\n%s ❌ ERROR: %s\n' "$LOG_PREFIX" "$*" >&2
          printf '%s    Full startup log: %s\n' "$LOG_PREFIX" "${LOG_FILE:-n/a}" >&2; exit 1; }
trap 'printf "\n%s ❌ start.sh stopped unexpectedly (line %s, exit code %s)\n" "$LOG_PREFIX" "$LINENO" "$?" >&2' ERR
getvar() { eval "printf '%s' \"\${$1:-}\""; }             # value of the variable whose NAME is $1

# KEY=VALUE arguments become environment variables (a few dangerous names are refused).
apply_args() {
  local arg key
  for arg in "$@"; do
    case "$arg" in
      *=*) key="${arg%%=*}"
           case "$key" in
             ''|[0-9]*|*[!A-Za-z0-9_]*) warn "Ignoring malformed argument: $arg" ;;
             PATH|HOME|SHELL|IFS|PS4|BASH_ENV|ENV|LD_*|DYLD_*|PYTHON*) warn "Ignoring unsupported argument: $key" ;;
             *) export "$arg" ;;
           esac ;;
    esac
  done
}
open_url() { "$OPEN_CMD" "$1" >/dev/null 2>&1 || true; }   # an app may redefine this (see Data Inventory)

# ── Arguments, pass 1: flags (KEY=VALUE pairs are applied after the settings file is loaded) ──
DRY_RUN=0; OPEN_BROWSER=1; RESET_VENV=0; NO_UPDATE=0; PASS_ARGS=""
for arg in "$@"; do
  case "$arg" in
    --check)       DRY_RUN=1 ;;
    --no-browser)  OPEN_BROWSER=0 ;;
    --reset-venv)  RESET_VENV=1 ;;
    --no-update)   NO_UPDATE=1 ;;
    -h|--help)     awk '/^# ─/{n++; next} n==1{print substr($0,3)}' "$SELF"; exit 0 ;;
    --*)           printf 'Unknown option: %s (see ./start.sh --help)\n' "$arg" >&2; exit 2 ;;
    *=*)           ;;
    *)             printf 'Unknown argument: %s (see ./start.sh --help)\n' "$arg" >&2; exit 2 ;;
  esac
done

# ── Startup log: everything below is also written to runtime/logs/start.log ──
mkdir -p "$ROOT_DIR/runtime/logs"
LOG_FILE="$ROOT_DIR/runtime/logs/start.log"
if [ -f "$LOG_FILE" ] && [ "$(wc -c < "$LOG_FILE")" -gt 1048576 ]; then
  tail -n 2000 "$LOG_FILE" > "$LOG_FILE.tmp" && mv "$LOG_FILE.tmp" "$LOG_FILE"
fi
exec > >(tee -a "$LOG_FILE") 2>&1
export PYTHONUNBUFFERED=1

VERSION="unknown"
if [ -f "$ROOT_DIR/$VERSION_FILE" ]; then VERSION="$(tr -d '[:space:]' < "$ROOT_DIR/$VERSION_FILE")"; fi

say "$RULE"
say " $APP_NAME startup"
say " Version : v$VERSION"
say " Root dir: $ROOT_DIR"
say " System  : $(uname -s) $(uname -m)"
say " Date    : $(date '+%Y-%m-%d %H:%M:%S')"
say "$RULE"

# A start.sh that lost its executable bit (copied, unzipped, edited and re-saved) gives
# "./start.sh: Permission denied". Running it once with `bash start.sh` repairs it for next time.
if [ ! -x "$SELF" ]; then
  if chmod +x "$SELF" 2>/dev/null; then note "start.sh was not executable — fixed (chmod +x)."
  else warn "start.sh is not executable and could not be fixed. Run: chmod +x start.sh"; fi
fi

# ── 1. Configuration ─────────────────────────────────────────────────────────
blank; say "[1/6] Configuration..."
mkdir -p "$ROOT_DIR/runtime/cache"
export PYTHONPYCACHEPREFIX="$ROOT_DIR/runtime/cache/pycache"   # keeps __pycache__ out of the source tree
apply_args "$@"                            # KEY=VALUE arguments win over the settings file
[ "${NO_BROWSER:-0}" != "1" ] || OPEN_BROWSER=0
[ "${AK_LAUNCHER:-0}" != "1" ] || OPEN_BROWSER=0         # the AK App Launcher opens its own window

# ── 2. Python ────────────────────────────────────────────────────────────────
blank; say "[2/6] Locating Python ${MIN_PY_MAJOR}.${MIN_PY_MINOR}+..."
py_ok() {
  "$1" -c "import sys; sys.exit(0 if sys.version_info[:2] >= ($MIN_PY_MAJOR, $MIN_PY_MINOR) else 1)" >/dev/null 2>&1
}
PYTHON=""
PY_OVERRIDE="$(getvar "${ENV_PREFIX}_PYTHON")"
if [ -n "$PY_OVERRIDE" ]; then
  py_ok "$PY_OVERRIDE" || die "${ENV_PREFIX}_PYTHON=$PY_OVERRIDE is not a Python ${MIN_PY_MAJOR}.${MIN_PY_MINOR}+ interpreter"
  PYTHON="$PY_OVERRIDE"
else
  for cand in python3.12 python3.13 python3.11 python3.10 python3.14 python3 \
              /opt/homebrew/bin/python3 /usr/local/bin/python3 \
              /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    p="$(command -v "$cand" 2>/dev/null || true)"
    [ -n "$p" ] || continue
    # On macOS /usr/bin/python3 is a stub that opens the "install developer tools" dialog.
    if [ "$p" = "/usr/bin/python3" ] && [ "$(uname -s)" = "Darwin" ]; then continue; fi
    if py_ok "$p"; then PYTHON="$p"; break; fi
  done
fi
[ -n "$PYTHON" ] || die "Python ${MIN_PY_MAJOR}.${MIN_PY_MINOR}+ was not found. Install it once, then run ./start.sh again:
    macOS:         brew install python        (or https://www.python.org/downloads/)
    Debian/Ubuntu: sudo apt install python3 python3-venv"
say "  Found: $("$PYTHON" --version 2>&1) at $PYTHON"

# ── 3. Virtual environment ───────────────────────────────────────────────────
blank; say "[3/6] Virtual environment..."
VENV="$(getvar "${ENV_PREFIX}_VENV")"; [ -n "$VENV" ] || VENV="$ROOT_DIR/runtime/venv"
VPY="$VENV/bin/python"                  # always call the venv python directly
say "  venv path: $VENV"
if [ "$RESET_VENV" = "1" ] && [ -d "$VENV" ]; then say "  --reset-venv: removing the old venv..."; rm -rf "$VENV"; fi
if [ -d "$VENV" ]; then
  # A venv breaks when its Python is upgraded or removed.
  if [ ! -x "$VPY" ] || ! py_ok "$VPY" || ! "$VPY" -m pip --version >/dev/null 2>&1; then
    say "  Rebuilding venv (its Python is missing or too old)..."
    rm -rf "$VENV"
  else
    say "  Existing venv OK: $("$VPY" --version 2>&1)"
  fi
fi
if [ ! -d "$VENV" ]; then
  say "  Creating new venv..."
  mkdir -p "$(dirname "$VENV")"
  "$PYTHON" -m venv "$VENV" || die "Could not create the virtual environment. On Debian/Ubuntu: sudo apt install python3-venv"
fi
export VIRTUAL_ENV="$VENV" PATH="$VENV/bin:$PATH"     # same effect as `source activate`, for tools the app starts
say "  Active Python: $("$VPY" --version 2>&1) at $VPY"

# ── 4. Dependencies ──────────────────────────────────────────────────────────
blank; say "[4/6] Installing / verifying dependencies..."
REQ="$ROOT_DIR/requirements.txt"
[ -f "$REQ" ] || die "requirements.txt not found in $ROOT_DIR"
STAMP="$VENV/.req_stamp"
SIG="$("$VPY" - "$REQ" <<'PY'
import hashlib, sys
print(sys.version.split()[0] + "-" + hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()[:16])
PY
)"
deps_import_ok() {
  # shellcheck disable=SC2086
  "$VPY" -c "import importlib, sys; [importlib.import_module(m) for m in sys.argv[1:]]" $CHECK_MODULES >/dev/null 2>&1
}
is_online() {
  [ "$(getvar "${ENV_PREFIX}_OFFLINE")" = "1" ] && return 1
  "$VPY" -c "import socket; socket.create_connection(('pypi.org', 443), 4).close()" >/dev/null 2>&1
}
http_ok() {     # http_ok URL [timeout-seconds]: 0 if the URL answers with a success status
  "$VPY" -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=float(sys.argv[2]))" "$1" "${2:-2}" >/dev/null 2>&1
}
server_up() {   # server_up URL: 0 if anything answers (even an error page)
  "$VPY" -c "import sys, urllib.request, urllib.error
try:
    urllib.request.urlopen(sys.argv[1], timeout=1)
except urllib.error.HTTPError:
    pass
except Exception:
    sys.exit(1)" "$1" >/dev/null 2>&1
}
if [ "$(cat "$STAMP" 2>/dev/null || true)" = "$SIG" ] && deps_import_ok; then
  ok "requirements.txt satisfied (unchanged since the last install) — skipping pip."
elif is_online; then
  say "  Internet detected — installing requirements.txt (the first run can take a few minutes)..."
  PIP_LOG="$(mktemp)"
  "$VPY" -m pip install --quiet --disable-pip-version-check --upgrade pip >/dev/null 2>&1 || true
  if "$VPY" -m pip install --disable-pip-version-check --prefer-binary --timeout 20 --retries 2 \
        -r "$REQ" >"$PIP_LOG" 2>&1; then
    grep -E '^(Collecting|Successfully installed)' "$PIP_LOG" | cut -c1-110 | sed "s|^|$LOG_PREFIX     ↳ |" || true
    rm -f "$PIP_LOG"
  else
    tail -n 40 "$PIP_LOG" | sed "s|^|$LOG_PREFIX     |"
    rm -f "$PIP_LOG"
    die "pip install failed (see the output above). Fix the cause, then run ./start.sh again — it continues where it stopped."
  fi
  deps_import_ok || die "Packages installed but could not be imported ($CHECK_MODULES). Run ./start.sh --reset-venv"
  printf '%s' "$SIG" > "$STAMP"
  "$VPY" -m pip freeze > "$ROOT_DIR/runtime/freeze.txt" 2>/dev/null || true
  ok "Dependencies installed (exact versions saved in runtime/freeze.txt)."
else
  if deps_import_ok; then
    warn "Offline — skipping dependency install; using the packages already in the venv."
    note "Run once with internet access after changing requirements.txt."
  else
    die "No internet connection and the dependencies are not installed yet. Connect once and run ./start.sh again."
  fi
fi

# ── 5. Optional features & environment checks ────────────────────────────────
blank; say "[5/6] Optional features and environment checks..."
# Optional features never stop the app: report what is (not) available and how to enable it.
# (An app's own required downloads, e.g. models, may stop here with a clear message.)
ok "Database: ${TT_DB_PATH:-$ROOT_DIR/data/database/timetracker.db}"
ok "Invoices are saved in: $ROOT_DIR/data/invoices"

# GitHub update: the repository comes from TT_GITHUB_REPO, the git "origin" remote, or Settings.
# updater.py prints human lines plus a final "RESULT:<code>" line (it never stops the launcher).
say "  GitHub update check..."
if [ "$NO_UPDATE" = "1" ]; then
  note "Skipped (--no-update)."
else
  UPD_MODE="auto"; [ "$DRY_RUN" != "1" ] || UPD_MODE="check"     # --check only looks, it never installs
  UPD_OUT="$("$VPY" "$ROOT_DIR/app/backend/updater.py" "$UPD_MODE" 2>&1 || true)"
  UPD_RESULT=""
  while IFS= read -r line; do
    case "$line" in
      RESULT:*) UPD_RESULT="${line#RESULT:}" ;;
      '') ;;
      *) say "$line" ;;
    esac
  done <<UPD_EOF
$UPD_OUT
UPD_EOF
  case "$UPD_RESULT" in
    updated)   ok "Update installed. Restarting $APP_NAME with the new version..."; blank
               exec env TT_JUST_UPDATED=1 "$SELF" "$@" ;;
    available) warn "An update is available (not installed because of --check)." ;;
    current)   ok "No update needed." ;;
    error)     warn "The update did not run (the app starts as it is)." ;;
    *)         note "Updates: $UPD_RESULT" ;;
  esac
fi

# ── 6. Start ─────────────────────────────────────────────────────────────────
blank; say "[6/6] Starting $APP_NAME..."
HOST="127.0.0.1"
PORT="${AK_PORT:-}"                                  # set by the AK App Launcher
[ -n "$PORT" ] || PORT="$(getvar "$PORT_VAR")"
[ -n "$PORT" ] || PORT="$DEFAULT_PORT"
case "$PORT" in ''|*[!0-9]*) die "$PORT_VAR (or AK_PORT) must be a number, got: '$PORT'" ;; esac
export "$PORT_VAR=$PORT"                              # apps that read their own port variable pick it up
CHECK_HOST="$HOST"; if [ "$HOST" = "0.0.0.0" ]; then CHECK_HOST="127.0.0.1"; fi
if "$VPY" -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); r = s.connect_ex((sys.argv[1], int(sys.argv[2]))); s.close(); sys.exit(0 if r == 0 else 1)" "$CHECK_HOST" "$PORT"; then
  die "Port $PORT is already in use — is another copy of $APP_NAME running? Stop it, or use: ./start.sh $PORT_VAR=$((PORT + 1))"
fi
SHOW_HOST="$CHECK_HOST"
if [ "$HOST" = "0.0.0.0" ]; then
  SHOW_HOST="$("$VPY" -c "import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('10.255.255.255', 1)); print(s.getsockname()[0])" 2>/dev/null || echo "YOUR-IP")"
fi
URL="http://$SHOW_HOST:$PORT"

if [ "$DRY_RUN" = "1" ]; then
  blank; say "$RULE"; say " --check finished: environment is ready. The app was NOT started."; say "$RULE"
  sleep 0.3; exit 0
fi

blank
say "$RULE"
say " Open: $URL"
say " Startup log: runtime/logs/start.log"
say " Press Ctrl-C to stop."
say "$RULE"
blank

trap - ERR
cd "$ROOT_DIR"
exec "$VPY" -m uvicorn main:app --app-dir app/backend --host "$HOST" --port "$PORT"
