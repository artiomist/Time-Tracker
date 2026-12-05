#!/bin/sh
# Time Tracker - launcher. Works on a fresh Mac: finds Python 3.10+, creates runtime/venv, installs the packages (again only when
# requirements.txt or Python changes), then starts the local web server. It ends by exec-ing the server, so closing the
# launcher window (or Ctrl-C) stops it.
#
# Optional environment variables (also as trailing arguments: ./start.sh PORT=8433):
#   PORT        port to listen on            (default: 8432)
#   TT_DB_PATH  full path to the SQLite file (default: data/database/timetracker.db)
#   TT_IDLE_MINUTES  stop the timer after this many minutes without keyboard/mouse input (default: 5, 0 = off)
cd "$(dirname "$0")" || exit 1
ROOT=$(pwd); RT="$ROOT/runtime"; VENV="$RT/venv"; VPY="$VENV/bin/python"
LOG_PREFIX="[TIME-TRACKER]"
say() { printf '%s %s\n' "$LOG_PREFIX" "$*"; }
blank() { printf '\n'; }
die() { printf '\n%s ERROR: %s\n' "$LOG_PREFIX" "$*" >&2; exit 1; }
RULE="════════════════════════════════════════"

for arg in "$@"; do
  case "$arg" in
    *=*) export "${arg?}" ;;
  esac
done
PORT="${PORT:-8432}"

VERSION=$(cat "$ROOT/VERSION.md" 2>/dev/null | tr -d '[:space:]')
[ -n "$VERSION" ] || VERSION="unknown"

say "$RULE"
say " Time Tracker startup"
say " Version : v$VERSION"
say " App dir : $ROOT"
say " Data dir: $ROOT/data"
say " Port    : $PORT"
say " Date    : $(date '+%Y-%m-%d %H:%M:%S')"
say "$RULE"

# ── 1. Python ────────────────────────────────────────────────────────────────
# First Python >= 3.10. /usr/bin/python3 is skipped on purpose: on a fresh Mac it is a stub that pops up the
# "install developer tools" dialog (and the Python behind it is 3.9, too old).
find_python() {
  for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    p=$(command -v "$c" 2>/dev/null) || continue
    [ "$p" = "/usr/bin/python3" ] && continue
    "$p" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)' >/dev/null 2>&1 && { printf '%s' "$p"; return 0; }
  done
  return 1
}

blank
say "[1/4] Locating Python 3.10+..."
PY=$(find_python) || die "Python 3.10 or newer was not found. Install it once, then run ./start.sh again:
  - Homebrew:  brew install python        (Homebrew itself: https://brew.sh)
  - or the macOS installer from https://www.python.org/downloads/macos/"
say "  Found: $("$PY" --version 2>&1) at $PY"

# ── 2. Virtual environment ───────────────────────────────────────────────────
blank
say "[2/4] Virtual environment..."
# a venv whose Python vanished or is too old (e.g. after a Python upgrade) is rebuilt
if [ -e "$VPY" ] && ! "$VPY" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)' >/dev/null 2>&1; then
  say "  Rebuilding venv (its Python changed or vanished)..."; rm -rf "$VENV"
fi
if [ ! -x "$VPY" ]; then
  say "  Creating new venv at $VENV ..."
  mkdir -p "$RT" && "$PY" -m venv "$VENV" || die "could not create the virtual environment in runtime/venv"
else
  say "  Existing venv OK: $("$VPY" --version 2>&1)"
fi
say "  Active Python: $("$VPY" --version 2>&1) at $VPY"

# ── 3. Packages ──────────────────────────────────────────────────────────────
blank
say "[3/4] Installing / verifying dependencies..."
CHECK='import fastapi, uvicorn'
STAMP="$VENV/.req_stamp"
SIG=$("$VPY" -c 'import sys, hashlib; print(sys.version.split()[0] + "-" + hashlib.sha256(open("requirements.txt", "rb").read()).hexdigest()[:16])')
if [ "$(cat "$STAMP" 2>/dev/null)" != "$SIG" ] || ! "$VPY" -c "$CHECK" >/dev/null 2>&1; then
  say "  Installing packages (the first start takes a minute)..."
  "$VPY" -m pip install --disable-pip-version-check --upgrade pip >/dev/null 2>&1
  "$VPY" -m pip install -q --disable-pip-version-check -r requirements.txt \
    || die "package installation failed. Check the internet connection and run ./start.sh again (it continues where it stopped)."
  "$VPY" -c "$CHECK" || die "packages installed but cannot be imported; delete runtime/venv and run ./start.sh again"
  printf '%s' "$SIG" > "$STAMP"
fi
say "  ✅ requirements.txt satisfied."

# ── 4. Start ─────────────────────────────────────────────────────────────────
blank
say "[4/4] Starting Time Tracker..."
blank
say "$RULE"
say " Serving on http://127.0.0.1:$PORT  - press Ctrl-C to stop."
say " Database: ${TT_DB_PATH:-$ROOT/data/database/timetracker.db}"
say "$RULE"
blank
exec "$VPY" -m uvicorn main:app --app-dir app/backend --host 127.0.0.1 --port "$PORT"
