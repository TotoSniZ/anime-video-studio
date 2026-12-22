"""Everything that can be done to a project. The page and Claude use the same actions.

What Claude may not do alone: spend, and change something that would make finished work outdated.
In both cases a card appears in the Studio and the user clicks.
"""
import base64
import os
import subprocess
import sys
import time

from . import ais, corrections, costs, making, media
from .config import Problem
from .project import MIX, SIZES, film_length, kind_of


def number(value, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise Problem("bad_number") from None
    if not low <= value <= high:                                # also refuses "not a number"
        raise Problem("bad_number")
    return round(value, 3)


class Actions:
    def __init__(self, projects, queue, store):
        self.projects, self.queue, self.store = projects, queue, store
        self.screens = {}            # project -> what Claude asks the page to show

    def run(self, name, project, args, by="user"):
        method = getattr(self, f"do_{name}", None)
        if not method:
            raise Problem("action_unknown", action=name)
        result = method(self.projects.get(project), args, by)
        self.projects.get(project).save()
        return result if result is not None else {"ok": True}

    # --- Asking the user ---------------------------------------------------------------
    def ask(self, project, kind, action, args, details):
        cards = project.state["approvals"]
        for card in cards:
            if card["status"] == "waiting" and card["action"] == action and card["args"] == args:
                return {"waiting_for_user": card["id"], **details}
        number = max([card["id"] for card in cards], default=0) + 1
        cards.append({"id": number, "kind": kind, "action": action, "args": args, "status": "waiting", "at": time.time(),
                      **details})
        project.state["approvals"] = cards[-60:]
        return {"waiting_for_user": number, "note": "A card is now shown in the Studio. Nothing is done until the user clicks. "
                "Do not repeat the call. After a click, a changed picture or music is made again by itself if it is free.", **details}

    def do_answer_approval(self, project, args, by):
        if by != "user":
            raise Problem("user_only")
        card = next((c for c in project.state["approvals"] if c["id"] == args.get("id") and c["status"] == "waiting"), None)
        if not card:
            raise Problem("quote_expired")
        if not args.get("yes"):
            card["status"] = "refused"
            return None
        if card["kind"] == "spend":
            result = getattr(self, f"do_{card['action']}")(project, card["args"], "user")
            quote = result.get("quote")
            if quote:
                if "id" not in quote:
                    return {"quote": quote}
                if quote["price"] > card["price"]:
                    card["price"] = quote["price"]
                    raise Problem("quote_changed")
                if card["action"] == "launch_corrections":
                    corrections.launch(project, self.queue, card["args"].get("stage", "edit"), quote["id"])
                else:
                    making.approve(project, self.queue, quote["id"])
        else:
            getattr(self, f"do_{card['action']}")(project, card["args"], "user")
            self.follow(project, card["args"].get("element", ""))
        card["status"] = "accepted"
        return None

    def follow(self, project, element):
        """After an accepted change, the changed picture or music is made again at once if it is free."""
        if project.kinds().get(kind_of(element), {}).get("task") and project.current(element) and not self.queue.busy(project, element):
            if not ais.is_paid(making.card_of(project, element)):
                making.create(project, self.queue, [element])

    # --- Content --------------------------------------------------------------------------
    def do_write(self, project, args, by):
        element, data = str(args.get("element", "")), args.get("data") or {}
        if by == "claude" and element in project.elements and not element.endswith(":new"):
            kind = kind_of(element)
            aspects = project.changed_aspects(element, data) if kind in ("shot", "character", "location") else None
            if aspects != set():
                redo = project.impact(element, aspects)["redo"]
                finished = [e for e in redo if project.status(e) == "validated"
                            or project.current(e).get("ai") in {c["id"] for c in ais.cards().values() if ais.is_paid(c)}]
                if finished:
                    return self.ask(project, "change", "write", {"element": element, "data": data},
                                    {"element": element, "redo": redo, "price": self.price_of(project, redo)})
        return {"element": project.write(element, data)}

    def price_of(self, project, elements):
        """Estimated price to make these elements again."""
        total = 0
        for element in elements:
            if kind_of(element) in ("clip", "final", "image", "voice"):
                try:
                    total += sum(line["price"] for line in making.plan(project, [element]))
                except Problem:
                    pass
        return round(total, 2)

    def do_impact(self, project, args, by):
        aspects = None
        if args.get("data") is not None and kind_of(args["element"]) in ("shot", "character", "location"):
            aspects = project.changed_aspects(args["element"], args["data"])
            if not aspects:
                return {"redo": [], "same": [], "price": 0}
        found = project.impact(args["element"], aspects)
        return {**found, "price": self.price_of(project, found["redo"])}

    def do_remove(self, project, args, by):
        if by == "claude" and kind_of(args["element"]) == "shot":
            number = args["element"].partition(":")[2]
            made = [f"{k}:{number}" for k in ("image", "voice", "clip", "final") if project.current(f"{k}:{number}")]
            if made:
                return self.ask(project, "change", "remove", {"element": args["element"]},
                                {"element": args["element"], "redo": made, "price": 0})
        project.remove(args["element"])

    def do_order_shots(self, project, args, by):
        project.order_shots(args.get("order") or [])

    def do_choose(self, project, args, by):
        if self.queue.busy(project, args["element"]):
            raise Problem("in_progress", element=args["element"])
        project.choose(args["element"], args["version"])

    def do_validate(self, project, args, by):
        project.validate(args.get("elements") or [], bool(args.get("on", True)))

    def do_mix(self, project, args, by):
        """The edit: cuts and volumes of a shot (shot, values), an added sound (sound: {id, ...}), or the music. Free, nothing is made again."""
        values, mix = args.get("values") or {}, {"shots": {}, "sounds": [], **project.mix}
        if args.get("shot") is not None:
            shot = args["shot"]
            if shot not in project.shots():
                raise Problem("element_unknown", element=f"shot:{shot}")
            if unknown := set(values) - set(MIX):
                raise Problem("unknown_fields", fields=", ".join(sorted(unknown)))
            new = project.mix_of(shot)
            for name, value in values.items():
                if name in ("join", "speech"):
                    if value not in {"join": ("cut", "dissolve", "black"), "speech": ("auto", "clip", "voice")}[name]:
                        raise Problem("bad_number")
                    new[name] = value
                elif name == "length_s" and value in (None, "", 0):
                    new[name] = None
                else:
                    new[name] = number(value, *{"start_s": (0, 600), "length_s": (0.3, 120)}.get(name, (0, 3)))
            mix["shots"] = {**mix["shots"], str(shot): {name: value for name, value in new.items() if value != MIX[name]}}
        if args.get("sound"):
            wanted = args["sound"]
            sound = next((dict(one) for one in mix["sounds"] if one["id"] == wanted.get("id")), None)
            if not sound:
                raise Problem("element_unknown", element="sound")
            if "at_s" in wanted:
                sound["at_s"] = number(wanted["at_s"], 0, 600)
            if "volume" in wanted:
                sound["volume"] = number(wanted["volume"], 0, 3)
            if "shot" in wanted:
                if wanted["shot"] not in project.shots():
                    raise Problem("element_unknown", element=f"shot:{wanted['shot']}")
                sound["shot"] = wanted["shot"]
            mix["sounds"] = [sound if one["id"] == sound["id"] else one for one in mix["sounds"]
                             if one["id"] != sound["id"] or not wanted.get("remove")]          # the file itself stays in the project
        if args.get("music_volume") is not None:
            mix["music_volume"] = number(args["music_volume"], 0, 3)
        self.keep_mix(project, mix)

    @staticmethod
    def keep_mix(project, mix):
        """Only what differs from the usual: an untouched edit stays exactly as it was."""
        mix["shots"] = {name: values for name, values in mix["shots"].items() if values}
        if mix.get("music_volume") == 1:
            del mix["music_volume"]
        project.state["mix"] = {name: value for name, value in mix.items() if value or name == "music_volume"}

    def do_keep(self, project, args, by):
        project.keep(args.get("elements") or [])

    # --- Creations --------------------------------------------------------------------------
    def do_create(self, project, args, by):
        options = {key: args[key] for key in ("instruction", "edit", "preset", "replace") if args.get(key) is not None}
        if options.get("preset") not in (None, "best", "web"):
            raise Problem("action_unknown", action="preset")
        elements = args.get("elements") or []
        if not elements:
            raise Problem("not_creatable", element="")
        for element in elements:
            if self.queue.busy(project, element):
                raise Problem("in_progress", element=element)
        result = making.create(project, self.queue, elements, args.get("ai"), args.get("count", 1), options)
        if by == "claude" and "quote" in result:
            paid = {**args, "elements": [line["element"] for line in result["quote"]["lines"]]}
            free = {"free_ones_started": len(result["jobs"])} if result["jobs"] else {}
            return {**self.spend_card(project, "create", paid, result["quote"]), **free}
        return result

    def do_video_ai(self, project, args, by):
        """Which AI makes the clip of these shots: the id of a card, or auto to follow the settings."""
        name, chosen = args.get("ai") or "auto", project.state.setdefault("video_ai", {})
        if name != "auto":
            ais.card_for("video", name)
        for number in args.get("shots") or []:
            if number not in project.shots():
                raise Problem("element_unknown", element=f"shot:{number}")
            if name == "auto":
                chosen.pop(str(number), None)
            else:
                chosen[str(number)] = name
        self.drop_old_prices(project)
        return {"video": {n: making.video_choice(project, n) for n in args.get("shots") or []}}

    def do_video_mode(self, project, args, by):
        """Share the clips by difficulty (auto), or make them all with the free AI (local) or the paid one (paid)."""
        if args.get("mode") not in ais.MODES:
            raise Problem("action_unknown", action="video_mode")
        ais.change_settings(video_mode=args["mode"])
        self.drop_old_prices(project)
        return {"video": {n: making.video_choice(project, n) for n in project.shots()}}

    def drop_old_prices(self, project):
        """A price shown for another AI is no longer valid."""
        for card in project.state["approvals"]:
            if card["status"] == "waiting" and card["kind"] == "spend" and not card["args"].get("ai") and any(
                    project.expected(e) and making.card_of(project, e)["id"] != name for e, name in card.get("ais", {}).items()):
                card["status"] = "replaced"

    def spend_card(self, project, action, args, quote):
        details = {"elements": [line["element"] for line in quote["lines"]], "ais": {line["element"]: line["ai"] for line in quote["lines"] if line["ai"]}, "price": quote["price"],
                   "missing": quote["missing"], "left": quote["left"], "too_expensive": quote["too_expensive"]}
        if quote["missing"] or quote["too_expensive"]:
            return {"refused": "missing validations" if quote["missing"] else "over budget", **details}
        return self.ask(project, "spend", action, args, details)

    def do_approve(self, project, args, by):
        if by != "user":
            raise Problem("user_only")
        quote = making.QUOTES.get(args.get("id")) or {}
        if quote.get("corrections"):
            return corrections.launch(project, self.queue, quote["corrections"], args["id"])
        return {"jobs": making.approve(project, self.queue, args.get("id"))}

    def do_queue(self, project, args, by):
        self.queue.act(args.get("action"), args.get("job"))

    # --- Remarks -------------------------------------------------------------------------------
    def do_add_correction(self, project, args, by):
        values = {key: args[key] for key in ("stage", "timecode", "color", "area", "source", "scope", "fix") if key in args}
        frame = self.save_picture(project, args["picture"]) if args.get("picture") else args.get("frame")
        return corrections.add(project, args.get("shot", 0), args.get("text", ""), frame=frame, **values)

    def do_change_correction(self, project, args, by):
        return corrections.change(project, args.get("id"), **{k: v for k, v in args.items() if k != "id"})

    def do_remove_correction(self, project, args, by):
        corrections.remove(project, args.get("id"))

    def do_launch_corrections(self, project, args, by):
        result = corrections.launch(project, self.queue, args.get("stage", "edit"))
        if by == "claude" and "quote" in result:
            return self.spend_card(project, "launch_corrections", args, result["quote"])
        return result

    def do_decide(self, project, args, by):
        corrections.decide(project, self.queue, args["element"], bool(args.get("keep_new")))

    # --- Project --------------------------------------------------------------------------------
    def do_project_settings(self, project, args, by):
        state = project.state
        if args.get("title"):
            state["title"] = str(args["title"]).strip()[:120]
        if args.get("ratio"):
            if args["ratio"] not in SIZES:
                raise Problem("bad_ratio")
            if args["ratio"] != state["video"]["ratio"] and any(project.current(f"image:{n}") for n in project.shots()):
                raise Problem("ratio_too_late")
            state["video"]["ratio"] = args["ratio"]
        if args.get("duration_s") is not None:
            state["video"].update(duration_s=film_length(args["duration_s"]), duration_chosen=True)
        if args.get("voice_language"):
            state["voice_language"] = str(args["voice_language"])[:5]
        for key in ("subtitles", "look", "credits"):
            if key in args:
                state["finish"][key] = args[key]
        if state["finish"]["look"] not in media.LOOKS:
            state["finish"]["look"] = "none"
        state["finish"]["credits"] = str(state["finish"]["credits"])[:200]
        if args.get("budget") is not None:
            if by != "user":
                raise Problem("user_only")
            state["budget"]["max"] = min(max(float(args["budget"]), 0), 10_000)
        if args.get("duration_s") is not None:
            return {"wanted_s": state["video"]["duration_s"], "shots_s": round(sum(project.shot(n)["duration_s"] for n in project.shots()), 1),
                    "note": "Only the wanted length changed. The shots keep theirs until they are written again."}

    def do_open_folder(self, project, args, by):
        if by != "user":
            raise Problem("user_only")
        made = project.path_of("handoff") if args.get("element") == "handoff" else None
        folder = made.parent if made else project.folder / "episodes/01/renders"
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])

    def do_show(self, project, args, by):
        """Claude moves the page: step, shot, player."""
        self.screens[project.id] = {"at": time.time(), **{k: args[k] for k in ("step", "shot", "screen", "player") if args.get(k)}}

    def save_picture(self, project, data_url):
        head, _, body = str(data_url).partition(",")
        if head != "data:image/jpeg;base64" or len(body) > 6_000_000:
            raise Problem("bad_picture")
        raw = base64.b64decode(body, validate=True)
        if raw[:3] != b"\xff\xd8\xff":
            raise Problem("bad_picture")
        folder = project.folder / "episodes/01/remarks"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{int(time.time() * 1000)}.jpg"
        path.write_bytes(raw)
        return path.relative_to(project.folder).as_posix()


