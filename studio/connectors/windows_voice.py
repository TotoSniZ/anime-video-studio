"""The voices already installed in Windows. Free, instant, a little robotic: good enough to judge the rhythm."""
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from .. import media
from ..draw import number
from .base import Connector as Base

SCRIPT = Path(__file__).with_name("windows_voice.ps1")
LOW = re.compile(r"\b(grave|profonde?|homme|vieux|deep|low|man|old)\b", re.I)
HIGH = re.compile(r"\b(aigu[eë]?|douce|jeune|femme|fille|enfant|high|soft|young|woman|girl|child)\b", re.I)


class Connector(Base):
    def status(self):
        return {"ready": True} if sys.platform == "win32" else {"ready": False, "reason": "windows_only"}

    async def run(self, request, job):
        voice = f"{request.get('voice', '')} {request.get('instruction', '')}"
        pitch = -18 if LOW.search(voice) else 12 if HIGH.search(voice) else 0
        pitch += number(request.get("speaker") or "voice") % 9 - 4          # each character sounds a little different
        language = {"fr": "fr-FR", "en": "en-US"}.get(request["language"], request["language"])
        text, target, clean = job.folder / "text.xml", job.folder / "raw.wav", job.folder / "voice.wav"
        text.write_text(f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{escape(language)}">'
                        f'<prosody pitch="{pitch:+d}%">{escape(request["text"])}</prosody></speak>', encoding="utf-8")
        await media.execute("powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, "-Text", text,
                            "-Target", target, "-Language", language)
        await media.ffmpeg("-i", target, "-af", "silenceremove=start_periods=1:start_threshold=-50dB", "-ar", "48000", clean)
        return {"file": clean, "meta": {}}
