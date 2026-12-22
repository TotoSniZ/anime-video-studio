"""Higgsfield, an online service paid by use. The cards describe the models with the same words as for fal.

Each request has its own number, saved before sending: after a cut the same one is sent again, and the service never charges it twice.
The exact price is asked (free) just before: above the price the user accepted, nothing is sent.
"""
import asyncio
import os
import random
import re
import uuid
from datetime import datetime

import httpx2

from ..config import Problem
from .fal import Connector as Fal, at, explain

SERVICE = os.environ.get("STUDIO_HIGGSFIELD_ADDRESS", "https://api.higgsfield.ai")      # replaced by a fake service in the tests
TRIES = 6
STEP = 0.02 if os.environ.get("STUDIO_FAST") else 1


class Connector(Fal):
    def headers(self, job):
        return {"Authorization": f"Key {job.key('higgsfield')}"}

    def client(self):
        return httpx2.AsyncClient(timeout=60, follow_redirects=False)

    async def picture(self, path, job):
        """The service only takes addresses: the picture goes to its own storage, deleted after some days."""
        small = await self.shrink(path, job)
        try:
            async with self.client() as http:
                place = await http.post(f"{SERVICE}/files/generate-upload-url", json={"content_type": "image/jpeg"}, headers=self.headers(job))
                if place.status_code >= 400:
                    raise Problem("ai_refused", detail=explain(place))
                place = place.json()
                sent = await http.put(place["upload_url"], content=small.read_bytes(), headers=place["upload_headers"])      # without the key
                if sent.status_code >= 300:
                    raise Problem("ai_failed", detail=f"HTTP {sent.status_code}")
                return place["public_url"]
        except httpx2.HTTPError:
            raise Problem("ai_failed", detail="No connection") from None

    async def check_price(self, http, recipe, body, job):
        try:
            answer = await http.post(f"{SERVICE}/estimate/{recipe['model']}", json=body, headers=self.headers(job))
        except httpx2.HTTPError:
            raise Problem("ai_failed", detail="No connection") from None
        if answer.status_code >= 400:
            raise Problem("ai_refused", detail=explain(answer))
        try:
            price = float(answer.json()["usd"])
        except (ValueError, KeyError, TypeError):
            raise Problem("ai_failed", detail="Price not given") from None
        if price > job.price + 0.01:
            raise Problem("price_changed", price=price, announced=job.price)
        return price

    async def send(self, http, job):
        """The same number for every attempt: the service answers with the same task."""
        sending, answer = job.remote["sending"], None
        for attempt in range(TRIES):
            if attempt:
                await asyncio.sleep(STEP * 2 ** attempt)
            try:
                answer = await http.post(f"{SERVICE}/{sending['model']}", json=sending["body"],
                                         headers={**self.headers(job), "Idempotency-Key": sending["number"]})
            except httpx2.HTTPError:
                answer = None
                continue
            if answer.status_code < 500 and answer.status_code != 429:
                break
        if answer is None or answer.status_code >= 500 and answer.status_code != 503:
            raise Problem("interrupted_paid")                     # perhaps received: the user looks at their account
        if answer.status_code >= 400:
            raise Problem("ai_refused", detail=explain(answer))
        number = str(answer.json().get("request_id", ""))
        if not re.fullmatch(r"[\w-]{1,80}", number):
            raise Problem("ai_failed", detail="No task number")
        job.save_remote({"request_id": number, "price": job.remote.get("price")})

    async def run(self, request, job):
        recipe = self.recipe(request)
        if request["task"] == "convert" and not request.get("draft_id"):
            raise Problem("draft_expired", element="")
        async with self.client() as http:
            if not job.remote:
                body = await self.fields(recipe, request, job, request.get("seed") or random.randrange(1 << 31))
                price = await self.check_price(http, recipe, body, job)
                job.save_remote({"sending": {"model": recipe["model"], "body": body, "number": str(uuid.uuid4())}, "price": price})
            try:
                if "request_id" not in job.remote:
                    await self.send(http, job)
                address = f"{SERVICE}/requests/{job.remote['request_id']}"
                result = await self.finished(http, f"{address}/status", job)
            except asyncio.CancelledError:
                if job.cancelled and "request_id" in job.remote:            # the user's choice, not the Studio closing
                    stopped = await http.post(f"{SERVICE}/requests/{job.remote['request_id']}/cancel", headers=self.headers(job))
                    job.save_remote({**job.remote, "stopped_in_time": stopped.status_code < 300})
                raise
            target = await self.receive(http, at(result, recipe["output"]), request, job, SERVICE)
        meta = {"request_id": job.remote["request_id"]}
        if request.get("draft"):
            meta["draft_id"] = job.remote["request_id"]
            try:                                                            # the service forgets the draft on that day
                meta["draft_expires_at"] = int(datetime.fromisoformat(result["expires_at"]).timestamp() * 1000)
            except (KeyError, TypeError, ValueError):
                pass
        return {"file": target, "meta": meta, "cost": job.remote.get("price")}

    async def finished(self, http, url, job):
        pause = 2
        while True:
            answer = await self.ask(http, url, self.headers(job))
            if answer.status_code >= 400:
                raise Problem("ai_refused", detail=explain(answer))
            result = answer.json()
            state = result.get("status")
            if state == "completed":
                return result
            if state in ("failed", "canceled"):
                raise Problem("ai_failed", detail=str(result.get("error") or state)[:400])
            if state == "nsfw":
                raise Problem("ai_refused", detail=str(result.get("error") or "nsfw")[:400])
            await asyncio.sleep(pause * STEP)
            pause = min(pause * 1.5, 10)
