"""The AIs: one card in ai/*.json, one connector in studio/connectors/. Nothing else knows their names."""
import importlib
import os
import time

from .config import AI_CARDS, KEYS, SETTINGS, Problem, read_json, write_json

TASKS = ("image", "video", "voice", "music")
MODES = ("auto", "local", "paid")      # how the clips are shared between the free AI and the paid one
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
    if task == "video" and not name:
        local, paid = video_pair(known)
        return paid if paid and video_mode(known) == "paid" else local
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


def upscaler(ready=True):
    """The AI that enlarges the free clips. Not a choice: used if it is installed. Never the real one during the tests."""
    if os.environ.get("STUDIO_SIMULATE"):
        return None
    return next((card for card in cards().values() if "upscale" in card["tasks"] and (not ready or is_ready(card))), None)


def usd_per_euro():
    """Dollars for one euro, only to show amounts. 0: euros are not shown. European Central Bank, 22 December 2026."""
    chosen = settings()
    return chosen.get("usd_per_euro", 1.069 if chosen.get("language") != "en" else 0)


def video_mode(known=None):
    saved = settings()
    if saved.get("video_mode") in MODES:
        return saved["video_mode"]
    old = (known or cards()).get(saved.get("ais", {}).get("video"))       # chosen before sharing existed
    return "paid" if old and is_paid(old) else "auto"


def video_pair(known=None):
    """The free AI and the paid AI used for the clips. The paid one may be None."""
    known = known or cards()
    chosen = settings().get("ais", {})
    wanted = [known.get(chosen.get(name)) for name in ("video", "video_paid")]
    wanted = [card for card in wanted if card and "video" in card["tasks"]]
    local = next((card for card in wanted if not is_paid(card)), None) or default_for("video", known)
    paid = next((card for card in reversed(wanted) if is_paid(card)), None)
    if not paid:
        others = [card for card in known.values() if "video" in card["tasks"] and is_paid(card)]
        paid = max(others, key=lambda card: (is_ready(card), card.get("recommended", 0)), default=None)
    return local, paid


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
    READY.clear()
    try:
        KEYS.chmod(0o600)
    except OSError:
        pass


def status(card):
    if card.get("key") and not key(card["key"]):
        return {"ready": False, "reason": "key_missing"}
    return connector(card).status()
