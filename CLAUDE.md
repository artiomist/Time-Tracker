# CLAUDE.md: Time Tracker

Self-hosted, local-only time tracker. Port 8432.

## Stack and conventions
- FastAPI single process, raw `sqlite3` (no ORM), one vanilla JS page. No npm, no build step.
- Run with `./start.sh` (macOS/Linux) or `start.bat` (Windows); uvicorn, `--app-dir app/backend`. Keep the two launchers in step: same stages, same messages. `.gitattributes` pins LF / CRLF.
- Do not create empty folders or unnecessary files. `data/` and `runtime/` are created at runtime and git-ignored.
- Bump `VERSION.md` and add a `CHANGELOG.md` entry for every change.

## Layout
- `app/backend/main.py`: all API routes, rounding logic. `db.py`: schema, `MIGRATIONS` (columns added after 0.5.0), connection (`db_conn()` context manager). `invoice.py`: Excel/PDF rendering from a snapshot dict. `updater.py`: stdlib-only GitHub updater plus small launcher helpers (`sig`, `online`, `portbusy`).
- `app/frontend/static/`: `index.html`, `app.js`, `style.css`; `icons/` holds the favicon and app icons.
- `data/database/timetracker.db`, `data/exports/*.csv`, `data/invoices/*`: user data.

## Data model
`companies` (bill-to contact/address, invoice language) → `projects` (hourly_rate optional, optional bill-to override) → `entries` (date, start/end local time, duration_seconds, rounded_minutes, comment, invoiced, invoiced_on, paid, paid_on, invoice_id). `invoices` holds one row per export with a JSON `snapshot` the files are rendered from. `end_time IS NULL` = running; a unique partial index allows only one. `invoice_view` is the flat view for invoicing.

## Rules
- `rounded_minutes` is stored per entry (multiple of 15). Mode `up` = ceil, `nearest` = round, minimum 15. Changing the mode re-rounds only non-invoiced entries.
- Times are local wall-clock; an end earlier than the start means the session crossed midnight.
- Companies/projects with entries cannot be deleted (archive instead).
- Auto-stop lives in a background thread in `main.py` (`watch_loop`, started by the FastAPI lifespan): a wall-clock gap > 30 s between 5 s checks = the computer slept, and only when the `stop_on_sleep` setting is on (default off, header checkbox) the timer ends at the previous check; macOS idle time (`ioreg` `HIDIdleTime`) >= `TT_IDLE_MINUTES` (default 5, 0 = off) ends it at the last input. `stop_running(at=...)` never ends an entry before its start. The reason is kept in memory only (`last_auto_stop`, returned by `/api/state`).
- Resume: only the most recent entry (newest date + start), finished, not invoiced, ended < 15 min ago (`RESUME_WINDOW`), with no timer running. `POST /api/entries/{id}/resume` clears `end_time`/`duration_seconds`/`rounded_minutes` on that same row; `/api/state` returns `resumable` with the seconds left.
- The version shown in the header comes from `VERSION.md` via `GET /api/settings`.
- Settings (rounding, `stop_on_sleep`, `time_format` = `24h`|`12h`, default 24h) live in the `settings` table and are edited in the gear popup. Times are always stored and sent as 24h `HH:MM`; `time_format` only changes display and the text time fields in the entry dialog (`fmtTime`, `parseTimeInput` in `app.js`).
- The date/project summary rows in the entries table are built in `groupRows()` on the client from the already-filtered list. They are display only: never feed them to totals, export or the API.
- Invoices: `POST /api/invoices` takes entry ids (client sends the visible, finished, not-invoiced ones), groups them by date (one line per date, rounded minutes, project rate, `Decimal` half-up money), allocates the number inside one `BEGIN IMMEDIATE` transaction (`invoice_last_seq` setting, `invoices.seq` and `number` UNIQUE, numbers never reused) and renders the files before committing, so a render error saves nothing. Entries with an `invoice_id` cannot be un-invoiced one by one; delete the invoice. An invoice is paid when all its entries are paid (`sync_invoice_paid`). Nothing about the issuer or client is hardcoded: it comes from the `invoice_profile` setting and the company/project; only fixed labels live in `invoice.py` (en/fr).
- Updates: `updater.py` (default repo `artiomist/Time-Tracker` as the last fallback) runs from the launchers (`auto`/`check`, last output line `RESULT:<code>`) and from the app (`/api/update`, `/api/update/apply`, restart by `os.execv`; on Windows exit code 75, which `start.bat` answers by starting over). Never overwrite `data/`, `runtime/`, `.git/`.
- Invoice rules (0.8.0): an invoice covers one company; several projects only when the `multi_project_invoice` setting is on (one line per date and project, snapshot `projects` lists their names, `invoices.project_id` is the first one). Numbering is locked after the first setup (`invoice_numbering_locked`, `numbering()['locked']`); `PUT /api/invoices/numbering` needs `unlock: true` once locked, always re-locks, and rejects a format whose next 1000 numbers clash with existing `invoices.number`. `next_free_seq` skips taken numbers. `POST /api/entries` rejects an end time that is not later than the start (the midnight rule applies only to timers and edits).
- Frontend gotcha: the `[hidden]` rule in `style.css` must keep `!important`, otherwise `.btn` display rules show hidden buttons. `formDialog` supports `info`, `validate`, `setup`, `note` fields and `disabled` fields; `infoDialog()` is the OK-only popup.
- Frontend gotcha: `replaceChildren` and `append` take nodes, not arrays: spread them (`...list.map(...)`). `h()` flattens its own children.
- Setup guide (0.9.0): `GUIDE_STEPS` / `guideShow` / `guideNext(done)` in `app.js` drive a floating orange `.guide` popup (steps `profile` > `numbering` > `company` > `project` > `start`). It advances only from the matching hook (closing Invoice settings / Invoice Numbering, a successful Add company / Add project, a started timer), is hidden while `#dlg` is open, and ends through `guideFinish()` which stores the `onboarding_done` setting. `guideInit()` skips it for databases with entries or invoices.
- Invoice settings (0.10.0): the `invoice_profile` JSON also holds `quebec_tax` (bool, default false) and `currency` (empty means `CAD`, upper-cased). With `quebec_tax` on, `create_invoice` adds `taxes` (`[{label: TPS|TVQ, rate, amount}]`) and `grand_total` to the snapshot (rates `TPS_RATE`/`TVQ_RATE` in `main.py`, `Decimal` half-up, both on the subtotal); `invoices.total_amount` then stores the grand total. `invoice.py` draws the lines only when `snap["taxes"]` exists, so old snapshots render as before. `put_profile` validates the email (`EMAIL_RE`) and normalizes the phone with `clean_phone` (`(123) 456-7890`); the page mirrors this with `phoneDigits` / `formatPhone` / `attachPhoneMask` (`mask: 'phone'` on a `formDialog` field).
- Invoice files (0.10.0): the Files links call `POST /api/invoices/{id}/file/{fmt}/open`, which creates a missing file from the snapshot and reveals it, but never overwrites an existing one (users edit the Excel file).
- Windows icon (0.10.0): `start.bat` makes `Time Tracker.lnk` once with `icons/app.ico` (PowerShell `WScript.Shell`; `*.lnk` is git-ignored). There is no `start.sh` equivalent.
