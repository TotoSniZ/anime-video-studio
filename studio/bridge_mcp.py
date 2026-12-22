"""The only link with Claude Code: a small MCP server that Claude Code starts itself.

To connect another assistant, replace this file. It only needs the /bridge/* addresses.
"""
import asyncio
import contextlib
import json
import uuid

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver import Context, Image

from .config import LONG_POLL_S, RUNTIME, read_json

BRIDGE = uuid.uuid4().hex
HEARTBEAT_S = 2


async def call(client, path, **data):
    """Send to the running Studio. The address is read each time: the Studio may have restarted."""
    runtime = read_json(RUNTIME)
    if not runtime:
        raise ConnectionError("Studio is not running")
    response = await client.post(f"http://127.0.0.1:{runtime['port']}/bridge/{path}",
                                 json={"bridge": BRIDGE, **data},
                                 headers={"X-Studio-Token": runtime["token"]}, timeout=LONG_POLL_S + 10)
    if response.status_code == 403:
        raise ConnectionError("Studio restarted")
    response.raise_for_status()
    return response.json()


async def heartbeat(client):
    path = "heartbeat?take=1"       # the newest Claude takes the place of an older one
    while True:
        try:
            await call(client, path)
            path = "heartbeat"
        except (ConnectionError, httpx2.HTTPError):
            pass
        await asyncio.sleep(HEARTBEAT_S)


@contextlib.asynccontextmanager
async def lifespan(server):
    async with httpx2.AsyncClient(trust_env=False) as client:
        task = asyncio.create_task(heartbeat(client))
        server.http = client
        try:
            yield {}
        finally:
            task.cancel()


mcp = MCPServer("studio", lifespan=lifespan, log_level="WARNING")


def content(value, images=()):
    text = json.dumps(value, ensure_ascii=False)
    return [text, *(Image(path=path) for path in images or [])]


async def use(name, **args):
    """Run a tool of the Studio. It is the Studio that checks and refuses, not this file."""
    try:
        result = await call(mcp.http, "tool", name=name, args={k: v for k, v in args.items() if v is not None})
    except (ConnectionError, httpx2.HTTPError):
        return content({"error": "The Studio is restarting. Try again in a few seconds."})
    return content(result.get("result", result), result.get("images"))


async def wait(ctx):
    turns = 0
    while True:
        turns += 1
        await ctx.report_progress(turns)     # tells Claude Code that the call is alive
        try:
            result = await call(mcp.http, "next")
        except (ConnectionError, httpx2.HTTPError):
            await asyncio.sleep(1)           # Studio closed or restarting: keep trying
            continue
        if result["action"] == "request":
            return content(result["request"], result.get("images"))
        if result["action"] == "stop":
            return content({"action": "stop", "reason": "Another Claude session is now connected."})


@mcp.tool()
async def wait_for_request(ctx: Context):
    """Wait for the next request of the user. Blocks until there is one."""
    return await wait(ctx)


@mcp.tool()
async def reply_and_wait(request_id: int, text: str, ctx: Context, choices: list[str] | None = None):
    """Show an answer in the Studio, then wait for the next request.

    text: 1 to 3 short sentences, a list only if it was asked for. In French always "vous", never "tu", even if the user says "tu".
    choices: 2 to 4 short answers shown as buttons, when you ask a question. The recommended one first.
    """
    while True:
        try:
            await call(mcp.http, "answer", id=request_id, text=text, choices=choices)
            break
        except (ConnectionError, httpx2.HTTPError):
            await asyncio.sleep(1)
    return await wait(ctx)


@mcp.tool()
async def read_guide(topic: str):
    """Instructions for a step: idea, script, characters, images, audio, animatic, clips, sorting, edit, corrections,
    conversion, finishing, export. Read it when the step begins."""
    return await use("read_guide", topic=topic)


@mcp.tool()
async def look(project: str, element: str | None = None):
    """Read the state of the project, or one element: idea, style, script, shots, shot:3, character:<id>, image:3, clip:3..."""
    return await use("look", project=project, element=element)


@mcp.tool()
async def look_at_picture(project: str, element: str, version: str | None = None, seconds: float | None = None):
    """See a picture (image:3, character:<id>) or a film (clip:3, animatic, edit). Without `seconds`, a clip gives 4 moments."""
    return await use("look_at_picture", project=project, element=element, version=version, seconds=seconds)


@mcp.tool()
async def write(project: str, element: str, data: dict):
    """Write a text, a shot or a sheet. Free, reversible, older versions are kept.

    idea, style, script: {"text"}. character:new, location:new or character:<id>: {"name", "description", "prompt", "voice"}.
    shot:new or shot:<n>: {"duration_s", "location": id, "characters": [ids], "framing", "camera", "action", "end_action",
    "speaker": id, "dialogue", "sound", "difficulty": 1-3, "prompt", "motion_prompt", "after": shot number}. music: {"description"}.
    Several people speaking in one shot: one line each in "dialogue", "First name: words.\\nOther name: words.". Only send the fields that change. Create characters and locations before the shots that use them.
    """
    return await use("write", project=project, element=element, data=data)


