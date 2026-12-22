"""ComfyUI on this computer: pictures, music and clips, from the recipes in ai/workflows/."""
import asyncio
import atexit
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx2

from .. import ais, media
from ..config import AI_CARDS, DATA, Problem, quiet_process, tie
from .base import Connector as Base

PLACES = [Path(p) for p in ("C:/ComfyUI_windows_portable", "D:/ComfyUI_windows_portable", Path.home() / "ComfyUI_windows_portable",
                            Path.home() / "ComfyUI")]
IDLE_S = 180
started = {}                                       # the ComfyUI started by the Studio, if any


def address():
    return ais.settings().get("comfyui_address", "http://127.0.0.1:8188")


def folder():
    """The folder that contains main.py."""
    chosen = ais.settings().get("comfyui_folder")
    for place in [Path(chosen)] if chosen else PLACES:
        for path in (place, place / "ComfyUI"):
            if (path / "main.py").is_file():
                return path
    return None


def python_of(path):
    for candidate in (path.parent / "python_embeded/python.exe", path / ".venv/Scripts/python.exe", path / ".venv/bin/python",
                      path / "venv/Scripts/python.exe", path / "venv/bin/python"):
        if candidate.is_file():
            return candidate
    return None


async def alive(http):
    try:
        return (await http.get("/system_stats", timeout=3)).status_code == 200
    except httpx2.HTTPError:
        return False


@atexit.register
def stop():
    if started.get("process"):
        started["process"].terminate()


async def start(http, job):
    """Start ComfyUI without any window, reachable from this computer only."""
    if await alive(http):
        return
    path = folder()
    if not path or not python_of(path):
        raise Problem("comfyui_missing")
    process = started.get("process")
    if not process or process.poll() is not None:
        port = address().rsplit(":", 1)[-1]
        with (DATA / "comfyui.log").open("ab") as log:
            started["process"] = process = subprocess.Popen(
                [str(python_of(path)), "-s", "main.py", "--listen", "127.0.0.1", "--port", port, "--disable-all-custom-nodes",
                 "--disable-auto-launch"], cwd=path, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **quiet_process())
        started["job"] = tie(process)
    for _ in range(180):
        if await alive(http):
            return
        if process.poll() is not None:
            break
        await job.progress(0.02)
        await asyncio.sleep(1)
    raise Problem("ai_failed", detail="ComfyUI did not start, see data/comfyui.log")


async def rest(queue):
    """Give the graphics memory back when nothing more is asked."""
    await asyncio.sleep(IDLE_S)
    if started.get("process") and not queue.rows("lane='gpu' AND state IN ('queued','running')"):
        async with httpx2.AsyncClient(base_url=address(), trust_env=False) as http:
            try:
                await http.post("/free", json={"unload_models": True, "free_memory": True})
            except httpx2.HTTPError:
                pass


def fill(recipe, values):
    """Put the values in the recipe. A part whose picture is missing is taken out with its links."""
    graph = json.loads(json.dumps(recipe))
    removed = set()
    for number, node in graph.items():
        for name, value in node["inputs"].items():
            if isinstance(value, str) and (whole := re.fullmatch(r"\{(\w+)\}", value)):
                node["inputs"][name] = values.get(whole[1])
                if values.get(whole[1]) is None:
                    removed.add(number)
    graph = {number: node for number, node in graph.items() if number not in removed}
    for node in graph.values():
        node["inputs"] = {name: value for name, value in node["inputs"].items()
                          if not (isinstance(value, list) and value and str(value[0]) in removed)}
    return graph


def area(size, pixels, step=64):
    """Same shape, with the number of pixels the model prefers."""
    width, height = size
    scale = (pixels / (width * height)) ** 0.5
    return round(width * scale / step) * step, round(height * scale / step) * step


