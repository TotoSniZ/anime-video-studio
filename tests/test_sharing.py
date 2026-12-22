"""The clips shared between the free AI and the paid one, and the download of a model. Nothing is spent, nothing leaves the computer."""
import asyncio
import hashlib
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["STUDIO_SIMULATE"] = os.environ["STUDIO_FAST"] = "1"

import tests                                                       # noqa: E402,F401  (real projects stay out of reach)
from studio import ais, costs, fetch, making                        # noqa: E402
from studio.actions import Actions                                  # noqa: E402
from studio.config import Problem                                   # noqa: E402
from studio.installs import Installs                                # noqa: E402
from studio.jobs import Queue                                       # noqa: E402
from studio.project import Projects                                 # noqa: E402

FREE, PAID, ONLINE = "simulator", "simulator-paid", "fal-kling"


class Sharing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def notify():
            pass
        ais.change_settings(ais={}, video_mode=None)
        ais.save_key("fal", "")
        costs.SEEN.clear()
        self.projects = Projects()
        self.queue = Queue(self.projects, notify, Path(tempfile.mkdtemp(dir=FOLDER.name)) / "jobs.db")
        self.loop = asyncio.create_task(self.queue.loop())
        self.actions = Actions(self.projects, self.queue, None)
        p = self.p = self.projects.create(title="Partage", idea="Test")
        for level in (1, 3, 2):
            p.write("shot:new", {"duration_s": 1, "action": f"niveau {level}", "difficulty": level})

    async def asyncTearDown(self):
        self.loop.cancel()
        await self.queue.close()

    async def calm(self):
        async with asyncio.timeout(60):
            while self.queue.rows("state IN ('queued','running')"):
                await asyncio.sleep(0.02)
        self.assertEqual(self.queue.rows("state='failed'"), [])

    def who(self):
        return [making.video_choice(self.p, n)["ai"] for n in self.p.shots()]

    def why(self, number):
        return making.video_choice(self.p, number)["reason"]

    async def test_three_settings_and_one_shot(self):
        self.assertEqual(self.who(), [FREE, PAID, FREE])                    # automatic from the start
        self.assertEqual(self.why(2), "hard")
        self.actions.run("video_mode", self.p.id, {"mode": "local"})
        self.assertEqual(self.who(), [FREE] * 3)
        self.actions.run("video_ai", self.p.id, {"shots": [1], "ai": PAID})
        self.assertEqual(self.who(), [PAID, FREE, FREE])                    # the choice for one shot wins
        self.actions.run("video_mode", self.p.id, {"mode": "paid"})
        self.actions.run("video_ai", self.p.id, {"shots": [3], "ai": FREE})
        self.assertEqual(self.who(), [PAID, PAID, FREE])
        again = Projects().get(self.p.id)                                   # kept after a restart
        self.assertEqual([making.video_choice(again, n)["ai"] for n in again.shots()], [PAID, PAID, FREE])
        self.actions.run("video_ai", self.p.id, {"shots": [1, 3], "ai": "auto"})
        self.actions.run("video_mode", self.p.id, {"mode": "auto"})
        self.assertEqual(self.who(), [FREE, PAID, FREE])
        for name, args in (("video_ai", {"shots": [1], "ai": "unknown"}), ("video_ai", {"shots": [9], "ai": FREE}), ("video_mode", {"mode": "x"})):
            with self.assertRaises(Problem):
                self.actions.run(name, self.p.id, args)

    async def test_paid_not_ready_and_too_long(self):
        ais.change_settings(ais={"video_paid": ONLINE}, video_mode="auto")
        self.assertEqual((self.who(), self.why(2)), ([FREE] * 3, "hard_not_ready"))      # no key: nothing is blocked
        ais.save_key("fal", "test-key")
        self.assertEqual((self.who(), self.why(2)), ([FREE, ONLINE, FREE], "hard"))
        self.p.write("shot:1", {"duration_s": 70})
        self.assertEqual(self.why(1), "long")
        ais.save_key("fal", "")
        ais.change_settings(video_mode="paid")
        with self.assertRaises(Problem) as refused:                         # no price shown for an AI that cannot work
            making.create(self.p, self.queue, ["clip:1"])
        self.assertEqual(refused.exception.code, "key_missing")

    async def test_older_settings_and_guess(self):
        ais.change_settings(ais={"video": PAID})
        self.assertEqual(ais.video_mode(), "paid")                          # a paid AI chosen before sharing existed
        self.p.write("character:a", {"name": "A"})
        self.p.write("character:b", {"name": "B"})
        self.p.write("shot:new", {"duration_s": 1, "characters": ["a", "b"]})
        self.p.write("shot:new", {"duration_s": 1})
        self.assertEqual([making.demand(self.p, n) for n in self.p.shots()], [1, 3, 2, 2, 1])

    async def test_free_ones_start_and_paid_ones_wait(self):
        p = self.p
        making.create(p, self.queue, ["image:1", "image:2", "image:3", "music", "animatic"])
        await self.calm()
        p.validate(["style", "image:1", "image:2", "image:3", "music", "animatic"])
        clips = ["clip:1", "clip:2", "clip:3"]
        result = self.actions.run("create", p.id, {"elements": clips}, by="claude")
        self.assertEqual((result["free_ones_started"], result["elements"]), (2, ["clip:2"]))
        await self.calm()
        self.assertEqual([bool(p.current(clip)) for clip in clips], [True, False, True])
        self.assertEqual(p.spent(), 0)
        self.actions.run("answer_approval", p.id, {"id": result["waiting_for_user"], "yes": True})
        await self.calm()
        self.assertEqual([p.current(clip)["ai"] for clip in clips], [FREE, PAID, FREE])
        self.assertEqual([len(p.get(clip)["versions"]) for clip in clips], [1, 1, 1])
        self.assertAlmostEqual(p.spent(), 0.198)
        p.validate(clips)
        making.create(p, self.queue, ["edit"])
        await self.calm()
        p.validate(["edit"])
        quote = making.create(p, self.queue, ["final:1", "final:2", "final:3"])["quote"]
        self.assertEqual([line["element"] for line in quote["lines"]], ["final:2"])      # only the paid clip has a paid conversion
        making.approve(p, self.queue, quote["id"])
        await self.calm()
        making.create(p, self.queue, ["finish"])                            # clips of both AIs in the same film
        await self.calm()
        self.assertTrue(p.path_of("finish").is_file())

    async def test_changed_generator_cancels_the_price(self):
        p = self.p
        making.create(p, self.queue, ["image:2", "music", "image:1", "image:3", "animatic"])
        await self.calm()
        p.validate(["style", "image:1", "image:2", "image:3", "music", "animatic"])
        self.actions.run("create", p.id, {"elements": ["clip:2"]}, by="claude")
        quote = making.create(p, self.queue, ["clip:2"])["quote"]
        self.actions.run("video_ai", p.id, {"shots": [1], "ai": FREE})
        self.assertEqual(p.state["approvals"][-1]["status"], "waiting")     # another shot: this price is still right
        self.actions.run("video_ai", p.id, {"shots": [2], "ai": FREE})
        self.assertEqual(p.state["approvals"][-1]["status"], "replaced")
        with self.assertRaises(Problem) as refused:
            making.approve(p, self.queue, quote["id"])
        self.assertEqual(refused.exception.code, "quote_changed")


    async def test_estimate_then_planned_and_real(self):
        p, projects = self.p, self.projects
        found = costs.costs(p, projects)
        self.assertEqual(found["modes"]["local"], {"low": 0, "usual": 0, "high": 0, "paid_shots": 0, "minutes": 0, "on": None})
        slow = {"render_time": {"clip_s": 4, "minutes": 11, "on": "card"}}
        p.write("shot:1", {"duration_s": 4})
        self.assertEqual((costs.minutes(p, 1, slow), costs.minutes(p, 1, {})), (11, 0))
        one = {"low": 3 * 0.066 + 3 * 0.246, "usual": 3 * 1.7 * 0.066 + 3 * 0.246, "high": 3 * 5 * 0.066 + 3 * 0.246}    # 3 s at least
        for name, price in one.items():
            self.assertAlmostEqual(found["modes"]["auto"][name], price, delta=0.006)
            self.assertAlmostEqual(found["modes"]["paid"][name], 3 * price, delta=0.006)
        self.assertEqual((found["mode"], found["planned"], found["real"]), ("auto", {k: v for k, v in found["modes"]["auto"].items() if k in ("low", "usual", "high")}, 0))
        ais.change_settings(ais={"video_paid": ONLINE})                      # without a key, the estimate is already useful
        self.assertGreater(costs.costs(p, projects)["modes"]["auto"]["usual"], 1)
        self.assertEqual(costs.costs(p, projects)["planned"]["usual"], 0)    # but today everything would be free
        ais.change_settings(ais={})
        making.create(p, self.queue, ["image:1", "image:2", "image:3", "music", "animatic"])
        await self.calm()
        p.validate(["style", "image:1", "image:2", "image:3", "music", "animatic"])
        for _ in range(3):                                                  # two failed tries, then the good one
            making.approve(p, self.queue, making.create(p, self.queue, ["clip:2"])["quote"]["id"])
            await self.calm()
        p.validate(["clip:2"])
        p.write("shot:2", {"duration_s": 4})                                # the first forecast stays, to compare honestly
        shot = costs.costs(p, projects)["shots"][1]
        self.assertEqual((shot["tries"], shot["real"], shot["lost"]), (3, 0.594, 0.396))
        self.assertAlmostEqual(shot["planned"]["usual"], one["usual"], places=3)

    async def test_own_numbers_after_enough_shots(self):
        p = self.p
        for _ in range(9):
            p.write("shot:new", {"duration_s": 1, "difficulty": 3})
        for number in p.shots():
            p.add_version(f"clip:{number}", ai=PAID)
            p.elements[f"clip:{number}"]["validated"] = "v1"
            p.state["ledger"] += [{"element": f"clip:{number}", "amount": 0.2, "simulated": True, "at": 0}] * (2 if number % 2 else 4)
        costs.SEEN.clear()
        with unittest.mock.patch.object(self.projects, "all", lambda: [{"id": p.id}]):
            learned = costs.learn(self.projects)
        self.assertTrue(learned["own"])
        self.assertEqual(learned[3], {"low": 1, "usual": 3.2, "high": 4})
        self.assertEqual(learned[1]["usual"], 3)                            # too few simple shots: the general number
        costs.SEEN.clear()
        with unittest.mock.patch.object(self.projects, "all", lambda: []):
            self.assertEqual(costs.learn(self.projects)[3], costs.TRIES)


