# Changelog

## 0.11.0
**Invoices**
- With **Add TPS/TVQ** on, the row under the lines is now **SUB-TOTAL** (**SOUS-TOTAL** in French) and the last row is **TOTAL** (it was GRAND TOTAL / TOTAL GÉNÉRAL), in the Excel file, the PDF and the export preview. Without taxes the row stays **TOTAL**, as before. The label follows the invoice language, and old invoices (rendered from their saved snapshot) change the same way.

**Timer**
- **Keyboard shortcut**: Ctrl+Enter (Cmd+Enter on a Mac) starts or stops the timer, also while typing the comment. It is ignored while a dialog is open. The Start/Stop button shows it as a tooltip, and Settings mentions it.
- **Idle prompt**: after an automatic stop (no keyboard/mouse for `TT_IDLE_MINUTES`, or sleep with *Stop on sleep*) the page asks, once, when you come back: *Keep N min and resume* (the timer continues on the same entry, so the time away is counted) or *Leave it out*. Resuming after an automatic stop works however long you were away, as long as it is still the last entry and not invoiced. Nothing changes if you ignore it: the timer stays stopped at the last activity, as before.
- **Idle detection now also works on Windows** (`GetLastInputInfo`) and on Linux when the `xprintidle` tool is installed; before it was macOS only. Untested on real Windows/Linux machines: if it misbehaves, `TT_IDLE_MINUTES=0` turns it off.
- Start / stop / resume / auto-stop now take the database write lock first (`BEGIN IMMEDIATE`), so the menu-bar launcher and the browser can no longer race each other into a `500` (two timers started at the same moment).

**Safety**
- **Cross-site protection**: the server refuses requests whose `Host` is a domain name (DNS rebinding) and data-changing requests that come from another website (CSRF). Open the app at `http://127.0.0.1:<port>` or `localhost`; any IP address works; add other names with `TT_ALLOWED_HOSTS=name1,name2`. Also added `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options` and `Referrer-Policy` headers.
- **Excel formula injection**: a comment, company or project name starting with `=` is kept as text in the invoice Excel file, and gets a leading apostrophe in the CSV export (before, Excel could have run it as a formula).
- **Entries on an invoice are frozen**: their project, date and times can no longer be edited and they cannot be deleted (only the comment and *Paid* can change), so an invoice and its entries can no longer disagree. The Edit dialog explains it and the trash icon is hidden. Delete the invoice to release them.
- **Hourly rate** must be a number from 0 to 100000 (negative, NaN and absurd values are refused).
- **Database backup before every update** (zip or git): `runtime/backups/db-before-update-v<version>-<date>.db`, the 5 newest are kept; an update is cancelled if the backup fails. The downloaded update archive is checked for `..` / absolute paths before extraction.
- **Offline banner**: a red bar appears when the page cannot reach the server (stopped or restarting) and disappears by itself; a running timer is kept by the server, so no time is lost.
- Windows: *Show in Explorer* passes the path as its own argument (paths with commas or accents); `start.bat` keeps everything after the updater in one block, because an update can replace `start.bat` while it is running and cmd reads batch files piece by piece.
- `requirements.txt` has version ranges (next major excluded) instead of bare names.

**Developer**
- `tests/test_core.py` (`python -m unittest discover -s tests -v`): rounding, midnight spans, money, tax lines and labels, formula injection, the request guard, the updater checks and a full API flow (the API part needs `pip install httpx`).
- `TODO.md`: what was reviewed and left for later.

