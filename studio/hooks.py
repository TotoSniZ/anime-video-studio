"""Run by Claude Code itself, to keep Claude in the waiting loop.

ready: before a prompt, wait until the link with the Studio works (Claude Code connects it in the background).
stop:  when Claude ends its turn, send it back to the loop.
"""
import json
import sys
import time
import urllib.request

from .config import RUNTIME, read_json


def claude_state():
    runtime = read_json(RUNTIME)
    if not runtime:
        return None
    request = urllib.request.Request(f"http://127.0.0.1:{runtime['port']}/bridge/status",
                                     headers={"X-Studio-Token": runtime["token"]})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as response:
            return json.load(response)["claude"]
    except (OSError, ValueError):
        return None                 # Studio closed


def ready(limit=30):
    end = time.monotonic() + limit
    while time.monotonic() < end and claude_state() == "disconnected":
        time.sleep(0.2)
    time.sleep(1)                   # the tools appear just after the link


def stop():
    if claude_state() in ("busy", "starting", "not_listening"):
        print(json.dumps({"decision": "block", "reason":
              "The user only sees the Studio. If a request is unanswered, call reply_and_wait with your answer; "
              "otherwise call wait_for_request. These tools are connected now."}))


if __name__ == "__main__":
    {"ready": ready, "stop": stop}[sys.argv[1]]()
