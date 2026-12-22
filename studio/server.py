"""Local web server. Reachable only from this computer."""
import asyncio
import contextlib
import hmac
import secrets
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .config import LONG_POLL_S

WEB = Path(__file__).parent / "web"
COOKIE = "studio_session"
MAX_TEXT = 20_000
HEARTBEAT_LIMIT_S = 7
STARTING_LIMIT_S = 60
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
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
        self.working_on = None
        self.linked_at = 0.0
        self.listened = False         # has this Claude waited for a request yet?
        self.version = 0
        self.changed = asyncio.Condition()

    def claude_state(self):
        if self.bridge_id is None or time.monotonic() - self.last_seen > HEARTBEAT_LIMIT_S:
            return "disconnected"
        if self.waiting:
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
                given, expected = request.cookies.get(COOKIE, ""), studio.page_token
            elif kind == "bridge":
                given, expected = request.headers.get("x-studio-token", ""), studio.bridge_token
            else:
                given = expected = ""
            if not hmac.compare_digest(given.encode(), expected.encode()):
                return reply({"error": "token"}, 403)
            return await handler(request)
        return checked

    async def body(request):
        if int(request.headers.get("content-length") or 0) > MAX_TEXT * 8:
            return {}
        try:
            value = await request.json()
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}

    # --- Page -------------------------------------------------------------
    async def index(request):
        response = FileResponse(WEB / "index.html", headers=SECURITY_HEADERS)
        response.set_cookie(COOKIE, studio.page_token, httponly=True, samesite="strict")
        return response

    async def asset(request):
        path = (WEB / request.path_params["path"]).resolve()
        if not path.is_relative_to(WEB) or not path.is_file():
            return Response(status_code=404)
        return FileResponse(path, headers=SECURITY_HEADERS)

    async def updates(request):
        """Answer at once if something changed, otherwise wait. Returns the whole visible state."""
        known = (request.query_params.get("version"), request.query_params.get("claude"))
        end = time.monotonic() + LONG_POLL_S
        while known == (str(studio.version), studio.claude_state()) and time.monotonic() < end:
            await studio.wait_change(1)   # 1 s: also notices a Claude that vanished silently
        return reply({"version": studio.version, "claude": studio.claude_state(),
                      "messages": studio.store.recent()})

    async def send(request):
        text = (await body(request)).get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            return reply({"error": "text"}, 400)
        message_id = studio.store.add(text.strip())
        await studio.notify()
        return reply({"id": message_id})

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
                    studio.working_on = found["id"]
                    return reply({"action": "request", "request": found})
                await studio.wait_change(1)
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
        saved = studio.store.answer(data["id"], data["text"])
        studio.working_on = None
        await studio.notify()
        return reply({"saved": saved})

    async def status(request):
        return reply({"claude": studio.claude_state()})

    return Starlette(routes=[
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
