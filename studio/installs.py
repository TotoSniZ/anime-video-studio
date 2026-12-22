"""Installations started from « Tools and budget ». Short, readable, from official addresses only."""
import asyncio
import shutil
import sys
import time

from . import ais
from .config import DATA, ROOT, Problem, quiet_process, tie

VOXCPM = ROOT / ".voxcpm"
PYTHON = VOXCPM / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

RECIPES = {
    "dictation": {
        "size_gb": 0.9, "source": "pypi.org, huggingface.co/Systran",
        "steps": [[sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r",
                   str(ROOT / "requirements-dictation.txt")],
                  [sys.executable, "-c", "from faster_whisper.utils import download_model as d; d('base'); d('small')"]]},
    "voxcpm": {
        "size_gb": 8, "source": "pypi.org, pytorch.org, huggingface.co/openbmb/VoxCPM2",
        "steps": [["PYTHON-3.12", "-m", "venv", str(VOXCPM)],
                  [str(PYTHON), "-m", "pip", "install", "torch", "torchaudio", "--index-url",
                   "https://download.pytorch.org/whl/cu128"],
                  [str(PYTHON), "-m", "pip", "install", "voxcpm", "soundfile"],
                  [str(PYTHON), "-c", "from huggingface_hub import snapshot_download as d; d('openbmb/VoxCPM2')"]]},
}


def recipes():
    """The ones above, and the AIs whose card lists files to download: one step for each file."""
    found = dict(RECIPES)
    for name, card in ais.cards().items():
        if files := card.get("downloads"):
            found[name] = {"size_gb": round(sum(file["bytes"] for file in files) / 1e9, 1),
                           "source": ", ".join(sorted({"/".join(file["url"].split("/")[2:5]) for file in files})),
                           "steps": [[sys.executable, "-m", "studio.fetch", name, str(number)] for number in range(len(files))]}
    return found


def old_python():
    """VoxCPM2 needs Python 3.10 to 3.12."""
    for version in ("3.12", "3.11", "3.10"):
        if sys.platform == "win32" and shutil.which("py"):
            import subprocess
            if subprocess.run(["py", f"-{version}", "-c", ""], capture_output=True, **quiet_process()).returncode == 0:
                return ["py", f"-{version}"]
        elif shutil.which(f"python{version}"):
            return [f"python{version}"]
    return None


class Installs:
    def __init__(self, notify):
        self.notify, self.running, self.process = notify, {}, {}

    def known(self):
        return {name: {"size_gb": recipe["size_gb"], "source": recipe["source"]} for name, recipe in recipes().items()}

    def view(self):
        return self.running

    def start(self, name):
        recipe = recipes().get(name)
        if not recipe:
            raise Problem("install_unknown")
        if self.running.get(name, {}).get("state") == "running":
            raise Problem("in_progress", element=name)
        if shutil.disk_usage(ROOT).free < (recipe["size_gb"] + 5) * 1e9:
            raise Problem("disk_full")
        self.running[name] = {"state": "running", "step": 0, "steps": len(recipe["steps"]), "line": ""}
        self.task = asyncio.create_task(self.run(name, recipe["steps"]))

    def stop(self, name):
        """A stopped download continues where it was at the next start."""
        if self.running.get(name, {}).get("state") == "running":
            self.running[name]["state"] = "stopped"
            if process := self.process.get(name):
                process.terminate()

    async def run(self, name, steps):
        state = self.running[name]
        try:
            with (DATA / f"install-{name}.log").open("ab") as log:
                for number, command in enumerate(steps, 1):
                    state["step"] = number
                    if command[0].startswith("PYTHON-"):
                        found = await asyncio.to_thread(old_python)
                        if not found:
                            state.update(state="failed", line="Python 3.10 - 3.12: https://www.python.org/downloads/")
                            return
                        command = [*found, *command[1:]]
                    process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE,
                                                                   stderr=asyncio.subprocess.STDOUT, cwd=ROOT, **quiet_process())
                    self.process[name] = process
                    job = tie(process._transport.get_extra_info("subprocess"))      # stops with the Studio
                    shown = 0
                    await self.notify()
                    async for line in process.stdout:
                        log.write(line)
                        state["line"] = line.decode(errors="replace").strip()[-160:] or state["line"]
                        if time.monotonic() - shown > 3:
                            shown = time.monotonic()
                            await self.notify()
                    code = await process.wait()
                    del job
                    if state["state"] == "stopped":
                        return
                    if code:
                        state["state"] = "failed"
                        return
                    await self.notify()
            state["state"] = "done"
            ais.READY.clear()
        except Exception as error:
            state.update(state="failed", line=str(error)[:200])
        finally:
            await self.notify()
