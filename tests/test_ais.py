"""The connectors, without any network and without spending: the online service is replaced by a fake one on this computer."""
import asyncio
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("STUDIO_DATA", FOLDER.name)
os.environ["STUDIO_SETTINGS"], os.environ["STUDIO_KEYS"] = str(Path(FOLDER.name) / "settings.json"), str(Path(FOLDER.name) / "keys.json")
os.environ["STUDIO_SIMULATE"] = os.environ["STUDIO_FAST"] = "1"
SEEN = {"posts": [], "keys": [], "cancelled": 0, "checks": 0, "hold": False, "refuse": False}


class Service(BaseHTTPRequestHandler):
    def answer(self, value, code=200, kind="application/json"):
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN["posts"].append((self.path, body))
        SEEN["keys"].append(self.headers.get("Authorization"))
        if SEEN["refuse"]:
            return self.answer({"detail": [{"msg": "Refused picture", "type": "content_policy_violation"}]}, 422)
        base = f"{ADDRESS}/task/{len(SEEN['posts'])}"
        return self.answer({"request_id": f"r{len(SEEN['posts'])}", "status_url": f"{base}/status", "response_url": base, "cancel_url": f"{base}/cancel"})

    def do_PUT(self):
        SEEN["cancelled"] += 1
        self.answer({"status": "ALREADY_COMPLETED"}, 400)

    def do_GET(self):
        if self.path == "/film.mp4":
            SEEN["keys"].append(self.headers.get("Authorization") or "none")
            return self.answer(FILM.read_bytes(), kind="video/mp4")
        if self.path.endswith("/status"):
            SEEN["checks"] += 1
            return self.answer({"status": "IN_PROGRESS" if SEEN["hold"] or SEEN["checks"] % 3 else "COMPLETED"})
        return self.answer({"video": {"url": f"{ADDRESS}/film.mp4"}, "draft_id": "d1", "draft_expires_at": 1999999999999})

    def log_message(self, *_):
        pass


SERVER = ThreadingHTTPServer(("127.0.0.1", 0), Service)
ADDRESS = os.environ["STUDIO_FAL_ADDRESS"] = f"http://127.0.0.1:{SERVER.server_port}"
threading.Thread(target=SERVER.serve_forever, daemon=True).start()

from studio import ais, making, media                               # noqa: E402
from studio.config import AI_CARDS, Problem                         # noqa: E402
from studio.jobs import Queue                                       # noqa: E402
from studio.project import Projects                                 # noqa: E402

FILM = Path(FOLDER.name) / "film.mp4"


