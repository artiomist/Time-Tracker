# Changelog

## 0.3.1
- Updated icon set: new `favicon.svg` (also the launcher icon), plus `favicon.ico`, `favicon-32.png`, `apple-touch-icon.png`, `icon-512.png` and `app-icon-128.png` in `app/frontend/static/`; `index.html` links the PNG, ICO and Apple touch icons.
- New `start.sh` (bash launcher with `--check`, `--no-browser`, `--reset-venv`, startup log in `runtime/logs/start.log`). The port setting is now `TT_PORT` (was `PORT`); the AK App Launcher's `AK_PORT` wins over both.
## 0.3.0
- New icon (`favicon.svg`, also the launcher icon).
- Auto-stop when the computer goes to sleep: the timer ends at the last moment the computer was awake.
- Auto-stop when the computer is left alone (no keyboard/mouse input) for 5 minutes: the timer ends at the last input, so the idle time is not counted. Change with `TT_IDLE_MINUTES` (`0` turns the idle check off). Idle detection is macOS only; sleep detection works everywhere.
- The Tracker tab shows why the timer stopped (e.g. "Stopped automatically at 14:32: the computer went to sleep"). `GET /api/state` returns it as `auto_stopped`.

## 0.2.0
- `start.sh` rewritten to the staged launcher format (Python 3.10+ detection, venv rebuild, dependency stamp, `KEY=VALUE` arguments). Default port is now 8432.
- Added `favicon.svg` (also used as the launcher icon).
- Added `GET /api/menu` (running timer + projects, most recently used first) so the launcher can start/stop tracking from the menu bar.

## 0.1.0
- First version: companies/projects, start/stop timer, manual entries, 15-minute rounding (up or nearest), per-entry comment, invoiced flag, CSV export, `invoice_view` in SQLite.
