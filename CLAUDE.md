# CLAUDE.md: Time Tracker

Self-hosted, local-only time tracker. Port 8432.

## Stack and conventions
- FastAPI single process, raw `sqlite3` (no ORM), one vanilla JS page. No npm, no build step.
- Run with `./start.sh` (uvicorn, `--app-dir app/backend`).
- Do not create empty folders or unnecessary files. `data/` and `runtime/` are created at runtime and git-ignored.
- Bump `VERSION.md` and add a `CHANGELOG.md` entry for every change.

## Layout
- `app/backend/main.py`: all API routes, rounding logic. `db.py`: schema, connection (`db_conn()` context manager).
- `app/frontend/static/`: `index.html`, `app.js`, `style.css`.
- `data/database/timetracker.db`, `data/exports/*.csv`: user data.

## Data model
`companies` → `projects` (hourly_rate optional) → `entries` (date, start/end local time, duration_seconds, rounded_minutes, comment, invoiced). `end_time IS NULL` = running; a unique partial index allows only one. `invoice_view` is the flat view for invoicing.

## Rules
- `rounded_minutes` is stored per entry (multiple of 15). Mode `up` = ceil, `nearest` = round, minimum 15. Changing the mode re-rounds only non-invoiced entries.
- Times are local wall-clock; an end earlier than the start means the session crossed midnight.
- Companies/projects with entries cannot be deleted (archive instead).
- Auto-stop lives in a background thread in `main.py` (`watch_loop`, started by the FastAPI lifespan): a wall-clock gap > 30 s between 5 s checks = the computer slept, and only when the `stop_on_sleep` setting is on (default off, header checkbox) the timer ends at the previous check; macOS idle time (`ioreg` `HIDIdleTime`) >= `TT_IDLE_MINUTES` (default 5, 0 = off) ends it at the last input. `stop_running(at=...)` never ends an entry before its start. The reason is kept in memory only (`last_auto_stop`, returned by `/api/state`).
- Resume: only the most recent entry (newest date + start), finished, not invoiced, ended < 15 min ago (`RESUME_WINDOW`), with no timer running. `POST /api/entries/{id}/resume` clears `end_time`/`duration_seconds`/`rounded_minutes` on that same row; `/api/state` returns `resumable` with the seconds left.
- The version shown in the header comes from `VERSION.md` via `GET /api/settings`.
- Settings (rounding, `stop_on_sleep`, `time_format` = `24h`|`12h`, default 24h) live in the `settings` table and are edited in the gear popup. Times are always stored and sent as 24h `HH:MM`; `time_format` only changes display and the text time fields in the entry dialog (`fmtTime`, `parseTimeInput` in `app.js`).
- The date/project summary rows in the entries table are built in `groupRows()` on the client from the already-filtered list. They are display only: never feed them to totals, export or the API.
