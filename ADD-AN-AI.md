# Add an AI

[Français](ADD-AN-AI.fr.md)

Nothing to change in the rest of the program. One card, and a connector if none fits. Written so that your own Claude Code can do it: open it in this folder and say "read ADD-AN-AI.md and add <name of the AI>".

## 1. Read the official documentation

Of today, not from memory: inputs, limits, price, licence, what it does with the pictures sent. Do not add an AI that you cannot test or whose price you do not know.

## 2. Write the card `ai/<id>.json`

```json
{
  "format": 1, "id": "my-video-ai", "name": { "fr": "Mon IA vidéo", "en": "My video AI" },
  "connector": "my_video_ai", "tasks": ["video"], "access": "online", "lane": "online",
  "inputs": ["text", "start_image"], "duration_s": [1, 10], "draft": false, "sound": false,
  "price": { "per_s": 0.1 }, "key": "my-service", "checked_on": "2026-12-22"
}
```

All the fields: [FORMAT.md](FORMAT.md). The screens follow the card: no draft button if `draft` is false, a shot longer than 10 seconds is refused before any payment, the field for the key appears by itself.

Four connectors may already be enough:
- `comfyui`: put a workflow exported in **API format** in `ai/workflows/`, replace the values with `"{prompt}"`, `"{negative}"`, `"{seed}"`, `"{width}"`, `"{height}"`, `"{frames}"`, `"{seconds}"`, `"{start_image}"`, `"{source_image}"`, `"{reference_1}"`, and list the needed `models`. Example: `ai/comfyui-anime.json`. To offer an "Install" button, add `downloads` (`url` on huggingface.co with a fixed commit, `to`, `bytes`, `sha256`) and `install`, equal to the `id`. Example: `ai/wan-2.2.json`.
- `fal`: describe the model and its fields in `requests`. Example: `ai/fal-kling.json`.
- `higgsfield`: the same words as `fal`. Example: `ai/higgsfield-kling.json`.
- `simulator`: pretend results, to try a card without spending anything.

## 3. Otherwise, write `studio/connectors/<connector>.py`

```python
from .base import Connector as Base


class Connector(Base):
    def status(self):
        return {"ready": True}                       # or {"ready": False, "reason": "not_installed"}

    async def run(self, request, job):
        target = job.folder / "clip.mp4"             # temporary folder, emptied afterwards
        ...
        await job.progress(0.5)
        return {"file": target, "meta": {"seed": 1}, "cost": None}     # real price if the service gives it
```

`request["task"]` is `image`, `video`, `convert`, `voice` or `music`. Useful fields: `prompt`, `negative`, `size`, `seed`, `references`, `source_image`, `start_image`, `duration_s`, `draft`, `draft_file`, `draft_id`, `text`, `voice`, `language`. Pictures are paths of files.

Rules:
- Errors: `raise Problem("ai_failed", detail="...")`, or `ai_refused` if the service said no. Never put a key in a message.
- The key comes from `job.key("my-service")` and only goes to that service.
- **Paid service:** call `job.save_remote({...})` as soon as it gives a task number, and use `job.remote` if it exists instead of sending again. After a power cut, the work is then found again and not paid twice. If you do not know whether the request arrived, `raise Problem("interrupted_paid")`: never send it again.
- The price check and the user's click are done by the Studio before `run`.

## 4. Test

1. `.venv\Scripts\python.exe -m unittest discover -t . -s tests`
2. First without paying: replace the service with a pretend one, as in `tests/test_ais.py`.
3. Restart the Studio, choose the AI in "Tools and budget", and use "Try another AI" on one shot to compare it side by side.
4. Write in `tested_on` your system, graphics card and its memory, only after a real result. Someone else adds theirs after it.
5. One paid test at most, the smallest possible, only with the owner's agreement.
