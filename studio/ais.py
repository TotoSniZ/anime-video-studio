"""The AIs: one card in ai/*.json, one connector in studio/connectors/. Nothing else knows their names."""
import importlib
import os
import time

from .config import AI_CARDS, KEYS, SETTINGS, Problem, read_json, write_json

TASKS = ("image", "video", "voice", "music")
READY = {}                           # card id -> (time, ready), to avoid looking at the disk all the time


def cards():
    found = {}
    for path in sorted(AI_CARDS.glob("*.json")):
        card = read_json(path)
        if card and card.get("format") and card.get("id") and card.get("connector"):
            found[card["id"]] = card
    if not os.environ.get("STUDIO_SIMULATE"):               # pretend prices are only for the tests
        chosen = settings().get("ais", {}).values()
        found = {name: card for name, card in found.items() if not card.get("tests_only") or name in chosen}
    return found


def connector(card):
    name = card["connector"]
    if not name.replace("_", "").isalnum():
        raise Problem("ai_unknown", ai=name)
    return importlib.import_module(f"studio.connectors.{name}").Connector(card)


def settings():
    return read_json(SETTINGS) or {}


def change_settings(**values):
    write_json(SETTINGS, {**settings(), **values})


def card_for(task, name=None):
    """The AI chosen for a need, or the free simulator."""
    known = cards()
    chosen = name or settings().get("ais", {}).get(task)
    card = known.get(chosen)
    if name and (not card or task not in card["tasks"]):
        raise Problem("ai_unknown", ai=name)
    if not card or task not in card["tasks"]:
        card = default_for(task, known)
    return card


def default_for(task, known):
    """Nothing chosen yet: the best free AI already on this computer, otherwise the simulator."""
    free = [c for c in known.values() if task in c["tasks"] and not is_paid(c)]
    if not os.environ.get("STUDIO_SIMULATE"):
        for card in sorted(free, key=lambda c: -c.get("recommended", 0)):
            if card.get("recommended") and is_ready(card):
                return card
    return next(c for c in free if c.get("simulated"))


def is_ready(card):
    moment, ready = READY.get(card["id"], (0, False))
    if time.monotonic() - moment > 30 or not moment:
        ready = status(card)["ready"]
        READY[card["id"]] = (time.monotonic(), ready)
    return ready


def price(card, request):
    """Price announced before launching, in the card's currency."""
    prices = card.get("price") or {}
    if request["task"] == "image":
        return round(prices.get("per_image", 0), 4)
    if request["task"] in ("video", "convert"):
        quality = "draft" if request.get("draft") else "final"
        return round(prices.get(f"{quality}_per_s", prices.get("per_s", 0)) * request["duration_s"], 4)
    return round(prices.get("per_s", 0) * request.get("duration_s", 0), 4)


def is_paid(card):
    return any((card.get("price") or {}).values())


# --- Access keys: never sent to the page, to Claude or to a log ---------------------
def key(service):
    return (read_json(KEYS) or {}).get(service, "")


def save_key(service, value):
    keys = read_json(KEYS) or {}
    if value:
        keys[service] = value
    else:
        keys.pop(service, None)
    write_json(KEYS, keys)
    try:
        KEYS.chmod(0o600)
    except OSError:
        pass


def status(card):
    if card.get("key") and not key(card["key"]):
        return {"ready": False, "reason": "key_missing"}
    return connector(card).status()
