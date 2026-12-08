# Time Tracker

Small self-hosted time tracker for client projects. FastAPI + SQLite + vanilla JS, no build step.

## Run
```
./start.sh            # macOS / Linux, http://127.0.0.1:8432  (override with TT_PORT=...)
start.bat             # Windows, same stages and messages
./start.sh --check    # run every setup step, then stop without starting the app
```
On Windows the first start also creates `Time Tracker.lnk` with the app icon; copy it to the Desktop or pin it to the taskbar.

First start creates `runtime/venv` and installs the dependencies. Options (both launchers): `--check`, `--no-browser`, `--reset-venv`, `--no-update`, `KEY=VALUE`. On Windows write the pair in quotes in PowerShell: `.\start.bat "TT_PORT=9000"`. Python 3.10+ is required (`winget install Python.Python.3.12` on Windows).

## Install from GitHub in one line
```
# macOS / Linux, with git (recommended: updates then use git pull)
git clone https://github.com/artiomist/Time-Tracker.git && cd Time-Tracker && ./start.sh

# macOS / Linux, without git
curl -L https://github.com/artiomist/Time-Tracker/archive/HEAD.tar.gz | tar xz && cd Time-Tracker-* && ./start.sh

# Windows (PowerShell), with git
git clone https://github.com/artiomist/Time-Tracker.git; cd Time-Tracker; .\start.bat
```
Private repository: `gh repo clone artiomist/Time-Tracker` (GitHub CLI) or a clone URL with your token, and set `TT_GITHUB_TOKEN` for updates. `start.sh` creates the venv and installs the dependencies itself. When you first push, run `git update-index --chmod=+x start.sh` so the script stays executable.

This project: https://github.com/artiomist/Time-Tracker (also the default update source).

## Updates
On every start the launcher looks at `VERSION.md` on the repository's default branch. If it is higher, it installs the update (`git pull --ff-only` in a clone; otherwise it downloads the branch zip, saves the old files in `runtime/backups/` and copies the new ones over, never touching `data/`) and restarts itself. The repository is read from `TT_GITHUB_REPO`, else the git `origin` remote, else **Settings > GitHub repository**, else the built-in default `artiomist/Time-Tracker` (its link is shown in Settings). **Settings** also has *Check now* and *Update and restart* (the header shows a green badge when an update is waiting). Turn it off with `--no-update` or `TT_AUTO_UPDATE=0`. Release a new version by bumping `VERSION.md` and pushing.

Before every update a copy of the database is saved to `runtime/backups/db-before-update-*.db` (the 5 newest are kept), and the update is cancelled if that copy fails.

## Use
- **Companies & Projects** tab: create companies, add projects (optional hourly rate), archive/rename/delete.
- **Tracker** tab: pick a project, optionally type what you're doing, press **Start / Stop**. Starting a new timer stops the running one. The timer is stored in the database, so closing the window does not lose it.
- The timer stops by itself when nobody touched the keyboard or mouse for 5 minutes (it ends at the last activity, so the idle time is not billed). Change the limit with `./start.sh TT_IDLE_MINUTES=10`, or `TT_IDLE_MINUTES=0` to turn it off. Works on macOS and Windows, and on Linux when `xprintidle` is installed. When you come back the page asks whether to keep that time (resume) or leave it out.
- **Ctrl+Enter** (**Cmd+Enter** on a Mac) starts or stops the timer from anywhere in the page, also while typing the comment.
- Tick **Stop on sleep** (Settings, off by default) to also end the timer when the Mac goes to sleep; it ends at the moment the Mac fell asleep. The page says why a timer stopped.
- **Resume** (play icon on the last row): for 15 minutes after the last entry ended, it reopens that entry and the timer keeps running on the same row. The gap between the stop and the resume counts as time worked. Not offered for invoiced entries.
- Forgot to start? **+ Add entry** (or the pencil icon on any row) to set date, start, end, comment. A new entry's end must be later than its start.
- **Settings** (gear icon, top right): rounding *up* to the next 15 min (default) or *nearest* 15 min (changing it re-rounds entries not yet marked invoiced), **Stop on sleep**, and the time format (24-hour by default, or AM/PM).
- **Search box** (Tracker, filter row): type to narrow the list by date, company, project, comment or time; totals and *Export as invoice* follow what is visible. **Group by date** (checkbox, remembered) groups each day's entries per project with a summary row; off shows the plain list.
- When a day has two or more entries for the same project, a greyed summary row above them shows the summed actual and rounded time and the comments joined. It is only a display grouping: totals, CSV and the database are unchanged.
- **Reset filters** (orange) clears every filter and only shows while one is on. The Invoices tab has the same *Reset filter* button when its status filter is not *All invoices*.
- With a project selected, a notice tells you when some of the shown entries are already invoiced and will not be part of a new invoice.
- Tick **Inv.** by hand for an entry you invoiced elsewhere; entries exported by the app are locked to their invoice. **Paid** records that the client paid.

