"""The task queue. It keeps running whatever the screen, and starts again after a restart."""
import asyncio
import json
import shutil
import sqlite3
import time
import traceback

from . import ais, making
from .config import DATA, JOBS, Problem
from .project import Projects, kind_of  # noqa: F401  (Projects: type of the shared store)

LANES = {"gpu": 1, "cpu": 2, "online": 4}
SAVE_EVERY_S = 0.5


class Job:
    """What a connector receives."""

    def __init__(self, queue, row):
        self.queue, self.id, self.price = queue, row["id"], row["price"]
        self.remote = json.loads(row["remote"] or "{}")
        self.folder = DATA / "work" / f"job-{self.id}"
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir(parents=True)
        self.last = 0.0

    async def progress(self, value):
        self.queue.live[self.id] = max(0.0, min(1.0, value))
        if time.monotonic() - self.last > SAVE_EVERY_S:
            self.last = time.monotonic()
            await self.queue.notify()

    def key(self, service):
        return ais.key(service)

    @property
    def cancelled(self):
        """True if the user cancelled. False if the Studio is only closing."""
        return self.queue.rows("id=?", self.id)[0]["state"] == "cancelling"

    def save_remote(self, value):
        self.remote = value
        self.queue.db.execute("UPDATE jobs SET remote=? WHERE id=?", (json.dumps(value), self.id))


