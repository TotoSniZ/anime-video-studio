"""The edit, given to a professional editing program: separate files, and a timeline that DaVinci Resolve and Premiere Pro can open.

The timeline is written in the Final Cut Pro 7 XML format (xmeml), that both programs import.
"""
import shutil
import xml.etree.ElementTree as Tree
from urllib.parse import quote

from . import media, subtitles
from .project import slug

PICTURE = ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
README = """STUDIO

Français
1. DaVinci Resolve : Fichier > Importer > Timeline, puis film.xml. Premiere Pro : Fichier > Importer, puis film.xml.
2. Si les fichiers ne sont pas trouvés, indiquez le dossier « media ».
3. Les sous-titres sont sur leur propre piste, au-dessus des plans : lettres blanches à contour noir, fond transparent (media/subtitles.mov).
   Pour changer leur texte : subtitles.srt, ou subtitles.ass, le format des fansubs (Aegisub). À refaire dans votre logiciel : l'ambiance de couleur, le texte de fin, et la baisse de la
   musique pendant les voix.

English
1. DaVinci Resolve: File > Import > Timeline, then film.xml. Premiere Pro: File > Import, then film.xml.
2. If the files are not found, choose the "media" folder.
3. The subtitles are on their own track, above the shots: white letters with a black edge, transparent background (media/subtitles.mov).
   To change their text: subtitles.srt, or subtitles.ass, the format of the fansubs (Aegisub). To do again in your program: the colour look, the end text, and the music going down under the voices.
"""


def frames(seconds):
    return round(seconds * media.FPS)


def node(parent, name, text=None, **attributes):
    found = Tree.SubElement(parent, name, attributes)
    if text is not None:
        found.text = str(text)
    return found


def rate(parent):
    found = node(parent, "rate")
    node(found, "timebase", media.FPS)
    node(found, "ntsc", "FALSE")


def address(path):
    text = path.resolve().as_posix()
    return "file://localhost" + quote(text if text.startswith("/") else f"/{text}")


class Timeline:
    def __init__(self, title, size, total):
        self.size, self.known, self.count = size, set(), 0
        self.root = Tree.Element("xmeml", version="4")
        film = node(self.root, "sequence", id="film")
        node(film, "name", title)
        node(film, "duration", frames(total))
        rate(film)
        code = node(film, "timecode")
        rate(code)
        node(code, "string", "00:00:00:00")
        node(code, "frame", 0)
        node(code, "displayformat", "NDF")
        content = node(film, "media")
        self.video, self.audio = node(content, "video"), node(content, "audio")
        self.picture_format(node(self.video, "format"))
        node(self.audio, "numOutputChannels", 2)
        self.sound_format(node(self.audio, "format"))

    def picture_format(self, parent):
        found = node(parent, "samplecharacteristics")
        rate(found)
        node(found, "width", self.size[0])
        node(found, "height", self.size[1])
        node(found, "anamorphic", "FALSE")
        node(found, "pixelaspectratio", "square")
        node(found, "fielddominance", "none")

    def sound_format(self, parent):
        found = node(parent, "samplecharacteristics")
        node(found, "depth", 16)
        node(found, "samplerate", 48000)

    def file(self, parent, path, length, picture, sound):
        name = f"file-{path.stem}"
        found = node(parent, "file", id=name)
        if name in self.known:
            return
        self.known.add(name)
        node(found, "name", path.name)
        node(found, "pathurl", address(path))
        rate(found)
        node(found, "duration", frames(length))
        inside = node(found, "media")
        if picture:
            self.picture_format(node(inside, "video"))
        if sound:
            channel = node(inside, "audio")
            self.sound_format(channel)
            node(channel, "channelcount", 2)

    def item(self, track, path, length, start, end, begin, picture, sound, channel=None, shown=None):
        """start, end: in the film. begin: in the file. shown: what is written when a transition covers an edge."""
        self.count += 1
        found = node(track, "clipitem", id=f"item-{self.count}")
        node(found, "name", path.stem)
        node(found, "enabled", "TRUE")
        node(found, "duration", frames(length))
        rate(found)
        first, last = shown or (frames(start), frames(end))
        node(found, "start", first)
        node(found, "end", last)
        node(found, "in", frames(begin))
        node(found, "out", frames(begin) + frames(end) - frames(start))
        self.file(found, path, length, picture, sound)
        source = node(found, "sourcetrack")
        node(source, "mediatype", "audio" if channel else "video")
        node(source, "trackindex", channel or 1)
        return found

    def turn(self, track, start, end, side):
        found = node(track, "transitionitem")
        node(found, "start", frames(start))
        node(found, "end", frames(end))
        node(found, "alignment", side)
        rate(found)
        effect = node(found, "effect")
        for name, value in (("name", "Cross Dissolve"), ("effectid", "Cross Dissolve"), ("effectcategory", "Dissolve"),
                            ("effecttype", "transition"), ("mediatype", "video")):
            node(effect, name, value)

    def sounds(self, pieces, picture=False):
        """One row for the sounds that do not overlap, another row for the others. Stereo: two tracks for each row."""
        rows = []
        for piece in sorted(pieces, key=lambda one: one["start"]):
            row = next((row for row in rows if row[-1]["end"] <= piece["start"] + 1e-6), None)
            row.append(piece) if row else rows.append([piece])
        for row in rows:
            tracks = [node(self.audio, "track") for _ in range(2)]
            for piece in row:
                items = [self.item(track, piece["file"], piece["length"], piece["start"], piece["end"], piece.get("from", 0), picture, True,
                                   channel) for channel, track in enumerate(tracks, 1)]
                for item in items:
                    self.volume(item, piece["volume"])
            for channel, track in enumerate(tracks, 1):
                node(track, "outputchannelindex", channel)

    @staticmethod
    def volume(item, value):
        effect = node(node(item, "filter"), "effect")
        for name, text in (("name", "Audio Levels"), ("effectid", "audiolevels"), ("effectcategory", "audiolevels"),
                           ("effecttype", "audiolevels"), ("mediatype", "audio")):
            node(effect, name, text)
        level = node(effect, "parameter")
        for name, text in (("parameterid", "level"), ("name", "Level"), ("valuemin", 0), ("valuemax", 3.98107), ("value", round(min(value, 3.98), 4))):
            node(level, name, text)

    def write(self, path):
        Tree.indent(self.root)
        text = Tree.tostring(self.root, encoding="unicode")
        path.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n{text}\n', encoding="utf-8")


