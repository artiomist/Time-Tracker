"""GitHub self-update. Standard library only, so the launchers can run it before the app is installed.

Where the repository comes from (first match wins):
  1. TT_GITHUB_REPO environment variable        "owner/repo" or a github.com URL
  2. the `origin` remote of the git checkout    (when the app folder is a git clone)
  3. the "GitHub repository" field in Settings  (stored in the database)
  4. DEFAULT_REPO below                          (the project's own repository)

An update is available when VERSION.md on the repository's default branch is higher than the local one.
  - git checkout:  `git pull --ff-only`
  - anything else: the branch is downloaded as a zip and copied over the app files. `data/`, `runtime/`
    and `.git/` are never touched. The previous files and a copy of the database are saved in runtime/backups/ first
    (also for a git update: the database copy).
Private repository: set TT_GITHUB_TOKEN (a fine-grained token with read access to Contents).

Command line (used by start.sh / start.bat). Every command ends with one line `RESULT:<code>`:
  python updater.py check     RESULT:current | available | norepo | offline | error
  python updater.py auto      RESULT:current | updated | norepo | offline | disabled | error
  python updater.py sig FILE  print the dependency signature of a requirements file
  python updater.py online    RESULT:online | offline   (can pip reach pypi.org?)
  python updater.py portbusy HOST PORT      RESULT:busy | free
"""
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("TT_DB_PATH", ROOT / "data" / "database" / "timetracker.db"))
SKIP_TOP = {"data", "runtime", ".git", "__pycache__", ".DS_Store"}  # never replaced, never backed up
DEFAULT_REPO = "artiomist/Time-Tracker"
TIMEOUT = 8
UA = {"User-Agent": "time-tracker-updater"}


# ------------------------------------------------------------------ repository / version
def parse_repo(s):
    """'owner/repo', 'https://github.com/owner/repo(.git)' or 'git@github.com:owner/repo.git' -> 'owner/repo' (else None)."""
    s = (s or "").strip()
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", s) or re.fullmatch(r"([\w.-]+)/([\w.-]+?)(?:\.git)?", s)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def is_git_checkout():
    return (ROOT / ".git").exists() and shutil.which("git") is not None


def detect_repo():
    """-> (repo or None, where it came from)."""
    repo = parse_repo(os.environ.get("TT_GITHUB_REPO"))
    if repo:
        return repo, "TT_GITHUB_REPO"
    if is_git_checkout():
        try:
            out = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                                 capture_output=True, text=True, timeout=5).stdout
            repo = parse_repo(out)
            if repo:
                return repo, "git remote origin"
        except Exception:
            pass
    try:
        c = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=2)
        row = c.execute("SELECT value FROM settings WHERE key='github_repo'").fetchone()
        c.close()
        repo = parse_repo(row[0]) if row else None
        if repo:
            return repo, "Settings"
    except Exception:
        pass
    return DEFAULT_REPO, "default"


def local_version():
    try:
        return (ROOT / "VERSION.md").read_text().strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return "0"


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def _get(url, accept=None, token=None, timeout=TIMEOUT):
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def remote_version(repo, token=None):
    if token:
        url = f"https://api.github.com/repos/{repo}/contents/VERSION.md"
        accept = "application/vnd.github.raw+json"
    else:
        url, accept = f"https://raw.githubusercontent.com/{repo}/HEAD/VERSION.md", None
    with _get(url, accept, token) as r:
        text = r.read().decode("utf-8", "replace").strip()
    first = text.splitlines()[0].strip() if text else ""
    if not re.fullmatch(r"\d+(\.\d+)*", first):
        raise ValueError(f"VERSION.md in {repo} does not hold a version number")
    return first


def check():
    """Never raises. -> dict(repo, source, local, remote, update_available, error, offline)."""
    repo, source = detect_repo()
    out = {"repo": repo, "source": source, "local": local_version(), "remote": None,
           "update_available": False, "error": None, "offline": False, "git": is_git_checkout()}
    if not repo:
        return out
    try:
        out["remote"] = remote_version(repo, os.environ.get("TT_GITHUB_TOKEN"))
        out["update_available"] = vtuple(out["remote"]) > vtuple(out["local"])
    except urllib.error.HTTPError as e:
        out["error"] = (f"GitHub answered {e.code}: repository not found, or private "
                        f"(set TT_GITHUB_TOKEN)" if e.code in (401, 403, 404) else f"GitHub answered {e.code}")
    except (urllib.error.URLError, socket.timeout, OSError) as e:
        out["offline"], out["error"] = True, f"cannot reach GitHub ({getattr(e, 'reason', e)})"
    except Exception as e:
        out["error"] = str(e)
    return out


# ------------------------------------------------------------------ apply
def _backup():
    dest = ROOT / "runtime" / "backups"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"before-{local_version()}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in ROOT.rglob("*"):
            rel = p.relative_to(ROOT)
            if rel.parts[0] in SKIP_TOP or "__pycache__" in rel.parts or not p.is_file():
                continue
            z.write(p, rel.as_posix())
    for old in sorted(dest.glob("before-*.zip"), key=lambda f: f.stat().st_mtime)[:-3]:  # keep the 3 newest
        old.unlink(missing_ok=True)
    return path


def _backup_db():
    """Consistent copy of the database (sqlite backup API: safe while the app runs) taken before any update.
    -> path, or None when there is no database yet. Keeps the 5 newest."""
    if not DB_PATH.is_file():
        return None
    dest = ROOT / "runtime" / "backups"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"db-before-update-v{local_version()}-{time.strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10)
    try:
        out = sqlite3.connect(path)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    for old in sorted(dest.glob("db-before-update-*.db"), key=lambda f: f.stat().st_mtime)[:-5]:
        old.unlink(missing_ok=True)
    return path


