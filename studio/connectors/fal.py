"""fal.ai, an online service paid by use. The models and their fields are described in the cards, not here.

The task number is saved as soon as the service gives it: after a cut, the work is found again and never paid twice.
"""
import asyncio
import base64
import math
import os
import random
import re
from urllib.parse import urlsplit

import httpx2

from .. import media
from ..config import Problem
from .base import Connector as Base

QUEUE = os.environ.get("STUDIO_FAL_ADDRESS", "https://queue.fal.run")      # replaced by a fake service in the tests
PATIENCE = 120                                                             # failed checks in a row before giving up


def at(value, path):
    """at(result, "video.url") or at(result, "images.0.url")"""
    for part in path.split("."):
        value = value[int(part)] if isinstance(value, list) and value else value.get(part) if isinstance(value, dict) else None
    return value


def explain(answer):
    try:
        data = answer.json()
    except ValueError:
        return f"HTTP {answer.status_code}"
    detail = data.get("detail", data) if isinstance(data, dict) else data
    if isinstance(detail, list):
        detail = "; ".join(str(item.get("msg", item)) if isinstance(item, dict) else str(item) for item in detail)
    return str(detail)[:400]


def trusted(url, service=QUEUE):
    """The key only goes to the service itself."""
    return urlsplit(url)[:2] == urlsplit(service)[:2]


class Connector(Base):
    async def shrink(self, path, job):
        small = job.folder / "sent.jpg"
        await media.ffmpeg("-i", path, "-vf", "scale='min(1600,iw)':'min(1600,ih)':force_original_aspect_ratio=decrease", "-q:v", "3",
                           "-frames:v", "1", small)
        return small

    async def picture(self, path, job):
        """A picture inside the request itself: nothing stays on a sharing site."""
        small = await self.shrink(path, job)
        return "data:image/jpeg;base64," + base64.b64encode(small.read_bytes()).decode()

    async def fields(self, recipe, request, job, seed):
        width, height = request.get("size", (1, 1))
        ratio = min(("9:16", "16:9", "1:1", "4:5"), key=lambda r: abs(int(r.split(":")[0]) / int(r.split(":")[1]) - width / height))
        values = {"prompt": request.get("prompt", ""), "negative": request.get("negative", ""), "seed": seed, "ratio": ratio,
                  "duration_s": math.ceil(request.get("duration_s", 0)), "draft_id": request.get("draft_id")}
        found = {}
        for name, value in recipe["input"].items():
            key = re.fullmatch(r"\{(\w+)\}", value) if isinstance(value, str) else None
            if not key:
                found[name] = value
            elif key[1] in ("start_image", "source_image"):
                found[name] = await self.picture(request[key[1]], job) if request.get(key[1]) else None
            elif key[1] == "references":
                sources = [request["source_image"]] if request.get("source_image") else request.get("references", [])
                found[name] = [await self.picture(path, job) for path in sources]
            else:
                found[name] = values.get(key[1])
        return {name: value for name, value in found.items() if value is not None}

    def recipe(self, request):
        recipes, task = self.card["requests"], request["task"]
        if task == "image" and "edit" in recipes and (request.get("references") or request.get("source_image")):
            return recipes["edit"]
        return recipes[task]

    async def run(self, request, job):
        headers = {"Authorization": f"Key {job.key('fal')}"}
        recipe, seed = self.recipe(request), request.get("seed") or random.randrange(1 << 31)
        if request["task"] == "convert" and not request.get("draft_id"):
            raise Problem("draft_expired", element="")
        async with httpx2.AsyncClient(timeout=60, follow_redirects=False) as http:
            if not job.remote:
                body = await self.fields(recipe, request, job, seed)
                try:
                    answer = await http.post(f"{QUEUE}/{recipe['model']}", json=body, headers=headers)
                except httpx2.ConnectError:
                    raise Problem("ai_failed", detail="No connection") from None       # nothing was sent
                except httpx2.HTTPError:
                    raise Problem("interrupted_paid") from None                         # sent, but no answer: never sent again
                if answer.status_code in (401, 403):
                    raise Problem("ai_refused", detail=explain(answer))
                if answer.status_code >= 400:
                    raise Problem("ai_refused", detail=explain(answer))
                sent = answer.json()
                if not all(trusted(sent[name]) for name in ("status_url", "response_url", "cancel_url")):
                    raise Problem("ai_refused", detail="Unexpected address")
                job.save_remote({**{name: sent[name] for name in ("request_id", "status_url", "response_url", "cancel_url")}, "seed": seed})
            try:
                await self.wait(http, headers, job)
            except asyncio.CancelledError:
                if job.cancelled:                                # the user's choice, not the Studio closing
                    stopped = await http.put(job.remote["cancel_url"], headers=headers)
                    job.save_remote({**job.remote, "stopped_in_time": stopped.status_code < 300})
                raise
            answer = await self.ask(http, job.remote["response_url"], headers)
            if answer.status_code >= 400:
                raise Problem("ai_refused", detail=explain(answer))
            result = answer.json()
            target = await self.receive(http, at(result, recipe["output"]), request, job, QUEUE)
        meta = {name: at(result, path) for name, path in recipe.get("keep", {}).items()}
        cost = at(result, recipe["cost"]) if recipe.get("cost") else None
        return {"file": target, "meta": {**meta, "seed": job.remote.get("seed"), "request_id": job.remote["request_id"]},
                "cost": cost if isinstance(cost, (int, float)) else None}

    async def receive(self, http, url, request, job, service):
        if not url or not (url.startswith("https://") or trusted(url, service)):
            raise Problem("ai_failed", detail="No file in the answer")
        target = job.folder / ("image.png" if request["task"] == "image" else "clip.mp4")
        received = job.folder / "received"
        async with http.stream("GET", url, follow_redirects=True) as stream:       # without the key
            if stream.status_code != 200:
                raise Problem("ai_failed", detail=f"HTTP {stream.status_code}")
            with received.open("wb") as file:
                async for part in stream.aiter_bytes():
                    file.write(part)
        if request["task"] == "image":
            await media.clean_picture(received, target)
        else:
            received.replace(target)
        return target

    async def ask(self, http, url, headers):
        for attempt in range(PATIENCE):
            try:
                answer = await http.get(url, headers=headers)
                if answer.status_code < 500 and answer.status_code != 429:
                    return answer
            except httpx2.HTTPError:
                pass
            await asyncio.sleep(min(10, 1 + attempt))
        raise Problem("ai_failed", detail="No connection")

    async def wait(self, http, headers, job):
        checks = 0
        while True:
            answer = await self.ask(http, job.remote["status_url"], headers)
            if answer.status_code >= 400:
                raise Problem("ai_refused", detail=explain(answer))
            state = answer.json()
            if state.get("status") == "COMPLETED":
                if state.get("error"):
                    raise Problem("ai_refused", detail=str(state["error"])[:400])
                return
            checks += 1
            await job.progress(0.05 if state.get("status") == "IN_QUEUE" else min(0.95, 0.1 + checks / 150))
            await asyncio.sleep(0.05 if "127.0.0.1" in QUEUE else 2)
