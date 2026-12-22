"""A video project: its files, its elements, and what depends on what.

An element is anything that can be made, checked and made again: `idea`, `style`, `script`, `shot:3`,
`character:hero`, `location:place`, `image:3`, `voice:3`, `music`, `animatic`, `clip:3`, `edit`, `final:3`,
`finish`, `export`. The links between them come from my-workflow.json, never from this file.
"""
import hashlib
import json
import re
import shutil
import time
import unicodedata
from functools import cached_property

from . import subtitles
from .config import FORMAT, PROJECTS, TEMPLATES, Problem, read_json, write_json, write_text

TEXTS = {"idea": "idea.md", "style": "style.md", "script": "episodes/01/script.md"}
SHOT_FIELDS = ("duration_s", "location", "characters", "framing", "camera", "action", "end_action", "speaker", "dialogue",
               "sound", "difficulty", "prompt", "motion_prompt")
ASPECTS = {"visual": ("location", "characters", "framing", "action", "end_action", "prompt"),
           "motion": ("camera", "action", "duration_s", "sound", "motion_prompt"),
           "dialogue": ("speaker", "dialogue"), "timing": ("duration_s",)}
FOLDERS = {"image": "images", "clip": "drafts", "final": "finals", "voice": "audio", "music": "audio", "sound": "audio",
           "animatic": "renders", "edit": "renders", "finish": "renders", "export": "renders", "handoff": "renders"}
