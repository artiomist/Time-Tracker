"""Time Tracker: FastAPI backend (single process, raw sqlite3)."""
import csv
import io
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, date as date_cls, time as time_cls, timedelta
from pathlib import Path
from typing import Optional

import sqlite3
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import db

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
EXPORT_DIR = db.ROOT / "data" / "exports"
STEP = 15  # billing increment, minutes
RESUME_WINDOW = 15 * 60  # the last entry can be resumed for this long after it ended (seconds)
try:
    VERSION = (db.ROOT / "VERSION.md").read_text().strip()
except OSError:
    VERSION = "unknown"

# Auto-stop: end a running timer when the Mac goes to sleep or is left alone.
IDLE_LIMIT = int(float(os.environ.get("TT_IDLE_MINUTES", "5")) * 60)  # seconds; 0 = idle check off
WATCH_EVERY = 5      # seconds between checks
SLEEP_GAP = 30       # a gap this long between two checks means the computer was asleep
last_auto_stop = None  # {"entry_id", "end_time", "message"} of the most recent automatic stop


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=watch_loop, name="auto-stop", daemon=True).start()
    yield


app = FastAPI(title="Time Tracker", lifespan=lifespan)
db.init_db()


@app.middleware("http")
async def no_cache(request, call_next):
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------- helpers
def now():
    return datetime.now().replace(microsecond=0)


def parse_date(s):
    try:
        return date_cls.fromisoformat(s).isoformat()
    except (ValueError, TypeError):
        raise HTTPException(422, f"Invalid date: {s}")


def parse_time(s):
    try:
        return time_cls.fromisoformat(s).strftime("%H:%M:%S")
    except (ValueError, TypeError):
        raise HTTPException(422, f"Invalid time: {s}")


def span_seconds(d, start, end):
    s = datetime.fromisoformat(f"{d}T{start}")
    e = datetime.fromisoformat(f"{d}T{end}")
    if e < s:  # session crossed midnight
        e += timedelta(days=1)
    return int((e - s).total_seconds())


