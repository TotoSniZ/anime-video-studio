"""The whole path with the free simulator, without Claude."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path

FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("STUDIO_DATA", FOLDER.name)
os.environ["STUDIO_SETTINGS"] = str(Path(FOLDER.name) / "settings.json")
os.environ["STUDIO_FAST"] = os.environ["STUDIO_SIMULATE"] = "1"
os.environ["STUDIO_KEYS"] = str(Path(FOLDER.name) / "keys.json")

from studio import ais, corrections, making                      # noqa: E402
from studio.config import Problem                                # noqa: E402
from studio.jobs import Queue                                    # noqa: E402
from studio.project import Project, Projects                     # noqa: E402

PAID = "simulator-paid"


class Path12(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def notify():
            pass
        self.projects = Projects()
        self.queue = Queue(self.projects, notify, Path(tempfile.mkdtemp(dir=FOLDER.name)) / "jobs.db")
        self.loop = asyncio.create_task(self.queue.loop())
        p = self.p = self.projects.create(title="Duel au sommet", idea="Deux guerriers se défient.")
        p.write("character:kaen", {"name": "Kaen", "description": "Guerrier roux", "voice": "grave"})
        p.write("character:yuki", {"name": "Yuki", "description": "Cheveux blancs"})
        p.write("location:peak", {"name": "Sommet", "description": "Neige et lune"})
        p.write("script", {"text": "Kaen défie Yuki."})
        for index in range(3):
            p.write("shot:new", {"duration_s": 1, "characters": ["yuki" if index == 1 else "kaen"], "location": "peak",
                                 "action": f"action {index}", "speaker": "kaen" if index == 0 else "",
                                 "dialogue": "Viens." if index == 0 else ""})

    async def asyncTearDown(self):
        self.loop.cancel()
        await self.queue.close()

    async def finish(self):
        async with asyncio.timeout(60):
            while self.queue.rows("state IN ('queued','running')"):
                await asyncio.sleep(0.02)
        failed = [(row["element"], row["error"]) for row in self.queue.rows("state='failed'")]
        self.assertEqual(failed, [])

    async def make(self, *elements, **options):
        result = making.create(self.p, self.queue, list(elements), **options)
        self.assertIn("jobs", result)
        await self.finish()

    async def until_animatic(self):
        await self.make("character:kaen", "character:yuki", "location:peak", "image:1", "image:2", "image:3", "voice:1",
                        "music", "animatic")

    async def test_from_idea_to_export_then_back(self):
        p = self.p
        await self.until_animatic()
        self.assertEqual(p.status("image:2"), "provisional")
        # Paid: refused while one single dependency is missing, element by element.
        quote = making.create(p, self.queue, ["clip:2"], ai=PAID)["quote"]
        self.assertNotIn("id", quote)
        self.assertEqual(set(quote["missing"]), {"image:2", "character:yuki", "location:peak", "animatic"})
        p.validate(["idea", "style", "character:yuki", "location:peak", "image:2", "animatic"])
        self.assertEqual(p.missing("clip:2"), [])                # not image 1, 3 nor Kaen
        self.assertIn("image:1", p.missing("clip:1"))
        quote = making.create(p, self.queue, ["clip:2"], ai=PAID)["quote"]
        self.assertAlmostEqual(quote["price"], 0.198)            # 3 seconds at least for this AI
        self.assertEqual(p.spent(), 0)
        making.approve(p, self.queue, quote["id"])
        with self.assertRaises(Problem):
            making.approve(p, self.queue, quote["id"])           # a price is accepted only once
        await self.finish()
        self.assertAlmostEqual(p.spent(), 0.198)
        self.assertEqual(p.status("clip:2"), "review")
        await self.make("clip:1", "clip:3", "edit")

        # A remark, a new version, before and after.
        corrections.add(p, 1, "La main a six doigts", area=[[0.4, 0.5], [0.5, 0.6]])
        corrections.add(p, 1, "Plus de vent")
        launched = corrections.launch(p, self.queue, "edit")
        self.assertEqual(len(launched["jobs"]), 1)               # one single new version for both
        await self.finish()
        self.assertEqual([c["status"] for c in p.corrections], ["to_check"] * 2)
        corrections.decide(p, self.queue, "clip:1", keep_new=False)
        self.assertEqual(p.get("clip:1")["current"], "v1")
        self.assertEqual([c["status"] for c in p.corrections], ["refused"] * 2)
        await self.finish()

        self.assertEqual(set(making.create(p, self.queue, ["final:2"])["quote"]["missing"]), {"clip:2", "edit"})
        p.validate(["clip:2", "edit"])
        making.approve(p, self.queue, making.create(p, self.queue, ["final:2"])["quote"]["id"])
        await self.make("final:1", "final:3", "finish", "export")
        self.assertEqual((p.current("export")["meta"]["width"], p.current("export")["meta"]["height"]), (1080, 1920))
        self.assertAlmostEqual(p.current("export")["meta"]["duration_s"], 3, delta=0.15)

        # Back to a character: only what depends on it.
        announced = p.impact("character:yuki")
        self.assertEqual(announced["redo"], ["image:2", "animatic", "clip:2", "edit", "final:2", "finish", "export"])
        p.write("character:yuki", {"description": "Cheveux blancs, une cicatrice"})
        redo = {e for e in p.all_elements() if p.status(e) == "redo"}
        self.assertEqual(redo, {"character:yuki", *announced["redo"]})
        self.assertNotIn("redo", (p.status("image:1"), p.status("clip:1"), p.status("voice:1")))
        p.keep(["image:2"])                                      # keep the picture in spite of the change
        self.assertNotIn("redo", (p.status("image:2"), p.status("clip:2"), p.status("export")))
        # Everything is found again after closing.
        p.save()
        again = Project(p.folder)
        self.assertEqual([again.status(e) for e in again.all_elements()], [p.status(e) for e in p.all_elements()])

    async def test_budget_is_applied_by_the_program(self):
        p = self.p
        await self.until_animatic()
        p.validate(p.all_elements() and ["idea", "style", "character:kaen", "character:yuki", "location:peak", "image:1",
                                         "image:2", "image:3", "animatic"])
        p.state["budget"]["max"] = 0.5
        quote = making.create(p, self.queue, ["clip:1", "clip:2", "clip:3"], ai=PAID)["quote"]
        self.assertTrue(quote["too_expensive"])
        self.assertNotIn("id", quote)
        first = making.create(p, self.queue, ["clip:1", "clip:2"], ai=PAID)["quote"]
        second = making.create(p, self.queue, ["clip:3"], ai=PAID)["quote"]
        making.approve(p, self.queue, first["id"])
        with self.assertRaises(Problem) as caught:               # the first task already holds the money
            making.approve(p, self.queue, second["id"])
        self.assertEqual(caught.exception.code, "over_budget")
        await self.finish()
        p.write("shot:3", {"action": "other"})
        p.state["budget"]["max"] = 20
        self.assertIn("image:3", making.create(p, self.queue, ["clip:3"], ai=PAID)["quote"]["missing"])

    async def test_queue_and_restart(self):
        p, queue = self.p, self.queue
        queue.act("pause_all")
        jobs = making.create(p, queue, ["image:1", "image:2", "image:3"])["jobs"]
        await asyncio.sleep(0.1)
        self.assertEqual({p.status(f"image:{n}") for n in (1, 2, 3)}, {"queued"})
        queue.act("first", jobs[2])
        queue.act("cancel", jobs[0])
        self.assertEqual([job["element"] for job in queue.view()["jobs"]], ["image:3", "image:2"])
        queue.db.execute("UPDATE jobs SET state='running' WHERE id=?", (jobs[1],))
        paid = queue.add(p, "clip:1", ais.cards()[PAID], {}, 0.2)
        queue.db.execute("UPDATE jobs SET state='running' WHERE id=?", (paid,))
        path = queue.db.execute("PRAGMA database_list").fetchone()[2]
        self.loop.cancel()
        await queue.close()
        p.save()
        self.projects = Projects()

        async def notify():
            pass
        self.queue = Queue(self.projects, notify, Path(path))
        self.p = self.projects.get(p.id)
        self.assertEqual(self.p.status("image:2"), "queued")
        self.assertEqual(self.p.get("clip:1")["error"]["code"], "interrupted_paid")   # never paid twice
        self.loop = asyncio.create_task(self.queue.loop())
        async with asyncio.timeout(30):
            while self.queue.rows("state IN ('queued','running')"):
                await asyncio.sleep(0.02)
        self.assertEqual([self.p.status(f"image:{n}") for n in (1, 2, 3)], ["todo", "provisional", "provisional"])

    async def test_steps_can_be_removed(self):
        workflow = self.p.workflow
        for phase in workflow["phases"]:
            phase["steps"] = [s for s in phase["steps"] if s["id"] not in ("audio", "sorting")]
        for kind in ("voice", "music"):
            workflow["elements"].pop(kind)
        await self.make("image:1", "image:2", "image:3", "animatic")
        self.assertEqual(self.p.status("animatic"), "provisional")
        self.assertEqual(self.p.progress()["steps"], 10)


if __name__ == "__main__":
    unittest.main()