## Invoices
1. **Invoices > Invoice settings**: your name, address, website, email, phone (digits only, shown as `(123) 456-7890`), currency (CAD by default), **Add TPS/TVQ for Quebec** in its own panel (off by default; adds TPS 5% and TVQ 9.975% lines under a SUB-TOTAL (SOUS-TOTAL in French) and a final TOTAL; without taxes the single row is TOTAL, with your TPS and TVQ numbers printed next to them when filled in) and the texts printed on the invoice (in English and in French). **Invoices > Invoice Numbering** (or the first export) asks for prefix, digits and the first number.
2. **Companies & Projects > edit company**: contact person, address and invoice language of the client. A project may override contact and address. The project needs an hourly rate.
3. **Tracker**: filter on one company and one project (and dates if you like). **Export as invoice (N)** takes the visible entries that are not invoiced yet, one line per date with the rounded time, and creates the Excel and/or PDF in `data/invoices/`. If the visible entries span several companies or projects, a popup asks you to select just one. Turn on **Settings > Invoice several projects at once** to let one invoice cover several projects of one company (one line per date and project, each at its own rate).
4. **Invoices** tab: the **Excel** / **PDF** links show the file in Finder / Explorer (a missing file is created first; an existing one is never replaced, so your edits to the Excel file are safe), tick **Paid** (edit the paid date), or delete an invoice to release its entries. Invoice numbers are unique, always go up and are never reused. After the first setup the **Invoice Numbering** dialog is locked to keep the numbering consistent; untick *Locked* (and confirm) to change it. A new format is refused if it would produce a number an existing invoice already has.
PDF text uses a system Unicode font when one is found (Arial, DejaVu...), otherwise Helvetica, which covers French and other Western European names.
- **Export CSV** writes the filtered entries to `data/exports/` and reveals the file in Finder.

## Database
`data/database/timetracker.db` (SQLite). For invoices query the view:
```sql
SELECT * FROM invoice_view WHERE company_name = 'Acme' AND invoiced = 0 ORDER BY date;
-- columns: entry_id, company_name, project_name, date, start_time, end_time,
--          actual_minutes, rounded_minutes, rounded_hours, hourly_rate, amount, comment,
--          invoiced, invoiced_on, invoice_number, paid, paid_on
```

## Things to know

* Security: the app has no login. It listens on `127.0.0.1` only (the launchers fix this) and refuses requests with a domain-name `Host` and cross-site data-changing requests. Open it at `http://127.0.0.1:<port>` or `localhost`; other names need `TT_ALLOWED_HOSTS`. Never bind it to `0.0.0.0` on a network you do not trust.
* Entries on an exported invoice are locked (project, date, times, delete); delete the invoice to release them.
* Tests: `python -m unittest discover -s tests -v` (the API tests need `pip install httpx`).
* Excel totals: they are formulas, so a previewer that doesn't calculate (such as Quick Look) may show them blank. Excel and LibreOffice are fine, and the PDF always shows them.
* Updates need `VERSION.md`: the repository must have `VERSION.md` in its root and you bump it for each release. Updating a git clone uses `git pull`; a repo with local changes will warn and skip.
* Windows log: `start.bat` logs the startup steps to `runtime\logs\start.log`, but not the app's own output the way `start.sh` does.

## Launcher
Command `./start.sh`, port 8432 (the launcher passes `AK_PORT` and `AK_LAUNCHER=1`), icon `app/frontend/static/icons/favicon.svg`.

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
