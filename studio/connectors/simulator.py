"""Free pretend AI: real files, made with a small drawing tool and FFmpeg."""
import asyncio
import os
import random

from .. import draw, media
from .base import Connector as Base


class Connector(Base):
    def status(self):
        return {"ready": True} if media.available() else {"ready": False, "reason": "ffmpeg_missing"}

    async def run(self, request, job):
        seed = request.get("seed") or random.randrange(1 << 30)
        for step in range(8):                    # let the queue be seen working
            await job.progress(step / 10)
            await asyncio.sleep(0.01 if os.environ.get("STUDIO_FAST") else 0.15)
        result = await getattr(self, request["task"])(request, job, seed)
        await job.progress(1)
        return result

    async def image(self, request, job, seed):
        width, height = request["size"]
        people = request.get("people") or []
        picture = await asyncio.to_thread(draw.scene, width // 2, height // 2, request.get("place") or "plain", people, seed)
        small, target = job.folder / "small.png", job.folder / "image.png"
        small.write_bytes(picture)
        await media.ffmpeg("-i", small, "-vf", f"scale={width}:{height}:flags=bicubic", target)
        return {"file": target, "meta": {"seed": seed}}

    async def video(self, request, job, seed):
        width, height = request["size"]
        length, target = request["duration_s"], job.folder / "clip.mp4"
        frames, zoom = max(1, round(length * media.FPS)), 0.14 if seed % 2 else 0.08
        move = f"zoompan=z='1+{zoom}*on/{frames}':x='(iw-iw/zoom)*{(seed % 5) / 4}':y='(ih-ih/zoom)/2'"
        noise = f"anoisesrc=color=brown:amplitude=0.04:r=48000:d={length}"
        if request.get("spoken"):                                  # short notes, as for the voices
            noise = f"aevalsrc='0.2*sin(2*PI*190*t)*between(mod(t,0.16),0,0.11)*lt(t,{length * 0.7})':d={length}:s=48000"
        await media.ffmpeg("-loop", "1", "-t", length, "-i", request["start_image"], "-f", "lavfi", "-t", length, "-i", noise, "-vf",
                           f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,crop={width * 2}:{height * 2},"
                           f"{move}:d=1:s={width}x{height}:fps={media.FPS}", "-shortest", *media.ENCODE, target)
        meta = {"seed": seed}
        if request.get("draft"):
            meta["draft_id"] = f"simulated-{seed}"
        return {"file": target, "meta": meta}

    async def convert(self, request, job, seed):
        width, height = request["size"]
        target = job.folder / "final.mp4"
        await media.ffmpeg("-i", request["draft_file"], "-vf", media.fit(width, height), *media.ENCODE, target)
        return {"file": target, "meta": {}}

    async def voice(self, request, job, seed):
        """One short note for each syllable: enough to judge the rhythm."""
        syllables = max(2, min(90, len(request["text"]) // 3))
        length = round(syllables * 0.16 + 0.2, 2)
        base = 130 + draw.number(request.get("speaker") or "voice") % 150
        sound = (f"aevalsrc='0.3*sin(2*PI*({base}+18*sin(5*floor(t/0.16)))*t)*between(mod(t,0.16),0,0.11)"
                 f"*sin(PI*mod(t,0.16)/0.11)':d={length}:s=48000")
        target = job.folder / "voice.wav"
        await media.ffmpeg("-f", "lavfi", "-i", sound, target)
        return {"file": target, "meta": {}}

    async def music(self, request, job, seed):
        root = (110, 98, 123.5, 87.3)[seed % 4]
        notes = "+".join(f"sin(2*PI*{root * ratio:.2f}*t)" for ratio in (1, 1.5, 2, 2.4))
        beat = f"0.07*({notes})*(0.6+0.4*cos(PI*t/2))+0.12*sin(2*PI*55*t)*exp(-9*mod(t,0.5))"
        target = job.folder / "music.wav"
        await media.ffmpeg("-f", "lavfi", "-i", f"aevalsrc='{beat}':d={request['duration_s']}:s=48000", "-af",
                           "lowpass=f=1800", target)
        return {"file": target, "meta": {"seed": seed}}
