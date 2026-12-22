"""How each element is made: prepare the request, check the money, save the result."""
import asyncio
import logging
import math
import os
import secrets
import shutil
import time
from pathlib import Path

from . import ais, costs, handoff, media, subtitles
from .config import Problem
from .project import kind_of
from .speech import recognizer

ASSEMBLED = ("animatic", "edit", "finish", "export", "handoff")
LANGUAGES = {"fr": "French", "en": "English", "de": "German", "es": "Spanish", "it": "Italian", "nl": "Dutch", "pt": "Portuguese",
             "ja": "Japanese", "ko": "Korean", "zh": "Chinese"}
BETWEEN_LINES_S = 0.25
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
    return {"ai": card["id"], "name": card["name"], "paid": ais.is_paid(card), "reason": reason, "level": level, "speaks": bool(card.get("speaks"))}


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
        if meta.get("meta", {}).get("imported"):
            return ais.video_pair()[0]                    # the user's own clip: nothing to pay to convert it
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


def soundtrack(project, number):
    """For an AI that also makes the sound: who says what, and what is heard."""
    lines, sound = project.lines(number), project.shot(number).get("sound", "").rstrip(".")
    words = []
    if project.mix_of(number)["speech"] == "voice" or not lines:
        words.append("Nobody speaks.")
    else:
        for line in lines:
            who = sheet(project, "character", line["speaker"]) if line["speaker"] else {}
            looks, voice = (str(who.get(key) or "").strip().rstrip(".")[:140] for key in ("description", "voice"))
            name = f"{who.get('name')} ({looks})" if looks else who.get("name") or "A voice"
            language = LANGUAGES.get(project.state["voice_language"], project.state["voice_language"])
            words.append(f"{name} says in {language}{f', {voice} voice' if voice else ''}: \"{line['text']}\". Lips match the words.")
    words.append(f"Sound effects: {sound}." if sound else "Natural sound effects of the action.")
    return " ".join(words), bool(lines) and words[0] != "Nobody speaks."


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
        if card.get("speaks"):
            words, request["spoken"] = soundtrack(project, int(name))
            request["prompt"] += f" {words}"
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
        lines = project.lines(int(name))
        if len(lines) > 1 and ais.is_paid(card):
            raise Problem("one_line_only")                  # each request is paid, and found again after a cut: one at a time
        request["lines"] = [{**line, "voice": sheet(project, "character", line["speaker"]).get("voice", "") if line["speaker"] else "",
                             "voice_sample": voice_sample(project, element, line["speaker"], card)} for line in lines]
        request.update(request["lines"][0])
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
        if other != element and version and version.get("ai") == card["id"] and {line["speaker"] for line in project.lines(number)} == {speaker} \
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
async def speak(connector, request, job):
    """Several lines in one shot: each one is said by its own character, then they are put one after the other."""
    parts, voices = [], {}
    for index, line in enumerate(request["lines"]):
        own = voices.get(line["speaker"])
        result = await connector.run({**request, **line, "voice_sample": line["voice_sample"] or own}, job)
        part = job.folder / f"line-{index}.wav"
        await media.ffmpeg("-i", result["file"], "-ar", "48000", "-ac", "1", part)
        voices.setdefault(line["speaker"], str(part))
        parts.append(part)
    target = job.folder / "lines.wav"
    return {"file": target, "meta": {"lines": await media.one_after_the_other(parts, target, BETWEEN_LINES_S)}}


async def convert(project, number, clip, job):
    """A clip already in its best quality: enlarged if it is smaller than the film and if an AI for that is installed."""
    details, card = await media.probe(clip), ais.upscaler()
    if not card or not details["width"] or min(details["width"], details["height"]) >= min(project.size(final=True)):
        return {"file": clip, "meta": {}}
    result = await ais.connector(card).run({"task": "upscale", "source": str(clip), "size": project.size(final=True)}, job)
    return {**result, "meta": {**result.get("meta", {}), "enlarged_by": card["id"]}}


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
    number, also = element.partition(":")[2], []
    if kind == "final" and not card.get("draft"):
        inputs = project.inputs(element)
        result = await convert(project, number, project.path_of(f"clip:{number}"), job)
    else:
        request = request_for(project, element, card, options)
        if request.get("spoken"):                            # the clip says the lines: other words, other clip
            also = [f"shot:{number}#dialogue", *(f"{e}#{a}" for e, a in project.expand("speaker", element))]
        inputs = project.inputs(element, also)
        if len(request.get("lines", [])) > 1:
            result = await speak(ais.connector(card), request, job)
        else:
            result = await ais.connector(card).run(request, job)
        if request.get("spoken"):
            result.setdefault("meta", {})["speaks"] = True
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
                        file=target.relative_to(project.folder).as_posix(), **({"also": also} if also else {}),
                        **({"instruction": options["instruction"]} if options.get("instruction") else {}))
    if price:
        project.state["ledger"][-1]["version"] = version["id"]