class Online(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        SEEN.update(posts=[], keys=[], cancelled=0, checks=0, hold=False, refuse=False)
        if not FILM.exists():
            await media.ffmpeg("-f", "lavfi", "-i", "color=red:s=270x480:r=24:d=3", *media.ENCODE, FILM)
        self.path = Path(tempfile.mkdtemp(dir=FOLDER.name)) / "jobs.db"
        self.projects = Projects()
        self.start()
        ais.save_key("fal", "test-key")
        ais.change_settings(ais={"video": "fal-kling"})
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

    async def calm(self):
        async with asyncio.timeout(30):
            while self.queue.rows("state IN ('queued','running','cancelling')"):
                await asyncio.sleep(0.02)

    def pay(self, element):
        quote = making.create(self.p, self.queue, [element])["quote"]
        self.assertEqual(quote["missing"], [])
        making.approve(self.p, self.queue, quote["id"])
        return quote["price"]

    async def test_draft_then_conversion(self):
        self.assertAlmostEqual(self.pay("clip:1"), 0.198)               # 2.4 s becomes 3 whole seconds
        await self.calm()
        path, body = SEEN["posts"][0]
        self.assertEqual((path, body["duration"], body["resolution"]), ("/kling/v4.5-preview/image-to-video", 3, "480p"))
        self.assertTrue(body["start_image_url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(SEEN["keys"], ["Key test-key", "none"])        # the key never goes with the download
        self.assertEqual(self.p.current("clip:1")["meta"]["draft_id"], "d1")
        self.assertEqual(self.p.spent(), 0.198)
        self.assertNotIn("test-key", (self.p.folder / "state.json").read_text(encoding="utf-8"))
        self.p.validate(["clip:1"])
        making.create(self.p, self.queue, ["edit"])
        await self.calm()
        self.p.validate(["edit"])
        self.assertAlmostEqual(self.pay("final:1"), 0.738)
        await self.calm()
        self.assertEqual(SEEN["posts"][1], ("/kling/v4.5-preview/draft-to-video", {"draft_id": "d1"}))

    async def test_found_again_after_a_cut_and_never_sent_twice(self):
        SEEN["hold"] = True
        self.pay("clip:1")
        while not SEEN["checks"]:
            await asyncio.sleep(0.02)
        await self.stop()                                               # the Studio closes
        self.assertEqual(SEEN["cancelled"], 0)
        SEEN["hold"] = False
        self.start()
        await self.calm()
        self.assertEqual(len(SEEN["posts"]), 1)
        self.assertEqual(self.p.status("clip:1"), "review")
        self.assertEqual(self.p.spent(), 0.198)

    async def test_cancel_too_late_is_counted_and_refusal_is_free(self):
        SEEN["hold"] = True
        self.pay("clip:1")
        while not SEEN["checks"]:
            await asyncio.sleep(0.02)
        self.queue.act("cancel", self.queue.rows("state='running'")[0]["id"])
        await self.calm()
        self.assertEqual((SEEN["cancelled"], self.p.spent()), (1, 0.198))
        SEEN["refuse"] = True
        self.pay("clip:1")
        await self.calm()
        self.assertEqual(self.p.spent(), 0.198)
        self.assertEqual(self.p.get("clip:1")["error"]["details"]["detail"], "Refused picture")


class SecondAi(unittest.IsolatedAsyncioTestCase):
    """A made-up AI with other limits, added with its card only, as ADD-AN-AI.md says."""

    async def test_card_only(self):
        cards = Path(tempfile.mkdtemp(dir=FOLDER.name))
        for path in AI_CARDS.glob("*.json"):
            (cards / path.name).write_bytes(path.read_bytes())
        (cards / "short-ai.json").write_text(json.dumps({
            "format": 1, "id": "short-ai", "name": {"fr": "IA courte", "en": "Short AI"}, "connector": "simulator", "tasks": ["video"],
            "access": "online", "lane": "online", "inputs": ["text", "start_image"], "duration_s": [1, 10], "draft": False, "sound": False,
            "price": {"per_s": 0.1}, "checked_on": "2026-12-22"}), encoding="utf-8")

        async def notify():
            pass
        original, ais.AI_CARDS = ais.AI_CARDS, cards
        projects = Projects()
        queue = Queue(projects, notify, cards / "jobs.db")
        loop = asyncio.create_task(queue.loop())

        async def make(*elements):
            quote = making.create(p, queue, list(elements)).get("quote")
            if quote:
                making.approve(p, queue, quote["id"])
            async with asyncio.timeout(60):
                while queue.rows("state IN ('queued','running')"):
                    await asyncio.sleep(0.02)
            self.assertEqual(queue.rows("state='failed'"), [])
            p.validate(list(elements))
            return quote and quote["price"]
        try:
            ais.change_settings(ais={"video": "short-ai"})
            p = projects.create(title="Second", idea="Test", budget=5)
            p.write("shot:new", {"duration_s": 2, "action": "Le vent"})
            await make("image:1", "music", "animatic")
            p.validate(["style"])
            self.assertAlmostEqual(await make("clip:1"), 0.2)
            self.assertNotIn("draft_id", p.current("clip:1")["meta"])
            await make("edit")
            self.assertFalse(await make("final:1"))                    # nothing to convert: no second payment
            await make("finish")
            await make("export")
            self.assertTrue(p.path_of("export").is_file())
            self.assertEqual(p.spent(), 0.2)
            p.write("shot:new", {"duration_s": 12, "action": "Trop long"})
            await make("image:2", "animatic")
            with self.assertRaises(Problem) as refused:
                quote = making.create(p, queue, ["clip:2"])["quote"]
                making.approve(p, queue, quote["id"])
            self.assertEqual(refused.exception.code, "too_long")
        finally:
            ais.AI_CARDS = original
            loop.cancel()
            await queue.close()


class Cards(unittest.TestCase):
    def test_every_card_is_complete(self):
        for name, card in ais.cards().items():
            with self.subTest(name):
                self.assertTrue({"name", "tasks", "access", "inputs", "price", "checked_on"} <= set(card))
                self.assertIn("ready", ais.status(card))
                for recipe in card.get("workflows", {}).values():
                    graph = json.loads((AI_CARDS / "workflows" / recipe).read_text(encoding="utf-8"))
                    links = {value[0] for node in graph.values() for value in node["inputs"].values() if isinstance(value, list)}
                    self.assertLessEqual(links, set(graph))

    def test_no_ai_name_in_the_program(self):
        names = re.compile(r"kling|nano-banana|illustrious|ace-step|wan-2", re.I)
        root = AI_CARDS.parent
        for path in [*root.glob("studio/*.py"), *root.glob("studio/web/*.js"), *root.glob("templates/*.json")]:
            with self.subTest(path.name):
                self.assertIsNone(names.search(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
