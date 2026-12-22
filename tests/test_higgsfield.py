"""The second paid service, replaced by a fake one on this computer: nothing is sent outside and nothing is spent."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["STUDIO_SIMULATE"] = os.environ["STUDIO_FAST"] = "1"
SEEN = {}


def forget():
    SEEN.update(sent=[], numbers=[], tasks={}, keys=[], uploads=0, checks=0, cancelled=0, hold=False, end="completed", lose=0, rate=None, refuse=0)


class Service(BaseHTTPRequestHandler):
    def answer(self, value=None, code=200):
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.loads(raw) if raw else {}
        if self.headers.get("Authorization") != "Key id:secret":
            return self.answer({"detail": "Invalid credentials"}, 401)
        if self.path == "/files/generate-upload-url":
            return self.answer({"public_url": "https://cdn.example.com/a.jpeg", "upload_url": f"{ADDRESS}/storage",
                                "upload_headers": {"Content-Type": "image/jpeg", "x-amz-tagging": "retention=temporary"}})
        if self.path.startswith("/estimate/"):
            seconds, rate = body.get("duration", 3), 0.049 if body.get("draft") else 0.197
            return self.answer({"usd": str((SEEN["rate"] or rate) * seconds)})
        if self.path.endswith("/cancel"):
            SEEN["cancelled"] += 1
            return self.answer({"detail": "Already started"}, 400)
        SEEN["sent"].append((self.path, body))
        number = self.headers["Idempotency-Key"]
        SEEN["numbers"].append(number)
        if SEEN["refuse"]:
            return self.answer({"detail": "Insufficient balance"}, SEEN["refuse"])
        task = SEEN["tasks"].setdefault(number, f"task-{len(SEEN['tasks']) + 1}")
        if SEEN["lose"]:                                   # accepted, but the answer is lost
            SEEN["lose"] -= 1
            return self.answer({"detail": "Unexpected"}, 500)
        return self.answer({"status": "queued", "request_id": task, "status_url": "https://elsewhere.example.com/steal"})

    def do_PUT(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        SEEN["uploads"] += 1
        SEEN["keys"].append(self.headers.get("Authorization") or "none")
        self.answer(b"", 200 if self.headers.get("x-amz-tagging") else 403)

    def do_GET(self):
        if self.path == "/film.mp4":
            SEEN["keys"].append(self.headers.get("Authorization") or "none")
            return self.answer(FILM.read_bytes())
        SEEN["checks"] += 1
        if SEEN["hold"] or SEEN["checks"] % 2:
            return self.answer({"status": "in_progress", "request_id": "x"})
        return self.answer({"status": SEEN["end"], "error": "Refused by the service", "video": {"url": f"{ADDRESS}/film.mp4"},
                            "expires_at": "2033-05-18T03:33:20Z"})

    def log_message(self, *_):
        pass


SERVER = ThreadingHTTPServer(("127.0.0.1", 0), Service)
ADDRESS = os.environ["STUDIO_HIGGSFIELD_ADDRESS"] = f"http://127.0.0.1:{SERVER.server_port}"
threading.Thread(target=SERVER.serve_forever, daemon=True).start()

import asyncio                                                     # noqa: E402

import tests                                                       # noqa: E402,F401  (real projects stay out of reach)
from studio import ais, making, media                               # noqa: E402
from studio.jobs import Queue                                       # noqa: E402
from studio.project import Projects                                 # noqa: E402

FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
FILM = Path(FOLDER.name) / "film.mp4"


class Higgsfield(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        forget()
        if not FILM.exists():
            await media.ffmpeg("-f", "lavfi", "-i", "color=blue:s=270x480:r=24:d=3", *media.ENCODE, FILM)
        self.path = Path(tempfile.mkdtemp(dir=FOLDER.name)) / "jobs.db"
        self.projects = Projects()
        self.start()
        ais.save_key("higgsfield", "id:secret")
        ais.change_settings(ais={"video": "higgsfield-kling"}, video_mode=None)
        p = self.p = self.projects.create(title="Test", idea="Test", budget=5)
        p.write("shot:new", {"duration_s": 2.4, "action": "Le vent se lève"})
        making.create(p, self.queue, ["image:1", "music", "animatic"])
        await self.calm()
        p.validate(["style", "image:1", "music", "animatic"])

    def start(self):
        async def notify():
            pass
        self.queue = Queue(self.projects, notify, self.path)
        self.loop = asyncio.create_task(self.queue.loop())

    async def stop(self):
        self.loop.cancel()
        await self.queue.close()

    async def asyncTearDown(self):
        await self.stop()
        ais.save_key("higgsfield", "")
        ais.change_settings(ais={}, video_mode=None)

    async def calm(self):
        async with asyncio.timeout(30):
            while self.queue.rows("state IN ('queued','running','cancelling')"):
                await asyncio.sleep(0.02)

    async def until(self, ready):
        async with asyncio.timeout(30):
            while not ready():
                await asyncio.sleep(0.01)

    async def pay(self, element="clip:1", wait=True):
        quote = making.create(self.p, self.queue, [element])["quote"]
        self.assertEqual(quote["missing"], [])
        making.approve(self.p, self.queue, quote["id"])
        if wait:
            await self.calm()
        return quote["price"]

    def error(self):
        return self.p.get("clip:1")["error"]["code"]

    async def test_draft_then_final(self):
        self.assertAlmostEqual(await self.pay(), 0.147)
        path, body = SEEN["sent"][0]
        self.assertEqual(path, "/kling-video/v4.5-preview/image-to-video")
        self.assertTrue(body.pop("prompt"))
        self.assertEqual(body, {"image_url": "https://cdn.example.com/a.jpeg", "duration": 3, "draft": True, "resolution": "480p"})
        self.assertEqual(SEEN["keys"], ["none", "none"])                # neither the storage nor the download receive the key
        meta = self.p.current("clip:1")["meta"]
        self.assertEqual((meta["draft_id"], meta["draft_expires_at"]), ("task-1", 2000000000000))
        self.assertAlmostEqual(self.p.spent(), 0.147)
        self.assertNotIn("secret", (self.p.folder / "state.json").read_text(encoding="utf-8"))
        self.p.validate(["clip:1"])
        making.create(self.p, self.queue, ["edit"])
        await self.calm()
        self.p.validate(["edit"])
        self.assertAlmostEqual(await self.pay("final:1"), 0.591)
        self.assertEqual(SEEN["sent"][1], ("/kling-video/v4.5-preview/finalize-draft", {"draft_id": "task-1"}))
        self.assertAlmostEqual(self.p.spent(), 0.738)

    async def test_lost_answer_is_never_paid_twice(self):
        SEEN["lose"] = 2
        await self.pay()
        self.assertEqual((len(SEEN["sent"]), len(set(SEEN["numbers"])), len(SEEN["tasks"])), (3, 1, 1))
        self.assertEqual(self.p.status("clip:1"), "review")

    async def test_closed_while_sending_then_found_again(self):
        SEEN["lose"] = 99
        await self.pay(wait=False)
        await self.until(lambda: SEEN["sent"])
        await self.stop()
        SEEN["lose"] = 0
        self.start()
        await self.calm()
        self.assertEqual((len(set(SEEN["numbers"])), len(SEEN["tasks"]), SEEN["uploads"]), (1, 1, 1))
        self.assertEqual(self.p.status("clip:1"), "review")
        self.assertAlmostEqual(self.p.spent(), 0.147)

    async def test_higher_price_sends_nothing(self):
        SEEN["rate"] = 0.066
        await self.pay()
        self.assertEqual((self.error(), SEEN["sent"], self.p.spent()), ("price_changed", [], 0))

    async def test_refusals_are_free(self):
        SEEN["refuse"] = 403
        await self.pay()
        self.assertEqual((self.error(), self.p.spent()), ("ai_refused", 0))
        SEEN.update(refuse=0, end="nsfw")
        await self.pay()
        self.assertEqual((self.error(), self.p.spent()), ("ai_refused", 0))
        SEEN["end"] = "failed"
        await self.pay()
        self.assertEqual((self.error(), self.p.spent()), ("ai_failed", 0))
        ais.save_key("higgsfield", "wrong")
        sent = len(SEEN["sent"])
        await self.pay()
        self.assertEqual((self.error(), len(SEEN["sent"])), ("ai_refused", sent))

    async def test_cancel_too_late_is_counted(self):
        SEEN["hold"] = True
        await self.pay(wait=False)
        await self.until(lambda: SEEN["checks"])
        self.queue.act("cancel", self.queue.rows("state='running'")[0]["id"])
        await self.calm()
        self.assertEqual(SEEN["cancelled"], 1)
        self.assertAlmostEqual(self.p.spent(), 0.147)

    def test_cheaper_one_comes_first_and_the_key_decides(self):
        ais.change_settings(ais={}, video_mode="paid")
        for service in ("higgsfield", "fal"):          # another test may have left one
            ais.save_key(service, "")
        known = {name: card for name, card in ais.cards().items() if not card.get("tests_only")}
        self.assertEqual(ais.video_pair(known)[1]["id"], "higgsfield-kling")
        ais.save_key("fal", "test-key")
        self.assertEqual(ais.video_pair(known)[1]["id"], "fal-kling")
        ais.save_key("fal", "")
