"""Paths and small helpers shared by every part of the Studio."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("STUDIO_DATA") or ROOT / "data")
PROJECTS = Path(os.environ.get("STUDIO_PROJECTS") or (DATA / "projects" if os.environ.get("STUDIO_DATA")
                                                      else ROOT / "projects"))
RUNTIME = DATA / "runtime.json"      # address and secret of the running Studio
DATABASE = DATA / "messages.db"
JOBS = DATA / "jobs.db"
SESSION = DATA / "claude-session.json"
# Personal choices, not in Git: Claude's model and effort, the AI for each need, language...
SETTINGS = Path(os.environ.get("STUDIO_SETTINGS") or ROOT / "settings.json")
KEYS = Path(os.environ.get("STUDIO_KEYS") or Path.home() / ".studio-ai" / "keys.json")   # outside every project and Git
AI_CARDS = ROOT / "ai"
TEMPLATES = ROOT / "templates"
GUIDES = ROOT / "guides"
DEFAULT_PORT = 47800
LONG_POLL_S = 20
FORMAT = 1                           # number written in every project file


def languages():
    """The languages of the page: one file each in web/locales. English is the base: what a translation lacks is shown in English."""
    return {path.stem: (read_json(path) or {}).get("language_name", path.stem) for path in sorted((ROOT / "studio/web/locales").glob("*.json"))}


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_text(path, text):
    """Write to a temporary file first, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    for attempt in range(20):        # Windows: an antivirus may hold the file for a moment
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            import time
            time.sleep(0.05)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def quiet_process():
    """Options for a helper program: no window, and lower priority than the player."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return {}


def tie(process):
    """Windows: a helper program stops with the Studio, even if the window is closed abruptly. Keep the returned value."""
    if sys.platform != "win32":
        return None
    import win32job
    job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
    win32job.AssignProcessToJobObject(job, int(process._handle))
    return job


class Problem(Exception):
    """An error the user can understand. `code` is a key of the locale files."""

    def __init__(self, code, **details):
        super().__init__(code)
        self.code, self.details = code, details
