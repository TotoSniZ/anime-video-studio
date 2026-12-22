"""For the tests only, never installed with a user's projects: a Studio in a temporary folder, with an invented seven-shot project.
With --blank, the empty Studio that a new user finds.
With --claude, your own Claude Code listens to it.

python -m tests.demo [fr|en] [--until edit] [--pictures comfyui-anime] [--claude] [--blank]      then open http://127.0.0.1:47850/
"""
import asyncio
import contextlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LANGUAGE = "en" if "en" in sys.argv[1:] else "fr"
FOLDER = Path(tempfile.mkdtemp(prefix="studio-demo-"))
os.environ.update(STUDIO_SIMULATE="1", STUDIO_DATA=str(FOLDER), STUDIO_SETTINGS=str(FOLDER / "settings.json"), STUDIO_KEYS=str(FOLDER / "keys.json"))

import uvicorn                                                    # noqa: E402

from studio import ais, launch, making                                 # noqa: E402
from studio.config import ROOT, RUNTIME, SETTINGS, write_json     # noqa: E402
from studio.server import Studio, create_app                      # noqa: E402
from studio.store import Store                                    # noqa: E402

WORDS = {
    "fr": {"title": "Duel au sommet", "idea": "Deux guerriers de même force se défient au sommet d'une montagne enneigée. Aucun ne gagne : ils repartent ensemble.",
           "script": "Kaen attend Yuki au sommet. Ils s'affrontent, à égalité. L'avalanche les force à s'allier.",
           "kaen": "Guerrier de 25 ans, cheveux roux courts, veste orange, cicatrice au menton.", "yuki": "Guerrière de 25 ans, longs cheveux blancs, manteau bleu nuit.",
           "peak": "Sommet enneigé la nuit, pleine lune, montagnes au loin.", "music": "Épique, tambours, montée lente",
           "lines": [("Kaen attend, immobile, sous la lune", "", 3, "plan large"), ("Yuki sort de la brume", "Tu es en retard.", 3, "plan moyen"),
                     ("Kaen dégaine lentement", "La montagne n'est pas pressée.", 3, "gros plan"), ("Les deux lames se croisent", "", 2, "plan large"),
                     ("Ils se repoussent, à égalité", "Encore toi.", 3, "plan moyen"), ("La neige gronde au-dessus d'eux", "", 2, "contre-plongée"),
                     ("Ils courent côte à côte", "Ensemble, alors.", 3, "travelling")]},
    "en": {"title": "Duel at the summit", "idea": "Two equally strong warriors meet at the top of a snowy mountain. Nobody wins: they leave together.",
           "script": "Kaen waits for Yuki at the summit. They fight, evenly matched. The avalanche forces them to team up.",
           "kaen": "Warrior, 25, short red hair, orange jacket, scar on the chin.", "yuki": "Warrior, 25, long white hair, dark blue coat.",
           "peak": "Snowy summit at night, full moon, mountains far away.", "music": "Epic, drums, slow build-up",
           "lines": [("Kaen waits, still, under the moon", "", 3, "wide shot"), ("Yuki steps out of the mist", "You are late.", 3, "medium shot"),
                     ("Kaen slowly draws his sword", "The mountain is in no hurry.", 3, "close-up"), ("The two blades cross", "", 2, "wide shot"),
                     ("They push each other back, evenly", "You again.", 3, "medium shot"), ("The snow rumbles above them", "", 2, "low angle"),
                     ("They run side by side", "Together, then.", 3, "tracking shot")]}}[LANGUAGE]


async def fill(studio, until):
    """Create the whole project with the free simulator, up to an element."""
    ais.change_settings(video_mode="local")
    p = studio.projects.create(title=WORDS["title"], idea=WORDS["idea"], language=LANGUAGE)
    p.state["video"]["duration_s"] = 19
    p.write("character:kaen", {"name": "Kaen", "description": WORDS["kaen"], "voice": "grave" if LANGUAGE == "fr" else "deep",
                              "prompt": "1boy, solo, upper body, looking at viewer, short red hair, orange jacket, scar on chin, katana, 25 years old"})
    p.write("character:yuki", {"name": "Yuki", "description": WORDS["yuki"],
                              "prompt": "1girl, solo, upper body, looking at viewer, long white hair, dark blue coat, blue eyes, 25 years old"})
    p.write("location:peak", {"name": "Sommet" if LANGUAGE == "fr" else "Summit", "description": WORDS["peak"],
                             "prompt": "no humans, scenery, snowy mountain peak, night, full moon"})
    p.write("script", {"text": WORDS["script"]})
    p.write("music", {"description": WORDS["music"]})
    for index, (action, line, seconds, framing) in enumerate(WORDS["lines"]):
        speaker = ("kaen" if index in (2, 6) else "yuki") if line else ""
        p.write("shot:new", {"duration_s": seconds, "characters": [["kaen"], ["yuki"], ["kaen"], ["kaen", "yuki"]][min(index, 3)], "location": "peak",
                             "framing": framing, "action": action, "speaker": speaker, "dialogue": line, "difficulty": 3 if index == 3 else 1})
    numbers = p.shots()
    stages = [["idea", "style", "script", *(f"shot:{n}" for n in numbers)], ["character:kaen", "character:yuki", "location:peak"],
              [f"image:{n}" for n in numbers], [*(e for e in p.all_elements() if e.startswith("voice:")), "music"], ["animatic"],
              [f"clip:{n}" for n in numbers], ["edit"], [f"final:{n}" for n in numbers], ["finish"], ["export"]]
    for elements in stages:
        if elements[0] not in ("idea",):
            making.create(p, studio.queue, elements)
            while studio.queue.rows("state IN ('queued','running')"):
                await asyncio.sleep(0.05)
        if until in elements:
            break
        p.validate(elements)
        p.save()
    p.save()
    ais.change_settings(video_mode=None)
    await studio.notify()


async def main():
    port = 47850 if LANGUAGE == "fr" else 47851
    write_json(SETTINGS, {"language": LANGUAGE, "welcomed": True, "ais": {"image": sys.argv[sys.argv.index("--pictures") + 1]} if "--pictures" in sys.argv else {}})
    studio = Studio(Store(FOLDER / "messages.db"), port)
    server = uvicorn.Server(uvicorn.Config(create_app(studio), host="127.0.0.1", port=port, log_level="warning"))
    running = asyncio.create_task(server.serve())
    until = sys.argv[sys.argv.index("--until") + 1] if "--until" in sys.argv else "edit"
    await asyncio.sleep(0.5)
    if "--blank" not in sys.argv:
        await fill(studio, until)
    process = None
    if "--claude" in sys.argv:
        write_json(RUNTIME, {"port": port, "token": studio.bridge_token})
        claude = launch.Claude()
        process = subprocess.Popen([*claude.command(), "-p", launch.FIRST_PROMPT], cwd=ROOT, env=claude.environment(),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    print(f"http://127.0.0.1:{port}/", flush=True)
    try:
        await running
    finally:
        if process:
            process.terminate()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
