"""Remarks on a film, and what they become."""
import time

from . import making
from .config import Problem

COLORS = ("orange", "blue", "yellow", "pink", "green")
SCOPES = ("shot", "moment", "episode")
FIXES = ("auto", "image", "clip", "voice", "edit")
STAGES = {"animatic": "image", "edit": "clip", "finish": "clip"}


def add(project, shot, text, stage="edit", timecode=0.0, color=None, area=None, source="text", scope="shot", fix="auto",
        frame=None):
    text = str(text).strip()
    if not text or int(shot) not in project.shots():
        raise Problem("remark_incomplete")
    if scope not in SCOPES or fix not in FIXES or stage not in STAGES:
        raise Problem("remark_incomplete")
    used = {c["color"] for c in project.corrections if c["shot"] == int(shot) and c["status"] == "todo"}
    if color not in COLORS:
        color = next((name for name in COLORS if name not in used), COLORS[0])
    points = [[round(min(max(float(x), 0), 1), 4), round(min(max(float(y), 0), 1), 4)] for x, y in (area or [])[:400]]
    seconds = max(0.0, float(timecode or 0))
    item = {"id": max([c["id"] for c in project.corrections], default=0) + 1, "shot": int(shot),
            "timecode": f"{int(seconds // 3600):02d}:{int(seconds // 60) % 60:02d}:{seconds % 60:06.3f}", "color": color,
            "area": points, "text": text[:2000], "source": source, "scope": scope, "status": "todo", "stage": stage, "fix": fix,
            "created_at": time.time(), **({"frame": frame} if frame else {})}
    project.corrections.append(item)
    project.save_corrections()
    return item


def get(project, number):
    item = next((c for c in project.corrections if c["id"] == number), None)
    if not item:
        raise Problem("remark_unknown")
    return item


def change(project, number, **values):
    item = get(project, number)
    if item["status"] != "todo":
        raise Problem("remark_started")
    for key, allowed in (("scope", SCOPES), ("fix", FIXES), ("color", COLORS)):
        if values.get(key) is not None:
            if values[key] not in allowed:
                raise Problem("remark_incomplete")
            item[key] = values[key]
    if values.get("text"):
        item["text"] = str(values["text"]).strip()[:2000]
    if values.get("area") is not None:
        item["area"] = values["area"]
    project.save_corrections()
    return item


def remove(project, number):
    item = get(project, number)
    if item["status"] == "doing":
        raise Problem("remark_started")
    project.corrections.remove(item)
    project.save_corrections()


def grouped(project, stage):
    """All the remarks of one shot are handled in a single new version."""
    groups = {}
    for item in project.corrections:
        if item["status"] != "todo" or item["stage"] != stage:
            continue
        shots = project.shots() if item["scope"] == "episode" else [item["shot"]]
        for number in shots:
            if item["fix"] == "voice" and stage != "animatic" and project.clip_speaks(number):
                kind = "clip"                                    # this voice comes from the clip
            else:
                kind = STAGES[stage] if item["fix"] == "auto" else item["fix"]
            element = "edit" if kind == "edit" else f"{kind}:{number}"
            if project.expected(element):
                groups.setdefault(element, []).append(item)
    return groups


def wording(items):
    parts = []
    for item in items:
        when = f" (around {item['timecode']})" if item["scope"] == "moment" else ""
        parts.append(f"{item['text']}{when}")
    return "Fix: " + "; ".join(parts) + ". Keep everything else identical."


def launch(project, queue, stage, quote_id=None):
    """Launch every remark still to do. Returns jobs, or a price to accept."""
    groups = grouped(project, stage)
    if not groups:
        raise Problem("no_remark")
    if quote_id:
        quote = making.QUOTES.get(quote_id)
        if not quote or quote.get("groups") != {e: [i["id"] for i in items] for e, items in groups.items()}:
            raise Problem("quote_changed")
    lines, options = [], {}
    for element, items in groups.items():
        options[element] = {"instruction": wording(items), "edit": True, "corrections": [i["id"] for i in items],
                            "before": project.get(element).get("current"), "choose": True}
        lines += making.plan(project, [element], None, 1, options[element])
    total = round(sum(line["price"] for line in lines), 4)
    if total:
        making.check_ready(lines)
        blocked = sorted({name for line in lines for name in line["missing"]})
        left = making.budget_left(project, queue)
        if not quote_id:
            quote = {"lines": lines, "price": total, "missing": blocked, "left": left, "too_expensive": total > left,
                     "project": project.id, "at": time.time(), "corrections": stage,
                     "groups": {e: [i["id"] for i in items] for e, items in groups.items()}}
            if not blocked and total <= left:
                quote["id"] = making.secrets.token_urlsafe(12)
                making.QUOTES[quote["id"]] = quote
            return {"quote": quote}
        quote = making.QUOTES.pop(quote_id)
        if quote["price"] != total or blocked or time.time() - quote["at"] > making.QUOTE_LIFE_S:
            raise Problem("quote_changed")
        if total > left:
            raise Problem("over_budget")
    jobs = []
    for line in lines:
        jobs += making.launch(project, queue, [line], options[line["element"]])
    for items in groups.values():
        for item in items:
            item["status"] = "doing"
            item["waiting"] = [e for e, group in groups.items() if item in group]
            item["results"] = {}
    project.save_corrections()
    project.save()
    return {"jobs": jobs}


def job_ended(project, element, options, state, queue):
    numbers = options.get("corrections")
    if not numbers:
        return
    for item in project.corrections:
        if item["id"] not in numbers or item["status"] != "doing":
            continue
        item["waiting"] = [name for name in item.get("waiting", []) if name != element]
        if state == "done":
            item["results"][element] = {"before": options.get("before"), "after": project.get(element)["current"]}
        if not item["waiting"]:
            item["status"] = "to_check" if item["results"] else "todo"
    project.save_corrections()


def decide(project, queue, element, keep_new):
    """After comparing: keep the new version of a shot, or go back to the old one."""
    touched = [c for c in project.corrections if c["status"] == "to_check" and element in c.get("results", {})]
    if not touched:
        raise Problem("remark_unknown")
    before = touched[0]["results"][element]["before"]
    if keep_new:
        if not project.outdated(element):
            project.validate([element])
    elif before:
        project.choose(element, before)
        if not project.outdated(element):
            project.validate([element])
    for item in touched:
        item["results"][element]["kept"] = "new" if keep_new else "old"
        if all("kept" in result for result in item["results"].values()):
            item["status"] = "done" if any(r["kept"] == "new" for r in item["results"].values()) else "refused"
    project.save_corrections()
    film = next((name for name in ("animatic", "edit") if name == touched[0]["stage"]), None)
    waiting = any(c["status"] in ("doing", "to_check") for c in project.corrections)
    if film and not waiting and project.current(film) and project.outdated(film) and not queue.busy(project, film):
        making.create(project, queue, [film])           # free: show the corrected film
    project.save()
