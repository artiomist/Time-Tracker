# CLAUDE.md: Time Tracker

Self-hosted, local-only time tracker. Port 8430.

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