async def listen(project, edited):
    """Find when each word is said, for the subtitles. Once for each voice or clip; without the recognition, the moments are estimated."""
    if os.environ.get("STUDIO_SIMULATE") or not recognizer.can_listen():
        return
    for number in project.shots():
        texts = [line["text"] for line in project.lines(number)]
        element = f"clip:{number}" if edited and project.clip_speaks(number) else f"voice:{number}"
        version, path = project.current(element), project.path_of(element)
        if not texts or not path or version.get("meta", {}).get("said", {}).get("of") == texts:
            continue
        words = " ".join(texts).split()
        try:
            heard = await asyncio.to_thread(recognizer.moments, await media.sound_of(path), project.state["voice_language"][:2])
        except Exception:                                       # a film without exact moments is better than no film
            logging.getLogger("studio").exception("listening to %s", element)
            continue
        version.setdefault("meta", {})["said"] = {"of": texts, "words": subtitles.follow(words, heard)}


def film_lines(project, element):
    """What the edit is made of: for each shot its file, its cuts, its sounds and its volumes."""
    edited, shots = element != "animatic", []
    part = {"animatic": "image", "edit": "clip"}.get(element, "final")
    for line in project.timeline(edited):
        number, kind = line["shot"], part
        if element == "handoff" and not project.current(f"final:{number}"):
            kind = "clip"                                                   # not converted yet: the draft
        path = project.path_of(f"{kind}:{number}")
        if not path:
            raise Problem("film_missing", element=f"{kind}:{number}")
        meta, mix = project.current(f"{kind}:{number}").get("meta", {}), project.mix_of(number)
        speaks = edited and project.clip_speaks(number) and bool(meta.get("sound"))
        voice = project.path_of(f"voice:{number}") if project.expected(f"voice:{number}") and not speaks else None
        said_twice = not speaks and (project.current(f"clip:{number}") or {}).get("meta", {}).get("speaks")
        heard = meta.get("sound") and edited and not said_twice             # otherwise two voices would say the same line
        shots.append({**line, "file": path, "still": part == "image", "voice": voice, "speaks": speaks,
                      "sound_volume": (1 if speaks else 0.5) * mix["clip_volume"] if heard else 0,
                      "voice_volume": 1.4 * mix["voice_volume"] if edited else 1.4,
                      "from_s": mix["start_s"] if edited else 0, "join": mix["join"] if edited else "cut"})
    if not shots:
        raise Problem("no_shot")
    return shots


def added_sounds(project, shots):
    starts, found = {shot["shot"]: shot["start"] for shot in shots}, []
    for sound in project.mix.get("sounds", []):
        path = project.folder / sound["file"]
        if sound["shot"] in starts and sound["volume"] and path.is_file():
            found.append({"file": path, "start": starts[sound["shot"]] + sound["at_s"], "volume": sound["volume"],
                          "duration_s": sound["duration_s"], "name": sound["name"]})
    return found


async def assemble(project, element, options, job):
    inputs = project.inputs(element)
    if element == "export":
        target, source = project.new_file(element, ".mp4"), project.path_of("finish")
        if not source:
            raise Problem("film_missing", element="finish")
        await media.export(source, target, options.get("preset", "best"))
    else:
        await listen(project, element != "animatic")
        shots, choices = film_lines(project, element), project.state["finish"]
        music = project.path_of("music") if "music" in project.kinds() else None
        sounds = added_sounds(project, shots) if element != "animatic" else []
        volume = 0.32 * project.mix.get("music_volume", 1) if element != "animatic" else 0.32
        await job.progress(0.2)
        if element == "handoff":
            target = await handoff.build(project, shots, sounds, music, volume, job)
        else:
            target, output = project.new_file(element, ".mp4"), job.folder / "film.mp4"
            await media.assemble(output, shots, project.size(final=element == "finish"), music=music, music_volume=volume, sounds=sounds,
                                 look=choices["look"] if element == "finish" else "none", titles=True if choices["subtitles"] else None,
                                 credits=choices["credits"] if element == "finish" else "", loud=element == "finish", work=job.folder)
            shutil.copyfile(output, target)
    meta = await media.probe(target) if target.suffix == ".mp4" else {}
    if element not in ("export", "handoff"):
        meta["timeline"] = project.timeline(edited=element != "animatic")
    project.add_version(element, inputs=inputs, meta=meta, file=target.relative_to(project.folder).as_posix())


def after(project, element, options, state, queue):
    """Follow a correction once its shot has been made again."""
    from . import corrections
    corrections.job_ended(project, element, options, state, queue)
