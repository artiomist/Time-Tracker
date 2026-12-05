# Changelog

## 0.2.0
- `start.sh` rewritten to the staged launcher format (Python 3.10+ detection, venv rebuild, dependency stamp, `KEY=VALUE` arguments). Default port is now 8432.
- Added `favicon.svg` (also used as the launcher icon).
- Added `GET /api/menu` (running timer + projects, most recently used first) so the launcher can start/stop tracking from the menu bar.

## 0.1.0
- First version: companies/projects, start/stop timer, manual entries, 15-minute rounding (up or nearest), per-entry comment, invoiced flag, CSV export, `invoice_view` in SQLite.
