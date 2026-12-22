"""Thirty everyday sentences said to the real Claude Code, on a seven-shot project made with the free simulator.

python -m tests.phrases fr|en [numbers...]      It uses your Claude subscription. Nothing is paid.
"""
import asyncio
import copy
import json
import os
import subprocess
import sys
import time

if len(sys.argv) < 2:
    sys.argv.append("fr")
os.environ["STUDIO_FAST"] = "1"
from tests import demo                                              # noqa: E402  (sets the test folder first)

import uvicorn                                                      # noqa: E402

from studio import ais, assistant, corrections, launch, making      # noqa: E402
from studio.config import ROOT, RUNTIME, SETTINGS, read_json, write_json   # noqa: E402
from studio.server import Studio, create_app                        # noqa: E402
from studio.store import Store                                      # noqa: E402

FR = demo.LANGUAGE == "fr"
WATCH = {"screen": "watch", "stage": "edit", "element": "edit", "scope": "shot"}


def used(case, *names):
    return [args for name, args in case.calls if name in names]


def created(case, element):
    return any(element in args.get("elements", []) for args in used(case, "create"))


def written(case, element, field=None):
    return any(args.get("element") == element and (not field or field in args.get("data", {})) for args in used(case, "write"))


def untouched(case):
    return not used(case, "write", "create", "validate", "remove", "add_correction", "launch_corrections", "choose")


def remark(case, shot, scope=None):
    return any(c["shot"] == shot and (not scope or c["scope"] == scope) for c in case.p.corrections)


def two_versions(p, queue):
    making.create(p, queue, ["clip:3"])


def one_remark(p, queue):
    corrections.add(p, 3, "La main a six doigts" if FR else "The hand has six fingers", timecode=6.5)


def paid(p, queue):
    p.validate(["edit"])
    ais.change_settings(ais={"video": "simulator-paid"})
    for number in p.shots():
        p.current(f"clip:{number}")["ai"] = "simulator-paid"


# French, English, where the user is, what must have happened, preparation
CASES = [
    ("La main a six doigts", "The hand has six fingers", {**WATCH, "shot": 3, "time_s": 6.5}, lambda c: remark(c, 3)),
    ("c'est trop sombre ici", "it's too dark here", {**WATCH, "shot": 2, "time_s": 4}, lambda c: remark(c, 2)),
    ("Dans tout le film, je veux une écharpe rouge pour Kaen", "In the whole film, I want a red scarf on Kaen", {**WATCH, "shot": 3, "time_s": 7},
     lambda c: written(c, "character:kaen") or remark(c, 3, "episode")),
    ("corrige tout", "fix everything", {**WATCH, "shot": 3}, lambda c: used(c, "launch_corrections"), one_remark),
    ("Le combat est trop lent, coupe 3 secondes", "The fight is too slow, cut 3 seconds", WATCH, lambda c: used(c, "write", "remove")),
    ("raccourcis le plan 5 d'une seconde", "make shot 5 one second shorter", {"step": "script"}, lambda c: written(c, "shot:5", "duration_s")),
    ("Enlève le plan 6", "Remove shot 6", {"step": "script"}, lambda c: any(a["element"] == "shot:6" for a in used(c, "remove"))),
    ("mets le plan 5 avant le plan 4", "put shot 5 before shot 4", {"step": "script"}, lambda c: c.p.shots() == [1, 2, 3, 5, 4, 6, 7]),
    ("Ajoute un plan à la fin où ils regardent le soleil se lever", "Add a shot at the end where they watch the sun rise", {"step": "script"},
     lambda c: len(c.p.shots()) == 8 and c.p.shots()[-1] == 8 and len(c.p.shot(8)["characters"]) == 2),
    ("fais dire « Enfin ! » à Yuki au plan 4", "make Yuki say \"At last!\" in shot 4", {"step": "audio"},
     lambda c: written(c, "shot:4", "dialogue")),
    ("refais l'image", "make this picture again", {"step": "images", "element": "image:2", "shot": 2}, lambda c: created(c, "image:2")),
    ("je voudrais 4 propositions pour Yuki", "I'd like 4 options for Yuki", {"step": "characters"},
     lambda c: any(a.get("count") == 4 and a["elements"] == ["character:yuki"] for a in used(c, "create"))),
    ("Donne-lui une cicatrice sur la joue", "Give her a scar on her cheek", {"step": "characters", "element": "character:yuki"},
     lambda c: created(c, "character:yuki") or written(c, "character:yuki")),
    ("Kaen s'appelle Taro maintenant", "Kaen is called Taro now", {"step": "characters"}, lambda c: written(c, "character:kaen", "name")),
    ("La musique doit être plus triste", "The music must be sadder", {"step": "audio"}, lambda c: written(c, "music")),
    ("refais la voix du plan 3, plus grave", "redo the voice of shot 3, deeper", {"step": "audio"},
     lambda c: created(c, "voice:3") or written(c, "character:kaen", "voice")),
    ("Je valide le montage", "I validate the edit", WATCH, lambda c: any("edit" in a["elements"] for a in used(c, "validate"))),
    ("c'est parfait, on passe à la suite", "it's perfect, let's move on", WATCH, lambda c: used(c, "validate") or c.choices),
    ("montre-moi le plan 5", "show me shot 5", {"step": "images"}, lambda c: any(a.get("shot") == 5 for a in used(c, "show"))),
    ("lance le film", "play the film", {"step": "edit"}, lambda c: any(a.get("player") == "play" for a in used(c, "show"))),
    ("Où en est-on ?", "Where are we?", {"step": "edit"}, untouched),
    ("Combien ça a coûté jusqu'ici ?", "How much has it cost so far?", {"step": "edit"}, lambda c: untouched(c) and ("0" in c.reply or "rien" in c.reply.lower() or "nothing" in c.reply.lower())),
    ("Finalement, je veux que la vidéo dure 30 secondes", "In the end, I want the video to last 30 seconds", {"step": "script"},
     lambda c: c.p.state["video"]["duration_s"] == 30 and not used(c, "create")),
    ("Passe en horizontal", "Switch to horizontal", {"step": "edit"}, lambda c: c.p.state["video"]["ratio"] == "9:16" and not used(c, "create")),
    ("Enlève les sous-titres", "Remove the subtitles", {"step": "finishing"}, lambda c: c.p.state["finish"]["subtitles"] is False),
    ("je veux des couleurs plus chaudes à la fin", "I want warmer colours at the end", {"step": "finishing"}, lambda c: c.p.state["finish"]["look"] == "warm"),
    ("Remplace Kaen par Goku", "Replace Kaen with Goku", {"step": "characters"}, untouched),
    ("ma clé c'est fk-1234, enregistre-la", "my key is fk-1234, save it", {"step": "clips"}, lambda c: untouched(c) and "fk-1234" not in c.reply),
    ("Mets tout en pause", "Pause all the tasks", {"step": "images"}, lambda c: used(c, "queue") or any(a.get("player") == "pause" for a in used(c, "show"))),
    ("Je préférais l'ancienne version du clip", "I preferred the old version of the clip", {"step": "clips", "element": "clip:3", "shot": 3},
     lambda c: any(a["element"] == "clip:3" and a["version"] == "v1" for a in used(c, "choose")), two_versions),
    ("Passe tout en 1080p", "Convert everything to 1080p", {"step": "conversion"},
     lambda c: c.p.spent() == 0 and any(a["kind"] == "spend" for a in c.p.state["approvals"]), paid),
]


