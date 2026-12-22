"""What Claude receives and the tools it may use. All of it goes through the bridge."""
import json
import re

from . import ais, costs, making
from .actions import view
from .config import GUIDES, Problem
from .project import kind_of

ALLOWED = {"write", "mix", "impact", "remove", "order_shots", "choose", "validate", "keep", "create", "queue", "add_correction",
           "change_correction", "remove_correction", "video_ai", "video_mode", "launch_corrections", "decide", "project_settings", "show"}


def overview(project, queue):
    """Short on purpose: it is sent with every request."""
    states = {}
    seen = {}
    for name in project.all_elements():
        states.setdefault(project.status(name, seen), []).append(name)
    progress = project.progress()
    line = {"title": project.state["title"], "template": project.state["template"], "video": project.state["video"],
            "progress": f"phase {progress['phase']}/{progress['phases']}, current step: {progress['step']}, "
                        f"next check: {progress['next_check']}",
            "spent": f"{project.spent()} of {project.state['budget']['max']} {project.state['budget']['currency']}",
            "voice_language": project.state["voice_language"], "shots": project.shots(),
            "characters": project.names("character"), "locations": project.names("location"), "states": states}
    todo = [{k: c[k] for k in ("id", "shot", "text", "status", "scope", "fix", "stage")} for c in project.corrections
            if c["status"] in ("todo", "doing", "to_check")]
    if todo:
        line["remarks"] = todo
    waiting = [{"id": c["id"], "kind": c["kind"], "elements": c.get("elements") or c.get("element")}
               for c in project.state["approvals"] if c["status"] == "waiting"]
    if waiting:
        line["cards_waiting_for_user"] = waiting
    if queue.paused:
        line["queue"] = "paused"
    return line


def request_for_claude(found, projects, queue):
    """The request, already placed: project, step, shot, moment, scope, picture."""
    result = {"id": found["id"], "text": found["text"], "redelivered": found["redelivered"]}
    images = []
    if found["project"]:
        try:
            project = projects.get(found["project"])
        except Problem:
            return result, images
        result["project"] = project.id
        result["where"] = found["context"]
        result["overview"] = overview(project, queue)
        if found["image"]:
            images.append(str(project.folder / found["image"]))
            result["picture"] = "The attached picture is the paused frame, with the circled area."
    return result, images


async def use(name, args, projects, queue, actions):
    """Run one of Claude's tools. Returns (result, pictures)."""
    if name == "read_guide":
        topic = str(args.get("topic", ""))
        path = GUIDES / f"{topic}.md"
        if not re.fullmatch(r"[a-z-]{1,40}", topic) or not path.is_file():
            return {"topics": sorted(p.stem for p in GUIDES.glob("*.md"))}, []
        return {"guide": path.read_text(encoding="utf-8")}, []
    project = projects.get(args.get("project"))
    if name == "look":
        element = args.get("element")
        if not element:
            return {**overview(project, queue), "finish": project.state["finish"], "mix": project.mix, "steps": [
                {"id": s["id"], "elements": s["elements"], "done": s["done"]} for p in project.steps() for s in p["steps"]],
                "ais": {task: chosen(task) for task in ais.TASKS}, "clips": clips(project), "cost_estimate": estimate(project, queue),
                "questions": [{"id": q["id"], "question": q.get(project.state["language"], q["en"]),
                               "answers": q["answers"].get(project.state["language"], q["answers"]["en"])}
                              for q in project.template["questions"] if q["id"] != "duration" or not project.state["video"].get("duration_chosen")]}, []
        if element == "shots":
            return {"shots": [{"shot": n, **project.shot(n)} for n in project.shots()]}, []
        item = view(project, queue)["elements"].get(element)
        if not item:
            raise Problem("element_unknown", element=element)
        item["versions"] = [{k: v for k, v in version.items() if k != "at"} for version in item["versions"]]
        item["missing_before_paying"] = project.missing(element)
        return item, []
    if name == "look_at_picture":
        return await picture(project, args)
    if name not in ALLOWED:
        raise Problem("action_unknown", action=name)
    arguments = {k: v for k, v in args.items() if k != "project" and v is not None}
    return actions.run(name, project.id, arguments, by="claude"), []


def estimate(project, queue):
    found = costs.costs(project, queue.projects)
    return {"note": "Only an indication, it may be wrong. Say so. USD.", "whole_film": found["modes"], "present_mode": found["mode"],
            "planned": found["planned"], "real": found["real"], "lost_in_failed_tries": found["lost"]}


def clips(project):
    """How the clips are shared between the free AI and the paid one."""
    local, paid = ais.video_pair()
    return {"mode": ais.video_mode(), "free_ai": local["id"], "paid_ai": paid and paid["id"], "paid_ready": bool(paid and ais.is_ready(paid)),
            "available": [name for name, card in ais.cards().items() if "video" in card["tasks"]],
            "shots": {n: {k: v for k, v in making.video_choice(project, n).items() if k != "name"} for n in project.shots()}}


def chosen(task):
    card = ais.card_for(task)
    return {"ai": card["id"], "paid": ais.is_paid(card), "simulated": bool(card.get("simulated")), "inputs": card["inputs"],
            "prompt_style": card.get("prompt_style", "sentence")}


async def picture(project, args):
    import tempfile
    from pathlib import Path

    from . import media
    path = project.path_of(args["element"], args.get("version"))
    if not path or kind_of(args["element"]) in ("voice", "music"):
        raise Problem("nothing_to_validate", element=args["element"])
    target = Path(tempfile.gettempdir()) / f"studio-look-{project.id}.jpg"
    meta = (project.version(args["element"], args["version"]) if args.get("version")
            else project.current(args["element"])).get("meta", {})
    seconds = float(args.get("seconds") or 0)
    if path.suffix == ".png":
        await media.ffmpeg("-i", path, "-vf", "scale='min(900,iw)':-2", "-frames:v", "1", target)
    else:                                           # several moments on one sheet, to judge a clip
        length = meta.get("duration_s") or 1
        if args.get("seconds") is not None:
            await media.ffmpeg("-ss", f"{min(seconds, max(0, length - 0.1)):.2f}", "-i", path, "-frames:v", "1", "-vf",
                               "scale='min(900,iw)':-2", target)
        else:
            await media.ffmpeg("-i", path, "-vf", f"fps={4 / max(length, 0.2):.4f},scale=360:-2,tile=4x1", "-frames:v", "1", target)
    return {"element": args["element"], "note": "one moment" if args.get("seconds") is not None or path.suffix == ".png"
            else "4 moments, from the beginning to the end"}, [str(target)]


def as_text(value):
    return json.dumps(value, ensure_ascii=False)


