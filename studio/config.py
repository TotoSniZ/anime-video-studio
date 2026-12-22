"""Paths and small helpers shared by the server, the bridge and the launcher."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("STUDIO_DATA") or ROOT / "data")
RUNTIME = DATA / "runtime.json"      # address and secret of the running Studio
DATABASE = DATA / "messages.db"
SESSION = DATA / "claude-session.json"
SETTINGS = ROOT / "settings.json"     # personal choices, not in Git: {"model": "...", "effort": "..."}
DEFAULT_PORT = 47800
LONG_POLL_S = 20


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path, value):
    """Write to a temporary file first, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
