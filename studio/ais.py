"""The AIs: one card in ai/*.json, one connector in studio/connectors/. Nothing else knows their names."""
import importlib

from .config import AI_CARDS, KEYS, SETTINGS, Problem, read_json, write_json

TASKS = ("image", "video", "voice", "music")


def cards():
    found = {}
    for path in sorted(AI_CARDS.glob("*.json")):
        card = read_json(path)
        if card and card.get("format") and card.get("id") and card.get("connector"):
            found[card["id"]] = card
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
        card = next(c for c in known.values() if c.get("simulated") and task in c["tasks"] and not is_paid(c))
    return card


def price(card, request):
    """Price announced before launching, in the card's currency."""
    prices = card.get("price") or {}
    if request["task"] == "image":
        return round(prices.get("per_image", 0), 4)
    if request["task"] in ("video", "convert"):
        quality = "draft" if request.get("draft") else "final"
        return round(prices.get(f"{quality}_per_s", 0) * request["duration_s"], 4)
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
