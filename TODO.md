# TODO

Reviewed in 0.11.0 and left for later (none of it loses data today).

- **Split `main.py`** (about 1,200 lines): move the invoice and settings helpers (`load_profile`, `numbering`, `create_invoice`, `render_invoice`) into their own modules, and the update routes into one.
- **Timer longer than a day**: an entry keeps the date it started on and its duration is exact (full date-time difference), but editing its start or end later recomputes it as at most one midnight. A forgotten timer shows up as a huge entry; idle/sleep auto-stop is the guard. Option: ask on Stop when the run is over 12 hours.
- **Daylight-saving change**: times are stored as local wall-clock, so an entry that spans the clock change is an hour off. Fixing it means storing UTC offsets; not worth it for a single user in one time zone.
- **Update integrity**: the zip comes from GitHub over HTTPS without a checksum or signature (the source is trusted). Option: verify a signed tag or a published SHA-256.
- **Removed files** in a new release are not deleted from an old install (the update only copies files over).
- **More tests**: invoice numbering collisions (`put_numbering` look-ahead), multi-project invoices, rounding re-run after changing the setting.
- **Windows**: idle detection and the `start.bat` update block were written without a Windows machine to try them on; check them once.

Not a problem (reviewed): path traversal in file names (`safe_name`), SQL injection (all queries are parameterized; the only f-strings use fixed column names), XSS (text is always inserted with `createTextNode`), the server only listens on 127.0.0.1, temp files (`mktemp` / `%TEMP%` per user), `extractall` (Python strips `..` itself, and the archive is now checked too).