MIX = {"start_s": 0, "length_s": None, "join": "cut", "clip_volume": 1, "voice_volume": 1, "speech": "auto"}      # edit of one shot
GROUPS = {"images": "image", "voices": "voice", "clips": "clip", "finals": "final"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def slug(text, taken=()):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-") or "project"
    name, number = base, 2
    while name in taken:
        name, number = f"{base}-{number}", number + 1
    return name


def kind_of(element):
    return element.partition(":")[0]


def upgrade(workflow):
    """A project made before the edit had its own settings (revision 2)."""
    kinds = workflow["elements"]
    if workflow.get("revision", 1) < 2:
        for kind in ("edit", "finish"):
            if kind in kinds and "mix" not in kinds[kind].get("needs", []):
                kinds[kind].setdefault("needs", []).append("mix")
        if "clip" in kinds and "handoff" not in kinds:
            kinds["handoff"] = {"task": "assemble", "needs": ["clips", "finals", "voices", "music", "shots#timing", "mix"]}
        workflow["revision"] = 2
    return workflow


def film_length(value):
    """The wanted length of the whole film, in seconds: from 5 seconds to 2 hours."""
    try:
        seconds = round(float(value), 1)
    except (TypeError, ValueError):
        raise Problem("bad_length") from None
    if not 5 <= seconds <= 7200:                      # also refuses nan
        raise Problem("bad_length")
    return int(seconds) if seconds == int(seconds) else seconds


class Project:
    def __init__(self, folder):
        self.folder = folder
        self.id = folder.name
        self.state = read_json(folder / "state.json")
        self.workflow = read_json(folder / "my-workflow.json")
        if not self.state or not self.workflow:
            raise Problem("project_unreadable", project=folder.name)
        if self.state.get("format", 0) > FORMAT:
            raise Problem("project_too_recent", project=folder.name)
        upgrade(self.workflow)
        self.corrections = (read_json(folder / "episodes/01/corrections.json") or {}).get("corrections", [])
        self.active = {}             # element -> "queued" or "running", filled by the job queue

    # --- Opening and saving --------------------------------------------------
    @classmethod
    def create(cls, title, idea="", template="anime", language="fr", ratio=None, duration_s=None, budget=20):
        model = read_json(TEMPLATES / f"{template}.json")
        if not model:
            raise Problem("template_unknown", template=template)
        PROJECTS.mkdir(parents=True, exist_ok=True)
        folder = PROJECTS / slug(title, {path.name for path in PROJECTS.iterdir()})
        folder.mkdir()
        write_json(folder / "my-workflow.json", {"format": FORMAT, **model["workflow"]})
        write_json(folder / "state.json", {
            "format": FORMAT, "title": title, "template": template, "language": language, "voice_language": language,
            "created_at": time.time(),
            "video": {"ratio": ratio or model["video"]["ratio"], "duration_s": duration_s or model["video"]["duration_s"],
                      "duration_chosen": bool(duration_s)},
            "budget": {"max": budget, "currency": "USD"}, "ledger": [], "shot_order": [], "elements": {},
            "finish": {"subtitles": True, "look": "none", "credits": ""}, "approvals": []})
        project = cls(folder)
        if idea:
            project.write("idea", {"text": idea})
        style = model.get("style", {})
        if style.get(language) or style.get("en"):
            project.write("style", {"text": style.get(language) or style["en"]})
        project.save()
        return project

    @cached_property
    def template(self):
        return read_json(TEMPLATES / f"{self.state['template']}.json") or read_json(TEMPLATES / "free.json")

    def save(self):
        self.state["progress"] = self.progress()
        self.state["updated_at"] = time.time()
        write_json(self.folder / "state.json", self.state)
        write_json(self.folder / "episodes/01/shots.json", {"format": FORMAT, "shots": [
            {"shot": number, **self.shot(number), "state": self.status(f"clip:{number}"),
             **self.draft_of(number)} for number in self.shots()]})

    def save_corrections(self):
        write_json(self.folder / "episodes/01/corrections.json", {"format": FORMAT, "corrections": self.corrections})

    def draft_of(self, number):
        meta = (self.current(f"clip:{number}") or {}).get("meta", {})
        return {key: meta[key] for key in ("draft_id", "draft_expires_at") if meta.get(key)}

    # --- Elements --------------------------------------------------------------
    @property
    def elements(self):
        return self.state["elements"]

    def get(self, element):
        return self.elements.get(element) or {"versions": [], "current": None, "validated": None}

    def version(self, element, version):
        return next((item for item in self.get(element)["versions"] if item["id"] == version), None)

    def current(self, element):
        return self.version(element, self.get(element).get("current"))

    def text(self, element):
        return (self.current(element) or {}).get("text", "")

    def shots(self):
        return self.state["shot_order"]

    def shot(self, number):
        return (self.current(f"shot:{number}") or {}).get("data", {})

    def lines(self, number):
        """The dialogue of a shot, one line each. « Name: words. » names who speaks, otherwise it is the speaker of the shot."""
        shot, known = self.shot(number), {}
        for name in self.names("character"):
            known[name.lower()] = known[str(self.get(f"character:{name}").get("data", {}).get("name", name)).strip().lower()] = name
        found = []
        for row in filter(str.strip, shot.get("dialogue", "").splitlines()):
            head, _, rest = row.partition(":")
            named = known.get(head.strip(" -\u00a0\u202f").lower()) if rest.strip() else None
            found.append({"speaker": named or shot.get("speaker") or "", "text": (rest if named else row).strip()})
        return found

    # --- The edit: cuts, volumes, added sounds. Kept apart from the shots, so that nothing has to be made again ---------
    @property
    def mix(self):
        return self.state.get("mix", {})

    def mix_of(self, number):
        return {**MIX, **self.mix.get("shots", {}).get(str(number), {})}

    def clip_speaks(self, number):
        """The clip itself says the dialogue, so the separate voice is not added on top."""
        meta, choice = (self.current(f"clip:{number}") or {}).get("meta", {}), self.mix_of(number)["speech"]
        return bool(meta.get("sound")) and (choice == "clip" or choice == "auto" and bool(meta.get("speaks")))

    def names(self, kind):
        return [key.partition(":")[2] for key in self.elements if key.startswith(f"{kind}:")]

    def kinds(self):
        return self.workflow["elements"]

    def all_elements(self):
        """Every element the workflow expects, made or not."""
        found = []
        for kind, rule in self.kinds().items():
            per = rule.get("per")
            if per == "shot":
                found += [f"{kind}:{n}" for n in self.shots() if self.expected(f"{kind}:{n}")]
            elif per == "name":
                found += [key for key in self.elements if kind_of(key) == kind]
            else:
                found.append(kind)
        return found

    def expected(self, element):
        kind, _, number = element.partition(":")
        if kind not in self.kinds():
            return False
        if self.kinds()[kind].get("per") == "shot":
            if not number.isdigit() or int(number) not in self.shots():
                return False
            return kind != "voice" or bool(self.shot(int(number)).get("dialogue", "").strip())
        return self.kinds()[kind].get("per") != "name" or element in self.elements

    def path_of(self, element, version=None):
        item = self.version(element, version) if version else self.current(element)
        return self.folder / item["file"] if item and item.get("file") else None

    # --- Links -------------------------------------------------------------------
    def expand(self, need, element):
        """Turn a rule such as `characters` into real elements: [(element, aspect)]."""
        number = element.partition(":")[2]
        shot = self.shot(int(number)) if number.isdigit() else {}
        name, _, aspect = need.partition("#")
        if name == "self":
            links = [(element, "description")]
        elif name == "shot":
            links = [(f"shot:{number}", aspect)]
        elif name == "shots":
            links = [(f"shot:{n}", aspect) for n in self.shots()]
        elif name == "characters":
            links = [(f"character:{c}", None) for c in shot.get("characters") or []]
        elif name == "location":
            links = [(f"location:{shot['location']}", None)] if shot.get("location") else []
        elif name == "speaker":
            speakers = dict.fromkeys(line["speaker"] for line in self.lines(int(number)) if line["speaker"])
            links = [(f"character:{name}", "voice") for name in speakers]
        elif name == "mix":
            return [("mix", "settings")]
        elif name in GROUPS:
            links = [(f"{GROUPS[name]}:{n}", None) for n in self.shots()]
        elif self.kinds().get(name, {}).get("per") == "shot":
            links = [(f"{name}:{number}", None)]
        else:
            links = [(name, aspect or None)]
        return [(e, a) for e, a in links if self.expected(e)]

    def needs(self, element, rule="needs", also=None):
        """also: links of this very version, such as the dialogue for a clip that speaks. By default those of the current one."""
        found = []
        for need in self.kinds().get(kind_of(element), {}).get(rule, []):
            found += self.expand(need, element)
        if rule == "needs":
            extra = (self.current(element) or {}).get("also", []) if also is None else also
            found += [link for link in map(self.split, extra) if link not in found]
        return found

    def mark(self, element, aspect):
        """What is compared to know if something changed."""
        if aspect == "settings":
            return fingerprint(self.mix) if self.mix else None
        if aspect in ASPECTS:
            shot = self.shot(int(element.partition(":")[2]))
            return fingerprint([shot.get(field) for field in ASPECTS[aspect]])
        if aspect == "description":
            data = self.get(element).get("data", {})
            return fingerprint([data.get("description"), data.get("prompt")])
        if aspect == "voice":
            return fingerprint(self.get(element).get("data", {}).get("voice"))
        return self.get(element).get("current")

    def inputs(self, element, also=None):
        return {f"{e}#{a}" if a else e: self.mark(e, a) for e, a in self.needs(element, also=also)}

    def outdated(self, element, seen=None):
        """Reasons why the current version no longer matches what it was made from."""
        version = self.current(element)
        if not version or "inputs" not in version:
            return []
        seen = seen if seen is not None else {}
        if element in seen:
            return seen[element]
        seen[element] = []
        reasons, recorded, kept = [], version["inputs"], version.get("kept", {})
        now = {}
        for dependency, aspect in self.needs(element):
            key = f"{dependency}#{aspect}" if aspect else dependency
            now[key] = self.mark(dependency, aspect)
            if kept.get(key) == now[key] and key in kept:
                continue
            if recorded.get(key) != now[key] or (not aspect and self.outdated(dependency, seen)):
                reasons.append(dependency)
        reasons += [key.partition("#")[0] for key in recorded if key not in now and key not in kept]
        seen[element] = reasons
        return reasons

    def status(self, element, seen=None):
        if element in self.active:
            return self.active[element]
        item = self.get(element)
        if not self.current(element):
            return "failed" if item.get("error") else "todo"
        if self.outdated(element, seen):
            return "redo"
        if item.get("validated") == item["current"]:
            return "validated"
        if any(not aspect and self.status(e, seen) != "validated" for e, aspect in self.needs(element)):
            return "provisional"
        return "review"

    def covers(self, gate, number):
        """A validated animatic or edit counts for shot 2 even if shot 5 changed since."""
        version = self.version(gate, self.get(gate).get("validated"))
        if not version:
            return False
        inputs = version.get("inputs", {})
        return all(self.mark(*self.split(key)) == value for key, value in inputs.items()
                   if key.partition("#")[0].partition(":")[2] == str(number))

    @staticmethod
    def split(key):
        element, _, aspect = key.partition("#")
        return element, aspect or None

    def missing(self, element):
        """What must be validated before spending money on this element."""
        number, found = element.partition(":")[2], []
        for dependency, aspect in self.needs(element):
            if not aspect and self.status(dependency) != "validated":
                found.append(dependency)
        for dependency, _ in self.needs(element, "gates"):
            if number and not dependency.partition(":")[2]:
                valid = self.covers(dependency, number)
            else:
                valid = self.status(dependency) == "validated"
            if not valid:
                found.append(dependency)
        return list(dict.fromkeys(found))

    def impact(self, element, aspects=None):
        """Everything already made that a change of this element makes outdated."""
        order, touched = self.all_elements(), {element}
        changed = True
        while changed:
            changed = False
            for other in order:
                if other in touched or not self.current(other):
                    continue
                for dependency, aspect in self.needs(other):
                    if dependency not in touched:
                        continue
                    if dependency == element and aspects is not None and aspect not in aspects:
                        continue
                    touched.add(other)
                    changed = True
                    break
        redo = [other for other in order if other in touched and other != element]
        same = [other for other in order if other not in touched and self.current(other)]
        return {"redo": redo, "same": same}

    def changed_aspects(self, element, data):
        """Which aspects of a shot or a sheet would change with this data."""
        kind = kind_of(element)
        if kind == "shot":
            old = self.shot(int(element.partition(":")[2]))
            new = {**old, **data}
            return {a for a, fields in ASPECTS.items() if [old.get(f) for f in fields] != [new.get(f) for f in fields]}
        old = self.get(element).get("data", {})
        new = {**old, **data}
        found = set()
        if (old.get("description"), old.get("prompt")) != (new.get("description"), new.get("prompt")):
            found |= {"description", None}
        if old.get("voice") != new.get("voice"):
            found.add("voice")
        return found

    # --- Changes --------------------------------------------------------------------
    def add_version(self, element, choose=True, **content):
        item = self.elements.setdefault(element, {"versions": [], "current": None, "validated": None})
        number = max([int(v["id"][1:]) for v in item["versions"]], default=0) + 1
        version = {"id": f"v{number}", "at": time.time(), **content}
        item["versions"].append(version)
        item.pop("error", None)
        if choose or not item["current"]:
            item["current"] = version["id"]
        return version

    def write(self, element, data):
        """Write a text, a shot or a sheet. Older versions are kept."""
        kind, _, name = element.partition(":")
        if kind in TEXTS:
            text = str(data.get("text", "")).strip()
            if not text or text == self.text(element):
                return element
            links = {"inputs": self.inputs(element)} if self.needs(element) else {}
            self.add_version(element, text=text, **links)
            write_text(self.folder / TEXTS[kind], text + "\n")
        elif kind == "shot":
            element = self.write_shot(name, data)
        elif kind in ("character", "location"):
            element = self.write_sheet(kind, name, data)
        elif kind == "music":
            item = self.elements.setdefault("music", {"versions": [], "current": None, "validated": None})
            item["data"] = {**item.get("data", {}), "description": str(data.get("description", ""))[:4000]}
        else:
            raise Problem("not_writable", element=element)
        return element

    def write_shot(self, name, data):
        unknown = set(data) - set(SHOT_FIELDS) - {"after"}
        if unknown:
            raise Problem("unknown_fields", fields=", ".join(sorted(unknown)))
        if name in ("", "new"):
            number = max([int(n) for n in self.names("shot")], default=0) + 1
            after = data.get("after")
            position = self.shots().index(after) + 1 if after in self.shots() else len(self.shots())
        elif name.isdigit() and int(name) in self.shots():
            number, position = int(name), None
        else:
            raise Problem("element_unknown", element=f"shot:{name}")
        new = {**self.shot(number), **{k: v for k, v in data.items() if k in SHOT_FIELDS}}
        try:
            new["duration_s"] = round(min(max(float(new.get("duration_s") or 4), 0.5), 120), 2)
        except (TypeError, ValueError):
            raise Problem("bad_duration") from None
        characters = new.get("characters") or []
        new["characters"] = [characters] if isinstance(characters, str) else list(characters)
        for kind, names in (("character", [*new["characters"], new.get("speaker")]), ("location", [new.get("location")])):
            for other in names:
                if other and f"{kind}:{other}" not in self.elements:
                    raise Problem("element_unknown", element=f"{kind}:{other}")
        for field in ("framing", "camera", "action", "end_action", "dialogue", "sound", "prompt", "motion_prompt"):
            new[field] = str(new.get(field) or "").strip()
        if new != self.shot(number):
            self.add_version(f"shot:{number}", data=new)
        if position is not None:
            self.shots().insert(position, number)
        return f"shot:{number}"

    def write_sheet(self, kind, name, data):
        unknown = set(data) - {"name", "description", "prompt", "voice"}
        if unknown:
            raise Problem("unknown_fields", fields=", ".join(sorted(unknown)))
        if name in ("", "new"):
            name = slug(data.get("name") or kind, set(self.names(kind)))
        elif not re.fullmatch(r"[a-z0-9-]{1,40}", name):
            name = slug(name, set())
        element = f"{kind}:{name}"
        item = self.elements.setdefault(element, {"versions": [], "current": None, "validated": None})
        old = item.get("data", {})
        new = {**old, **{key: str(value).strip() for key, value in data.items() if value is not None}}
        new.setdefault("name", name)
        if old and new != old:
            item.setdefault("older_data", []).append({"at": time.time(), **old})
        item["data"] = new
        voice = f"\n\nVoice: {new['voice']}" if new.get("voice") else ""
        write_text(self.folder / f"{kind}s/{name}/sheet.md", f"# {new['name']}\n\n{new.get('description', '')}{voice}\n")
        return element

    def remove(self, element):
        kind, _, name = element.partition(":")
        if kind == "shot" and name.isdigit() and int(name) in self.shots():
            self.shots().remove(int(name))          # versions stay in state.json
        elif kind in ("character", "location") and element in self.elements:
            field = "characters" if kind == "character" else "location"
            used = [n for n in self.shots() if name in (self.shot(n).get(field) or [])
                    or self.shot(n).get("speaker") == name and kind == "character"]
            if used:
                raise Problem("still_used", element=element, shots=", ".join(map(str, used)))
            self.state.setdefault("removed", {})[f"{element}@{int(time.time())}"] = self.elements.pop(element)
        else:
            raise Problem("not_removable", element=element)

    def order_shots(self, order):
        if sorted(order) != sorted(self.shots()):
            raise Problem("bad_order")
        self.state["shot_order"] = list(order)

    def choose(self, element, version):
        if not self.version(element, version):
            raise Problem("element_unknown", element=f"{element} {version}")
        self.elements[element]["current"] = version
        item = self.current(element)
        if kind_of(element) in TEXTS:
            write_text(self.folder / TEXTS[kind_of(element)], item["text"] + "\n")

    def validate(self, elements, on=True):
        for element in elements:
            if not self.current(element):
                raise Problem("nothing_to_validate", element=element)
            if element in self.active:
                raise Problem("in_progress", element=element)
            if on and self.outdated(element):
                raise Problem("is_outdated", element=element)
        for element in elements:
            self.elements[element]["validated"] = self.elements[element]["current"] if on else None

    def keep(self, elements):
        """Keep the existing version in spite of a change upstream."""
        for element in elements:
            version = self.current(element)
            if version:
                version["kept"] = self.inputs(element)
                version["kept"].update({k: None for k in version.get("inputs", {}) if k not in version["kept"]})

    def new_file(self, element, suffix):
        kind, _, name = element.partition(":")
        number = max([int(v["id"][1:]) for v in self.get(element)["versions"]], default=0) + 1
        if kind in ("character", "location"):
            base = self.folder / f"{kind}s/{name}"
            stem = f"{name}"
        else:
            base = self.folder / "episodes/01" / FOLDERS[kind]
            stem = f"{kind}-{int(name):02d}" if name.isdigit() else kind
        base.mkdir(parents=True, exist_ok=True)
        while (path := base / f"{stem}-v{number}{suffix}").exists():
            number += 1
        return path

    # --- Money ---------------------------------------------------------------------
    def spent(self):
        return round(sum(line["amount"] for line in self.state["ledger"]), 4)

    # --- Progress --------------------------------------------------------------------
    def step_elements(self, step):
        wanted = step.get("elements", [])
        return [e for e in self.all_elements() if kind_of(e) in wanted]

    def step_view(self, step, seen):
        elements = self.step_elements(step)
        states = [self.status(e, seen) for e in elements]
        goal = ("validated",) if step.get("check") or step.get("validates") else \
               ("validated", "review", "provisional")
        done = bool(states) and all(state in goal for state in states)
        return {"id": step["id"], "check": bool(step.get("check")), "title": step.get("title"), "elements": elements,
                "done": done, "made": sum(s not in ("todo", "failed", "queued", "running") for s in states),
                "total": len(states),
                "active": sum(s in ("queued", "running") for s in states), "redo": states.count("redo"),
                "review": sum(s in ("review", "provisional") for s in states), "failed": states.count("failed")}

    def steps(self):
        seen = {}
        return [{"id": phase["id"], "title": phase.get("title"),
                 "steps": [self.step_view(step, seen) for step in phase["steps"]]} for phase in self.workflow["phases"]]

    def progress(self):
        phases = self.steps()
        flat = [(number, step) for number, phase in enumerate(phases, 1) for step in phase["steps"]]
        works = [step["id"] for _, step in flat if not step["check"]]
        checks = [step for _, step in flat if step["check"]]
        phase, step = next(((n, s) for n, s in flat if not s["done"]), flat[-1])
        following = next((c["id"] for c in checks if not c["done"]), None)
        here = works.index(step["id"]) + 1 if step["id"] in works else None
        return {"phase": phase, "phases": len(phases), "step": step["id"], "step_number": here, "steps": len(works),
                "next_check": following, "checks_done": sum(c["done"] for c in checks), "checks": len(checks),
                "finished": all(s["done"] for _, s in flat), "spent": self.spent()}

    def timeline(self, edited=False):
        """edited: with the cuts of the edit. Otherwise the shots as they are written."""
        start, found = 0.0, []
        for number in self.shots():
            shot, speaks = self.shot(number), edited and self.clip_speaks(number)
            voice = self.current(f"voice:{number}") if self.expected(f"voice:{number}") else None
            length = edited and self.mix_of(number)["length_s"] or shot["duration_s"]
            line = {"shot": number, "start": round(start, 3), "duration_s": length,
                    "dialogue": " ".join(line["text"] for line in self.lines(number)),
                    "voice_s": length if speaks and shot.get("dialogue") else (voice or {}).get("meta", {}).get("duration_s")}
            if speaks:
                line["captions"] = self.captions(number, line, self.current(f"clip:{number}"), self.mix_of(number)["start_s"], within=True)
            else:
                line["captions"] = self.captions(number, line, voice)
            found.append(line)
            start += length
        tidy = subtitles.tidy([caption for line in found for caption in line["captions"]], start)
        for line in found:
            line["captions"], tidy = tidy[:len(line["captions"])], tidy[len(line["captions"]):]
        return found

    def captions(self, number, line, source, from_s=0, within=False):
        """[start, end, text] of the subtitles of a shot, in the film. source: the version that says them, its voice or its clip."""
        texts, start = [one["text"] for one in self.lines(number)], line["start"] - from_s
        if not texts:
            return []
        meta, found = (source or {}).get("meta", {}), []
        said, parts, index = meta.get("said") or {}, meta.get("lines") or [], 0
        spans = said.get("words") if said.get("of") == texts else None
        length, letters, at = max(line["voice_s"] or 0, min(line["duration_s"], 1.2)), sum(map(len, texts)) or 1, from_s
        for row, text in enumerate(texts):
            if len(parts) == len(texts):
                begin, end = parts[row]
            else:                                              # shared out by the length of each line
                begin, end = at, at + length * len(text) / letters
            at = end
            pieces = subtitles.cut(text, subtitles.room(self.size()))
            for piece in pieces:
                count = len(piece.split())
                stop = begin + (end - begin) * len(piece) / (sum(map(len, pieces)) or 1)
                if spans:                                      # heard: the exact moments
                    found.append([start + spans[index][0], start + spans[index + count - 1][1], piece])
                else:
                    found.append([start + begin, start + stop, piece])
                begin, index = stop, index + count
        if within:                                             # the clip is cut: so are its words
            first, last = line["start"], line["start"] + line["duration_s"]
            found = [[max(a, first), min(b, last), text] for a, b, text in found if b > first + 0.1 and a < last - 0.1]
        return found

    def size(self, final=False):
        width, height = SIZES.get(self.state["video"]["ratio"], SIZES["9:16"])
        if final:
            return width, height
        scale = 480 / min(width, height)
        return round(width * scale / 2) * 2, round(height * scale / 2) * 2

    def summary(self):
        progress = self.state.get("progress") or self.progress()
        return {"id": self.id, "title": self.state["title"], "video": self.state["video"], "progress": progress,
                "spent": self.spent(), "budget": self.state["budget"], "updated_at": self.state.get("updated_at", 0)}


class Projects:
    """Projects opened in memory: a single copy of each, so nothing is overwritten."""

    def __init__(self):
        self.open = {}

    def get(self, name):
        if name not in self.open:
            if not re.fullmatch(r"[a-z0-9-]{1,60}", name or "") or not (PROJECTS / name / "state.json").is_file():
                raise Problem("project_unknown", project=name)
            self.open[name] = Project(PROJECTS / name)
        return self.open[name]

    def create(self, **options):
        project = Project.create(**options)
        self.open[project.id] = project
        return project

    def all(self):
        found = []
        for path in PROJECTS.iterdir() if PROJECTS.is_dir() else []:
            try:
                found.append(self.get(path.name).summary())
            except Problem:
                continue
        return sorted(found, key=lambda item: -item["updated_at"])

    def archive(self, name):
        """Put a project aside. Nothing is deleted."""
        project = self.get(name)
        target = PROJECTS / ".archive" / f"{name}-{int(time.time())}"
        target.parent.mkdir(exist_ok=True)
        shutil.move(project.folder, target)
        self.open.pop(name)
