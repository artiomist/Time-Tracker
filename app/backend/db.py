"""SQLite layer: raw sqlite3, no ORM. The DB file is created on first start."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("TT_DB_PATH", ROOT / "data" / "database" / "timetracker.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL UNIQUE,
    archived INTEGER NOT NULL DEFAULT 0,
    invoice_person  TEXT NOT NULL DEFAULT '',  -- "Bill to" contact
    invoice_address TEXT NOT NULL DEFAULT '',  -- "Bill to" address (multi-line)
    language        TEXT NOT NULL DEFAULT ''   -- invoice language: '' = default, 'en' or 'fr'
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    hourly_rate REAL,
    archived    INTEGER NOT NULL DEFAULT 0,
    invoice_person  TEXT NOT NULL DEFAULT '',  -- optional override of the company's contact
    invoice_address TEXT NOT NULL DEFAULT '',  -- optional override of the company's address
    UNIQUE (company_id, name)
);

-- One row per tracked session. end_time IS NULL means the timer is running.
-- Times are local wall-clock time (this is a single-user local app).
CREATE TABLE IF NOT EXISTS entries (
    id               INTEGER PRIMARY KEY,
    project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    date             TEXT NOT NULL,            -- YYYY-MM-DD (day the session started)
    start_time       TEXT NOT NULL,            -- HH:MM:SS
    end_time         TEXT,                     -- HH:MM:SS, NULL while running
    duration_seconds INTEGER,                  -- actual time
    rounded_minutes  INTEGER,                  -- billable time, multiple of 15
    comment          TEXT NOT NULL DEFAULT '',
    invoiced         INTEGER NOT NULL DEFAULT 0,
    paid             INTEGER NOT NULL DEFAULT 0,
    invoiced_on      TEXT,                     -- YYYY-MM-DD, when it was put on an invoice
    paid_on          TEXT,                     -- YYYY-MM-DD
    invoice_id       INTEGER                   -- invoices.id when it was exported as an invoice
);

CREATE INDEX IF NOT EXISTS idx_entries_project_date ON entries (project_id, date);
-- At most one running timer at any time.
CREATE UNIQUE INDEX IF NOT EXISTS one_running_entry ON entries ((1)) WHERE end_time IS NULL;

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- One row per exported invoice. `snapshot` is the JSON the Excel/PDF files are rendered from,
-- so an invoice never changes after the fact. `seq` is the unique, ever-increasing counter.
CREATE TABLE IF NOT EXISTS invoices (
    id           INTEGER PRIMARY KEY,
    seq          INTEGER NOT NULL UNIQUE,
    number       TEXT NOT NULL UNIQUE,
    company_id   INTEGER NOT NULL REFERENCES companies(id) ON DELETE RESTRICT,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    language     TEXT NOT NULL,
    invoice_date TEXT NOT NULL,            -- date printed on the invoice
    invoiced_on  TEXT NOT NULL,            -- date prepared (the day it was exported)
    paid_on      TEXT,                     -- NULL = not paid yet
    total_minutes INTEGER NOT NULL,
    total_amount  REAL NOT NULL,
    snapshot     TEXT NOT NULL
);
"""

VIEWS = """
-- Flat, invoice-ready view: query this directly from any SQLite client.
DROP VIEW IF EXISTS invoice_view;
CREATE VIEW invoice_view AS
SELECT e.id                                              AS entry_id,
       c.name                                            AS company_name,
       p.name                                            AS project_name,
       e.date,
       e.start_time,
       e.end_time,
       ROUND(e.duration_seconds / 60.0, 1)               AS actual_minutes,
       e.rounded_minutes,
       ROUND(e.rounded_minutes / 60.0, 2)                AS rounded_hours,
       p.hourly_rate,
       ROUND(e.rounded_minutes / 60.0 * p.hourly_rate, 2) AS amount,
       e.comment,
       e.invoiced,
       e.invoiced_on,
       i.number                                          AS invoice_number,
       e.paid,
       e.paid_on
FROM entries e
JOIN projects p  ON p.id = e.project_id
JOIN companies c ON c.id = p.company_id
LEFT JOIN invoices i ON i.id = e.invoice_id
WHERE e.end_time IS NOT NULL;
"""


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def db_conn():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def write_conn():
    """Like db_conn(), but takes the write lock first (BEGIN IMMEDIATE): read-then-write flows such as
    stop + start cannot interleave with another writer (menu-bar launcher and browser at the same time)."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Columns added after 0.5.0: (table, column, definition). Applied to databases created by older versions.
MIGRATIONS = [
    ("companies", "invoice_person", "TEXT NOT NULL DEFAULT ''"),
    ("companies", "invoice_address", "TEXT NOT NULL DEFAULT ''"),
    ("companies", "language", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "invoice_person", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "invoice_address", "TEXT NOT NULL DEFAULT ''"),
    ("entries", "paid", "INTEGER NOT NULL DEFAULT 0"),
    ("entries", "invoiced_on", "TEXT"),
    ("entries", "paid_on", "TEXT"),
    ("entries", "invoice_id", "INTEGER"),
]


def migrate(conn):
    for table, col, ddl in MIGRATIONS:
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    # Entries marked invoiced by hand before 0.6.0 have no date: leave invoiced_on empty (shown as blank).


def init_db():
    with db_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        migrate(conn)
        conn.executescript(VIEWS)  # after the migration: the view uses the new columns
