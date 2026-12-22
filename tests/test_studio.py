import asyncio
import json
import re
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import httpx2
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import tests                                                       # noqa: E402,F401  (real projects stay out of reach)
from studio.config import ROOT, languages, write_json
from studio.launch import listen
from studio.server import Studio, create_app
from studio.store import Store


class Texts(unittest.TestCase):
    def test_languages(self):
        """English is complete. A translation may be unfinished, but never invents a text nor loses a {value}."""
        read = lambda name: json.loads((ROOT / f"studio/web/locales/{name}.json").read_text(encoding="utf-8"))
        english, values = read("en"), lambda text: sorted(set(re.findall(r"\{\w+\}", text)))
        self.assertTrue(all(english.values()))
        self.assertLessEqual({"en", "fr"}, languages().keys())
        for name in languages():
            for key, text in read(name).items():
                self.assertIn(key, english, name)
                self.assertTrue(text, f"{name}: {key}")
                self.assertEqual(values(text), values(english[key]), f"{name}: {key}")


class Storage(unittest.TestCase):
    def test_unanswered_message_survives_and_is_given_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "messages.db"
            store = Store(path)
            first, second = store.add("un"), store.add("deux")
            self.assertFalse(store.next_request()["redelivered"])
            store.close()
            store = Store(path)
            again = store.next_request()
            self.assertEqual((again["id"], again["redelivered"]), (first, True))
            self.assertTrue(store.answer(first, "ok"))
            self.assertFalse(store.answer(first, "other"))
            self.assertEqual(store.next_request()["id"], second)
            self.assertEqual(store.recent()[0]["reply"], "ok")
            store.close()


class Running(unittest.TestCase):
    """A real server and the real bridge, without Claude."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.data = Path(self.folder.name)
        self.store = Store(self.data / "messages.db")
        self.start()

    def start(self):
        connection, self.port = listen()
        self.studio = Studio(self.store, self.port)
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.studio), log_config=None,
                                                    timeout_graceful_shutdown=1))
        self.thread = threading.Thread(target=lambda: asyncio.run(self.server.serve(sockets=[connection])))
        self.thread.start()
        while not self.server.started:
            time.sleep(0.02)
        write_json(self.data / "runtime.json", {"port": self.port, "token": self.studio.bridge_token})
        self.http = httpx2.Client(base_url=f"http://127.0.0.1:{self.port}", trust_env=False, timeout=30)
        self.http.get("/")

    def stop(self):
        self.http.close()
        self.server.should_exit = True
        self.thread.join()

    def tearDown(self):
        self.stop()
        self.store.close()
        self.folder.cleanup()

    def send(self, text):
        return self.http.post("/api/messages", json={"text": text}).json()["id"]

    def test_other_sites_and_programs_are_refused(self):
        with httpx2.Client(base_url=f"http://127.0.0.1:{self.port}", trust_env=False) as stranger:
            self.assertEqual(stranger.post("/api/messages", json={"text": "x"}).status_code, 403)
            self.assertEqual(stranger.post("/bridge/next", json={}).status_code, 403)
            self.assertEqual(stranger.get("/", headers={"Host": "evil.example"}).status_code, 403)
        self.assertEqual(self.http.post("/api/messages", json={"text": "x"},
                                        headers={"Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(self.http.get("/web/..%2fserver.py").status_code, 404)
        self.assertEqual(self.http.post("/api/messages", json={"text": "  "}).status_code, 400)
        self.assertEqual(self.store.recent(), [])

    def parameters(self):
        return StdioServerParameters(command=sys.executable, args=["-m", "studio.bridge_mcp"], cwd=str(ROOT),
                                     env={**os.environ, "STUDIO_DATA": str(self.data), "PYTHONPATH": str(ROOT)})

    def test_conversation_through_the_bridge(self):
        async def talk():
            async with stdio_client(self.parameters()) as streams, ClientSession(*streams) as claude:
                await claude.initialize()
                async def tool(name, **arguments):
                    result = await claude.call_tool(name, arguments)
                    return json.loads(result.content[0].text)
                waiting = asyncio.create_task(tool("wait_for_request"))
                await asyncio.sleep(3)
                self.assertEqual(self.studio.claude_state(), "connected")
                for number in range(20):
                    text = f"message {number} é ✓\nligne 2"
                    message_id = await asyncio.to_thread(self.send, text)
                    request = await asyncio.wait_for(waiting, 5)
                    self.assertEqual((request["id"], request["text"]), (message_id, text))
                    self.assertEqual(self.studio.claude_state(), "busy")
                    waiting = asyncio.create_task(tool("reply_and_wait", request_id=message_id, text=f"r{number}"))
                    await asyncio.sleep(0.05)
                # The Studio stops and starts again while Claude waits.
                await asyncio.to_thread(self.stop)
                await asyncio.to_thread(self.start)
                message_id = await asyncio.to_thread(self.send, "after restart")
                self.assertEqual((await asyncio.wait_for(waiting, 15))["id"], message_id)
        asyncio.run(talk())
        answers = [message["reply"] for message in self.store.recent()]
        self.assertEqual(answers, [f"r{number}" for number in range(20)] + [None])

    def test_stop_hook_sends_claude_back(self):
        def hook():
            return subprocess.run([sys.executable, "-m", "studio.hooks", "stop"], cwd=ROOT, capture_output=True, text=True,
                                  env={**os.environ, "STUDIO_DATA": str(self.data)}).stdout
        self.assertEqual(hook(), "")
        self.studio.bridge_id, self.studio.last_seen = "x", time.monotonic() + 60
        self.assertIn("block", hook())
        self.assertEqual(self.studio.claude_state(), "not_listening")
        self.studio.linked_at = time.monotonic()
        self.assertEqual(self.studio.claude_state(), "starting")
        self.studio.rested = time.monotonic()           # between two waits: no false alarm
        self.assertEqual(self.studio.claude_state(), "connected")


if __name__ == "__main__":
    unittest.main()
