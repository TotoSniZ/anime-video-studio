"""How each element is made: prepare the request, check the money, save the result."""
import math
import secrets
import shutil
import time
from pathlib import Path

from . import ais, costs, media
from .config import Problem
from .project import kind_of

ASSEMBLED = ("animatic", "edit", "finish", "export")
QUOTES = {}                          # prices shown to the user, waiting for a click
QUOTE_LIFE_S = 900


def lane(card):
    return card.get("lane", "online" if card.get("access") == "online" else "gpu") if card else "cpu"


def rule(project, element):
    found = project.kinds().get(kind_of(element))
    if not found or not found.get("task") or not project.expected(element):
        raise Problem("not_creatable", element=element)
    return found


def demand(project, number):
    """How hard a shot is to animate: 1 simple, 2 medium, 3 demanding. Written with the script, otherwise guessed."""
    shot = project.shot(number)
    try:
        return min(max(int(shot.get("difficulty")), 1), 3)
    except (TypeError, ValueError):
        return 2 if len(shot.get("characters") or []) > 1 else 1


def video_choice(project, number, mode=None, ready=False):
    """The AI that will make the clip of this shot, and why. `mode`, `ready`: to imagine other settings."""
    known = ais.cards()
    level, own = demand(project, number), known.get(project.state.get("video_ai", {}).get(str(number)))
    local, paid = ais.video_pair(known)
    mode, reason = mode or ais.video_mode(known), None
    longest = (local.get("duration_s") or [0, 3600])[1]
    if own and "video" in own["tasks"]:
        card, reason = own, "own"
    elif mode == "paid" and paid:
        card, reason = paid, "all_paid"
    elif mode == "local" or not paid:
        card, reason = local, "all_local"
    else:
        hard = "long" if project.shot(number).get("duration_s", 0) > longest else "hard" if level == 3 else None
        if hard and (ready or ais.is_ready(paid)):
            card, reason = paid, hard
        else:
            card, reason = local, f"{hard}_not_ready" if hard else "simple"
    return {"ai": card["id"], "name": card["name"], "paid": ais.is_paid(card), "reason": reason, "level": level}


def check_ready(lines):
    """Never show a price for an AI that cannot work."""
    for name in {line["ai"] for line in lines if line["price"]}:
        state = ais.status(ais.cards()[name])
        if not state["ready"]:
            raise Problem(state["reason"], ai=name)


def card_of(project, element, name=None):
    task = rule(project, element)["task"]
    if task == "video" and not name:
        return ais.cards()[video_choice(project, int(element.partition(":")[2]))["ai"]]
    if task == "assemble":
        return None
    if task == "convert":
        meta = (project.current(f"clip:{element.partition(':')[2]}") or {})
        return ais.cards().get(meta.get("ai")) or ais.card_for("video", name)
    return ais.card_for(task, name)


def seconds_for(card, wanted):
    """What the AI really makes: some only know whole seconds, or have a minimum."""
    length = max(wanted, (card.get("duration_s") or [0.1])[0])
    return math.ceil(length) if card.get("whole_seconds") else length


def fill(template, **values):
    text = template
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value or "").strip().rstrip("."))
    return " ".join(text.replace(" .", "").replace("..", ".").split())


def sheet(project, kind, name):
    return project.get(f"{kind}:{name}").get("data", {})


