"""What a film may cost, and what it really cost. Only an indication: nothing here ever blocks or launches anything."""
import os
import time

from . import ais, making
from .project import kind_of

# Drafts paid for one good shot. `usual`: 13 drafts of the only public bill found, 555 s of drafts for 330 s of film.
TRIES = {"low": 1, "usual": 1.7, "high": 5}
ENOUGH, ENOUGH_LEVEL = 10, 4         # finished paid shots before the user's own numbers replace this one
SEEN = {}                            # projects -> (time, numbers): reading every project at each update would be slow


def paid_lines(project, element):
    return [line for line in project.state["ledger"] if line["element"] == element
            and (not line.get("simulated") or os.environ.get("STUDIO_SIMULATE"))]


def learn(projects):
    """How many drafts this user really pays for a shot, over all their projects."""
    moment, found = SEEN.get(id(projects), (0, None))
    if found and time.monotonic() - moment < 20:
        return found
    counts = {1: [], 2: [], 3: []}
    for summary in projects.all():
        project = projects.get(summary["id"])
        for number in project.shots():
            clip = project.get(f"clip:{number}")
            if clip.get("validated") and clip["validated"] == clip.get("current"):
                if tries := len(paid_lines(project, f"clip:{number}")):
                    counts[making.demand(project, number)].append(tries)
    every = sum(counts.values(), [])
    found = {"shots": len(every), "enough": ENOUGH, "own": len(every) >= ENOUGH}
    for level, tries in counts.items():
        used = tries if len(tries) >= ENOUGH_LEVEL else every
        found[level] = {"low": 1, "usual": round(sum(used) / len(used), 2), "high": max(used)} if found["own"] else TRIES
    SEEN[id(projects)] = (time.monotonic(), found)
    return found


def shot_cost(project, number, card, tries):
    """Low, usual and high cost of one shot: its drafts, then one final version."""
    if not ais.is_paid(card):
        return {"low": 0, "usual": 0, "high": 0}
    seconds = making.seconds_for(card, project.shot(number)["duration_s"])
    draft = ais.price(card, {"task": "video", "draft": bool(card.get("draft")), "duration_s": seconds})
    final = ais.price(card, {"task": "convert", "duration_s": seconds}) if card.get("draft") else 0
    return {name: round(count * draft + final, 4) for name, count in tries.items()}


def minutes(project, number, card):
    """Time this computer may need for one try, from the example written on the card."""
    known = card.get("render_time")
    return known["minutes"] / known["clip_s"] * project.shot(number)["duration_s"] if known else 0


def add(costs):
    return {name: round(sum(cost[name] for cost in costs), 2) for name in ("low", "usual", "high")}


def others(project, tries):
    """Pictures, voices and music, if a paid AI is chosen for them."""
    found = []
    for element in project.all_elements():
        task = project.kinds()[kind_of(element)].get("task")
        if task not in ("image", "voice", "music"):
            continue
        card = ais.card_for(task)
        if ais.is_paid(card):
            number = element.partition(":")[2]
            seconds = project.shot(int(number)).get("duration_s", 0) if number.isdigit() else project.state["video"]["duration_s"]
            price = ais.price(card, {"task": task, "duration_s": seconds})
            found.append({name: count * price for name, count in tries.items()})
    return add(found)


def costs(project, projects):
    """The estimate of the whole film for each way of sharing the shots, then planned and real for each shot."""
    known, learned = ais.cards(), learn(projects)
    kept, shots, sharing = project.state.get("forecast", {}), [], {}
    more = others(project, learned[2])
    for mode in ais.MODES:
        cards = [known[making.video_choice(project, n, mode, ready=True)["ai"]] for n in project.shots()]
        total = add([more, *(shot_cost(project, n, card, learned[making.demand(project, n)]) for n, card in zip(project.shots(), cards))])
        sharing[mode] = {**total, "paid_shots": sum(ais.is_paid(card) for card in cards),
                         "minutes": round(sum(minutes(project, n, card) for n, card in zip(project.shots(), cards))),
                         "on": next((card["render_time"]["on"] for card in cards if card.get("render_time")), None)}
    for number in project.shots():
        choice, clip = making.video_choice(project, number), f"clip:{number}"
        planned = kept.get(str(number)) or shot_cost(project, number, known[choice["ai"]], learned[choice["level"]])
        drafts, finals = paid_lines(project, clip), paid_lines(project, f"final:{number}")
        lost = [line for line in drafts if line.get("version") != project.get(clip).get("current")]
        shots.append({"shot": number, "level": choice["level"], "name": choice["name"], "planned": planned, "tries": len(drafts),
                      "real": round(sum(line["amount"] for line in drafts + finals), 4),
                      "lost": round(sum(line["amount"] for line in lost), 4)})
    spent = sum(line["amount"] for line in project.state["ledger"] if not line.get("simulated") or os.environ.get("STUDIO_SIMULATE"))
    return {"modes": sharing, "mode": ais.video_mode(known), "shots": shots, "real": round(spent, 4), "more": more,
            "other_real": round(spent - sum(shot["real"] for shot in shots), 4),
            "planned": add([more, *(shot["planned"] for shot in shots)]), "lost": round(sum(shot["lost"] for shot in shots), 4),
            "learned": {name: learned[name] for name in ("shots", "enough", "own")}}


def remember(project, element, card, projects):
    """Keep the forecast made before the first payment of a shot, to compare honestly later."""
    if kind_of(element) == "clip" and ais.is_paid(card):
        number = int(element.partition(":")[2])
        kept = project.state.setdefault("forecast", {})
        kept.setdefault(str(number), shot_cost(project, number, card, learn(projects)[making.demand(project, number)]))
