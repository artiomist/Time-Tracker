# Changelog

## 0.5.0
- New **Settings** popup (gear icon, top bar, right). It now holds **Rounding** and **Stop on sleep** (both moved out of the top bar) and a new **Time format** preference: 24-hour (default) or AM/PM.
- Time format applies to the Start/End columns and to the time fields of the Add/Edit entry dialog. Those fields are now text fields (`HH:MM`, or `h:mm AM/PM` in AM/PM mode) instead of the browser's native time input, which always followed the OS locale and showed AM/PM. Stored times are unchanged (24h). The setting is stored as `time_format` (`24h`/`12h`); `GET/PUT /api/settings` carry it.
- The entries table groups by date: within each day, entries of the same project are kept together, and when there are two or more they are preceded by a greyed summary row (entry count, actual and rounded time summed, "what was done" joined with " · ", repeated comments listed once). Display only: the entries, the totals above the table, the CSV export and `invoice_view` are unchanged.

## 0.4.0
- The top bar shows the app icon and the version number next to the title (`GET /api/settings` now also returns `version`, read from `VERSION.md`).
- New **Stop on sleep** checkbox in the top bar. It is **off by default**: until it is ticked, a sleeping computer no longer ends the running timer (the idle check is separate and unchanged). Stored as the `stop_on_sleep` setting; `GET/PUT /api/settings` carry `stop_on_sleep`, and `PUT` now accepts either field on its own.
- Edit and Delete are icon buttons (entries table, projects, company delete).
- **Resume** button (play icon) on the last entry while it ended less than 15 minutes ago, it is not invoiced and no timer is running. It reopens that same entry, so the timer continues on the same row and the gap counts as time worked. New `POST /api/entries/{id}/resume`; `GET /api/state` returns `resumable` (`entry_id`, `seconds_left`) or `null`.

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
