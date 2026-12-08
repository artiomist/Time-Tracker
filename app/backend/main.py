"""Time Tracker: FastAPI backend (single process, raw sqlite3)."""
import csv
import io
import ipaddress
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, date as date_cls, time as time_cls, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Optional

import sqlite3
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import db
import invoice as invoice_mod
import updater

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
EXPORT_DIR = db.ROOT / "data" / "exports"
INVOICE_DIR = db.ROOT / "data" / "invoices"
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
    threading.Thread(target=update_loop, name="update-check", daemon=True).start()
    yield


app = FastAPI(title="Time Tracker", lifespan=lifespan)
db.init_db()


# The app has no login: it is protected by listening on 127.0.0.1 only. That is not enough against a web page
# you visit in the same browser: such a page can send blind POST/PATCH/DELETE requests to localhost (CSRF), or
# point its own domain name at 127.0.0.1 (DNS rebinding) and then read everything. The guard below refuses both:
#   - the Host header must be localhost, an IP address (a domain name cannot be rebound to an IP literal),
#     or a name listed in TT_ALLOWED_HOSTS (comma separated; for a reverse proxy or a custom hosts entry);
#   - a request that changes data must come from this same site (Origin / Sec-Fetch-Site), or from no browser at all.
ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("TT_ALLOWED_HOSTS", "").split(",") if h.strip()}


def host_allowed(host_header):
    host = (host_header or "").strip().lower()
    if host.startswith("["):  # [::1]:8432
        host = host[1:].split("]")[0]
    elif host.count(":") == 1:  # name:port or 1.2.3.4:port
        host = host.split(":")[0]
    if host == "localhost" or host.endswith(".localhost") or host in ALLOWED_HOSTS:
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def origin_allowed(request):
    origin = request.headers.get("origin")
    if origin is None:  # curl, the menu-bar launcher, same-origin GET: no browser cross-site request
        return request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none")
    if origin == "null":
        return False
    host = origin.split("://", 1)[-1].split("/")[0].lower()
    return host == (request.headers.get("host") or "").lower()


