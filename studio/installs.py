"""Installations started from « Tools and budget ». Short, readable, from official addresses only."""
import asyncio
import shutil
import sys

from .config import DATA, ROOT, Problem, quiet_process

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
        self.notify, self.running = notify, {}

    def known(self):
        return {name: {"size_gb": recipe["size_gb"], "source": recipe["source"]} for name, recipe in RECIPES.items()}

    def view(self):
        return self.running

    def start(self, name):
        if name not in RECIPES:
            raise Problem("install_unknown")
        if self.running.get(name, {}).get("state") == "running":
            raise Problem("in_progress", element=name)
        if shutil.disk_usage(ROOT).free < (RECIPES[name]["size_gb"] + 5) * 1e9:
            raise Problem("disk_full")
        self.running[name] = {"state": "running", "step": 0, "steps": len(RECIPES[name]["steps"]), "line": ""}
        self.task = asyncio.create_task(self.run(name))

    async def run(self, name):
        state = self.running[name]
        try:
            with (DATA / f"install-{name}.log").open("ab") as log:
                for number, command in enumerate(RECIPES[name]["steps"], 1):
                    state["step"] = number
                    if command[0].startswith("PYTHON-"):
                        found = await asyncio.to_thread(old_python)
                        if not found:
                            state.update(state="failed", line="Python 3.10 - 3.12: https://www.python.org/downloads/")
                            return
                        command = [*found, *command[1:]]
                    process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE,
                                                                   stderr=asyncio.subprocess.STDOUT, **quiet_process())
                    async for line in process.stdout:
                        log.write(line)
                        state["line"] = line.decode(errors="replace").strip()[-160:] or state["line"]
                    if await process.wait():
                        state["state"] = "failed"
                        return
                    await self.notify()
            state["state"] = "done"
        except Exception as error:
            state.update(state="failed", line=str(error)[:200])
        finally:
            await self.notify()