def srt_time(seconds):
    whole = round(seconds * 1000)
    return f"{whole // 3_600_000:02d}:{whole // 60_000 % 60:02d}:{whole // 1000 % 60:02d},{whole % 1000:03d}"


def new_folder(project):
    base, number = project.folder / "episodes/01/renders", 1
    while (folder := base / f"handoff-v{number}").exists():
        number += 1
    (folder / "media").mkdir(parents=True)
    return folder


async def build(project, shots, sounds, music, music_volume, job):
    folder = new_folder(project)
    try:
        return await fill(folder, project, shots, sounds, music, music_volume, job)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)              # half a folder would only mislead
        raise


async def fill(folder, project, shots, sounds, music, music_volume, job):
    size, total = project.size(final=True), sum(shot["duration_s"] for shot in shots)
    film, place = Timeline(project.state["title"], size, total), folder / "media"
    track, clips, voices, others = node(film.video, "track"), [], [], []
    turns = [media.join_length(shots, index) for index in range(len(shots))] + [0]
    joins = [shot["join"] if turn else "cut" for shot, turn in zip(shots, turns)] + ["cut"]
    for index, shot in enumerate(shots):
        start, end, begin = shot["start"], shot["start"] + shot["duration_s"], shot["from_s"]
        under = turns[index + 1] if joins[index + 1] == "dissolve" else 0              # goes on under the next shot
        wanted = begin + shot["duration_s"] + under
        details = await media.probe(shot["file"])
        length, path = max(details["duration_s"], wanted), place / f"shot-{shot['shot']:02d}.mov"
        sound = ["-af", f"aresample=48000,apad=whole_dur={length:.3f}"] if details["sound"] else []
        await media.ffmpeg("-i", shot["file"], "-vf", f"{media.fit(*size)},tpad=stop_mode=clone:stop_duration={max(0, wanted - details['duration_s']) + 0.1:.3f}",
                           "-t", f"{length:.3f}", *sound, *PICTURE, path)
        if joins[index] == "dissolve":
            film.turn(track, start, start + turns[index], "start")
        elif joins[index] == "black":
            film.turn(track, start, start + turns[index], "start-black")
        film.item(track, path, length, start, end + under, begin, True, details["sound"],
                  shown=(frames(start) if joins[index] == "cut" else -1, frames(end) if joins[index + 1] == "cut" else -1))
        if joins[index + 1] == "black":
            film.turn(track, end - turns[index + 1], end, "end-black")
        if shot["sound_volume"]:
            clips.append({"file": path, "length": length, "start": start, "end": end, "from": begin, "volume": shot["sound_volume"]})
        if shot["voice"]:
            voices.append(await sound_file(shot["voice"], place / f"voice-{shot['shot']:02d}.wav", start, total, shot["voice_volume"]))
        await job.progress(0.2 + 0.7 * (index + 1) / len(shots))
    for number, sound in enumerate(sounds, 1):
        path = place / f"sound-{number:02d}-{slug(sound['name'])}.wav"
        others.append(await sound_file(sound["file"], path, sound["start"], total, sound["volume"]))
    film.sounds(clips, picture=True)
    film.sounds([piece for piece in voices if piece])
    film.sounds([piece for piece in others if piece])
    if music:
        path = place / "music.wav"
        await media.ffmpeg("-stream_loop", "-1", "-i", music, "-t", total, "-af", f"afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5",
                           "-ar", "48000", "-ac", "2", path)
        film.sounds([{"file": path, "length": total, "start": 0, "end": total, "volume": music_volume}])
    captions = [caption for shot in shots for caption in shot["captions"]]
    if captions:
        path = place / "subtitles.mov"
        await media.letters_alone(captions, size, total, path, job.folder)
        film.item(node(film.video, "track"), path, total, 0, total, 0, True, False)
    film.write(folder / "film.xml")
    (folder / "subtitles.srt").write_text("\n".join(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n" for n, (a, b, text) in
                                                    enumerate(captions, 1)), encoding="utf-8")
    if captions:
        subtitles.write(captions, size, folder / "subtitles.ass")
    (folder / "READ-ME.txt").write_text(README, encoding="utf-8")
    return folder / "film.xml"


async def sound_file(source, target, start, total, volume):
    if start >= total:
        return None
    await media.ffmpeg("-i", source, "-ar", "48000", "-ac", "2", target)
    length = (await media.probe(target))["duration_s"]
    return {"file": target, "length": length, "start": start, "end": min(total, start + length), "volume": volume}