class Connector(Base):
    def status(self):
        path = folder()
        if not path or not python_of(path):
            return {"ready": False, "reason": "comfyui_missing"}
        if any(not (path / "models" / name).is_file() for name in self.card["models"]):
            return {"ready": False, "reason": "model_missing"}
        return {"ready": True}

    def words(self, request, recipe):
        """Tags or sentences, as this recipe prefers."""
        card, extra = self.card, request.get("instruction", "")
        if recipe == "text" and request["task"] == "image":
            tags = ", ".join(part for part in [request.get("tags"), *request.get("people_tags", []), request.get("place_tags")] if part)
            return f"{card.get('prompt_before', '')}{tags or request['prompt']}{f', {extra}' if tags and extra else ''}"
        if recipe == "references":
            names = [*request.get("people", []), *(["the setting"] if request.get("place") else [])]
            seen = " ".join(f"Picture {i} shows {name}." for i, name in enumerate(names[:len(request["references"])], 1))
            return (f"{seen} Draw one new anime illustration with exactly these characters, same faces, same hair, same clothes, in this "
                    f"setting. {request['prompt']}")
        if recipe == "edit":
            return f"{extra or request['prompt']} Keep everything else identical."
        return request["prompt"]

    async def enlarge(self, request, job):
        """Enlarge a clip some pictures at a time, so that a long one fits in the memory."""
        source, few, parts = Path(request["source"]), self.card["pictures_at_once"], []
        count, rate = await media.pictures_in(source)
        recipe = json.loads((AI_CARDS / "workflows" / self.card["workflows"]["upscale"]).read_text(encoding="utf-8"))
        async with httpx2.AsyncClient(base_url=address(), timeout=httpx2.Timeout(60), trust_env=False) as http:
            await start(http, job)
            name = await self.lend(http, source, f"{job.id}-source{source.suffix}")
            for first in range(0, count, few):
                values = {"video": name, "first": first, "few": few, "width": request["size"][0], "height": request["size"][1], "fps": rate}
                part = job.folder / f"part-{len(parts)}.mp4"
                part.write_bytes(await self.ask(http, fill(recipe, values), None, "upscale"))
                parts.append(part)
                await job.progress(min(0.95, (first + few) / count))
        started["rest"] = asyncio.create_task(rest(job.queue))
        target = job.folder / "large.mp4"
        await media.glue(parts, source, target)
        return {"file": target, "meta": {}}

    async def lend(self, http, path, name):
        answer = await http.post("/upload/image", data={"overwrite": "true", "subfolder": "studio"},
                                 files={"image": (name, Path(path).read_bytes())})
        return f"studio/{answer.json()['name']}"

    async def ask(self, http, graph, job, recipe, found=None):
        """Give the recipe to ComfyUI, wait, and bring the file back. job: None when the progress is counted elsewhere."""
        answer = await http.post("/prompt", json={"prompt": graph})
        if answer.status_code != 200:
            raise Problem("ai_failed", detail=answer.text[:400])
        number = answer.json()["prompt_id"]
        try:
            output = await self.wait(http, number, job, recipe)
        except asyncio.CancelledError:
            await http.post("/queue", json={"delete": [number]})
            await http.post("/interrupt", json={"prompt_id": number})
            raise
        if found is not None:
            found.update(output)
        content = await http.get("/view", params={"filename": output["filename"], "subfolder": output.get("subfolder", ""),
                                                  "type": output.get("type", "output")})
        return content.content

    async def run(self, request, job):
        if request["task"] == "upscale":
            return await self.enlarge(request, job)
        recipes = self.card["workflows"]
        if request.get("source_image") and "edit" in recipes:
            recipe = "edit"
        elif request.get("references") and "references" in recipes:
            recipe = "references"
        else:
            recipe = "text"
        seed = request.get("seed") or random.randrange(1 << 48)
        width, height = area(request["size"], self.card.get("pixels", 1024 * 1024), self.card.get("step", 64))
        length = request.get("duration_s", 0)
        frames = max(5, round(length * self.card.get("fps", 24) / 4) * 4 + 1)
        values = {"prompt": self.words(request, recipe), "negative": request.get("negative", ""), "seed": seed, "width": width,
                  "height": height, "seconds": float(length), "frames": frames}
        limits = httpx2.Timeout(60)
        async with httpx2.AsyncClient(base_url=address(), timeout=limits, trust_env=False) as http:
            await start(http, job)
            pictures = {"source_image": request.get("source_image") or None, "start_image": request.get("start_image")}
            for index, path in enumerate((request.get("references") or [])[:3], 1):
                pictures[f"reference_{index}"] = path
            for name, path in pictures.items():
                if path:
                    values[name] = await self.lend(http, path, f"{job.id}-{name}{Path(path).suffix}")
            graph = fill(json.loads((AI_CARDS / "workflows" / recipes[recipe]).read_text(encoding="utf-8")), values)
            output = {}
            content = await self.ask(http, graph, job, recipe, output)
        received = job.folder / f"received{Path(output['filename']).suffix}"
        received.write_bytes(content)
        target = received
        if request["task"] == "video":
            target = job.folder / "clip.mp4"
            await media.ffmpeg("-i", received, *media.ENCODE, target)
        elif request["task"] == "music":
            target = job.folder / "music.wav"
            await media.ffmpeg("-i", received, "-ar", "48000", target)
        started["rest"] = asyncio.create_task(rest(job.queue))
        return {"file": target, "meta": {"seed": seed, "recipe": recipe}}

    async def wait(self, http, number, job, recipe):
        usual, begun, silent = self.card.get("usual_s", {}).get(recipe, 30), time.monotonic(), 0
        while True:
            await asyncio.sleep(0.5)
            if job:
                await job.progress(min(0.95, (time.monotonic() - begun) / usual * 0.9))
            try:
                found = (await http.get(f"/history/{number}")).json().get(number)
                silent = 0
            except (httpx2.HTTPError, ValueError):
                silent += 1
                if silent > 60:
                    raise Problem("ai_failed", detail="ComfyUI stopped") from None
                continue
            if not found:
                continue
            if found["status"].get("status_str") == "error":
                detail = next((data.get("exception_message", "") for name, data in found["status"].get("messages", [])
                               if name == "execution_error"), "")
                raise Problem("ai_failed", detail=detail[:400])
            files = [item for node in found["outputs"].values() for items in node.values() if isinstance(items, list)
                     for item in items if isinstance(item, dict) and item.get("filename")]
            if not files:
                raise Problem("ai_failed", detail="ComfyUI returned no file")
            return next((file for file in files if file.get("type") == "output"), files[0])        # not the preview of what was lent


if sys.platform != "win32":
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
