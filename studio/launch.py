"""Start the Studio, open the page, then run the user's own Claude Code in this window."""
import asyncio
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser

import uvicorn

from .config import DATA, DATABASE, DEFAULT_PORT, ROOT, RUNTIME, SESSION, SETTINGS, read_json, write_json
from .server import Studio, create_app
from .store import Store

FIRST_PROMPT = "Start: call wait_for_request and follow the Studio assistant section of CLAUDE.md."


class Claude:
    """Runs Claude Code, and starts it again after a crash."""

    def __init__(self):
        self.process = None
        self.restarting = False

    def command(self):
        session = read_json(SESSION)
        if session:
            identity = ["--resume", session["id"]]
        else:
            session = {"id": str(uuid.uuid4())}
            identity = ["--session-id", session["id"]]
        self.session = session
        hook = subprocess.list2cmdline([sys.executable, "-m", "studio.hooks"]).replace("\\", "/")
        settings = {"hooks": {
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": f"{hook} ready", "timeout": 40}]}],
            "Stop": [{"hooks": [{"type": "command", "command": f"{hook} stop", "timeout": 10}]}]}}
        chosen = read_json(SETTINGS) or {}             # nothing chosen: Claude Code's own default
        options = [part for key in ("model", "effort") if chosen.get(key) for part in (f"--{key}", str(chosen[key]))]
        return [shutil.which("claude"), *identity, *options,
                "--setting-sources", "project",       # not the user's personal plugins and hooks
                "--settings", json.dumps(settings),
                "--strict-mcp-config", "--mcp-config", str(ROOT / ".mcp.json"),
                "--no-chrome",
                "--tools", "",                        # no file or command access, only the Studio tools
                "--allowedTools", "mcp__studio",         # the Studio itself checks every action
                "--permission-mode", "dontAsk",       # never a question in a window nobody watches
                "--name", "Studio"]

    def environment(self):
        return {**os.environ, "STUDIO_PYTHON": sys.executable, "STUDIO_ROOT": str(ROOT), "STUDIO_DATA": str(DATA),
                "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1",
                "CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS": "0",     # a wait may last more than 2 minutes
                "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0",      # and more than 30 minutes
                "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}

    def restart(self):
        if self.process is None or self.process.poll() is not None:
            return False
        self.restarting = True
        self.process.terminate()
        return True

    def run(self, headless=False):
        """headless: Claude Code without its window (used by tests/reliability.py)."""
        quick_failures = 0
        while True:
            started = time.monotonic()
            command = self.command()
            self.process = subprocess.Popen([*command, *(["-p"] if headless else []), FIRST_PROMPT], cwd=ROOT,
                                            env=self.environment(), stdin=subprocess.DEVNULL if headless else None)
            code = self.process.wait()
            if code == 0 and not self.restarting:
                return
            self.restarting = False
            if time.monotonic() - started < 15:
                quick_failures += 1
                if "--resume" in command:
                    SESSION.unlink(missing_ok=True)      # conversation not found: start a new one
            else:
                quick_failures = 0
            if quick_failures >= 3:
                print("Claude Code does not start. Try the command: claude")
                return
            time.sleep(1)


def already_running():
    runtime = read_json(RUNTIME)
    if not runtime:
        return None
    request = urllib.request.Request(f"http://127.0.0.1:{runtime['port']}/bridge/status",
                                     headers={"X-Studio-Token": runtime["token"]})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=2):
            return runtime["port"]
    except (OSError, ValueError):
        return None


def listen():
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 20):
        connection = socket.socket()
        if sys.platform == "win32":
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            connection.bind(("127.0.0.1", port))
            return connection, port
        except OSError:
            connection.close()
    raise SystemExit("No free port for the Studio.")


def serve(claude):
    """Run the web server in a thread: closing this window closes everything together."""
    connection, port = listen()
    ready = threading.Event()

    async def main():
        studio = Studio(Store(DATABASE), port, claude.restart)
        config = uvicorn.Config(create_app(studio), log_level="warning", access_log=False, log_config=None)
        write_json(RUNTIME, {"port": port, "token": studio.bridge_token})
        ready.set()
        await uvicorn.Server(config).serve(sockets=[connection])

    threading.Thread(target=lambda: asyncio.run(main()), daemon=True).start()
    if not ready.wait(15):
        raise SystemExit("The Studio did not start.")
    return port


def remember_session(claude):
    """Keep the conversation number only once Claude is really connected."""
    while True:
        time.sleep(2)
        runtime, session = read_json(RUNTIME), getattr(claude, "session", None)
        if not session or read_json(SESSION) == session:
            continue
        request = urllib.request.Request(f"http://127.0.0.1:{runtime['port']}/bridge/status",
                                         headers={"X-Studio-Token": runtime["token"]})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as response:
                if json.load(response)["claude"] in ("connected", "busy"):
                    write_json(SESSION, session)
        except (OSError, ValueError):
            pass


def main():
    browser = "--no-browser" not in sys.argv
    port = already_running()
    if port:
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return
    signal.signal(signal.SIGINT, lambda *_: None)      # Ctrl+C belongs to Claude Code
    claude = Claude()
    port = serve(claude)
    print(f"Studio: http://127.0.0.1:{port}/")
    if browser:
        webbrowser.open(f"http://127.0.0.1:{port}/")
    if not shutil.which("claude"):
        print("Claude Code is not installed: https://code.claude.com/docs")
        threading.Event().wait()
    threading.Thread(target=remember_session, args=(claude,), daemon=True).start()
    claude.run("--headless" in sys.argv)


if __name__ == "__main__":
    main()