@mcp.tool()
async def edit(project: str, action: str, element: str | None = None, elements: list[str] | None = None,
               version: str | None = None, order: list[int] | None = None):
    """remove (a shot, character or location), order_shots (order), choose (element, version: use an older version),
    keep (elements: accept them as they are in spite of a change), impact (element: what a change would make outdated),
    validate (elements: ONLY when the user clearly says so. "The story" or "the script" includes idea, style, script and every shot)."""
    if action not in ("remove", "order_shots", "choose", "keep", "impact", "validate"):
        return content({"error": "action_unknown"})
    return await use(action, project=project, element=element, elements=elements, version=version, order=order)


@mcp.tool()
async def create(project: str, elements: list[str], count: int = 1, instruction: str | None = None, edit: bool = False,
                 ai: str | None = None):
    """Make images, voices, music, animatic, clips, edit, finals, finish, export, handoff (folder for DaVinci Resolve or Premiere). Returns at once: the Studio follows the work.

    count: several versions to choose from (4 for a character). instruction: what to change, in English. edit: start from the
    present picture to change a detail. Anything paid only shows a card with the price: the user decides.
    """
    return await use("create", project=project, elements=elements, count=count, instruction=instruction, edit=edit or None, ai=ai)


@mcp.tool()
async def mix(project: str, shot: int | None = None, values: dict | None = None, sound: dict | None = None,
              music_volume: float | None = None):
    """Settings of the edit. Free, no clip is made again; create `edit` afterwards to see the result. Volumes: 1 = normal, 0 = silent, 3 at most.

    shot + values: {"start_s": seconds skipped at the beginning of the clip, "length_s": length in the edit or null for the usual one,
    "join": how the shot arrives (cut, dissolve, black), "clip_volume", "voice_volume", "speech": the voice heard (auto, clip, voice)}.
    sound: an effect the user imported, {"id", "shot", "at_s": seconds after the beginning of its shot, "volume", "remove": true}.
    `look` without element gives the present settings."""
    return await use("mix", project=project, shot=shot, values=values, sound=sound, music_volume=music_volume)


@mcp.tool()
async def corrections(project: str, action: str, id: int | None = None, shot: int | None = None, text: str | None = None,
                      stage: str | None = None, time_s: float | None = None, scope: str | None = None, fix: str | None = None,
                      element: str | None = None, keep_new: bool | None = None):
    """Remarks on a film. action: add (shot, text, time_s, scope, fix, stage), change (id, ...), remove (id), launch (stage),
    decide (element, keep_new: only when the user says which version to keep).
    stage: animatic or edit. scope: shot, moment, episode. fix: auto, image, clip, voice, edit."""
    names = {"add": "add_correction", "change": "change_correction", "remove": "remove_correction", "launch": "launch_corrections",
             "decide": "decide"}
    if action not in names:
        return content({"error": "action_unknown"})
    return await use(names[action], project=project, id=id, shot=shot, text=text, stage=stage, timecode=time_s, scope=scope,
                     fix=fix, element=element, keep_new=keep_new)


@mcp.tool()
async def studio(project: str, action: str, title: str | None = None, ratio: str | None = None, duration_s: float | None = None,
                 voice_language: str | None = None, subtitles: bool | None = None, look: str | None = None,
                 credits: str | None = None, step: str | None = None, shot: int | None = None, player: str | None = None,
                 job_action: str | None = None, job: int | None = None, mode: str | None = None, shots: list[int] | None = None,
                 ai: str | None = None):
    """action settings: title, ratio (9:16, 16:9, 1:1, 4:5), duration_s (wanted length of the whole film), voice_language, subtitles, look (none, warm, cool,
    contrast), credits. action show: open a step or a shot on the user's screen, player: play or pause.
    action queue: job_action pause_all, resume_all, cancel, first, hold, release, with the job number.
    action generators: which AI makes the clips. mode, for all projects: auto (demanding shots with the paid AI, the others free),
    local (all free) or paid. Or shots + ai for some shots only: an id from `look` > clips > available, or auto. Costs nothing by itself."""
    if action == "settings":
        return await use("project_settings", project=project, title=title, ratio=ratio, duration_s=duration_s,
                         voice_language=voice_language, subtitles=subtitles, look=look, credits=credits)
    if action == "show":
        return await use("show", project=project, step=step, shot=shot, player=player)
    if action == "generators":
        if mode:
            return await use("video_mode", project=project, mode=mode)
        return await use("video_ai", project=project, shots=shots, ai=ai)
    if action == "queue":
        return await use("queue", project=project, action=job_action, job=job)
    return content({"error": "action_unknown"})


if __name__ == "__main__":
    mcp.run()