def request_for(project, element, card, options):
    """Everything the AI receives. Built when the task starts, so it uses the latest choices."""
    kind, _, name = element.partition(":")
    words, style = project.template["prompts"], project.text("style")
    extra = options.get("instruction", "")
    request = {"task": rule(project, element)["task"], "negative": words.get("negative", ""), "seed": options.get("seed"),
               "size": project.size(), "language": project.state["voice_language"], "instruction": extra}
    if kind in ("character", "location"):
        data = sheet(project, kind, name)
        if not data.get("description") and not data.get("prompt"):
            raise Problem("description_missing", element=element)
        request.update(prompt=fill(words[kind], description=data.get("description"), style=style), tags=data.get("prompt"),
                       people=[name] if kind == "character" else [], place=name if kind == "location" else "plain")
        source = project.path_of(element)
        if options.get("edit") and source:
            request["source_image"] = str(source)
    elif kind == "image":
        shot = project.shot(int(name))
        people = shot.get("characters") or []
        place = shot.get("location")
        request.update(prompt=fill(words["image"], framing=shot.get("framing"), action=shot.get("action"), style=style,
                                   characters="; ".join(f"{sheet(project, 'character', c).get('name')}: "
                                                        f"{sheet(project, 'character', c).get('description')}" for c in people),
                                   location=sheet(project, "location", place).get("description") if place else ""),
                       tags=shot.get("prompt"), people=people, place=place)
        request["people_tags"] = [sheet(project, "character", c).get("prompt", "") for c in people]
        request["place_tags"] = sheet(project, "location", place).get("prompt", "") if place else ""
        sources = [*(f"character:{c}" for c in people), *([f"location:{place}"] if place else [])]
        request["references"] = [str(p) for p in map(project.path_of, sources) if p][:card.get("max_references", 0)]
        source = project.path_of(element)
        if options.get("edit") and source:
            request["source_image"] = str(source)
    elif kind == "clip":
        shot, image = project.shot(int(name)), project.path_of(f"image:{name}")
        if not image and "start_image" in card["inputs"]:
            raise Problem("image_missing", element=f"image:{name}")
        high = (card.get("duration_s") or [0.1, 3600])[1]
        if shot["duration_s"] > high:
            raise Problem("too_long", element=element, limit=high)
        request.update(prompt=fill(words["clip"], action=shot.get("motion_prompt") or shot.get("action"),
                                   camera=shot.get("camera"), style=style),
                       start_image=image and str(image), duration_s=seconds_for(card, shot["duration_s"]), draft=bool(card.get("draft")),
                       size=project.size(final=not card.get("draft")))
    elif kind == "final":
        clip = project.current(f"clip:{name}")
        if not clip:
            raise Problem("clip_missing", element=f"clip:{name}")
        expires = clip.get("meta", {}).get("draft_expires_at")
        if expires and expires / 1000 < time.time():
            raise Problem("draft_expired", element=f"clip:{name}")
        request.update(draft_file=str(project.path_of(f"clip:{name}")), draft_id=clip.get("meta", {}).get("draft_id"),
                       duration_s=clip.get("meta", {}).get("made_s") or project.shot(int(name))["duration_s"],
                       size=project.size(final=True))
    elif kind == "voice":
        shot = project.shot(int(name))
        speaker = shot.get("speaker")
        request.update(text=shot["dialogue"], speaker=speaker,
                       voice=sheet(project, "character", speaker).get("voice", "") if speaker else "",
                       voice_sample=voice_sample(project, element, speaker, card))
    elif kind == "music":
        total = sum(project.shot(n)["duration_s"] for n in project.shots()) or project.state["video"]["duration_s"]
        words_for = project.get("music").get("data", {}).get("description") or project.text("idea")
        request.update(prompt=fill(words["music"], description=words_for), duration_s=max(10, round(total)))
    if extra:
        request["prompt"] = f"{request.get('prompt', '')} {extra}".strip()
    return request


def voice_sample(project, element, speaker, card):
    """Another line of the same character, so that the voice stays the same."""
    for number in project.shots():
        other = f"voice:{number}"
        version = project.current(other)
        if other != element and version and version.get("ai") == card["id"] and project.shot(number).get("speaker") == speaker \
                and not project.outdated(other):
            return str(project.path_of(other))
    return None


# --- Launching, with the money check -------------------------------------------------------
def plan(project, elements, ai=None, count=1, options=None):
    """What would be launched, and its price."""
    options, lines = options or {}, []
    for element in dict.fromkeys(elements):
        card = card_of(project, element, ai)
        amount = 0
        if card and ais.is_paid(card):
            draft_needed = kind_of(element) != "final" or card.get("draft")
            if draft_needed:
                try:
                    request = request_for(project, element, card, options)
                except Problem as problem:
                    if problem.code not in ("image_missing", "clip_missing"):
                        raise
                    number = int(element.partition(":")[2])
                    request = {"task": "video" if kind_of(element) == "clip" else "convert", "draft": kind_of(element) == "clip" and bool(card.get("draft")),
                               "duration_s": seconds_for(card, project.shot(number)["duration_s"])}
                amount = ais.price(card, request) * count
        lines.append({"element": element, "ai": card and card["id"], "price": round(amount, 4), "count": count,
                      "missing": project.missing(element) if amount else []})
    return lines


def budget_left(project, queue):
    return round(project.state["budget"]["max"] - project.spent() - queue.reserved(project.id), 4)


def create(project, queue, elements, ai=None, count=1, options=None):
    """Free work starts at once. Paid work returns a price to accept. A group may contain both."""
    options = {**(options or {}), "count": 1}
    count = min(max(int(count), 1), 8)
    for element in elements:
        rule(project, element)
    lines = plan(project, elements, ai, count, options)
    paid = [line for line in lines if line["price"]]
    if paid:
        check_ready(paid)
        free = launch(project, queue, [line for line in lines if not line["price"]], options)
        blocked = sorted({name for line in paid for name in line["missing"]})
        total = round(sum(line["price"] for line in paid), 4)
        left = budget_left(project, queue)
        quote = {"lines": paid, "price": total, "missing": blocked, "left": left, "too_expensive": total > left,
                 "ai": ai, "count": count, "options": options, "project": project.id, "at": time.time()}
        if not blocked and total <= left:
            quote["id"] = secrets.token_urlsafe(12)
            QUOTES[quote["id"]] = quote
        return {"quote": {key: value for key, value in quote.items() if key != "options"}, "jobs": free}
    return {"jobs": launch(project, queue, lines, options)}