class Install(unittest.IsolatedAsyncioTestCase):
    async def follow(self, code, stop=False):
        async def notify():
            seen.append((installs.running["x"]["state"], installs.running["x"]["line"]))
        seen, installs = [], Installs(notify)
        installs.running["x"] = {"state": "running", "step": 0, "steps": 1, "line": ""}
        task = asyncio.create_task(installs.run("x", [[sys.executable, "-c", code]]))
        if stop:
            async with asyncio.timeout(20):
                while not any(line == "12 %" for _, line in seen):
                    await asyncio.sleep(0.02)
            installs.stop("x")
        async with asyncio.timeout(20):
            await task
        return installs.running["x"]["state"]

    async def test_done_failed_and_stopped(self):
        self.assertEqual(await self.follow("print('100 %')"), "done")
        self.assertEqual(await self.follow("raise SystemExit('no')"), "failed")
        self.assertEqual(await self.follow("import time; print('12 %', flush=True); time.sleep(60)", stop=True), "stopped")

    async def test_every_card_can_be_installed_from_its_button(self):
        known = Installs(None).known()
        for name, card in ais.cards().items():
            if card.get("downloads"):
                self.assertEqual(card["install"], name)
                self.assertAlmostEqual(known[name]["size_gb"], card["size_gb"], delta=1)


