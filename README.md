# Time Tracker

Small self-hosted time tracker for client projects. FastAPI + SQLite + vanilla JS, no build step.

## Run
```
./start.sh            # http://127.0.0.1:8432  (override with TT_PORT=...)
./start.sh --check    # run every setup step, then stop without starting the app
```
First start creates `runtime/venv` and installs the dependencies.

## Use
- **Companies & Projects** tab: create companies, add projects (optional hourly rate), archive/rename/delete.
- **Tracker** tab: pick a project, optionally type what you're doing, press **Start / Stop**. Starting a new timer stops the running one. The timer is stored in the database, so closing the window does not lose it.
- The timer stops by itself when nobody touched the keyboard or mouse for 5 minutes (it ends at the last activity, so the idle time is not billed). Change the limit with `./start.sh TT_IDLE_MINUTES=10`, or `TT_IDLE_MINUTES=0` to turn it off.
- Tick **Stop on sleep** (Settings, off by default) to also end the timer when the Mac goes to sleep; it ends at the moment the Mac fell asleep. The page says why a timer stopped.
- **Resume** (play icon on the last row): for 15 minutes after the last entry ended, it reopens that entry and the timer keeps running on the same row. The gap between the stop and the resume counts as time worked. Not offered for invoiced entries.
- Forgot to start? **+ Add entry** (or the pencil icon on any row) to set date, start, end, comment.
- **Settings** (gear icon, top right): rounding *up* to the next 15 min (default) or *nearest* 15 min (changing it re-rounds entries not yet marked invoiced), **Stop on sleep**, and the time format (24-hour by default, or AM/PM).
- When a day has two or more entries for the same project, a greyed summary row above them shows the summed actual and rounded time and the comments joined. It is only a display grouping: totals, CSV and the database are unchanged.
- Tick **Inv.** once an entry is on an invoice; filter by "Not invoiced" to build the next one.
- **Export CSV** writes the filtered entries to `data/exports/` and reveals the file in Finder.

## Database
`data/database/timetracker.db` (SQLite). For invoices query the view:
```sql
SELECT * FROM invoice_view WHERE company_name = 'Acme' AND invoiced = 0 ORDER BY date;
-- columns: entry_id, company_name, project_name, date, start_time, end_time,
--          actual_minutes, rounded_minutes, rounded_hours, hourly_rate, amount, comment, invoiced
```

## Launcher
Command `./start.sh`, port 8432 (the launcher passes `AK_PORT` and `AK_LAUNCHER=1`), icon `app/frontend/static/favicon.svg`.

Start/stop from the menu bar. All calls are plain JSON over HTTP:
- `GET  /api/menu` -> `{"running": {...,"elapsed_seconds":N,"company_name","project_name"} | null, "projects": [{"id","label"}]}` (most recently used first)
- `POST /api/timer/start` with `{"project_id": 3}` (stops the running timer first)
- `POST /api/timer/stop`

```python
import requests
BASE = "http://127.0.0.1:8432"
m = requests.get(f"{BASE}/api/menu", timeout=2).json()
# running: show "Stop: <label> (hh:mm)"; else one "Start: <label>" item per project
requests.post(f"{BASE}/api/timer/start", json={"project_id": pid}, timeout=2)
requests.post(f"{BASE}/api/timer/stop", timeout=2)
```