@app.middleware("http")
async def guard(request, call_next):
    if not host_allowed(request.headers.get("host")):
        return JSONResponse({"detail": "Host not allowed. Open the app at http://127.0.0.1:<port> "
                                       "(or add the name to TT_ALLOWED_HOSTS)."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not origin_allowed(request):
        return JSONResponse({"detail": "Cross-site request refused."}, status_code=403)
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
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


def today_iso():
    return now().date().isoformat()


def sync_invoice_paid(conn, invoice_id):
    """An invoice is paid when every entry on it is paid; keep invoices.paid_on in step with the entries."""
    flags = [r["paid"] for r in conn.execute("SELECT paid FROM entries WHERE invoice_id=?", (invoice_id,))]
    inv = conn.execute("SELECT paid_on FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    if not inv:
        return
    if flags and all(flags) and not inv["paid_on"]:
        conn.execute("UPDATE invoices SET paid_on=? WHERE id=?", (today_iso(), invoice_id))
    elif not all(flags) and inv["paid_on"]:
        conn.execute("UPDATE invoices SET paid_on=NULL WHERE id=?", (invoice_id,))


def stop_on_sleep_enabled():
    with db.db_conn() as c:
        return get_setting(c, "stop_on_sleep", "0") == "1"


ENTRY_SQL = """
SELECT e.id, e.project_id, e.date, e.start_time, e.end_time, e.duration_seconds,
       e.rounded_minutes, e.comment, e.invoiced, e.paid, e.invoiced_on, e.paid_on, e.invoice_id,
       i.number AS invoice_number,
       p.name AS project_name, p.hourly_rate, c.id AS company_id, c.name AS company_name
FROM entries e
JOIN projects p  ON p.id = e.project_id
JOIN companies c ON c.id = p.company_id
LEFT JOIN invoices i ON i.id = e.invoice_id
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
    """Seconds since the last keyboard/mouse input. macOS: ioreg. Windows: GetLastInputInfo.
    Linux: the `xprintidle` tool when installed (X11). None when unknown."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=3).stdout
            vals = [int(v) for v in re.findall(r'"HIDIdleTime"\s*=\s*(\d+)', out)]
            return min(vals) / 1e9 if vals else None
        if sys.platform == "win32":
            import ctypes

            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
            info = LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(info)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            ctypes.windll.kernel32.GetTickCount.restype = ctypes.c_uint
            return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
        if sys.platform.startswith("linux") and shutil.which("xprintidle"):
            out = subprocess.run(["xprintidle"], capture_output=True, text=True, timeout=3).stdout.strip()
            return int(out) / 1000.0
    except Exception:
        pass
    return None


def auto_stop_view(c):
    """The last automatic stop, for the page: how long the user has been away and whether the time can still
    be kept (resume: only while that entry is still the last one and not invoiced)."""
    a = last_auto_stop
    if not a:
        return None
    r = c.execute("SELECT * FROM entries WHERE id=?", (a["entry_id"],)).fetchone()
    if r is None or r["end_time"] is None:
        return None
    ended = datetime.fromisoformat(f"{r['date']}T{r['start_time']}") + timedelta(seconds=r["duration_seconds"] or 0)
    last = last_entry(c)
    return {**a, "away_seconds": max(0, int((now() - ended).total_seconds())),
            "can_resume": bool(last and last["id"] == r["id"] and not r["invoiced"])}


def auto_stop(at, reason):
    """Stop the running timer as of `at` and remember why, so the page can say so."""
    global last_auto_stop
    with db.write_conn() as c:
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
    invoice_person: Optional[str] = None
    invoice_address: Optional[str] = None
    language: Optional[str] = None  # '' = use the default invoice language, or 'en' / 'fr'

class ProjectIn(BaseModel):
    company_id: int
    name: str
    hourly_rate: Optional[float] = None

class ProjectPatch(BaseModel):
    name: Optional[str] = None
    hourly_rate: Optional[float] = None
    archived: Optional[bool] = None
    invoice_person: Optional[str] = None
    invoice_address: Optional[str] = None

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
    paid: Optional[bool] = None

class SettingsIn(BaseModel):
    rounding: Optional[str] = None
    stop_on_sleep: Optional[bool] = None
    time_format: Optional[str] = None
    multi_project_invoice: Optional[bool] = None  # one invoice may cover several projects of one company
    github_repo: Optional[str] = None  # "owner/repo" or a GitHub URL; '' clears it
    onboarding_done: Optional[bool] = None  # first-run setup guide finished or skipped


class ProfileIn(BaseModel):
    from_name: str = ""
    from_tagline: str = ""
    from_address: str = ""
    from_website: str = ""
    from_email: str = ""
    from_phone: str = ""
    currency: str = ""
    quebec_tax: bool = False  # add TPS / TVQ lines to new invoices
    tps_number: str = ""  # printed next to the TPS line when set
    tvq_number: str = ""  # printed next to the TVQ line when set
    default_language: str = "en"
    texts: dict = {}


class NumberingIn(BaseModel):
    prefix: str = ""
    pad: int = 0
    next: int
    unlock: bool = False  # must be true to change the numbering once it is locked


class InvoiceIn(BaseModel):
    project_id: Optional[int] = None  # optional: the entries decide (one company; one project unless the setting allows more)
    entry_ids: list[int]
    invoice_date: Optional[str] = None
    language: Optional[str] = None
    formats: list[str] = ["xlsx", "pdf"]


class InvoicePatch(BaseModel):
    paid: Optional[bool] = None
    paid_on: Optional[str] = None


def clean_rate(v):
    """Hourly rate: None (not set) or a finite number from 0 to 100000, kept to cents."""
    if v is None:
        return None
    if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or v > 100000:
        raise HTTPException(422, "The hourly rate must be a number between 0 and 100000.")
    return round(float(v), 2)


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
            for col in ("invoice_person", "invoice_address"):
                if col in data:
                    c.execute(f"UPDATE companies SET {col}=? WHERE id=?", ((data[col] or "").strip(), cid))
            if "language" in data:
                if data["language"] not in ("", None, *invoice_mod.LANGUAGES):
                    raise HTTPException(422, "language must be empty, 'en' or 'fr'")
                c.execute("UPDATE companies SET language=? WHERE id=?", (data["language"] or "", cid))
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
                            (body.company_id, clean_name(body.name), clean_rate(body.hourly_rate)))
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
                c.execute("UPDATE projects SET hourly_rate=? WHERE id=?", (clean_rate(data["hourly_rate"]), pid))
            if "archived" in data:
                c.execute("UPDATE projects SET archived=? WHERE id=?", (int(bool(data["archived"])), pid))
            for col in ("invoice_person", "invoice_address"):
                if col in data:
                    c.execute(f"UPDATE projects SET {col}=? WHERE id=?", ((data[col] or "").strip(), pid))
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
        return {"running": running, "auto_stopped": None if running else auto_stop_view(c), "resumable": resumable}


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
    with db.write_conn() as c:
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
    with db.write_conn() as c:
        eid = stop_running(c, body.comment if body else None)
        if eid is None:
            raise HTTPException(409, "No timer is running")
        return get_entry(c, eid)


@app.post("/api/entries/{entry_id}/resume")
def resume_entry(entry_id: int):
    """Reopen the last entry (timer runs again on the same row) if it ended less than 15 minutes ago."""
    global last_auto_stop
    with db.write_conn() as c:
        if c.execute("SELECT 1 FROM entries WHERE end_time IS NULL").fetchone():
            raise HTTPException(409, "A timer is already running")
        if not c.execute("SELECT 1 FROM entries WHERE id=?", (entry_id,)).fetchone():
            raise HTTPException(404, "Entry not found")
        last = last_entry(c)
        if last["id"] != entry_id:
            raise HTTPException(409, "Only the last entry can be resumed")
        # After an automatic stop (idle / sleep) the user may keep the time away, however long it was.
        kept_after_auto = bool(last_auto_stop and last_auto_stop["entry_id"] == entry_id and not last["invoiced"])
        if not kept_after_auto and not resume_seconds_left(last):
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
    if en <= st:
        raise HTTPException(422, "The end time must be later than the start time.")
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
        if e["invoice_id"] and any(data.get(k) for k in ("project_id", "date", "start_time", "end_time")):
            raise HTTPException(409, "This entry is on an exported invoice, so its project, date and times are locked. "
                                     "Delete that invoice (Invoices tab) to release the entry first.")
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
            want = int(bool(data["invoiced"]))
            if e["invoice_id"] and not want:
                raise HTTPException(409, "This entry is on an exported invoice. Delete that invoice (Invoices tab) to release it.")
            if want and not e["invoiced"]:
                e["invoiced_on"] = today_iso()
            if not want:
                e["invoiced_on"] = None
            e["invoiced"] = want
        if "paid" in data:
            want = int(bool(data["paid"]))
            if want and not e["paid"]:
                e["paid_on"] = today_iso()
            if not want:
                e["paid_on"] = None
            e["paid"] = want
        if time_changed and e["end_time"]:
            e["duration_seconds"] = span_seconds(e["date"], e["start_time"], e["end_time"])
            e["rounded_minutes"] = round_minutes(e["duration_seconds"], get_setting(c, "rounding", "up"))
        c.execute(
            "UPDATE entries SET project_id=?, date=?, start_time=?, end_time=?, duration_seconds=?,"
            " rounded_minutes=?, comment=?, invoiced=?, invoiced_on=?, paid=?, paid_on=? WHERE id=?",
            (e["project_id"], e["date"], e["start_time"], e["end_time"], e["duration_seconds"],
             e["rounded_minutes"], e["comment"], e["invoiced"], e["invoiced_on"], e["paid"], e["paid_on"], entry_id))
        if e["invoice_id"] and "paid" in data:
            sync_invoice_paid(c, e["invoice_id"])
        return get_entry(c, entry_id)


@app.delete("/api/entries/{entry_id}")
def delete_entry(entry_id: int):
    with db.db_conn() as c:
        r = c.execute("SELECT invoice_id FROM entries WHERE id=?", (entry_id,)).fetchone()
        if r and r["invoice_id"]:
            raise HTTPException(409, "This entry is on an exported invoice. Delete that invoice (Invoices tab) to release it first.")
        c.execute("DELETE FROM entries WHERE id=?", (entry_id,))
    return {"ok": True}


def reveal(path):
    """Show a file in Finder / Explorer (Linux: open its folder; no-op elsewhere)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform.startswith("linux"):
            subprocess.Popen(["xdg-open", str(Path(path).parent)])
    except OSError:
        pass


# ---------------------------------------------------------------- settings / export
@app.get("/api/settings")
def get_settings():
    with db.db_conn() as c:
        return {"rounding": get_setting(c, "rounding", "up"),
                "stop_on_sleep": get_setting(c, "stop_on_sleep", "0") == "1",
                "time_format": get_setting(c, "time_format", "24h"),
                "multi_project_invoice": get_setting(c, "multi_project_invoice", "0") == "1",
                "github_repo": get_setting(c, "github_repo", ""),
                "onboarding_done": get_setting(c, "onboarding_done", "0") == "1",
                "idle_minutes": IDLE_LIMIT // 60,
                "idle_supported": system_idle_seconds() is not None,
                "version": VERSION}


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    if body.rounding is not None and body.rounding not in ("up", "nearest"):
        raise HTTPException(422, "rounding must be 'up' or 'nearest'")
    if body.time_format is not None and body.time_format not in ("24h", "12h"):
        raise HTTPException(422, "time_format must be '24h' or '12h'")
    repo = None
    if body.github_repo is not None:
        repo = updater.parse_repo(body.github_repo) if body.github_repo.strip() else ""
        if repo is None:
            raise HTTPException(422, "GitHub repository must look like owner/repo or https://github.com/owner/repo")
    with db.db_conn() as c:
        if repo is not None:
            set_setting(c, "github_repo", repo)
        if body.time_format is not None:
            set_setting(c, "time_format", body.time_format)
        if body.onboarding_done is not None:
            set_setting(c, "onboarding_done", "1" if body.onboarding_done else "0")
        if body.stop_on_sleep is not None:
            set_setting(c, "stop_on_sleep", "1" if body.stop_on_sleep else "0")
        if body.multi_project_invoice is not None:
            set_setting(c, "multi_project_invoice", "1" if body.multi_project_invoice else "0")
        if body.rounding is not None:
            set_setting(c, "rounding", body.rounding)
            # Re-round entries not yet invoiced; invoiced ones stay untouched.
            for r in c.execute("SELECT id, duration_seconds FROM entries "
                               "WHERE invoiced=0 AND end_time IS NOT NULL").fetchall():
                c.execute("UPDATE entries SET rounded_minutes=? WHERE id=?",
                          (round_minutes(r["duration_seconds"], body.rounding), r["id"]))
        return {"rounding": get_setting(c, "rounding", "up"),
                "stop_on_sleep": get_setting(c, "stop_on_sleep", "0") == "1",
                "time_format": get_setting(c, "time_format", "24h"),
                "multi_project_invoice": get_setting(c, "multi_project_invoice", "0") == "1",
                "github_repo": get_setting(c, "github_repo", ""),
                "onboarding_done": get_setting(c, "onboarding_done", "0") == "1"}


def csv_safe(v):
    """A cell that starts with = + - @ (or a tab / CR) is run as a formula by Excel: prefix it with an apostrophe."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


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
                    "Rounded minutes", "Rounded hours", "Hourly rate", "Amount", "Comment", "Invoiced",
                    "Invoice", "Paid"])
        for r in rows:
            rate = r["hourly_rate"]
            w.writerow([csv_safe(r["company_name"]), csv_safe(r["project_name"]), r["date"], r["start_time"][:5], r["end_time"][:5],
                        round(r["duration_seconds"] / 60, 1), r["rounded_minutes"],
                        round(r["rounded_minutes"] / 60, 2),
                        "" if rate is None else rate,
                        "" if rate is None else round(r["rounded_minutes"] / 60 * rate, 2),
                        csv_safe(r["comment"]), "yes" if r["invoiced"] else "no",
                        csv_safe(r["invoice_number"]), "yes" if r["paid"] else "no"])
    reveal(path)
    return {"path": str(path), "rows": len(rows)}