def round_minutes(seconds, mode):
    """Billable minutes: multiple of 15. 'up' = ceil, 'nearest' = round (min one step)."""
    if seconds <= 0:
        return 0
    unit = STEP * 60
    if mode == "nearest":
        return max(STEP, (seconds + unit // 2) // unit * STEP)
    return -(-seconds // unit) * STEP


def get_setting(conn, key, default):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def stop_on_sleep_enabled():
    with db.db_conn() as c:
        return get_setting(c, "stop_on_sleep", "0") == "1"


ENTRY_SQL = """
SELECT e.id, e.project_id, e.date, e.start_time, e.end_time, e.duration_seconds,
       e.rounded_minutes, e.comment, e.invoiced,
       p.name AS project_name, p.hourly_rate, c.id AS company_id, c.name AS company_name
FROM entries e
JOIN projects p  ON p.id = e.project_id
JOIN companies c ON c.id = p.company_id
"""


def get_entry(conn, entry_id):
    r = conn.execute(ENTRY_SQL + " WHERE e.id=?", (entry_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Entry not found")
    return dict(r)


def entry_filters(company_id, project_id, date_from, date_to, invoiced, finished_only=False):
    w, a = [], []
    if company_id:
        w.append("c.id=?"); a.append(company_id)
    if project_id:
        w.append("p.id=?"); a.append(project_id)
    if date_from:
        w.append("e.date>=?"); a.append(date_from)
    if date_to:
        w.append("e.date<=?"); a.append(date_to)
    if invoiced is not None:
        w.append("e.invoiced=?"); a.append(int(invoiced))
    if finished_only:
        w.append("e.end_time IS NOT NULL")
    return (" WHERE " + " AND ".join(w)) if w else "", a


def stop_running(conn, comment=None, at=None):
    """Stop the running timer. `at` = the moment it really ended (auto-stop); never before the start."""
    r = conn.execute("SELECT * FROM entries WHERE end_time IS NULL").fetchone()
    if not r:
        return None
    n = now()
    start = datetime.fromisoformat(f"{r['date']}T{r['start_time']}")
    if at is not None:
        n = min(n, max(start, at.replace(microsecond=0)))
    secs = max(0, int((n - start).total_seconds()))
    mode = get_setting(conn, "rounding", "up")
    conn.execute(
        "UPDATE entries SET end_time=?, duration_seconds=?, rounded_minutes=?, comment=? WHERE id=?",
        (n.strftime("%H:%M:%S"), secs, round_minutes(secs, mode),
         (comment if comment is not None else r["comment"]).strip(), r["id"]))
    return r["id"]


def last_entry(conn):
    """The most recent entry overall (same order as the list: newest date, then start time)."""
    return conn.execute("SELECT * FROM entries ORDER BY date DESC, start_time DESC, id DESC LIMIT 1").fetchone()


def resume_seconds_left(r):
    """Seconds left to resume entry `r`: finished, not invoiced, ended less than 15 min ago. 0 = not resumable."""
    if r is None or r["end_time"] is None or r["invoiced"]:
        return 0
    start = datetime.fromisoformat(f"{r['date']}T{r['start_time']}")
    ended_ago = (now() - (start + timedelta(seconds=r["duration_seconds"] or 0))).total_seconds()
    if ended_ago < 0:  # ends in the future (manual entry): nothing to resume yet
        return 0
    return max(0, int(RESUME_WINDOW - ended_ago))


# ---------------------------------------------------------------- auto-stop (sleep / idle)
def system_idle_seconds():
    """Seconds since the last keyboard/mouse input (macOS only; None when unknown)."""
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=3).stdout
        vals = [int(v) for v in re.findall(r'"HIDIdleTime"\s*=\s*(\d+)', out)]
        return min(vals) / 1e9 if vals else None
    except Exception:
        return None


def auto_stop(at, reason):
    """Stop the running timer as of `at` and remember why, so the page can say so."""
    global last_auto_stop
    with db.db_conn() as c:
        eid = stop_running(c, at=at)
        if eid is None:
            return
        end = get_entry(c, eid)["end_time"]
    last_auto_stop = {"entry_id": eid, "end_time": end,
                      "message": f"Stopped automatically at {end[:5]}: {reason}"}
    print(f"[TIME-TRACKER] {last_auto_stop['message']}", flush=True)


def watch_loop():
    last = time.time()
    while True:
        time.sleep(WATCH_EVERY)
        t = time.time()
        before, last = last, t
        try:
            if t - before > SLEEP_GAP and stop_on_sleep_enabled():  # frozen thread: the computer slept since `before`
                auto_stop(datetime.fromtimestamp(before), "the computer went to sleep")
                continue
            if IDLE_LIMIT:
                idle = system_idle_seconds()
                if idle is not None and idle >= IDLE_LIMIT:
                    auto_stop(datetime.fromtimestamp(t - idle),
                              f"no keyboard or mouse activity for {IDLE_LIMIT // 60} min")
        except Exception as e:  # never let the watcher die
            print(f"[TIME-TRACKER] auto-stop check failed: {e}", flush=True)


# ---------------------------------------------------------------- models
class CompanyIn(BaseModel):
    name: str

class CompanyPatch(BaseModel):
    name: Optional[str] = None
    archived: Optional[bool] = None

class ProjectIn(BaseModel):
    company_id: int
    name: str
    hourly_rate: Optional[float] = None

class ProjectPatch(BaseModel):
    name: Optional[str] = None
    hourly_rate: Optional[float] = None
    archived: Optional[bool] = None

class StartIn(BaseModel):
    project_id: int
    comment: Optional[str] = ""

class StopIn(BaseModel):
    comment: Optional[str] = None

class EntryIn(BaseModel):
    project_id: int
    date: str
    start_time: str
    end_time: str
    comment: Optional[str] = ""

class EntryPatch(BaseModel):
    project_id: Optional[int] = None
    date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    comment: Optional[str] = None
    invoiced: Optional[bool] = None

class SettingsIn(BaseModel):
    rounding: Optional[str] = None
    stop_on_sleep: Optional[bool] = None
    time_format: Optional[str] = None


def clean_name(s):
    s = (s or "").strip()
    if not s:
        raise HTTPException(422, "Name is required")
    return s


# ---------------------------------------------------------------- companies / projects
@app.get("/api/tree")
def tree(include_archived: bool = False):
    with db.db_conn() as c:
        out = []
        for co in c.execute("SELECT * FROM companies ORDER BY name COLLATE NOCASE"):
            if co["archived"] and not include_archived:
                continue
            q = "SELECT * FROM projects WHERE company_id=?"
            if not include_archived:
                q += " AND archived=0"
            projs = [dict(p) for p in c.execute(q + " ORDER BY name COLLATE NOCASE", (co["id"],))]
            out.append({**dict(co), "projects": projs})
        return out


@app.post("/api/companies")
def add_company(body: CompanyIn):
    try:
        with db.db_conn() as c:
            cur = c.execute("INSERT INTO companies(name) VALUES (?)", (clean_name(body.name),))
            return {"id": cur.lastrowid}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A company with this name already exists")


@app.patch("/api/companies/{cid}")
def patch_company(cid: int, body: CompanyPatch):
    data = body.model_dump(exclude_unset=True)
    try:
        with db.db_conn() as c:
            if "name" in data:
                c.execute("UPDATE companies SET name=? WHERE id=?", (clean_name(data["name"]), cid))
            if "archived" in data:
                c.execute("UPDATE companies SET archived=? WHERE id=?", (int(bool(data["archived"])), cid))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A company with this name already exists")
    return {"ok": True}


@app.delete("/api/companies/{cid}")
def delete_company(cid: int):
    try:
        with db.db_conn() as c:
            c.execute("DELETE FROM companies WHERE id=?", (cid,))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This company has tracked time. Archive it instead.")
    return {"ok": True}


@app.post("/api/projects")
def add_project(body: ProjectIn):
    try:
        with db.db_conn() as c:
            if not c.execute("SELECT 1 FROM companies WHERE id=?", (body.company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            cur = c.execute("INSERT INTO projects(company_id,name,hourly_rate) VALUES (?,?,?)",
                            (body.company_id, clean_name(body.name), body.hourly_rate))
            return {"id": cur.lastrowid}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This company already has a project with this name")


@app.patch("/api/projects/{pid}")
def patch_project(pid: int, body: ProjectPatch):
    data = body.model_dump(exclude_unset=True)
    try:
        with db.db_conn() as c:
            if "name" in data:
                c.execute("UPDATE projects SET name=? WHERE id=?", (clean_name(data["name"]), pid))
            if "hourly_rate" in data:
                c.execute("UPDATE projects SET hourly_rate=? WHERE id=?", (data["hourly_rate"], pid))
            if "archived" in data:
                c.execute("UPDATE projects SET archived=? WHERE id=?", (int(bool(data["archived"])), pid))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This company already has a project with this name")
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete_project(pid: int):
    try:
        with db.db_conn() as c:
            c.execute("DELETE FROM projects WHERE id=?", (pid,))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This project has tracked time. Archive it instead.")
    return {"ok": True}


# ---------------------------------------------------------------- timer
@app.get("/api/state")
def state():
    with db.db_conn() as c:
        r = c.execute(ENTRY_SQL + " WHERE e.end_time IS NULL").fetchone()
        running, resumable = None, None
        if r:
            running = dict(r)
            start = datetime.fromisoformat(f"{r['date']}T{r['start_time']}")
            running["elapsed_seconds"] = max(0, int((now() - start).total_seconds()))
        else:
            last = last_entry(c)
            left = resume_seconds_left(last)
            if left:
                resumable = {"entry_id": last["id"], "seconds_left": left}
        return {"running": running, "auto_stopped": None if running else last_auto_stop, "resumable": resumable}


@app.get("/api/menu")
def menu():
    """Compact payload for the launcher's menu bar: running timer + projects, most recently used first."""
    with db.db_conn() as c:
        rows = c.execute(
            "SELECT p.id, c.name AS company, p.name AS project, MAX(e.id) AS last"
            " FROM projects p JOIN companies c ON c.id = p.company_id"
            " LEFT JOIN entries e ON e.project_id = p.id"
            " WHERE p.archived = 0 AND c.archived = 0 GROUP BY p.id"
            " ORDER BY last IS NULL, last DESC, c.name COLLATE NOCASE, p.name COLLATE NOCASE").fetchall()
    projects = [{"id": r["id"], "label": f"{r['company']} \u2014 {r['project']}"} for r in rows]
    return {"running": state()["running"], "projects": projects}


@app.post("/api/timer/start")
def timer_start(body: StartIn):
    global last_auto_stop
    last_auto_stop = None
    with db.db_conn() as c:
        p = c.execute("SELECT archived FROM projects WHERE id=?", (body.project_id,)).fetchone()
        if not p:
            raise HTTPException(404, "Project not found")
        if p["archived"]:
            raise HTTPException(409, "Project is archived")
        stop_running(c)  # starting a new timer stops the current one
        n = now()
        c.execute("INSERT INTO entries(project_id,date,start_time,comment) VALUES (?,?,?,?)",
                  (body.project_id, n.date().isoformat(), n.strftime("%H:%M:%S"), (body.comment or "").strip()))
    return state()


@app.post("/api/timer/stop")
def timer_stop(body: Optional[StopIn] = None):
    global last_auto_stop
    last_auto_stop = None
    with db.db_conn() as c:
        eid = stop_running(c, body.comment if body else None)
        if eid is None:
            raise HTTPException(409, "No timer is running")
        return get_entry(c, eid)


@app.post("/api/entries/{entry_id}/resume")
def resume_entry(entry_id: int):
    """Reopen the last entry (timer runs again on the same row) if it ended less than 15 minutes ago."""
    global last_auto_stop
    with db.db_conn() as c:
        if c.execute("SELECT 1 FROM entries WHERE end_time IS NULL").fetchone():
            raise HTTPException(409, "A timer is already running")
        if not c.execute("SELECT 1 FROM entries WHERE id=?", (entry_id,)).fetchone():
            raise HTTPException(404, "Entry not found")
        last = last_entry(c)
        if last["id"] != entry_id:
            raise HTTPException(409, "Only the last entry can be resumed")
        if not resume_seconds_left(last):
            raise HTTPException(409, "This entry can no longer be resumed (it ended more than 15 minutes ago, or it is invoiced)")
        c.execute("UPDATE entries SET end_time=NULL, duration_seconds=NULL, rounded_minutes=NULL WHERE id=?", (entry_id,))
    last_auto_stop = None
    return state()


# ---------------------------------------------------------------- entries
@app.get("/api/entries")
def list_entries(company_id: Optional[int] = None, project_id: Optional[int] = None,
                 date_from: Optional[str] = None, date_to: Optional[str] = None,
                 invoiced: Optional[bool] = None):
    where, args = entry_filters(company_id, project_id, date_from, date_to, invoiced)
    with db.db_conn() as c:
        rows = c.execute(ENTRY_SQL + where + " ORDER BY e.date DESC, e.start_time DESC", args).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/entries")
def add_entry(body: EntryIn):
    d, st, en = parse_date(body.date), parse_time(body.start_time), parse_time(body.end_time)
    secs = span_seconds(d, st, en)
    with db.db_conn() as c:
        if not c.execute("SELECT 1 FROM projects WHERE id=?", (body.project_id,)).fetchone():
            raise HTTPException(404, "Project not found")
        mode = get_setting(c, "rounding", "up")
        cur = c.execute(
            "INSERT INTO entries(project_id,date,start_time,end_time,duration_seconds,rounded_minutes,comment)"
            " VALUES (?,?,?,?,?,?,?)",
            (body.project_id, d, st, en, secs, round_minutes(secs, mode), (body.comment or "").strip()))
        return get_entry(c, cur.lastrowid)


@app.patch("/api/entries/{entry_id}")
def patch_entry(entry_id: int, body: EntryPatch):
    data = body.model_dump(exclude_unset=True)
    with db.db_conn() as c:
        r = c.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Entry not found")
        e = dict(r)
        if "project_id" in data and data["project_id"] is not None:
            if not c.execute("SELECT 1 FROM projects WHERE id=?", (data["project_id"],)).fetchone():
                raise HTTPException(404, "Project not found")
            e["project_id"] = data["project_id"]
        time_changed = False
        if data.get("date"):
            e["date"] = parse_date(data["date"]); time_changed = True
        if data.get("start_time"):
            e["start_time"] = parse_time(data["start_time"]); time_changed = True
        if data.get("end_time"):
            if e["end_time"] is None:
                raise HTTPException(409, "Stop the timer to set the end time")
            e["end_time"] = parse_time(data["end_time"]); time_changed = True
        if "comment" in data:
            e["comment"] = (data["comment"] or "").strip()
        if "invoiced" in data:
            e["invoiced"] = int(bool(data["invoiced"]))
        if time_changed and e["end_time"]:
            e["duration_seconds"] = span_seconds(e["date"], e["start_time"], e["end_time"])
            e["rounded_minutes"] = round_minutes(e["duration_seconds"], get_setting(c, "rounding", "up"))
        c.execute(
            "UPDATE entries SET project_id=?, date=?, start_time=?, end_time=?, duration_seconds=?,"
            " rounded_minutes=?, comment=?, invoiced=? WHERE id=?",
            (e["project_id"], e["date"], e["start_time"], e["end_time"], e["duration_seconds"],
             e["rounded_minutes"], e["comment"], e["invoiced"], entry_id))
        return get_entry(c, entry_id)


@app.delete("/api/entries/{entry_id}")
def delete_entry(entry_id: int):
    with db.db_conn() as c:
        c.execute("DELETE FROM entries WHERE id=?", (entry_id,))
    return {"ok": True}


# ---------------------------------------------------------------- settings / export
@app.get("/api/settings")
def get_settings():
    with db.db_conn() as c:
        return {"rounding": get_setting(c, "rounding", "up"),
                "stop_on_sleep": get_setting(c, "stop_on_sleep", "0") == "1",
                "time_format": get_setting(c, "time_format", "24h"),
                "version": VERSION}


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    if body.rounding is not None and body.rounding not in ("up", "nearest"):
        raise HTTPException(422, "rounding must be 'up' or 'nearest'")
    if body.time_format is not None and body.time_format not in ("24h", "12h"):
        raise HTTPException(422, "time_format must be '24h' or '12h'")
    with db.db_conn() as c:
        if body.time_format is not None:
            set_setting(c, "time_format", body.time_format)
        if body.stop_on_sleep is not None:
            set_setting(c, "stop_on_sleep", "1" if body.stop_on_sleep else "0")
        if body.rounding is not None:
            set_setting(c, "rounding", body.rounding)
            # Re-round entries not yet invoiced; invoiced ones stay untouched.
            for r in c.execute("SELECT id, duration_seconds FROM entries "
                               "WHERE invoiced=0 AND end_time IS NOT NULL").fetchall():
                c.execute("UPDATE entries SET rounded_minutes=? WHERE id=?",
                          (round_minutes(r["duration_seconds"], body.rounding), r["id"]))
        return {"rounding": get_setting(c, "rounding", "up"),
                "stop_on_sleep": get_setting(c, "stop_on_sleep", "0") == "1",
                "time_format": get_setting(c, "time_format", "24h")}


@app.post("/api/export")
def export_csv(company_id: Optional[int] = None, project_id: Optional[int] = None,
               date_from: Optional[str] = None, date_to: Optional[str] = None,
               invoiced: Optional[bool] = None):
    """Write the filtered, finished entries to data/exports/*.csv and reveal it in Finder."""
    where, args = entry_filters(company_id, project_id, date_from, date_to, invoiced, finished_only=True)
    with db.db_conn() as c:
        rows = c.execute(ENTRY_SQL + where + " ORDER BY c.name COLLATE NOCASE, p.name COLLATE NOCASE,"
                         " e.date, e.start_time", args).fetchall()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = EXPORT_DIR / f"time-entries_{now().strftime('%Y-%m-%d_%H%M%S')}.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM: accents open correctly in Excel
        w = csv.writer(f)
        w.writerow(["Company", "Project", "Date", "Start", "End", "Actual minutes",
                    "Rounded minutes", "Rounded hours", "Hourly rate", "Amount", "Comment", "Invoiced"])
        for r in rows:
            rate = r["hourly_rate"]
            w.writerow([r["company_name"], r["project_name"], r["date"], r["start_time"][:5], r["end_time"][:5],
                        round(r["duration_seconds"] / 60, 1), r["rounded_minutes"],
                        round(r["rounded_minutes"] / 60, 2),
                        "" if rate is None else rate,
                        "" if rate is None else round(r["rounded_minutes"] / 60 * rate, 2),
                        r["comment"], "yes" if r["invoiced"] else "no"])
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    return {"path": str(path), "rows": len(rows)}


# ---------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