## 0.10.1
- **Invoice settings > new panel "TPS / TVQ (Quebec taxes)"** (between General and Texts). The *Add TPS/TVQ for Quebec* checkbox moved there from General, followed by two new text boxes, **TPS number** and **TVQ number**. The boxes are editable only while the checkbox is on; what you typed is kept when it is off.
- **Tax numbers on the invoice**: when a number is filled in, its tax line reads `TPS 5% (123456789123456)` / `TVQ 9.975% (…)` (`TVQ 9,975 % (…)` in French), in the Excel file, the PDF and the *Export as invoice* preview. In that case the rate is part of the label (the Rate column stays empty on that line and the Excel formula carries the rate). A tax with no number prints exactly as before (label, rate column, amount). Numbers are saved with the invoice, so later changes to the settings do not alter old invoices. Up to 40 characters, one line (`422` otherwise).
## 0.10.0
- **Invoice settings > General > Add TPS/TVQ for Quebec** (unchecked by default; the choice is saved with the invoice settings). When on, new invoices get a **TPS 5%** line and a **TVQ 9.975%** line directly under TOTAL, then a **GRAND TOTAL** (TOTAL GÉNÉRAL in French) that adds the two taxes to the subtotal. Both taxes are computed on the subtotal and rounded to the cent. In the Excel file the rates sit in the Rate column and the amounts and grand total are formulas, so they follow any edit. The *Export as invoice* preview shows the taxes too. The amount in the Invoices tab (and the Paid / Unpaid totals) is the grand total. Invoices made before, or with the box off, are unchanged; the setting is read when the invoice is created and stored in its snapshot.
- **Invoices tab > Files (Excel / PDF)** no longer download a copy. Clicking opens Finder / Explorer on the file (on Linux: its folder). If the file does not exist it is created first from the invoice snapshot. An existing file is **never** replaced, so edits you made to the Excel file are safe. New `POST /api/invoices/{id}/file/{xlsx|pdf}/open`; the old `GET .../file/{fmt}` download still exists.
- **Tracker warning**: with a project selected (and *All entries* in the invoiced filter), a notice says how many of the shown entries are already invoiced and will not be part of a new invoice.
- **Invoice settings validation**: the phone field accepts digits only (letters, commas, dashes, brackets and spaces are ignored) and shows `(123) 456-7890` as you type; a leading country code 1 is dropped; 10 digits are required to save. The email must look like `name@example.com`. The server checks and normalizes both (`422` on bad input).
- **Currency defaults to CAD** (an empty currency now becomes CAD and is stored in upper case).
- **start.bat** creates `Time Tracker.lnk` (once, git-ignored) with the app icon (`icons/app.ico`, 16 to 256 px); a `.bat` file cannot carry an icon itself. Copy the shortcut to the Desktop or pin it. Windows only; `start.sh` is unchanged.

## 0.9.0
- **First-run setup guide**: on the first launch (an empty database) a floating orange popup (same orange as *Reset filters*) leads you through the setup, one step at a time, pointing at the next thing to click: *Invoice settings* (your company), then *Invoice Numbering* (both on the Invoices tab; the popup moves on when you close the window), then the *Companies & Projects* tab for *New company name* + *Add company*, then the project name and rate + *Add project*, and finally the Tracker tab asking you to press *Start*. The popup hides while a dialog is open and has a *Skip the setup guide* link. It is stored as the `onboarding_done` setting, so it never returns; databases that already have entries or invoices never see it. If the page is reloaded mid-way it resumes at the first step that is still missing.
- The **Numbering** button and dialog are now called **Invoice Numbering**.
- README: the one-line install commands now use `https://github.com/artiomist/Time-Tracker` instead of `OWNER/REPO`.