class Queue:
    def __init__(self, projects, notify, path=JOBS):
        self.projects, self.notify = projects, notify
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, element TEXT, ai TEXT, lane TEXT, options TEXT,
            state TEXT, priority INTEGER DEFAULT 0, price REAL DEFAULT 0, remote TEXT, error TEXT,
            created_at REAL, started_at REAL, ended_at REAL)""")
        self.tasks, self.live, self.paused = {}, {}, False
        self.wake = asyncio.Event()
        for row in self.rows("state='running'"):
            paid = row["price"] > 0
            if paid and not json.loads(row["remote"] or "{}"):
                # Launched, but the service had not answered yet: never pay twice by guessing.
                self.finish(row, "failed", {"code": "interrupted_paid", "details": {}})
            else:
                self.db.execute("UPDATE jobs SET state='queued' WHERE id=?", (row["id"],))
        for row in self.rows("state IN ('queued','held')"):
            self.mark(row, "queued")

    def rows(self, where, *values):
        return self.db.execute(f"SELECT * FROM jobs WHERE {where} ORDER BY priority DESC, id", values).fetchall()

    def mark(self, row, state):
        try:
            project = self.projects.get(row["project"])
        except Problem:
            return
        if state:
            project.active[row["element"]] = state
        elif not self.rows("project=? AND element=? AND state IN ('queued','held','running')", row["project"], row["element"]):
            project.active.pop(row["element"], None)

    def reserved(self, project):
        """Money promised to tasks that are not finished."""
        row = self.db.execute("SELECT COALESCE(SUM(price),0) FROM jobs WHERE project=? AND state IN "
                              "('queued','held','running')", (project,)).fetchone()
        return row[0]

    def add(self, project, element, card, options, price=0):
        cursor = self.db.execute("INSERT INTO jobs(project,element,ai,lane,options,state,price,created_at) "
                                 "VALUES(?,?,?,?,?,'queued',?,?)",
                                 (project.id, element, card and card["id"], making.lane(card), json.dumps(options), price,
                                  time.time()))
        project.active.setdefault(element, "queued")
        self.wake.set()
        return cursor.lastrowid

    def busy(self, project, element):
        return bool(self.rows("project=? AND element=? AND state IN ('queued','held','running')", project.id, element))

    async def loop(self):
        while True:
            self.wake.clear()
            if not self.paused:
                try:
                    self.launch()
                except Exception:            # one broken project must not stop the others
                    (DATA / "errors.log").open("a", encoding="utf-8").write(traceback.format_exc() + "\n")
            with_timeout = asyncio.wait_for(self.wake.wait(), 2)
            try:
                await with_timeout
            except TimeoutError:
                pass

    def launch(self):
        running = self.rows("state='running'")
        used = {lane: sum(row["lane"] == lane for row in running) for lane in LANES}
        busy = {(row["project"], row["element"]) for row in running}
        waiting = self.rows("state='queued'")
        for row in waiting:
            if used[row["lane"]] >= LANES[row["lane"]] or (row["project"], row["element"]) in busy:
                continue
            if self.must_wait(row, waiting + running):
                continue
            used[row["lane"]] += 1
            busy.add((row["project"], row["element"]))
            self.db.execute("UPDATE jobs SET state='running', started_at=? WHERE id=?", (time.time(), row["id"]))
            self.mark(row, "running")
            self.tasks[row["id"]] = asyncio.create_task(self.run(row))

    def must_wait(self, row, others):
        """An animatic waits for the images already asked for."""
        try:
            project = self.projects.get(row["project"])
        except Problem:
            return False
        wanted = {element for element, _ in project.needs(row["element"])} - {row["element"]}
        return any(o["project"] == row["project"] and o["element"] in wanted and o["id"] != row["id"] for o in others)

    async def run(self, row):
        job = None
        try:
            job = Job(self, row)
            await self.notify()
            project = self.projects.get(row["project"])
            await making.make(project, row["element"], row["ai"], json.loads(row["options"]), row["price"], job)
            self.finish(row, "done")
        except asyncio.CancelledError:
            if self.db.execute("SELECT state FROM jobs WHERE id=?", (row["id"],)).fetchone()["state"] == "cancelling":
                if row["price"] and job.remote and not job.remote.get("stopped_in_time"):
                    self.projects.get(row["project"]).state["ledger"].append(     # already begun by the service: counted as spent
                        {"at": time.time(), "element": row["element"], "ai": row["ai"], "job": row["id"], "amount": row["price"],
                         "announced": row["price"], "simulated": False, "cancelled": True})
                self.finish(row, "cancelled")
        except Problem as problem:
            self.finish(row, "failed", {"code": problem.code, "details": problem.details})
        except Exception as error:
            (DATA / "errors.log").open("a", encoding="utf-8").write(traceback.format_exc() + "\n")
            self.finish(row, "failed", {"code": "unexpected", "details": {"detail": f"{type(error).__name__}: {error}"[:300]}})
        finally:
            self.tasks.pop(row["id"], None)
            self.live.pop(row["id"], None)
            if job:
                shutil.rmtree(job.folder, ignore_errors=True)
            self.wake.set()
            await self.notify()

    def finish(self, row, state, error=None):
        self.db.execute("UPDATE jobs SET state=?, error=?, ended_at=? WHERE id=?",
                        (state, json.dumps(error) if error else None, time.time(), row["id"]))
        self.mark(row, None)
        try:
            project = self.projects.get(row["project"])
        except Problem:
            return
        if error:
            project.elements.setdefault(row["element"], {"versions": [], "current": None, "validated": None})["error"] = error
        making.after(project, row["element"], json.loads(row["options"]), state, self)
        project.save()

    # --- Actions of the user ------------------------------------------------------------
    def act(self, action, job_id=None):
        if action in ("pause_all", "resume_all"):
            self.paused = action == "pause_all"
        else:
            row = next(iter(self.rows("id=?", job_id)), None)
            if not row or row["state"] not in ("queued", "held", "running"):
                raise Problem("job_finished")
            if action == "cancel":
                if row["id"] in self.tasks:
                    self.db.execute("UPDATE jobs SET state='cancelling' WHERE id=?", (row["id"],))
                    self.tasks[row["id"]].cancel()
                else:
                    self.finish(row, "cancelled")
            elif action == "hold" and row["state"] == "queued":
                self.db.execute("UPDATE jobs SET state='held' WHERE id=?", (row["id"],))
            elif action == "release" and row["state"] == "held":
                self.db.execute("UPDATE jobs SET state='queued' WHERE id=?", (row["id"],))
            elif action == "first":
                top = self.db.execute("SELECT COALESCE(MAX(priority),0) FROM jobs").fetchone()[0]
                self.db.execute("UPDATE jobs SET priority=? WHERE id=?", (top + 1, row["id"]))
            else:
                raise Problem("action_unknown", action=action)
        self.wake.set()

    def average(self, ai, kind):
        row = self.db.execute("SELECT AVG(ended_at-started_at) FROM (SELECT * FROM jobs WHERE state='done' AND ai IS ? "
                              "AND (element=? OR element LIKE ?) ORDER BY id DESC LIMIT 10)", (ai, kind, f"{kind}:%")).fetchone()
        return row[0]

    def view(self):
        found = []
        for row in self.rows("state IN ('queued','held','running','cancelling')"):
            usual = self.average(row["ai"], kind_of(row["element"]))
            left = max(1, usual - (time.time() - row["started_at"])) if usual and row["state"] == "running" else None
            found.append({"id": row["id"], "project": row["project"], "element": row["element"], "ai": row["ai"],
                          "state": row["state"], "lane": row["lane"], "progress": round(self.live.get(row["id"], 0), 3),
                          "left_s": left and round(left)})
        found.sort(key=lambda item: item["state"] != "running")
        return {"paused": self.paused, "jobs": found}

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.db.close()
