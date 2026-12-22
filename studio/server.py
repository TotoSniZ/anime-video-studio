"""Local web server. Reachable only from this computer."""
import asyncio
import contextlib
import hmac
import secrets
import tempfile
import time
import traceback
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import ais, assistant, installs, media
from .actions import Actions, view
from .config import DATA, LONG_POLL_S, TEMPLATES, Problem, languages, read_json
from .jobs import Queue
from .project import Projects, film_length, kind_of
from .speech import recognizer

WEB = Path(__file__).parent / "web"
COOKIE = "studio_session"              # followed by the port: two Studios may be open in the same browser
MAX_TEXT = 20_000
MAX_JSON = 8_000_000
MAX_IMPORT = 600_000_000
SERVED = {".png", ".jpg", ".mp4", ".wav", ".mp3"}
IMPORTS = {"image": ".png", "character": ".png", "location": ".png", "voice": ".wav", "music": ".wav", "sound": ".wav", "clip": ".mp4"}
HEARTBEAT_LIMIT_S = 7
STARTING_LIMIT_S = 60
BETWEEN_WAITS_S = 3
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
}


class Studio:
    def __init__(self, store, port, restart_claude=None):
        self.store = store
        self.port = port
        self.restart_claude = restart_claude or (lambda: False)
        self.bridge_token = secrets.token_urlsafe(32)
        self.page_token = secrets.token_urlsafe(32)
        self.bridge_id = None
        self.last_seen = 0.0
        self.waiting = 0
        self.rested = 0.0             # end of a wait without request: Claude is about to wait again
        self.working_on = None
        self.linked_at = 0.0
        self.listened = False         # has this Claude waited for a request yet?
        self.version = 0
        self.changed = asyncio.Condition()
        self.projects = Projects()
        self.queue = Queue(self.projects, self.notify, DATA / "jobs.db")
        self.actions = Actions(self.projects, self.queue, store)
        self.installs = installs.Installs(self.notify)

    def claude_state(self):
        if self.bridge_id is None or time.monotonic() - self.last_seen > HEARTBEAT_LIMIT_S:
            return "disconnected"
        if self.waiting or time.monotonic() - self.rested < BETWEEN_WAITS_S:
            return "connected"
        if self.working_on:
            return "busy"
        starting = not self.listened and time.monotonic() - self.linked_at < STARTING_LIMIT_S
        return "starting" if starting else "not_listening"

    async def notify(self):
        async with self.changed:
            self.version += 1
            self.changed.notify_all()

    async def wait_change(self, timeout):
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(timeout):
                async with self.changed:
                    await self.changed.wait()


