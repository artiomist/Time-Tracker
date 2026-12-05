# Time Tracker

Small self-hosted time tracker for client projects. FastAPI + SQLite + vanilla JS, no build step.

## Run
```
./start.sh            # http://127.0.0.1:8430  (override with PORT=...)
```
First start creates `runtime/venv` and installs the dependencies.

## Use
- **Companies & Projects** tab: create companies, add projects (optional hourly rate), archive/rename/delete.
- **Tracker** tab: pick a project, optionally type what you're doing, press **Start / Stop**. Starting a new timer stops the running one. The timer is stored in the database, so closing the window does not lose it.
- Forgot to start? **+ Add entry** (or **Edit** on any row) to set date, start, end, comment.
- Rounding (header): *up* to the next 15 min (default) or *nearest* 15 min. Changing it re-rounds entries not yet marked invoiced.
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
Command: `<path>/Time-Tracker/start.sh`, URL `http://127.0.0.1:8430`.
