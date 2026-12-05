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
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    hourly_rate REAL,
    archived    INTEGER NOT NULL DEFAULT 0,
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
    invoiced         INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_entries_project_date ON entries (project_id, date);
-- At most one running timer at any time.
CREATE UNIQUE INDEX IF NOT EXISTS one_running_entry ON entries ((1)) WHERE end_time IS NULL;

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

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
       e.invoiced
FROM entries e
JOIN projects p  ON p.id = e.project_id
JOIN companies c ON c.id = p.company_id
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


def init_db():
    with db_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