def launch(project, queue, lines, options):
    jobs = []
    for line in lines:
        card = ais.cards().get(line["ai"]) if line["ai"] else None
        if card and line["price"]:
            costs.remember(project, line["element"], card, queue.projects)
        first = project.current(line["element"]) is None or bool(options.get("replace", line["count"] == 1))
        for number in range(line["count"]):
            jobs.append(queue.add(project, line["element"], card, {**options, "choose": first and number == 0},
                                  round(line["price"] / line["count"], 4)))
    project.save()
    return jobs


def approve(project, queue, quote_id):
    """The user clicked on the price. Everything is checked again."""
    quote = QUOTES.pop(quote_id, None)
    if not quote or quote["project"] != project.id or time.time() - quote["at"] > QUOTE_LIFE_S:
        raise Problem("quote_expired")
    lines = plan(project, [line["element"] for line in quote["lines"]], quote["ai"], quote["count"], quote["options"])
    total = round(sum(line["price"] for line in lines), 4)
    if any(line["missing"] for line in lines) or total != quote["price"] or [line["ai"] for line in lines] != [line["ai"] for line in quote["lines"]]:
        raise Problem("quote_changed")
    if total > budget_left(project, queue):
        raise Problem("over_budget")
    if any(queue.busy(project, line["element"]) for line in lines):
        raise Problem("in_progress", element=lines[0]["element"])
    return launch(project, queue, lines, quote["options"])


# --- The work itself --------------------------------------------------------------------------
async def make(project, element, ai, options, price, job):
    kind = kind_of(element)
    if kind in ASSEMBLED:
        await assemble(project, element, options, job)
        return
    card = ais.cards().get(ai)
    if not card:
        raise Problem("ai_unknown", ai=ai)
    if price and not job.remote:
        if project.missing(element):
            raise Problem("quote_changed")
    state = ais.status(card)
    if not state["ready"]:
        raise Problem(state["reason"], ai=card["id"])
    inputs = project.inputs(element)
    if kind == "final" and not card.get("draft"):
        clip = project.path_of(f"clip:{element.partition(':')[2]}")    # already in full quality
        result = {"file": clip, "meta": {}}
    else:
        request = request_for(project, element, card, options)
        result = await ais.connector(card).run(request, job)
    source = Path(result["file"])
    target = project.new_file(element, source.suffix)
    shutil.copyfile(source, target)
    details = await media.probe(target)
    meta = {**result.get("meta", {}), **{key: value for key, value in details.items() if value is not None}}
    if kind == "clip":
        meta["made_s"] = details["duration_s"]
    if price:
        real = result.get("cost")
        project.state["ledger"].append({"at": time.time(), "element": element, "ai": card["id"], "job": job.id,
                                        "amount": round(price if real is None else real, 4), "announced": price,
                                        "simulated": bool(card.get("simulated"))})
    version = project.add_version(element, choose=options.get("choose", True), inputs=inputs, ai=card["id"], meta=meta,
                        file=target.relative_to(project.folder).as_posix(),
                        **({"instruction": options["instruction"]} if options.get("instruction") else {}))
    if price:
        project.state["ledger"][-1]["version"] = version["id"]


async def assemble(project, element, options, job):
    inputs = project.inputs(element)
    target = project.new_file(element, ".mp4")
    if element == "export":
        source = project.path_of("finish")
        if not source:
            raise Problem("film_missing", element="finish")
        await media.export(source, target, options.get("preset", "best"))
    else:
        part = {"animatic": "image", "edit": "clip", "finish": "final"}[element]
        shots = []
        for line in project.timeline():
            number = line["shot"]
            path = project.path_of(f"{part}:{number}")
            if not path:
                raise Problem("film_missing", element=f"{part}:{number}")
            meta = project.current(f"{part}:{number}").get("meta", {})
            voice = project.path_of(f"voice:{number}") if project.expected(f"voice:{number}") else None
            shots.append({**line, "file": path, "still": part == "image", "sound": meta.get("sound"), "voice": voice})
        if not shots:
            raise Problem("no_shot")
        choices = project.state["finish"] if element == "finish" else {}
        await job.progress(0.2)
        output = job.folder / "film.mp4"
        await media.assemble(output, shots, project.size(final=element == "finish"),
                             music=project.path_of("music") if "music" in project.kinds() else None,
                             look=choices.get("look", "none"), titles=True if choices.get("subtitles") else None,
                             credits=choices.get("credits", ""), loud=element == "finish", work=job.folder)
        shutil.copyfile(output, target)
    meta = await media.probe(target)
    if element != "export":
        meta["timeline"] = project.timeline()
    project.add_version(element, inputs=inputs, meta=meta, file=target.relative_to(project.folder).as_posix())


def after(project, element, options, state, queue):
    """Follow a correction once its shot has been made again."""
    from . import corrections
    corrections.job_ended(project, element, options, state, queue)
