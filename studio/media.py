"""Everything done with FFmpeg: animatic, edit, finishing, export, frames."""
import asyncio
import json
import shutil
from pathlib import Path

from .config import Problem, quiet_process

FPS = 24
ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
          "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
LOOKS = {"none": "", "warm": "colorbalance=rs=.06:gs=.01:bs=-.06:rm=.04:bm=-.04,", "cool": "colorbalance=rs=-.05:bs=.07:bm=.04,",
         "contrast": "eq=contrast=1.12:saturation=1.1,"}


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


async def probe(path):
    raw = await execute("ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height", "-of", "json", path)
    data = json.loads(raw)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    return {"duration_s": round(float(data.get("format", {}).get("duration") or 0), 3),
            "sound": any(s.get("codec_type") == "audio" for s in data.get("streams", [])),
            "width": video and video.get("width"), "height": video and video.get("height")}


def fit(width, height):
    return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={FPS}"


def ass_time(seconds):
    return f"{int(seconds // 3600)}:{int(seconds // 60) % 60:02d}:{seconds % 60:05.2f}"


def subtitles(lines, width, height, path):
    """Large subtitles, kept away from the bottom buttons of mobile applications."""
    size = round(min(width, height) * 0.062)
    margin = round(height * (0.2 if height > width else 0.07))
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,Arial,{size},&H00FFFFFF,&H00101010,&H80000000,1,1,{max(2, size // 14)},0,2,"
            f"{width // 12},{width // 12},{margin},1\n\n[Events]\nFormat: Layer, Start, End, Style, Text\n")
    rows = []
    for start, end, text in lines:
        clean = text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")
        rows.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,{clean}\n")
    Path(path).write_text(head + "".join(rows), encoding="utf-8")


async def assemble(target, shots, size, music=None, look="none", titles=None, credits="", loud=False, work=None):
    """Join pictures or clips with voices and music.

    shots: [{"file", "still": bool, "sound": bool, "duration_s", "start", "voice": path or None, "voice_s", "dialogue"}]
    """
    width, height = size
    inputs, chains, joined = [], [], []
    total = sum(shot["duration_s"] for shot in shots)
    for index, shot in enumerate(shots):
        length = shot["duration_s"]
        inputs += (["-loop", "1", "-framerate", str(FPS), "-t", str(length)] if shot["still"] else []) + ["-i", shot["file"]]
        chains.append(f"[{index}:v]{fit(width, height)},tpad=stop_mode=clone:stop_duration={length},"
                      f"trim=duration={length},setpts=PTS-STARTPTS[v{index}]")
        joined.append(f"[v{index}]")
    chains.append(f"{''.join(joined)}concat=n={len(shots)}:v=1:a=0[film]")
    count, sounds = len(shots), []
    for index, shot in enumerate(shots):
        delay = round(shot["start"] * 1000)
        if not shot["still"] and shot.get("sound"):
            chains.append(f"[{index}:a]aresample=48000,atrim=duration={shot['duration_s']},volume=0.5,"
                          f"adelay={delay}:all=1[s{index}]")
            sounds.append(f"[s{index}]")
    voices = []
    for index, shot in enumerate(shots):
        if shot.get("voice"):
            inputs += ["-i", shot["voice"]]
            chains.append(f"[{count}:a]aresample=48000,volume=1.4,adelay={round(shot['start'] * 1000)}:all=1[p{index}]")
            voices.append((shot["start"], shot["start"] + (shot.get("voice_s") or shot["duration_s"])))
            sounds.append(f"[p{index}]")
            count += 1
    if music:
        inputs += ["-stream_loop", "-1", "-i", music]
        talking = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in voices) or "0"
        chains.append(f"[{count}:a]aresample=48000,atrim=duration={total},volume='if({talking},0.14,0.32)':eval=frame,"
                      f"afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[m]")
        sounds.append("[m]")
        count += 1
    inputs += ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=48000:cl=stereo"]
    sounds.append(f"[{count}:a]")
    level = ",loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000" if loud else ",alimiter=limit=0.95"
    chains.append(f"{''.join(sounds)}amix=inputs={len(sounds)}:normalize=0:duration=longest,atrim=duration={total}{level}[sound]")
    film = LOOKS.get(look, "")
    if titles is not None or credits:
        lines = [(s["start"], s["start"] + max(s.get("voice_s") or 0, min(s["duration_s"], 1.2)), s["dialogue"])
                 for s in shots if titles is not None and s.get("dialogue")]
        if credits:
            lines.append((max(0, total - 2.5), total, credits))
        subtitles(lines, width, height, Path(work) / "titles.ass")
        film += "ass=titles.ass,"
    chains.append(f"[film]{film}format=yuv420p[picture]")
    script = Path(work) / "graph.txt"
    script.write_text(";\n".join(chains), encoding="utf-8")
    await ffmpeg(*inputs, "-/filter_complex", script.name, "-map", "[picture]", "-map", "[sound]", "-t", str(total), *ENCODE,
                 target, cwd=work)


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
