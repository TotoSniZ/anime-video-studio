"""The tests never touch the real projects, settings or keys, whatever the order in which they are loaded."""
import os
import sys
import tempfile
from pathlib import Path

if "unittest" in sys.modules and "studio.config" not in sys.modules:
    FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    for name, place in (("STUDIO_DATA", ""), ("STUDIO_SETTINGS", "settings.json"), ("STUDIO_KEYS", "keys.json")):
        os.environ[name] = str(Path(FOLDER.name) / place)
