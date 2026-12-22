"""Real trials with the user's Claude Code (uses the subscription quota).

python -m tests.reliability messages [count] | pause [minutes] | crash
Each trial has its own data folder, data/trial-<name>, and writes result.json there.
"""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx2

from studio.config import ROOT, read_json, write_json


class Trial:
    def __init__(self, name):
        self.data = ROOT / "data" / f"trial-{name}-{time.strftime('%Y%m%d-%H%M%S')}"
        self.data.mkdir(parents=True)
        self.result = {"trial": name}
        self.start()

    def start(self):
        begin = time.time()
        self.log = open(self.data / "launcher.log", "ab")
        self.process = subprocess.Popen([sys.executable, "-m", "studio.launch", "--headless", "--no-browser"], cwd=ROOT,
                                        env={**os.environ, "STUDIO_DATA": str(self.data)},
                                        stdout=self.log, stderr=self.log)
        while not (runtime := read_json(self.data / "runtime.json")) or \
                (self.data / "runtime.json").stat().st_mtime < begin:
            time.sleep(0.1)
        self.http = httpx2.Client(base_url=f"http://127.0.0.1:{runtime['port']}", trust_env=False, timeout=30)
        self.http.get("/")
        self.until(lambda state: state["claude"] in ("connected", "busy"), 90)
        self.result.setdefault("connection_s", []).append(round(time.time() - begin, 1))

    def state(self):
        return self.http.get("/api/updates?version=-1").json()

    def until(self, condition, limit):
        end = time.time() + limit
        while time.time() < end:
            state = self.state()
            if condition(state):
                return state
            time.sleep(0.1)
        raise TimeoutError(f"nothing after {limit} s, Claude is {state['claude']}")

    def send(self, text):
        return self.http.post("/api/messages", json={"text": text}).json()["id"]

    def ask(self, text, limit=120):
        message_id = self.send(text)
        find = lambda state: next(m for m in state["messages"] if m["id"] == message_id)
        return find(self.until(lambda state: find(state)["reply"] is not None, limit))

    def kill(self):
        """Brutal stop of the Studio, Claude Code and the bridge."""
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)], capture_output=True)
        else:
            self.process.kill()
        self.process.wait()

    def usage(self):
        session = read_json(self.data / "claude-session.json")
        calls = {}
        for path in (Path.home() / ".claude" / "projects").glob(f"*/{session['id']}.jsonl"):
            for row in path.read_text(encoding="utf-8").splitlines():
                message = json.loads(row).get("message") or {}
                if isinstance(message, dict) and message.get("usage"):
                    calls[message["id"]] = message
        total = {"model_calls": len(calls), "models": sorted({m["model"] for m in calls.values()})}
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            total[key] = sum(m["usage"].get(key) or 0 for m in calls.values())
        return total


def seconds(message):
    return round(message["answered_at"] - message["created_at"], 2)


def messages(trial, count=20):
    done = []
    for number in range(1, int(count) + 1):
        message = trial.ask(f"Combien font {number} + 7 ? Réponds seulement par le nombre.")
        done.append((message, message["reply"].strip().rstrip(".") == str(number + 7)))
    times = [seconds(m) for m, _ in done]
    trial.result.update(sent=len(done), correct=sum(ok for _, ok in done),
                        delivered_once=sum(m["deliveries"] == 1 for m, _ in done),
                        median_s=statistics.median(times), min_s=min(times), max_s=max(times), times_s=times)


def pause(trial, minutes=45):
    trial.ask("Le mot de passe du jeu est « tortue bleue ». Réponds seulement : noté.")
    before, lost, end = trial.usage(), 0, time.time() + float(minutes) * 60
    while time.time() < end:
        lost += trial.state()["claude"] != "connected"
        time.sleep(5)
    trial.result.update(minutes=float(minutes), checks_not_connected=lost, usage_before=before,
                        usage_after_pause=trial.usage())
    message = trial.ask("Quel est le mot de passe du jeu ?")
    trial.result.update(answer=message["reply"], answer_s=seconds(message), deliveries=message["deliveries"])


def crash(trial):
    trial.ask("Le mot de passe du jeu est « tortue bleue ». Réponds seulement : noté.")
    time.sleep(3)
    message_id = trial.send("Quel est le mot de passe du jeu ? Raconte ensuite une histoire de 200 mots.")
    trial.until(lambda state: state["claude"] == "busy", 20)
    trial.kill()
    trial.start()
    find = lambda state: next(m for m in state["messages"] if m["id"] == message_id)
    message = find(trial.until(lambda state: find(state)["reply"] is not None, 120))
    trial.result.update(answer=message["reply"][:120], deliveries=message["deliveries"], total_s=seconds(message),
                        messages_kept=len(trial.state()["messages"]))


if __name__ == "__main__":
    name, options = sys.argv[1], sys.argv[2:]
    trial = Trial(name)
    try:
        {"messages": messages, "pause": pause, "crash": crash}[name](trial, *options)
        trial.result["ok"] = True
    except Exception as error:
        trial.result.update(ok=False, error=repr(error))
    finally:
        trial.kill()
        if (trial.data / "claude-session.json").exists():
            trial.result["usage"] = trial.usage()
        write_json(trial.data / "result.json", trial.result)
        print(json.dumps(trial.result, ensure_ascii=False, indent=1))
