"""Everything done with FFmpeg: animatic, edit, finishing, export, frames."""
import asyncio
import json
import re
import shutil
from pathlib import Path

from . import subtitles
from .config import Problem, quiet_process

FPS = 24
ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
          "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
LOOKS = {"none": "", "warm": "colorbalance=rs=.06:gs=.01:bs=-.06:rm=.04:bm=-.04,", "cool": "colorbalance=rs=-.05:bs=.07:bm=.04,",
         "contrast": "eq=contrast=1.12:saturation=1.1,"}


known = {}


def available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


async def execute(*command, cwd=None):
    try:
        process = await asyncio.create_subprocess_exec(*map(str, command), cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                       **quiet_process())
    except FileNotFoundError:
        raise Problem("ffmpeg_missing") from None
    try:
        output, errors = await process.communicate()
    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise
    if process.returncode:
        raise Problem("ffmpeg_failed", detail=errors.decode(errors="replace").strip()[-600:])
    return output


async def ffmpeg(*arguments, cwd=None):
    await execute("ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments, cwd=cwd)


async def version():
    """7 for « ffmpeg version 7.1 ». A version without a number is a recent one, made from the latest code."""
    if "ffmpeg" not in known:
        found = re.match(r"ffmpeg version n?(\d+)\.", (await execute("ffmpeg", "-version")).decode(errors="replace"))
        known["ffmpeg"] = int(found[1]) if found else 99
    return known["ffmpeg"]


async def probe(path):
    raw = await execute("ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height", "-of", "json", path)
    data = json.loads(raw)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    return {"duration_s": round(float(data.get("format", {}).get("duration") or 0), 3),
            "sound": any(s.get("codec_type") == "audio" for s in data.get("streams", [])),
            "width": video and video.get("width"), "height": video and video.get("height")}


async def sound_of(path):
    """The sound of any file, as the recognition wants it: 16 kHz, one channel."""
    return await execute("ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-")


async def pictures_in(path):
    """How many pictures in a clip, and how many each second."""
    raw = json.loads(await execute("ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                                   "stream=nb_read_packets,avg_frame_rate", "-of", "json", path))["streams"][0]
    top, _, bottom = raw["avg_frame_rate"].partition("/")
    return int(raw["nb_read_packets"]), int(top) / int(bottom or 1)


async def glue(parts, sound_from, target):
    """Pieces of the same clip, end to end, with the sound of the original."""
    plan = Path(target).with_name("parts.txt")
    plan.write_text("".join(f"file '{Path(part).name}'\n" for part in parts), encoding="utf-8")
    await ffmpeg("-f", "concat", "-i", plan.name, "-i", sound_from, "-map", "0:v:0", "-map", "1:a:0?", *ENCODE, "-crf", "16", target,
                 cwd=plan.parent)


def fit(width, height):
    return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={FPS}"


async def one_after_the_other(parts, target, gap):
    """Join sounds. Returns the [start, end] of each one."""
    times, now = [], 0.0
    for part in parts:
        length = (await probe(part))["duration_s"]
        times.append([round(now, 3), round(now + length, 3)])
        now += length + gap
    inputs = [value for part in parts for value in ("-i", part)]
    last = len(parts) - 1
    chains = [f"[{i}:a]{'' if i == last else f'apad=pad_dur={gap},'}asetpts=PTS-STARTPTS[a{i}]" for i in range(len(parts))]
    chains.append(f"{''.join(f'[a{i}]' for i in range(len(parts)))}concat=n={len(parts)}:v=0:a=1[out]")
    await ffmpeg(*inputs, "-filter_complex", ";".join(chains), "-map", "[out]", target)
    return times


def join_length(shots, index):
    """Seconds of the transition between a shot and the one before. 0: a plain cut."""
    if shots[index].get("join", "cut") == "cut" or not index and shots[index]["join"] == "dissolve":
        return 0
    near = [shots[index]["duration_s"], *([shots[index - 1]["duration_s"]] if index else [])]
    return round(min(0.5, *(length / 3 for length in near)) * FPS) / FPS


def picture_chains(shots, width, height):
    """Cut each shot, then join them: plain cuts together, a dissolve over the beginning of a shot, or through black."""
    chains, groups = [], []
    for index, shot in enumerate(shots):
        length, begin, after = shot["duration_s"], shot.get("from_s") or 0, shots[index + 1]["join"] if index + 1 < len(shots) else None
        turn, following = join_length(shots, index), join_length(shots, index + 1) if after else 0
        shown = length + (following if after == "dissolve" else 0)               # it goes on under the next one
        effects = f",fade=t=in:st=0:d={turn}" if shot["join"] == "black" and turn else ""
        if after == "black" and following:
            effects += f",fade=t=out:st={length - following:.3f}:d={following}"
        chains.append(f"[{index}:v]{fit(width, height)},tpad=stop_mode=clone:stop_duration={begin + shown},trim=start={begin}:"
                      f"duration={shown},setpts=PTS-STARTPTS{effects},format=yuv420p,fps={FPS}[v{index}]")
        if index and shot["join"] == "dissolve" and turn:
            groups.append([index])
        elif groups:
            groups[-1].append(index)
        else:
            groups.append([index])
    for number, group in enumerate(groups):
        names = "".join(f"[v{index}]" for index in group)
        chains.append(f"{names}concat=n={len(group)}:v=1:a=0,fps={FPS}[g{number}]")
    film = "g0"
    for number, group in enumerate(groups[1:], 1):
        chains.append(f"[{film}][g{number}]xfade=transition=fade:duration={join_length(shots, group[0])}:offset={shots[group[0]]['start']},"
                      f"fps={FPS}[x{number}]")
        film = f"x{number}"
    return chains, film


async def assemble(target, shots, size, music=None, music_volume=0.32, sounds=(), look="none", titles=None, credits="", loud=False,
                   work=None):
    """Join pictures or clips with voices, added sounds and music.

    shots: [{"file", "still", "duration_s", "start", "from_s", "join", "sound_volume", "voice", "voice_volume", "voice_s", "speaks",
    "captions"}], sounds: [{"file", "start", "volume"}]
    """
    width, height = size
    inputs, total = [], sum(shot["duration_s"] for shot in shots)
    for shot in shots:
        still = ["-loop", "1", "-framerate", str(FPS), "-t", str(shot["duration_s"] + 1)] if shot["still"] else []
        inputs += [*still, "-i", shot["file"]]
    chains, film_name = picture_chains(shots, width, height)
    count, heard, talking = len(shots), [], []

    def add(source, start, chain):
        name = f"[s{len(heard)}]"
        chains.append(f"[{source}:a]aresample=48000,aformat=channel_layouts=stereo,{chain}adelay={round(start * 1000)}:all=1{name}")
        heard.append(name)

    for index, shot in enumerate(shots):
        if shot["sound_volume"]:
            length = shot["duration_s"]
            add(index, shot["start"], f"atrim=start={shot.get('from_s') or 0}:duration={length},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,"
                f"afade=t=out:st={max(0, length - 0.02):.3f}:d=0.02,volume={shot['sound_volume']:.3f},")
            if shot["speaks"]:
                talking.append((shot["start"], shot["start"] + length))
    for shot in shots:
        if shot["voice"] and shot["voice_volume"]:
            inputs += ["-i", shot["voice"]]
            add(count, shot["start"], f"volume={shot['voice_volume']:.3f},")
            talking.append((shot["start"], shot["start"] + (shot.get("voice_s") or shot["duration_s"])))
            count += 1
    for sound in sounds:
        inputs += ["-i", sound["file"]]
        add(count, sound["start"], f"volume={sound['volume']:.3f},")
        count += 1
    if music and music_volume:
        inputs += ["-stream_loop", "-1", "-i", music]
        during = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in talking) or "0"
        add(count, 0, f"atrim=duration={total},volume='if({during},{music_volume * 0.44:.3f},{music_volume:.3f})':eval=frame,"
            f"afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5,")
        count += 1
    inputs += ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=48000:cl=stereo"]
    heard.append(f"[{count}:a]")
    level = ",loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000" if loud else ",alimiter=limit=0.95"
    chains.append(f"{''.join(heard)}amix=inputs={len(heard)}:normalize=0:duration=longest,atrim=duration={total}{level}[sound]")
    film = LOOKS.get(look, "")
    if titles is not None or credits:
        lines = [caption for shot in shots if titles is not None for caption in shot.get("captions", [])]
        if credits:
            lines.append((max(0, total - 2.5), total, credits))
        subtitles.write(lines, size, Path(work) / "titles.ass")
        film += "ass=titles.ass,"
    chains.append(f"[{film_name}]{film}format=yuv420p[picture]")
    script = Path(work) / "graph.txt"
    script.write_text(";\n".join(chains), encoding="utf-8")
    quality = ["-preset", "medium", "-crf", "17"] if loud else []              # the last word wins: better for the final film
    given = ["-/filter_complex"] if await version() >= 7 else ["-filter_complex_script"]        # the older FFmpeg of some Linux systems
    await ffmpeg(*inputs, *given, script.name, "-map", "[picture]", "-map", "[sound]", "-t", str(total), *ENCODE, *quality,
                 target, cwd=work)


async def letters_alone(captions, size, total, target, work):
    """The subtitles on a transparent picture, to put above any film."""
    subtitles.write(captions, size, Path(work) / "subtitles.ass")
    await ffmpeg("-f", "lavfi", "-i", f"color=c=black@0:s={size[0]}x{size[1]}:r={FPS}:d={total},format=yuva444p10le", "-vf",
                 "ass=subtitles.ass:alpha=1", "-t", total, "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le", target, cwd=work)


async def export(source, target, preset):
    if preset == "web":
        await ffmpeg("-i", source, "-vf", "scale='trunc(iw*2/3/2)*2':-2", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", target)
    else:
        await ffmpeg("-i", source, "-c", "copy", "-movflags", "+faststart", target)


async def frame(source, target, seconds=0.0):
    length = (await probe(source))["duration_s"]
    await ffmpeg("-ss", f"{max(0, min(seconds, length - 0.1)):.3f}", "-i", source, "-frames:v", "1", target)


async def clean_picture(source, target):
    """Any picture given by the user becomes a plain PNG (or the call fails)."""
    await ffmpeg("-i", source, "-frames:v", "1", "-vf", "scale='min(2048,iw)':-2", target)