# ---------------------------------------------------------------- invoices
TEXT_KEYS = ("comments", "payment", "contact", "thanks")
PROFILE_KEYS = ("from_name", "from_tagline", "from_address", "from_website", "from_email", "from_phone", "currency",
                "tps_number", "tvq_number")
DEFAULT_CURRENCY = "CAD"
TPS_RATE, TVQ_RATE = Decimal("0.05"), Decimal("0.09975")  # Quebec: GST (TPS) 5 %, QST (TVQ) 9.975 %, both on the subtotal
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


def clean_phone(raw):
    """Digits only, formatted (123) 456-7890. '' stays ''. A leading country code 1 is dropped.
    Letters or other characters are refused; spaces, ( ) - . , + are ignored."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if re.search(r"[^\d\s().,+\-]", raw):
        raise HTTPException(422, "Phone: only numbers are allowed (no letters).")
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    if len(digits) != 10:
        raise HTTPException(422, "Phone must have 10 digits, e.g. (123) 456-7890.")
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def load_profile(conn):
    """Issuer details + per-language texts, with every key present."""
    p = {k: "" for k in PROFILE_KEYS}
    p["quebec_tax"] = False
    p["default_language"] = "en"
    p["texts"] = {lg: {k: "" for k in TEXT_KEYS} for lg in invoice_mod.LANGUAGES}
    try:
        stored = json.loads(get_setting(conn, "invoice_profile", "{}"))
    except ValueError:
        stored = {}
    for k in (*PROFILE_KEYS, "default_language"):
        if isinstance(stored.get(k), str):
            p[k] = stored[k]
    p["quebec_tax"] = stored.get("quebec_tax") is True
    p["currency"] = p["currency"].strip() or DEFAULT_CURRENCY
    for lg in invoice_mod.LANGUAGES:
        for k in TEXT_KEYS:
            v = (stored.get("texts") or {}).get(lg, {}).get(k)
            if isinstance(v, str):
                p["texts"][lg][k] = v
    return p


def format_number(prefix, pad, seq):
    return f"{prefix}{str(seq).zfill(pad) if pad else seq}"


def next_free_seq(conn, prefix, pad, start):
    """First sequence >= start whose seq and formatted number are both unused, so numbers stay unique
    even when the prefix or digit count was changed."""
    seq = start
    while conn.execute("SELECT 1 FROM invoices WHERE seq=? OR number=?",
                       (seq, format_number(prefix, pad, seq))).fetchone():
        seq += 1
    return seq


def numbering(conn):
    last = get_setting(conn, "invoice_last_seq", None)
    prefix, pad = get_setting(conn, "invoice_prefix", ""), int(get_setting(conn, "invoice_pad", "0"))
    # Locked after the first setup (a database configured by an older version counts as locked too).
    locked = last is not None and get_setting(conn, "invoice_numbering_locked", "1") == "1"
    out = {"configured": last is not None, "locked": locked, "prefix": prefix, "pad": pad, "next": None, "next_number": None}
    if last is not None:
        out["next"] = next_free_seq(conn, prefix, pad, int(last) + 1)
        out["next_number"] = format_number(prefix, pad, out["next"])
    return out


def money2(x):
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def invoice_file_path(snap, fmt):
    return INVOICE_DIR / f"{invoice_mod.safe_name(snap['number'])}_{invoice_mod.safe_name(snap['to']['company'])}.{fmt}"


def render_invoice(snap, fmt):
    INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    path = invoice_file_path(snap, fmt)
    (invoice_mod.build_xlsx if fmt == "xlsx" else invoice_mod.build_pdf)(snap, path)
    return path


def invoice_dict(r):
    d = dict(r)
    d.pop("snapshot", None)
    return d


INVOICE_SQL = """
SELECT i.id, i.seq, i.number, i.company_id, i.project_id, i.language, i.invoice_date, i.invoiced_on, i.paid_on,
       i.total_minutes, i.total_amount, c.name AS company_name, p.name AS project_name,
       (SELECT COUNT(*) FROM entries e WHERE e.invoice_id = i.id) AS entry_count