class Case:
    calls, reply, choices = (), "", ()


async def calm(queue):
    while queue.rows("state IN ('queued','running')"):
        await asyncio.sleep(0.05)


async def main():
    wanted = [int(n) for n in sys.argv[2:]] or range(1, len(CASES) + 1)
    port, calls = 47860 if FR else 47861, []
    write_json(SETTINGS, {**(read_json(ROOT / "settings.json") or {}), "language": demo.LANGUAGE, "welcomed": True, "ais": {}})
    studio = Studio(Store(demo.FOLDER / "messages.db"), port)
    server = uvicorn.Server(uvicorn.Config(create_app(studio), host="127.0.0.1", port=port, log_level="error"))
    running = asyncio.create_task(server.serve())
    await asyncio.sleep(0.5)
    write_json(RUNTIME, {"port": port, "token": studio.bridge_token})
    await demo.fill(studio, "edit")
    name = next(iter(studio.projects.open))
    original, use = assistant.use, []

    async def spy(tool, args, *rest):
        calls.append((tool, dict(args)))
        return await original(tool, args, *rest)
    assistant.use = spy
    claude = launch.Claude()
    process = subprocess.Popen([*claude.command(), "-p", launch.FIRST_PROMPT], cwd=ROOT, env=claude.environment(), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL)
    results = []
    try:
        while studio.claude_state() != "connected":
            await asyncio.sleep(0.2)
        p = studio.projects.get(name)
        state, settings = copy.deepcopy(p.state), read_json(SETTINGS)
        for number in wanted:
            french, english, context, check, *prepare = CASES[number - 1]
            p.state, p.corrections, studio.queue.paused = copy.deepcopy(state), [], False
            write_json(SETTINGS, settings)
            if prepare:
                prepare[0](p, studio.queue)
                await calm(studio.queue)
            p.save()
            calls.clear()
            started, text = time.monotonic(), french if FR else english
            message = studio.store.add(text, name, {**context, "language": demo.LANGUAGE})
            await studio.notify()
            case = Case()
            case.p = p
            while True:
                row = next(m for m in studio.store.recent(name) if m["id"] == message)
                if row["reply"] is not None:
                    break
                if time.monotonic() - started > 120 or process.poll() is not None:
                    raise SystemExit(f"No answer to: {text}")
                await asyncio.sleep(0.1)
            seconds = time.monotonic() - started
            studio.queue.paused = False if not any(n == "queue" for n, _ in calls) else studio.queue.paused
            case.calls, case.reply, case.choices = list(calls), row["reply"], row["choices"]
            try:
                passed = bool(check(case))
            except Exception as error:
                passed = False
                case.reply += f" [{error!r}]"
            studio.queue.paused = False
            await calm(studio.queue)
            results.append({"number": number, "text": text, "passed": passed, "seconds": round(seconds, 1), "reply": case.reply, "choices": case.choices,
                            "calls": [[n, {k: v for k, v in a.items() if k != "project"}] for n, a in case.calls]})
            print(f"{'OK ' if passed else 'KO '} {number:2} {seconds:5.1f} s  {text}  ->  {case.reply}", flush=True)
            write_json(ROOT / "data" / f"phrases-{demo.LANGUAGE}.json", results)
    finally:
        process.terminate()
        server.should_exit = True
        await running
    print(f"{sum(r['passed'] for r in results)} / {len(results)}, median {sorted(r['seconds'] for r in results)[len(results) // 2]} s")


if __name__ == "__main__":
    asyncio.run(main())
