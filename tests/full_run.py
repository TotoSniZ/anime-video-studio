"""From one sentence to the exported film, by talking to the real Claude of a running Studio. Free AIs only.

python -X utf8 -m tests.full_run 47801 fr "Un duel de 10 secondes..."      (address of the Studio, language, idea)
Everything goes through the same addresses as the page. Money is never accepted: a price stops the test.
"""
import json
import sys
import time

import httpx2

PORT, LANGUAGE, IDEA = sys.argv[1], sys.argv[2], sys.argv[3]
FR = LANGUAGE == "fr"
SAY = [
    ("Choisis tout pour moi, sans autre question, puis écris l'idée, le scénario, les fiches et tous les plans.",
     "Choose everything for me, no more questions, then write the idea, the script, the sheets and all the shots."),
    ("Je valide l'histoire et le scénario. Crée les personnages et les décors.", "I validate the story and the script. Create the characters and settings."),
    ("C'est parfait, je valide. Crée toutes les images, les voix et la musique.", "Perfect, I validate. Create all the pictures, the voices and the music."),
    ("Je valide tout ça. Monte l'animatique.", "I validate all of that. Put the animatic together."),
    ("Je valide l'animatique, lance les clips.", "I validate the animatic, launch the clips."),
    ("Je valide les clips, fais le montage.", "I validate the clips, make the edit."),
    ("Je valide le montage. Passe tout en qualité finale.", "I validate the edit. Convert everything to final quality."),
    ("Je valide. Fais les finitions.", "I validate. Do the finishing."),
    ("C'est bon, exporte le film.", "Good, export the film."),
]
STAGES = [(), ("shot", "character"), ("character",), ("image", "voice", "music"), ("animatic",), ("clip",), ("edit",), ("final",), ("finish",), ("export",)]


def main():
    begun = time.monotonic()
    base = f"http://127.0.0.1:{PORT}"
    with httpx2.Client(base_url=base, timeout=40, trust_env=False) as http:
        http.get("/")                                       # gives the page its secret
        name = http.post("/api/projects", json={"idea": IDEA, "language": LANGUAGE, "template": "anime"}).json()["id"]

        def view():
            return http.get("/api/updates", params={"project": name, "version": "-1", "claude": ""}).json()

        def settle(limit=600):
            """Wait for Claude's answer and for the end of the tasks, clicking Accept on free changes."""
            end = time.monotonic() + limit
            while time.monotonic() < end:
                data = view()
                for card in data["project"].get("approvals", []):
                    if card.get("price"):
                        raise SystemExit(f"STOP: a price was asked, {card}")
                    http.post(f"/api/projects/{name}/do/answer_approval", json={"id": card["id"], "yes": True})
                waiting = [m for m in data["messages"] if m.get("reply") is None and not m.get("error")]
                states = {e: v["state"] for e, v in data["project"]["elements"].items()}
                if not waiting and not any(s in ("queued", "running") for s in states.values()):
                    return data, states
                time.sleep(0.5)
            raise SystemExit("STOP: too long")

        data, states = settle()
        for number, (french, english) in enumerate(SAY, 1):
            text = french if FR else english
            started = time.monotonic()
            http.post("/api/messages", json={"text": text, "project": name, "context": {"language": LANGUAGE}})
            data, states = settle()
            last = data["messages"][-1]
            kinds = {}
            for element, state in states.items():
                kinds.setdefault(element.partition(":")[0], {}).setdefault(state, 0)
                kinds[element.partition(":")[0]][state] += 1
            print(f"\n[{time.monotonic() - started:5.1f} s] {text}\n   -> {last.get('reply')}\n   {json.dumps(kinds)}", flush=True)
            missing = [kind for kind in STAGES[number] if kind not in kinds or set(kinds[kind]) & {"todo", "failed", "redo"} and number > 1]
            if missing:
                print(f"   KO missing: {missing}", flush=True)
        video = data["project"]["elements"].get("export", {})
        print(f"\nProject: {name}\nExport: {json.dumps(video)[:400]}\nSpent: {data['project'].get('spent')}\nTotal: {time.monotonic() - begun:.0f} s")


if __name__ == "__main__":
    main()