## 0.8.0
- **Settings > GitHub**: shows the repository link (https://github.com/artiomist/Time-Tracker). It is also the built-in default for updates, used when no `TT_GITHUB_REPO`, git remote or Settings value exists.
- **.gitignore**: `/_versions/` added.
- **Bug fix:** *Reset filters* (and the invoice button) were always visible because a button style overrode the `hidden` attribute. Hidden elements are now really hidden: *Reset filters* only shows while a filter is changed.
- **Export as invoice** is always visible. When the visible entries are not valid for one invoice (more than one company, or more than one project) an info popup asks you to select only one company and one project; another popup explains when there is nothing to invoice or a rate is missing.
- **Add entry**: the end time must be later than the start time (checked in the dialog and by the server, `422`). Editing an existing entry still allows a session that crossed midnight.
- New setting **Invoice several projects at once** (Settings > General, off by default). One invoice may then cover several projects of one company: one line per date and project, each at its own rate, descriptions prefixed with the project name, the Invoices tab shows `P1 + P2`. An invoice never mixes companies. `POST /api/invoices` no longer needs `project_id` (the entries decide).
- **Numbering lock**: after the first setup the Numbering dialog is locked (fields disabled, *Locked* checkbox at the bottom with an explanation). Unchecking it asks for confirmation because it can break the numbering; saving locks it again. The server refuses changes unless `unlock` is sent. Databases from older versions start locked.
- **Unique numbers**: saving the numbering also checks the next 1000 numbers of the new format against the existing invoices and refuses a clash (possible after changing the prefix or digits). The next number shown and used skips any number already taken.
- **Invoices tab**: a *Reset filter* button appears when the status filter is not *All invoices*.
- README: removed the duplicate GitHub install section.

## 0.7.1
- Settings and Invoice settings: each panel's title now sits above the panel, not inside it.
- **Bug fix:** the English / Français tabs in Invoice settings did not switch. There is now one set of fields (comments, payment instructions, questions / contact, closing line) shown once; switching the tab swaps their contents to that language, and both languages are kept and saved together.
- Tracker: new **Group by date** checkbox (remembered in the browser). Off shows the plain list; on groups each day's entries per project under a summary row (a single entry stays as it is). Totals are the same either way.
- Tracker: new **search box** that narrows the list by typing (date, company, project, comment, time). Totals and *Export as invoice* use the visible entries. It counts as a filter for *Reset filters*.
- Tracker: the filters are on their own row; the buttons (Export as invoice, Add entry, Export CSV) and Group by date are on a second row.
- Buttons, drop-downs and text/date fields now share one height (34 px).
- README: added "Things to know" and "One-line install from GitHub".

## 0.7.0
- **Settings** popup: the categories are now separate darker panels with rounded corners (General, GitHub) with a divider line and space between them. **Check now** (and Update and restart) moved into the GitHub panel; Close stands alone at the bottom.
- **Invoice settings**: From, General and Texts each sit in a darker rounded panel. The texts have **English / Français tabs** (the default invoice language opens first); switching shows that language's four text fields, and both languages are saved together.
- Colors: orange (Reset filters, notices) is now `#edad2f`; danger (Stop, delete, errors) is `#ed2f6f`, in light and dark mode.
- Icons moved to `app/frontend/static/icons/` (`index.html` and the launcher icon path in the README updated).

## 0.6.0
- **Bug fix:** the Company and Project filters in the Tracker tab were empty (the option lists were handed to `replaceChildren` as an array, which turned them into text). They list the companies and projects again.
- **Reset filters** button (orange) next to the filters; it only appears while a filter is on.
- The active tab is now blue.
- **Paid** checkbox in the Tracker table. New entry columns `paid`, `invoiced_on`, `paid_on`, `invoice_id`; the tracker shows the checkboxes (hover for the date). Old databases are migrated automatically on start.
- **Invoices tab** lists every exported invoice: number, client, invoice date, date prepared (invoiced on), hours, amount, paid checkbox with an editable paid date, Excel / PDF downloads, delete. Paying an invoice marks its entries paid and the other way round (an invoice is paid when all its entries are). Deleting an invoice releases its entries; its number is never reused.
- **Export as invoice** (Tracker tab): appears when a project is selected in the filters. It takes the visible, finished entries that are not invoiced yet, makes one line per date (comments joined with "; ", rounded time, project rate), numbers the invoice and writes `data/invoices/<number>_<company>.xlsx` and/or `.pdf` (revealed in Finder / Explorer). The entries are marked invoiced.
- **Invoice numbering** lives in the database (`invoices.seq` unique, `invoice_last_seq` setting). The first export asks for the format: prefix, minimum digits and the first number. Later changes can only go higher than the last invoice.
- **Invoice builder**: your details (name, tagline, address, website, email, phone, currency) and four texts per language (comments, payment instructions, contact line, closing line) are set once in Invoices > Invoice settings. The client's contact person, address and invoice language are set on the company (Companies & Projects > edit); a project can override contact and address. English and French labels, Excel (with formulas for line amounts and totals) and PDF output. Nothing from the sample invoice is hardcoded. Each invoice keeps a snapshot, so files can always be regenerated identically.
- **GitHub updates**: `updater.py` finds the repository (`TT_GITHUB_REPO`, the git `origin` remote, or Settings > GitHub repository), compares `VERSION.md` with the default branch, and on start downloads the update (`git pull` for a clone, otherwise the branch zip, with a backup in `runtime/backups/`; `data/` is never touched) and restarts the launcher. Settings shows the status with **Check now** / **Update and restart**, and the header shows a badge when an update exists. `--no-update`, `TT_AUTO_UPDATE=0`, `TT_OFFLINE=1`, `TT_GITHUB_TOKEN` (private repository).
- **Windows**: new `start.bat` with the same stages, messages and options as `start.sh` (`--check`, `--no-browser`, `--reset-venv`, `--no-update`, `KEY=VALUE`). `.gitattributes` keeps `start.sh` on LF and `start.bat` on CRLF.
- New dependencies: `openpyxl`, `reportlab` (added to `requirements.txt`; the launchers install them).
- CSV export gains the `Invoice` and `Paid` columns; `invoice_view` gains `invoiced_on`, `invoice_number`, `paid`, `paid_on`.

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
