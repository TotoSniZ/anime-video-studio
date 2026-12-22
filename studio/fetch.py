"""Download one model file named in a card of ai/: resumed after a cut, and checked before it is used.

python -m studio.fetch <card id> <number of the file>
"""
import hashlib
import os
import sys
import time

import httpx2

from . import ais
from .connectors import comfyui

SOURCE = os.environ.get("STUDIO_FETCH_SOURCE", "https://huggingface.co/")      # only changed by the tests
TRIES = 8


def place_of(item, models):
    target = (models / item["to"]).resolve()
    if not item["url"].startswith(SOURCE) or not target.is_relative_to(models.resolve()) or target.suffix != ".safetensors":
        raise SystemExit(f"Refused: {item['url']}")
    return target


def receive(http, item, part):
    """Continue the file where it stopped."""
    done = part.stat().st_size if part.exists() else 0
    if done >= item["bytes"]:
        return
    with http.stream("GET", item["url"], headers={"Range": f"bytes={done}-"} if done else {}) as answer:
        answer.raise_for_status()
        if answer.status_code != 206:
            done = 0
        shown = 0
        with part.open("ab" if done else "wb") as file:
            for piece in answer.iter_bytes(1 << 20):
                file.write(piece)
                done += len(piece)
                if time.monotonic() - shown > 2:
                    shown = time.monotonic()
                    print(f"{done * 100 // item['bytes']} %", flush=True)


def fetch(item, models):
    target = place_of(item, models)
    if target.is_file() and target.stat().st_size == item["bytes"]:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with httpx2.Client(follow_redirects=True, timeout=60) as http:
        failures, before = 0, 0
        while (size := part.stat().st_size if part.exists() else 0) < item["bytes"]:
            failures, before = 0 if size > before else failures, size       # only counts the tries that bring nothing
            try:
                receive(http, item, part)
            except httpx2.HTTPError as error:
                print(type(error).__name__, flush=True)
                failures += 1
                if failures == TRIES:
                    raise SystemExit("The download stopped. Start it again: it continues where it was.") from None
                time.sleep(min(2 ** failures, 30))
    with part.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != item["sha256"]:
        part.unlink()
        raise SystemExit("The file received is damaged. Start again.")
    part.replace(target)


if __name__ == "__main__":
    folder = comfyui.folder()
    if not folder:
        raise SystemExit("ComfyUI not found")
    fetch(ais.cards()[sys.argv[1]]["downloads"][int(sys.argv[2])], folder / "models")
