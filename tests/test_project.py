"""The whole path with the free simulator, without Claude."""
import asyncio
import os
import tempfile
import unittest
import xml.etree.ElementTree as Tree
from pathlib import Path
from unittest import mock

FOLDER = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["STUDIO_FAST"] = os.environ["STUDIO_SIMULATE"] = "1"

import tests                                                       # noqa: E402,F401  (real projects stay out of reach)
from studio import ais, assistant, corrections, making, media               # noqa: E402
from studio.actions import Actions                               # noqa: E402
from studio.config import Problem, read_json, write_json         # noqa: E402
from studio.jobs import Queue                                    # noqa: E402
from studio.project import Project, Projects, film_length                     # noqa: E402

PAID = "simulator-paid"


class Path12(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def notify():
            pass
        self.projects = Projects()
        self.queue = Queue(self.projects, notify, Path(tempfile.mkdtemp(dir=FOLDER.name)) / "jobs.db")
        self.loop = asyncio.create_task(self.queue.loop())
        self.actions = Actions(self.projects, self.queue, None)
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

    async def film(self):
        """Three clips made by an AI that also speaks, in two lines for the first shot."""
        p = self.p
        p.write("shot:1", {"characters": ["kaen", "yuki"], "dialogue": "Kaen : Viens.\nYuki : Non, jamais.", "sound": "vent"})
        await self.until_animatic()
        p.validate(["idea", "style", "character:kaen", "character:yuki", "location:peak", "image:1", "image:2", "image:3", "animatic"])
        making.approve(p, self.queue, making.create(p, self.queue, ["clip:1"], ai=PAID)["quote"]["id"])
        await self.make("clip:2", "clip:3", "edit")

    async def test_a_clip_that_speaks(self):
        p = self.p
        await self.film()
        lines = p.current("voice:1")["meta"]["lines"]
        self.assertEqual(len(lines), 2)
        self.assertGreater(lines[1][0], lines[0][1])
        prompt = making.request_for(p, "clip:1", ais.cards()[PAID], {})["prompt"]
        self.assertIn('Kaen (Guerrier roux) says in French, grave voice: "Viens."', prompt)
        self.assertIn('Yuki (Cheveux blancs) says in French: "Non, jamais."', prompt)
        self.assertIn("Sound effects: vent.", prompt)
        self.assertNotIn("says", making.request_for(p, "clip:1", ais.cards()["simulator"], {})["prompt"])
        first, second = making.film_lines(p, "edit")[:2]
        self.assertEqual((first["voice"], first["sound_volume"], second["sound_volume"]), (None, 1, 0.5))     # never two voices
        self.assertEqual([text for *_, text in first["captions"]], ["Viens.", "Non, jamais."])
        self.assertTrue(making.film_lines(p, "animatic")[0]["voice"])
        self.actions.run("mix", p.id, {"shot": 1, "values": {"speech": "voice"}})
        first = making.film_lines(p, "edit")[0]
        self.assertTrue(first["voice"])
        self.assertEqual(first["sound_volume"], 0)
        # Other words: the clip that says them must be made again, not the others.
        self.assertIn("clip:1", p.impact("shot:1", {"dialogue"})["redo"])
        self.assertNotIn("clip:2", p.impact("shot:2", {"dialogue"})["redo"])
        p.write("shot:1", {"dialogue": "Kaen : Va-t'en."})
        self.assertEqual((p.status("clip:1"), p.status("clip:2")), ("redo", "review"))
        p.keep(["clip:1"])
        self.assertNotEqual(p.status("clip:1"), "redo")

    async def test_cuts_sounds_and_handoff(self):
        p, mix = self.p, lambda **args: self.actions.run("mix", self.p.id, args)
        await self.film()
        before = p.status("clip:1"), p.status("shot:1"), p.status("animatic")
        mix(shot=1, values={"start_s": 0.5, "length_s": 1.5})
        mix(shot=2, values={"join": "dissolve"})
        mix(shot=3, values={"join": "black", "clip_volume": 0})
        self.assertEqual((p.status("clip:1"), p.status("shot:1"), p.status("animatic")), before)
        self.assertEqual(p.status("edit"), "redo")
        sound = p.new_file("sound", ".wav")
        await media.ffmpeg("-f", "lavfi", "-i", "sine=f=3000:d=0.4:r=48000", sound)
        p.state["mix"]["sounds"] = [{"id": 1, "shot": 2, "at_s": 0.3, "volume": 1, "name": "Épée !", "duration_s": 0.4,
                                     "file": sound.relative_to(p.folder).as_posix()}]
        for bad in ({"start_s": "x"}, {"start_s": float("nan")}, {"length_s": 500}, {"join": "star"}, {"other": 1}):
            with self.assertRaises(Problem):
                mix(shot=1, values=bad)
        await self.make("edit", "handoff")
        self.assertAlmostEqual(p.current("edit")["meta"]["duration_s"], 3.5, delta=0.1)
        self.assertEqual([line["start"] for line in p.current("edit")["meta"]["timeline"]], [0, 1.5, 2.5])
        path = p.path_of("handoff")
        root = Tree.parse(path).getroot()
        self.assertEqual(sorted(f.name for f in (path.parent / "media").iterdir()),
                         ["music.wav", "shot-01.mov", "shot-02.mov", "shot-03.mov", "sound-01-epee.wav", "subtitles.mov"])
        self.assertIn("00:00:00,000 --> ", (path.parent / "subtitles.srt").read_text(encoding="utf-8"))
        items = root.findall("sequence/media/video/track/clipitem")
        self.assertEqual((items.pop().findtext("name"), (path.parent / "subtitles.ass").exists()), ("subtitles", True))
        self.assertEqual([(i.findtext("start"), i.findtext("end"), i.findtext("in")) for i in items],
                         [("0", "-1", "12"), ("-1", "-1", "0"), ("-1", "84", "0")])
        self.assertEqual([t.findtext("alignment") for t in root.iter("transitionitem")], ["start", "end-black", "start-black"])
        for item in root.iter("clipitem"):                       # nothing is taken outside the files
            self.assertLessEqual(int(item.findtext("out")), int(item.findtext("duration")))
        mix(sound={"id": 1, "remove": True})
        for shot in (1, 2, 3):
            mix(shot=shot, values={"start_s": 0, "length_s": None, "join": "cut", "clip_volume": 1})
        self.assertEqual(p.state["mix"], {})
        self.assertTrue(sound.is_file())

    async def test_the_length_is_chosen_at_the_start_and_changed_later(self):
        p = self.projects.create(title="Court", idea="x", duration_s=film_length("80"))
        self.assertEqual(p.state["video"]["duration_s"], 80)

        async def asked(project):
            found, _ = await assistant.use("look", {"project": project.id}, self.projects, self.queue, self.actions)
            return [question["id"] for question in found["questions"]]
        self.assertNotIn("duration", await asked(p))
        self.assertIn("duration", await asked(self.p))
        done = self.actions.run("project_settings", self.p.id, {"duration_s": 30}, by="claude")
        self.assertEqual((done["wanted_s"], done["shots_s"], self.p.state["video"]["duration_s"]), (30, 3, 30))
        self.assertNotIn("duration", await asked(self.p))
        for bad in ("x", 0, 2, 9000, float("nan")):
            with self.assertRaises(Problem):
                self.actions.run("project_settings", self.p.id, {"duration_s": bad})

    async def test_an_older_project_gets_the_new_settings(self):
        p = self.p
        await self.until_animatic()
        await self.make("clip:1", "clip:2", "clip:3", "edit")
        state = p.status("edit")
        old = read_json(p.folder / "my-workflow.json")
        old.pop("revision")
        old["elements"].pop("handoff")
        for kind in ("edit", "finish"):
            old["elements"][kind]["needs"].remove("mix")
        for version in p.get("edit")["versions"]:
            version["inputs"].pop("mix#settings")
        write_json(p.folder / "my-workflow.json", old)
        p.save()
        again = Project(p.folder)
        self.assertEqual(again.status("edit"), state)            # not made again for nothing
        self.assertIn("handoff", again.all_elements())

    async def test_free_clips_are_really_enlarged(self):
        p, asked = self.p, []

        class Large:
            async def run(self, request, job):
                asked.append(request)
                return {"file": request["source"]}
        await self.until_animatic()
        await self.make("clip:1")
        card = {"id": "large", "connector": "none", "tasks": ["upscale"]}
        with mock.patch.object(ais, "upscaler", return_value=card), mock.patch.object(ais, "connector", return_value=Large()):
            result = await making.convert(p, "1", p.path_of("clip:1"), None)
        self.assertEqual((asked[0]["size"], result["meta"]["enlarged_by"]), ((1080, 1920), "large"))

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