def _safe_members(z):
    """Refuse an archive with an absolute path or a '..' part before anything is written."""
    for name in z.namelist():
        parts = Path(name.replace("\\", "/")).parts
        if name.startswith(("/", "\\")) or ".." in parts or (parts and re.match(r"^[A-Za-z]:", parts[0])):
            raise RuntimeError(f"the downloaded archive contains an unsafe path: {name}")


def _apply_zip(repo, token):
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "update.zip"
        url = (f"https://api.github.com/repos/{repo}/zipball" if token
               else f"https://github.com/{repo}/archive/HEAD.zip")
        with _get(url, token=token, timeout=60) as r, open(zpath, "wb") as f:
            shutil.copyfileobj(r, f)
        extract = Path(tmp) / "x"
        with zipfile.ZipFile(zpath) as z:
            _safe_members(z)
            z.extractall(extract)
        tops = [p for p in extract.iterdir() if p.is_dir()]
        src = tops[0] if len(tops) == 1 else extract
        if not (src / "VERSION.md").is_file() or not (src / "app" / "backend" / "main.py").is_file():
            raise RuntimeError("the downloaded archive does not look like Time Tracker (VERSION.md or main.py missing)")
        backup = _backup()
        for p in src.rglob("*"):
            rel = p.relative_to(src)
            if rel.parts[0] in SKIP_TOP or "__pycache__" in rel.parts or not p.is_file():
                continue
            target = ROOT / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, target)
        for script in ("start.sh",):
            if os.name == "posix" and (ROOT / script).exists():
                (ROOT / script).chmod(0o755)
        return backup


def _apply_git():
    r = subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("git pull failed (local changes or a diverged branch?): " + (r.stderr or r.stdout).strip()[:300])


def _requirements_sig():
    f = ROOT / "requirements.txt"
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else ""


def update(install_deps=False):
    """Check, then update. Never raises. -> check() dict plus `updated`, `new_version`, `message`."""
    info = check()
    info.update(updated=False, new_version=None, message="")
    if info["error"] or not info["repo"] or not info["update_available"]:
        info["message"] = info["error"] or ("no GitHub repository configured" if not info["repo"] else "already up to date")
        return info
    token = os.environ.get("TT_GITHUB_TOKEN")
    before = _requirements_sig()
    try:
        _backup_db()  # an update never starts without a fresh copy of the data
    except Exception as e:
        info["error"] = f"update cancelled: the database could not be backed up first ({e})"
        info["message"] = info["error"]
        return info
    try:
        if info["git"] and (ROOT / ".git").exists():
            _apply_git()
        else:
            _apply_zip(info["repo"], token)
    except Exception as e:
        info["error"] = f"update failed: {e}"
        info["message"] = info["error"]
        return info
    info["updated"], info["new_version"] = True, local_version()
    info["message"] = f"updated to v{info['new_version']}"
    if install_deps and _requirements_sig() != before:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary",
                            "-r", str(ROOT / "requirements.txt")], capture_output=True, text=True)
        if r.returncode != 0:
            info["message"] += " (but the new dependencies could not be installed: run start.sh / start.bat)"
    return info


# ------------------------------------------------------------------ command line
def _say(*a):
    print(*a, flush=True)


def _result(code):
    _say(f"RESULT:{code}")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    try:
        if cmd == "sig":
            req = Path(argv[2])
            _say(sys.version.split()[0] + "-" + hashlib.sha256(req.read_bytes()).hexdigest()[:16])
        elif cmd == "online":
            try:
                socket.create_connection(("pypi.org", 443), 4).close()
                _result("online")
            except OSError:
                _result("offline")
        elif cmd == "portbusy":
            s = socket.socket()
            s.settimeout(0.5)
            busy = s.connect_ex((argv[2], int(argv[3]))) == 0
            s.close()
            _result("busy" if busy else "free")
        elif cmd in ("check", "auto"):
            if cmd == "auto":
                if os.environ.get("TT_AUTO_UPDATE", "1") == "0":
                    _say("  Automatic updates are switched off (TT_AUTO_UPDATE=0).")
                    return _result("disabled")
                if os.environ.get("TT_OFFLINE") == "1":
                    _say("  Offline mode (TT_OFFLINE=1): not checking for updates.")
                    return _result("offline")
                if os.environ.get("TT_JUST_UPDATED") == "1":
                    _say("  Just updated: not checking again.")
                    return _result("current")
            info = check()
            if not info["repo"]:
                _say("  No GitHub repository configured (set TT_GITHUB_REPO, clone with git, or use Settings).")
                return _result("norepo")
            _say(f"  Repository: {info['repo']} (from {info['source']})")
            if info["error"]:
                _say(f"  Update check skipped: {info['error']}")
                return _result("offline" if info["offline"] else "error")
            _say(f"  Installed v{info['local']}, latest v{info['remote']}")
            if not info["update_available"]:
                _say("  Up to date.")
                return _result("current")
            if cmd == "check":
                _say(f"  Update available: v{info['remote']}")
                return _result("available")
            _say(f"  Update found: downloading v{info['remote']} ({'git pull' if info['git'] else 'zip archive'})...")
            res = update()
            if res["updated"]:
                _say(f"  Updated to v{res['new_version']}. Your data was not touched"
                     f"{'; previous files saved in runtime/backups/' if not info['git'] else ''}.")
                return _result("updated")
            _say(f"  {res['message']}")
            return _result("error")
        else:
            _say(f"unknown command: {cmd}")
            return _result("error")
    except Exception as e:  # the launcher must never die because of the updater
        _say(f"  updater error: {e}")
        _result("error")


if __name__ == "__main__":
    main(sys.argv)