CONTENT = os.urandom(3_000_000)
ASKED = []


class Files(BaseHTTPRequestHandler):
    def do_GET(self):
        ASKED.append(self.headers.get("Range"))
        begin = int((self.headers.get("Range") or "bytes=0-")[6:-1])
        body = CONTENT[begin:]
        self.send_response(206 if begin else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[:2_000_000] if len(ASKED) == 1 else body)      # the first answer is cut

    def log_message(self, *_):
        pass


class Download(unittest.TestCase):
    def setUp(self):
        ASKED.clear()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.source, fetch.SOURCE = fetch.SOURCE, f"http://127.0.0.1:{self.server.server_port}/"
        self.models = Path(tempfile.mkdtemp(dir=FOLDER.name))
        self.item = {"url": f"{fetch.SOURCE}a.safetensors", "to": "loras/a.safetensors", "bytes": len(CONTENT),
                     "sha256": hashlib.sha256(CONTENT).hexdigest()}

    def tearDown(self):
        fetch.SOURCE = self.source
        self.server.shutdown()
        self.server.server_close()

    def test_resumed_after_a_cut_then_checked(self):
        fetch.fetch(self.item, self.models)
        self.assertEqual((self.models / "loras/a.safetensors").read_bytes(), CONTENT)
        self.assertEqual(len(ASKED), 2)
        self.assertTrue(ASKED[1].startswith("bytes="))
        fetch.fetch(self.item, self.models)                                 # already there: nothing asked again
        self.assertEqual(len(ASKED), 2)

    def test_damaged_file_and_other_places_are_refused(self):
        with self.assertRaises(SystemExit):
            fetch.fetch({**self.item, "sha256": "0" * 64}, self.models)
        self.assertEqual(list(self.models.rglob("*.*")), [])
        for change in ({"to": "../../a.safetensors"}, {"to": "a.exe"}, {"url": "https://example.com/a.safetensors"}):
            with self.assertRaises(SystemExit):
                fetch.fetch({**self.item, **change}, self.models)

    def test_cards_list_what_they_download(self):
        for name, card in ais.cards().items():
            for item in card.get("downloads", []):
                with self.subTest(name):
                    self.assertTrue(item["url"].startswith(self.source))
                    self.assertIn(item["to"], card["models"])
                    self.assertEqual(len(item["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
