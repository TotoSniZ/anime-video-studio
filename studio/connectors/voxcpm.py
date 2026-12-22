"""VoxCPM2 on this computer, in its own Python (it needs 3.10 to 3.12). The voice is invented from its description."""
import json
import random
from pathlib import Path

from .. import media
from ..installs import PYTHON
from .base import Connector as Base

SCRIPT = Path(__file__).with_name("voxcpm_run.py")


class Connector(Base):
    def status(self):
        return {"ready": True} if PYTHON.is_file() else {"ready": False, "reason": "not_installed"}

    async def run(self, request, job):
        described = ", ".join(part for part in (request.get("voice"), request.get("instruction")) if part)
        order, target, clean = job.folder / "order.json", job.folder / "raw.wav", job.folder / "voice.wav"
        seed = request.get("seed") or random.randrange(1 << 31)
        order.write_text(json.dumps({"text": f"({described}){request['text']}" if described else request["text"], "seed": seed,
                                     "target": str(target), "sample": request.get("voice_sample")}), encoding="utf-8")
        await job.progress(0.1)
        await media.execute(PYTHON, SCRIPT, order)
        await media.ffmpeg("-i", target, "-ar", "48000", clean)
        return {"file": clean, "meta": {"seed": seed}}