def create_app(studio):
    allowed_hosts = {f"127.0.0.1:{studio.port}", f"localhost:{studio.port}"}
    allowed_origins = {f"http://{host}" for host in allowed_hosts}

    def reply(value, status=200):
        return JSONResponse(value, status, headers=SECURITY_HEADERS)

    def guard(kind, handler):
        """Refuse other websites (Host, Origin) and other programs (secret)."""
        async def checked(request):
            if request.headers.get("host") not in allowed_hosts:
                return reply({"error": "host"}, 403)
            origin = request.headers.get("origin")
            if origin is not None and origin not in allowed_origins:
                return reply({"error": "origin"}, 403)
            if kind == "page":
                given, expected = request.cookies.get(f"{COOKIE}_{studio.port}", ""), studio.page_token
            elif kind == "bridge":
                given, expected = request.headers.get("x-studio-token", ""), studio.bridge_token
            else:
                given = expected = ""
            if not hmac.compare_digest(given.encode(), expected.encode()):
                return reply({"error": "token"}, 403)
            try:
                return await handler(request)
            except Problem as problem:
                return reply({"error": problem.code, "details": problem.details}, 409)
            except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                with (DATA / "errors.log").open("a", encoding="utf-8") as log:
                    log.write(traceback.format_exc() + "\n")
                return reply({"error": "bad_request"}, 400)
        return checked

    async def body(request):
        if int(request.headers.get("content-length") or 0) > MAX_JSON:
            return {}
        try:
            value = await request.json()
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}

    # --- Page -------------------------------------------------------------
    async def index(request):
        response = FileResponse(WEB / "index.html", headers=SECURITY_HEADERS)
        response.set_cookie(f"{COOKIE}_{studio.port}", studio.page_token, httponly=True, samesite="strict")
        return response

    async def asset(request):
        path = (WEB / request.path_params["path"]).resolve()
        if not path.is_relative_to(WEB) or not path.is_file():
            return Response(status_code=404)
        return FileResponse(path, headers=SECURITY_HEADERS)

    async def updates(request):
        """Answer at once if something changed, otherwise wait. Returns the whole visible state."""
        query = request.query_params
        known, end = (query.get("version"), query.get("claude")), time.monotonic() + LONG_POLL_S
        while known == (str(studio.version), studio.claude_state()) and time.monotonic() < end:
            await studio.wait_change(1)   # 1 s: also notices a Claude that vanished silently
        name, chosen = query.get("project") or None, ais.settings()
        result = {"version": studio.version, "claude": studio.claude_state(), "messages": studio.store.recent(name),
                  "queue": studio.queue.view(), "installs": studio.installs.view(),
                  "languages": languages(), "settings": {"language": chosen.get("language") or "en", "pause_back_s": chosen.get("pause_back_s", 0.8),
                               "welcomed": bool(chosen.get("welcomed")), "usd_per_euro": ais.usd_per_euro()}}
        if name:
            project = studio.projects.get(name)
            result["project"] = view(project, studio.queue)
            result["ais"] = {task: {"id": card["id"], "name": card["name"], "access": card["access"], "paid": ais.is_paid(card),
                                    "draft": bool(card.get("draft")), "sound": bool(card.get("sound")),
                                    "simulated": bool(card.get("simulated")), "duration_s": card.get("duration_s"),
                                    "edit": "source_image" in card["inputs"]}
                             for task in ais.TASKS for card in [ais.card_for(task)]}
            result["ais"]["video"]["all"] = [{"id": c["id"], "name": c["name"], "paid": ais.is_paid(c), "ready": ais.is_ready(c)}
                                             for c in ais.cards().values() if "video" in c["tasks"]]
            card = ais.upscaler(ready=False)
            result["ais"]["upscale"] = {"name": card["name"], "ready": ais.is_ready(card)} if card else None
            result["show"] = studio.actions.screens.get(name)
        else:
            result["projects"] = studio.projects.all()
            result["templates"] = [{"id": t["id"], "name": t["name"], "duration_s": t["video"]["duration_s"]} for t in map(read_json, sorted(TEMPLATES.glob("*.json"))) if t]
        return reply(result)

    async def send(request):
        data = await body(request)
        text = data.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            return reply({"error": "text"}, 400)
        name, picture = data.get("project"), None
        if name:
            project = studio.projects.get(name)
            if data.get("picture"):
                picture = studio.actions.save_picture(project, data["picture"])
        context = {key: value for key, value in (data.get("context") or {}).items()
                   if key in ("step", "shot", "element", "time_s", "stage", "scope", "color", "screen", "version", "language")}
        message_id = studio.store.add(text.strip(), name, context, picture)
        await studio.notify()
        return reply({"id": message_id})

    async def new_project(request):
        data = await body(request)
        idea = str(data.get("idea", "")).strip()[:MAX_TEXT]
        if not idea:
            return reply({"error": "text"}, 400)
        title = " ".join(idea.split()[:7])[:60]
        length = data.get("duration_s") and film_length(data["duration_s"])
        project = studio.projects.create(title=title, idea=idea, template=data.get("template") or "anime",
                                         language=data["language"] if data.get("language") in languages() else "en",
                                         duration_s=length, budget=ais.settings().get("budget", 20))
        studio.store.add(idea, project.id, {"screen": "home", "step": "idea", "language": data.get("language"),
                                            "event": "new_project"})
        await studio.notify()
        return reply({"id": project.id})

    async def do(request):
        name = request.path_params["project"]
        result = studio.actions.run(request.path_params["action"], name, await body(request))
        await studio.notify()
        return reply(result)

    async def archive(request):
        name = request.path_params["project"]
        if studio.queue.rows("project=? AND state IN ('queued','held','running')", name):
            raise Problem("in_progress", element="")
        studio.projects.archive(name)
        await studio.notify()
        return reply({"ok": True})

    async def files(request):
        folder = studio.projects.get(request.path_params["project"]).folder.resolve()
        path = (folder / request.path_params["path"]).resolve()
        if not path.is_relative_to(folder) or path.suffix.lower() not in SERVED or not path.is_file():
            return Response(status_code=404)
        headers = {**SECURITY_HEADERS, "Cache-Control": "private, max-age=86400"}
        if request.query_params.get("download"):
            headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
        return FileResponse(path, headers=headers)

    async def bring(request):
        """A picture, a sound or a clip chosen by the user. It is converted, never used as it is."""
        project, element = studio.projects.get(request.path_params["project"]), request.path_params["element"]
        kind, _, number = element.partition(":")
        known = number.isdigit() and int(number) in project.shots() if kind == "sound" else project.expected(element)
        if kind not in IMPORTS or not known:
            raise Problem("not_creatable", element=element)
        with tempfile.TemporaryDirectory(dir=DATA) as folder:
            source, target, size = Path(folder) / "received", Path(folder) / f"clean{IMPORTS[kind]}", 0
            with source.open("wb") as file:
                async for part in request.stream():
                    size += len(part)
                    if size > MAX_IMPORT:
                        raise Problem("file_too_big")
                    file.write(part)
            try:
                if IMPORTS[kind] == ".png":
                    await media.clean_picture(source, target)
                elif IMPORTS[kind] == ".wav":
                    await media.ffmpeg("-i", source, "-vn", "-ar", "48000", target)
                else:
                    await media.ffmpeg("-i", source, "-map", "0:v:0", "-map", "0:a:0?", *media.ENCODE, target)
            except Problem as problem:
                raise Problem("file_unreadable") from problem
            path = project.new_file("sound" if kind == "sound" else element, target.suffix)
            path.write_bytes(target.read_bytes())
        meta = {k: v for k, v in (await media.probe(path)).items() if v is not None}
        if kind == "sound":                         # an effect added to the edit, at the beginning of this shot
            sounds = project.mix.get("sounds", [])
            name = request.query_params.get("name", "").rsplit(".", 1)[0].strip()[:60]
            sounds = [*sounds, {"id": max([one["id"] for one in sounds], default=0) + 1, "shot": int(number), "at_s": 0, "volume": 1,
                                "name": name or path.stem, "file": path.relative_to(project.folder).as_posix(), "duration_s": meta["duration_s"]}]
            Actions.keep_mix(project, {"shots": {}, **project.mix, "sounds": sounds})
            project.save()
            await studio.notify()
            return reply({"ok": True})
        if kind == "clip":
            meta["made_s"] = meta["duration_s"]
        project.add_version(element, inputs=project.inputs(element), meta={**meta, "imported": True},
                            file=path.relative_to(project.folder).as_posix())
        project.save()
        await studio.notify()
        return reply({"ok": True})

    async def speech(request):
        raw = await request.body()
        if len(raw) > 4_000_000:
            raise Problem("file_too_big")
        if not recognizer.installed():
            raise Problem("dictation_missing")
        query, dialogues = request.query_params, []
        if query.get("project") and query.get("playing"):
            project = studio.projects.get(query["project"])
            dialogues = [project.shot(n).get("dialogue") for n in project.shots()]
        result = await asyncio.to_thread(recognizer.hear, raw, query["language"] if query.get("language") in languages() else "en",
                                         bool(query.get("playing")), dialogues)
        return reply(result)

    async def prepare_speech(request):
        if not recognizer.installed():
            raise Problem("dictation_missing")
        for role in ("fast", "good"):              # both, or the first commands would wait for the second model
            await asyncio.to_thread(recognizer.load, role)
        return reply({"ok": True})

    async def tools(request):
        known = []
        used = ais.settings().get("ais", {}).values()
        for card in (c for c in ais.cards().values() if not c.get("tests_only") or c["id"] in used):
            known.append({**{k: card.get(k) for k in ("id", "name", "tasks", "access", "price", "duration_s", "draft", "simulated",
                                                      "checked_on", "key", "size_gb", "link", "licence", "render_time")},
                          "paid": ais.is_paid(card), "status": await asyncio.to_thread(ais.status, card),
                          "install": card.get("install")})
        chosen, pair = ais.settings(), ais.video_pair()
        services = sorted({card["key"] for card in ais.cards().values() if card.get("key")})
        return reply({"ais": known, "chosen": {task: ais.card_for(task)["id"] for task in ais.TASKS},
                      "video": {"mode": ais.video_mode(), "local": pair[0]["id"], "paid": pair[1] and pair[1]["id"]},
                      "dictation": recognizer.status(), "ffmpeg": media.available(),
                      "keys": {name: bool(ais.key(name)) for name in services}, "budget": chosen.get("budget", 20),
                      "installs": studio.installs.known()})

    async def change_tools(request):
        data = await body(request)
        if "ai" in data:
            card = ais.card_for(data["task"], data["ai"])
            mode, place = ais.video_mode(), "video_paid" if data["task"] == "video" and ais.is_paid(card) else data["task"]
            ais.change_settings(video_mode=mode, ais={**ais.settings().get("ais", {}), place: card["id"]})
        if data.get("video_mode") in ais.MODES:
            ais.change_settings(video_mode=data["video_mode"])
        if "key" in data:
            services = {card.get("key") for card in ais.cards().values()}
            if data["key"].get("service") not in services:
                raise Problem("ai_unknown", ai="")
            ais.save_key(data["key"]["service"], str(data["key"].get("value", "")).strip())
        if "budget" in data:
            ais.change_settings(budget=min(max(float(data["budget"]), 0), 10_000))
        if data.get("language") in languages():
            ais.change_settings(language=data["language"])
        if "pause_back_s" in data:
            ais.change_settings(pause_back_s=min(max(float(data["pause_back_s"]), 0), 5))
        if "usd_per_euro" in data:
            ais.change_settings(usd_per_euro=min(max(float(data["usd_per_euro"]), 0), 100))
        if data.get("welcomed"):
            ais.change_settings(welcomed=True)
        if data.get("install"):
            studio.installs.start(data["install"])
        if data.get("install_stop"):
            studio.installs.stop(data["install_stop"])
        await studio.notify()
        return reply({"ok": True})

    async def restart(request):
        return reply({"ok": bool(studio.restart_claude())})

    # --- Bridge -----------------------------------------------------------
    async def heartbeat(request):
        bridge = (await body(request)).get("bridge")
        if studio.bridge_id not in (None, bridge) and time.monotonic() - studio.last_seen <= HEARTBEAT_LIMIT_S:
            if not request.query_params.get("take"):
                return reply({"active": False})
        if studio.bridge_id != bridge:
            studio.bridge_id, studio.working_on = bridge, None
            studio.linked_at, studio.listened = time.monotonic(), False
        studio.last_seen = time.monotonic()
        await studio.notify() if request.query_params.get("take") else None
        return reply({"active": True})

    async def next_request(request):
        bridge = (await body(request)).get("bridge")
        if studio.bridge_id is None:        # the Studio restarted while Claude was waiting
            studio.bridge_id = bridge
        if bridge != studio.bridge_id:
            return reply({"action": "stop"})
        studio.last_seen = time.monotonic()
        studio.waiting += 1
        studio.listened = True
        await studio.notify()
        try:
            end = time.monotonic() + LONG_POLL_S
            while time.monotonic() < end:
                if bridge != studio.bridge_id:
                    return reply({"action": "stop"})
                if await request.is_disconnected():
                    return reply({"action": "none"})
                found = studio.store.next_request()
                if found:
                    studio.rested = 0.0
                    studio.working_on = found["id"]
                    content, images = assistant.request_for_claude(found, studio.projects, studio.queue)
                    return reply({"action": "request", "request": content, "images": images})
                await studio.wait_change(1)
            studio.rested = time.monotonic()
            return reply({"action": "none"})
        finally:
            studio.waiting -= 1
            await studio.notify()

    async def answer(request):
        data = await body(request)
        if data.get("bridge") != studio.bridge_id:
            return reply({"action": "stop"})
        if not isinstance(data.get("id"), int) or not isinstance(data.get("text"), str):
            return reply({"error": "answer"}, 400)
        choices = [str(c)[:80] for c in data.get("choices") or [] if str(c).strip()][:6]
        saved = studio.store.answer(data["id"], data["text"], choices)
        studio.working_on, studio.rested = None, time.monotonic()
        await studio.notify()
        return reply({"saved": saved})

    async def status(request):
        return reply({"claude": studio.claude_state()})

    async def tool(request):
        data = await body(request)
        if data.get("bridge") != studio.bridge_id:
            return reply({"action": "stop"})
        try:
            result, images = await assistant.use(data.get("name"), data.get("args") or {}, studio.projects, studio.queue,
                                                 studio.actions)
        except Problem as problem:
            return reply({"result": {"error": problem.code, **problem.details}, "images": []})
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            return reply({"result": {"error": "bad_arguments", "detail": str(error)[:300]}, "images": []})
        await studio.notify()
        return reply({"result": result, "images": images})

    @contextlib.asynccontextmanager
    async def lifespan(app):
        worker = asyncio.create_task(studio.queue.loop())
        yield
        worker.cancel()
        await studio.queue.close()

    return Starlette(lifespan=lifespan, routes=[
        Route("/api/projects", guard("page", new_project), methods=["POST"]),
        Route("/api/projects/{project}/archive", guard("page", archive), methods=["POST"]),
        Route("/api/projects/{project}/do/{action}", guard("page", do), methods=["POST"]),
        Route("/api/projects/{project}/import/{element}", guard("page", bring), methods=["POST"]),
        Route("/api/speech", guard("page", speech), methods=["POST"]),
        Route("/api/speech/prepare", guard("page", prepare_speech), methods=["POST"]),
        Route("/api/tools", guard("page", tools)),
        Route("/api/tools", guard("page", change_tools), methods=["POST"]),
        Route("/files/{project}/{path:path}", guard("page", files)),
        Route("/bridge/tool", guard("bridge", tool), methods=["POST"]),
        Route("/", guard("open", index)),
        Route("/web/{path:path}", guard("open", asset)),
        Route("/api/updates", guard("page", updates)),
        Route("/api/messages", guard("page", send), methods=["POST"]),
        Route("/api/restart-claude", guard("page", restart), methods=["POST"]),
        Route("/bridge/heartbeat", guard("bridge", heartbeat), methods=["POST"]),
        Route("/bridge/next", guard("bridge", next_request), methods=["POST"]),
        Route("/bridge/answer", guard("bridge", answer), methods=["POST"]),
        Route("/bridge/status", guard("bridge", status)),
    ])