FROM invoices i
JOIN companies c ON c.id = i.company_id
JOIN projects p  ON p.id = i.project_id
"""


@app.get("/api/invoices/profile")
def get_profile():
    with db.db_conn() as c:
        return load_profile(c)


@app.put("/api/invoices/profile")
def put_profile(body: ProfileIn):
    if body.default_language not in invoice_mod.LANGUAGES:
        raise HTTPException(422, "default_language must be 'en' or 'fr'")
    data = {k: (getattr(body, k) or "").strip() for k in PROFILE_KEYS}
    if data["from_email"] and not EMAIL_RE.match(data["from_email"]):
        raise HTTPException(422, "Email is not valid, e.g. name@example.com.")
    data["from_phone"] = clean_phone(data["from_phone"])
    data["currency"] = data["currency"].upper() or DEFAULT_CURRENCY
    for k, name in (("tps_number", "TPS"), ("tvq_number", "TVQ")):
        if len(data[k]) > 40 or "\n" in data[k]:
            raise HTTPException(422, f"{name} number is too long (40 characters at most, one line).")
    data["quebec_tax"] = bool(body.quebec_tax)
    data["default_language"] = body.default_language
    data["texts"] = {lg: {k: str((body.texts.get(lg) or {}).get(k, "")).strip() for k in TEXT_KEYS}
                     for lg in invoice_mod.LANGUAGES}
    with db.db_conn() as c:
        set_setting(c, "invoice_profile", json.dumps(data, ensure_ascii=False))
        return load_profile(c)


@app.get("/api/invoices/numbering")
def get_numbering():
    with db.db_conn() as c:
        return numbering(c)


@app.put("/api/invoices/numbering")
def put_numbering(body: NumberingIn):
    prefix = body.prefix.strip()
    if len(prefix) > 12 or not 0 <= body.pad <= 10 or body.next < 1:
        raise HTTPException(422, "Prefix: up to 12 characters. Digits: 0 to 10. Next number: 1 or more.")
    with db.db_conn() as c:
        c.execute("BEGIN IMMEDIATE")
        if numbering(c)["locked"] and not body.unlock:
            raise HTTPException(409, "The numbering is locked to keep invoice numbers consistent. Unlock it first.")
        top = c.execute("SELECT MAX(seq) AS m FROM invoices").fetchone()["m"] or 0
        if body.next <= top:
            raise HTTPException(409, f"The next number must be higher than the last invoice ({top}): numbers are never reused.")
        # The new format must not produce a number that an existing invoice already has (only possible when the
        # prefix or digit count changed). Look ahead so the clash is caught now, not at the 50th invoice.
        used = {r["number"] for r in c.execute("SELECT number FROM invoices")}
        for seq in range(body.next, body.next + 1000):
            n = format_number(prefix, body.pad, seq)
            if n in used:
                raise HTTPException(409, f"With this format the invoice number {n} would be used twice (it already exists). "
                                         "Change the prefix, the digits or the next number.")
        set_setting(c, "invoice_prefix", prefix)
        set_setting(c, "invoice_pad", str(body.pad))
        set_setting(c, "invoice_last_seq", str(body.next - 1))
        set_setting(c, "invoice_numbering_locked", "1")
        return numbering(c)


@app.get("/api/invoices")
def list_invoices():
    with db.db_conn() as c:
        rows = c.execute(INVOICE_SQL + " ORDER BY i.seq DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            snap = json.loads(c.execute("SELECT snapshot FROM invoices WHERE id=?", (r["id"],)).fetchone()["snapshot"])
            d["currency"] = snap.get("currency", "")
            if len(snap.get("projects") or []) > 1:
                d["project_name"] = " + ".join(snap["projects"])
            out.append(d)
        return out


@app.post("/api/invoices")
def create_invoice(body: InvoiceIn):
    """Turn the given finished, not-yet-invoiced entries of one company into an invoice (one line per date, per project)."""
    formats = [f for f in dict.fromkeys(body.formats) if f in ("xlsx", "pdf")]
    if not formats:
        raise HTTPException(422, "Choose at least one file format (Excel or PDF)")
    if not body.entry_ids:
        raise HTTPException(422, "No entries to invoice")
    inv_date = parse_date(body.invoice_date) if body.invoice_date else today_iso()
    written = []
    try:
        with db.db_conn() as c:
            c.execute("BEGIN IMMEDIATE")  # numbering is allocated inside this transaction: no duplicates possible
            profile = load_profile(c)
            if not profile["from_name"]:
                raise HTTPException(422, "Fill in your invoice details first (Invoices tab, Invoice settings).")
            num_cfg = numbering(c)
            if not num_cfg["configured"]:
                raise HTTPException(409, "Invoice numbering is not configured yet (Invoices tab, Invoice Numbering).")

            ids = list(dict.fromkeys(body.entry_ids))
            rows = c.execute(ENTRY_SQL + f" WHERE e.id IN ({','.join('?' * len(ids))})"
                             " ORDER BY e.date, e.start_time", ids).fetchall()
            if len(rows) != len(ids):
                raise HTTPException(404, "Some entries no longer exist. Reload the page.")
            for r in rows:
                if r["end_time"] is None:
                    raise HTTPException(409, "A running entry cannot be invoiced. Stop the timer first.")
                if r["invoiced"]:
                    raise HTTPException(409, f"Entry of {r['date']} is already invoiced. Reload the page.")
            if len({r["company_id"] for r in rows}) > 1:
                raise HTTPException(422, "An invoice can only cover one company. Select entries of a single company.")
            project_ids = list(dict.fromkeys(r["project_id"] for r in rows))
            if body.project_id is not None and project_ids != [body.project_id]:
                raise HTTPException(422, "All entries must belong to the selected project")
            multi = len(project_ids) > 1
            if multi and get_setting(c, "multi_project_invoice", "0") != "1":
                raise HTTPException(422, "These entries belong to several projects. Select one project, or turn on "
                                         "\"Invoice several projects at once\" in Settings.")
            projects = {pr["id"]: pr for pr in c.execute(
                f"SELECT * FROM projects WHERE id IN ({','.join('?' * len(project_ids))})", project_ids)}
            norate = [projects[i]["name"] for i in project_ids if projects[i]["hourly_rate"] is None]
            if norate:
                raise HTTPException(422, "No hourly rate for: " + ", ".join(f'"{n}"' for n in norate) +
                                         ". Set it in Companies & Projects first.")
            first = projects[project_ids[0]]  # the invoice row points at the first project; the snapshot lists them all
            proj = first
            comp = c.execute("SELECT * FROM companies WHERE id=?", (proj["company_id"],)).fetchone()

            # One line per date; with several projects, one line per date and project (each at its own rate).
            groups = {}
            for r in rows:
                groups.setdefault((r["date"], r["project_id"]), []).append(r)
            lines = []
            for (d, pid), group in sorted(groups.items(), key=lambda kv: (kv[0][0], project_ids.index(kv[0][1]))):
                pr = projects[pid]
                rate = pr["hourly_rate"]
                minutes = sum(r["rounded_minutes"] or 0 for r in group)
                comments = list(dict.fromkeys(" ".join(r["comment"].split()) for r in group if r["comment"].strip()))
                text = "; ".join(comments) or pr["name"]
                if multi:
                    text = f"{pr['name']}: {text}" if comments else pr["name"]
                hours = round(minutes / 60, 2)
                lines.append({"date": d, "description": text, "hours": hours,
                              "rate": rate, "total": money2(Decimal(str(hours)) * Decimal(str(rate)))})
            total_minutes = sum(r["rounded_minutes"] or 0 for r in rows)
            total_amount = money2(sum(Decimal(str(x["total"])) for x in lines))

            lang = body.language or comp["language"] or profile["default_language"]
            if lang not in invoice_mod.LANGUAGES:
                raise HTTPException(422, "language must be 'en' or 'fr'")
            seq = next_free_seq(c, num_cfg["prefix"], num_cfg["pad"], num_cfg["next"])
            number = format_number(num_cfg["prefix"], num_cfg["pad"], seq)
            snap = {
                "number": number, "language": lang, "invoice_date": inv_date, "currency": profile["currency"],
                "from": {"name": profile["from_name"], "tagline": profile["from_tagline"],
                         "address": profile["from_address"], "website": profile["from_website"],
                         "email": profile["from_email"], "phone": profile["from_phone"]},
                "to": {"person": (proj["invoice_person"] if not multi else "") or comp["invoice_person"], "company": comp["name"],
                       "address": (proj["invoice_address"] if not multi else "") or comp["invoice_address"]},
                "texts": profile["texts"][lang], "lines": lines,
                "projects": [projects[i]["name"] for i in project_ids],
                "total_hours": round(total_minutes / 60, 2), "total_amount": total_amount,
            }
            grand_total = total_amount
            if profile["quebec_tax"]:  # TPS and TVQ are both computed on the subtotal, each rounded to the cent
                sub = Decimal(str(total_amount))
                taxes = [{"label": lb, "rate": float(rate * 100), "amount": money2(sub * rate), "number": profile[key]}
                         for lb, rate, key in (("TPS", TPS_RATE, "tps_number"), ("TVQ", TVQ_RATE, "tvq_number"))]
                grand_total = money2(sub + sum(Decimal(str(t["amount"])) for t in taxes))
                snap["taxes"], snap["grand_total"] = taxes, grand_total
            cur = c.execute(
                "INSERT INTO invoices(seq,number,company_id,project_id,language,invoice_date,invoiced_on,"
                "total_minutes,total_amount,snapshot) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (seq, number, comp["id"], proj["id"], lang, inv_date, today_iso(), total_minutes, grand_total,
                 json.dumps(snap, ensure_ascii=False)))
            iid = cur.lastrowid
            c.executemany("UPDATE entries SET invoiced=1, invoiced_on=?, invoice_id=? WHERE id=?",
                          [(today_iso(), iid, r["id"]) for r in rows])
            set_setting(c, "invoice_last_seq", str(seq))
            for fmt in formats:  # still inside the transaction: if a file cannot be written, nothing is saved
                written.append(render_invoice(snap, fmt))
            result = invoice_dict(c.execute(INVOICE_SQL + " WHERE i.id=?", (iid,)).fetchone())
            if multi:
                result["project_name"] = " + ".join(snap["projects"])
    except HTTPException:
        raise
    except Exception as e:
        for p in written:
            p.unlink(missing_ok=True)
        raise HTTPException(500, f"Could not create the invoice: {e}")
    result["files"] = [str(p) for p in written]
    reveal(written[0])
    return result


@app.get("/api/invoices/{iid}/file/{fmt}")
def invoice_file(iid: int, fmt: str):
    """Download the invoice. Files are rebuilt from the saved snapshot when missing, so they never go stale."""
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(404, "Unknown format")
    with db.db_conn() as c:
        r = c.execute("SELECT snapshot FROM invoices WHERE id=?", (iid,)).fetchone()
    if not r:
        raise HTTPException(404, "Invoice not found")
    snap = json.loads(r["snapshot"])
    path = invoice_file_path(snap, fmt)
    if not path.is_file():
        path = render_invoice(snap, fmt)
    media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if fmt == "xlsx"
             else "application/pdf")
    return FileResponse(path, media_type=media, filename=path.name)


@app.post("/api/invoices/{iid}/file/{fmt}/open")
def open_invoice_file(iid: int, fmt: str):
    """Show the invoice file in Finder / Explorer. A missing file is created first; an existing one is never
    replaced, because the user may have edited it (the Excel file in particular)."""
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(404, "Unknown format")
    with db.db_conn() as c:
        r = c.execute("SELECT snapshot FROM invoices WHERE id=?", (iid,)).fetchone()
    if not r:
        raise HTTPException(404, "Invoice not found")
    snap = json.loads(r["snapshot"])
    path = invoice_file_path(snap, fmt)
    created = not path.is_file()
    if created:
        try:
            path = render_invoice(snap, fmt)
        except Exception as e:
            raise HTTPException(500, f"Could not create the file: {e}")
    reveal(path)
    return {"path": str(path), "name": path.name, "created": created}


@app.patch("/api/invoices/{iid}")
def patch_invoice(iid: int, body: InvoicePatch):
    data = body.model_dump(exclude_unset=True)
    with db.db_conn() as c:
        inv = c.execute("SELECT * FROM invoices WHERE id=?", (iid,)).fetchone()
        if not inv:
            raise HTTPException(404, "Invoice not found")
        if "paid" in data and data["paid"] is False:
            paid_on = None
        elif data.get("paid_on"):
            paid_on = parse_date(data["paid_on"])
        elif data.get("paid"):
            paid_on = inv["paid_on"] or today_iso()
        else:
            return invoice_dict(c.execute(INVOICE_SQL + " WHERE i.id=?", (iid,)).fetchone())
        c.execute("UPDATE invoices SET paid_on=? WHERE id=?", (paid_on, iid))
        c.execute("UPDATE entries SET paid=?, paid_on=? WHERE invoice_id=?", (int(paid_on is not None), paid_on, iid))
        return invoice_dict(c.execute(INVOICE_SQL + " WHERE i.id=?", (iid,)).fetchone())


@app.delete("/api/invoices/{iid}")
def delete_invoice(iid: int):
    """Delete the invoice and release its entries (back to not invoiced, not paid). The number is not reused."""
    with db.db_conn() as c:
        inv = c.execute("SELECT snapshot FROM invoices WHERE id=?", (iid,)).fetchone()
        if not inv:
            raise HTTPException(404, "Invoice not found")
        snap = json.loads(inv["snapshot"])
        c.execute("UPDATE entries SET invoiced=0, invoiced_on=NULL, paid=0, paid_on=NULL, invoice_id=NULL WHERE invoice_id=?", (iid,))
        c.execute("DELETE FROM invoices WHERE id=?", (iid,))
    for fmt in ("xlsx", "pdf"):
        invoice_file_path(snap, fmt).unlink(missing_ok=True)
    return {"ok": True}


# ---------------------------------------------------------------- updates (GitHub)
update_state = {"info": None, "checked_at": None}
UPDATE_EVERY = 6 * 3600


def run_update_check():
    info = updater.check()
    update_state["info"], update_state["checked_at"] = info, now().isoformat()
    return info


def update_loop():
    time.sleep(8)
    while True:
        try:
            info = run_update_check()
            if info["update_available"]:
                print(f"[TIME-TRACKER] Update available: v{info['remote']} (installed v{info['local']})", flush=True)
        except Exception as e:
            print(f"[TIME-TRACKER] update check failed: {e}", flush=True)
        time.sleep(UPDATE_EVERY)


def restart_app():
    """Start the new code. macOS/Linux: same process id (the launcher keeps working). Windows: exit code 75,
    which start.bat answers by running the whole startup again."""
    print("[TIME-TRACKER] Restarting after update...", flush=True)
    if sys.platform == "win32":
        os._exit(75)
    os.execv(sys.executable, [sys.executable] + sys.orig_argv[1:])


@app.get("/api/update")
def get_update(refresh: bool = False):
    info = update_state["info"]
    if refresh or info is None:
        info = run_update_check()
    return {**info, "checked_at": update_state["checked_at"]}


@app.post("/api/update/apply")
def apply_update():
    info = updater.update(install_deps=True)
    if info["updated"]:
        threading.Timer(1.0, restart_app).start()
    elif info["error"]:
        raise HTTPException(502, info["error"])
    return info


# ---------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