def view(project, queue):
    """All the page needs to draw a project."""
    seen = {}
    elements = {}
    for name in dict.fromkeys([*project.all_elements(), *(f"shot:{n}" for n in project.shots())]):
        item = project.get(name)
        elements[name] = {"state": project.status(name, seen), "current": item.get("current"), "validated": item.get("validated"),
                          "error": item.get("error"), "data": item.get("data"),
                          "outdated": sorted(set(project.outdated(name, seen))),
                          "versions": [{k: v[k] for k in ("id", "at", "file", "text", "data", "ai", "meta", "instruction") if k in v}
                                       for v in item["versions"][-12:]]}
    return {**project.summary(), "progress": project.progress(), "phases": project.steps(), "elements": elements,
            "shots": project.shots(), "timeline": project.timeline(), "corrections": project.corrections,
            "finish": project.state["finish"], "mix": {"music_volume": 1, "sounds": [], **project.mix,
                                                       "shots": {n: {**project.mix_of(n), "speaks": project.clip_speaks(n)} for n in project.shots()}},
            "voice_language": project.state["voice_language"],
            "costs": costs.costs(project, queue.projects),
            "video_ais": {n: {**making.video_choice(project, n), "own": project.state.get("video_ai", {}).get(str(n))} for n in project.shots()},
            "reserved": round(queue.reserved(project.id), 4),
            "pretend": round(sum(x["amount"] for x in project.state["ledger"] if x["simulated"]), 4),
            "approvals": [c for c in project.state["approvals"] if c["status"] == "waiting"],
            "screens": {step["id"]: step["screen"] for phase in project.workflow["phases"] for step in phase["steps"]},
            "checks": project.template["checks"], "tasks": {k: r.get("task") for k, r in project.kinds().items()}}
