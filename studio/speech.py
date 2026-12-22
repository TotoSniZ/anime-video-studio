"""Speech recognition on this computer (Whisper), and the short commands of the player."""
import difflib
import importlib.util
import io
import os
import re
import sys
import threading
import time
import unicodedata
import wave
from pathlib import Path

from .ais import settings
from .subtitles import sharpen

NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9,
           "dix": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
N = r"(?:\d+|" + "|".join(NUMBERS) + ")"
POLITE = {"fr": r"(?:euh|vas y|alors|bon|ok|okay|allez|claude|stp|s il te plait|s il vous plait|merci|voila|la|maintenant)",
          "en": r"(?:um|uh|so|ok|okay|claude|please|thanks|thank you|now|hey|right)"}
COMMANDS = {
    "fr": [("fix_all", r"corrige(?:z|r)?(?: moi)? (?:tout|tous|toutes)(?: ca| cela)?|(?:lance|applique|fais)(?:z|r)?(?: toutes)? les corrections"),
           ("next_shot", r"(?:le )?plan suivant|(?:passe|va) au (?:plan )?suivant"),
           ("previous_shot", r"(?:le )?plan precedent|(?:reviens|retourne|va) au (?:plan )?precedent"),
           ("shot", rf"(?:(?:va|vas|retourne|reviens|passe|montre)(?: moi)? (?:au |le )?)?plan {N}"),
           ("pause", r"pauses?|poses?|(?:mets|met|fais)(?: en| une| sur)? pause|stop|stoppe|arrete(?: toi| ca| la video)?|attends?"),
           ("back", rf"recule(?:z|r)?(?: un peu| encore)?(?: (?:de |d )?{N}(?: secondes?)?)?|recul|reviens(?: un peu)?(?: en arriere)?"
                    rf"|(?:retour|en|retourne en) arriere(?: (?:de |d )?{N}(?: secondes?)?)?"),
           ("forward", rf"avance(?:z|r)?(?: un peu| encore)?(?: (?:de |d )?{N}(?: secondes?)?)?"),
           ("replay", r"(?:rejoue|relance|repasse|remets)(?: le plan| ce plan| ca| la video)?|depuis le debut|recommence"),
           ("play", r"lance(?:z|r)?(?: la)?(?: video| lecture)?|joue(?: la video)?|lecture|play|demarre(?: la video)?|vas y|c est parti"
                    r"|continue(?:z|r)?|reprends?|poursuis|on continue|la suite"),
           ("undo", r"annule(?:r|z)?(?: ca| la remarque| la derniere remarque)?|oublie(?: ca)?")],
    "en": [("fix_all", r"(?:fix|correct) (?:everything|all|them all|it all|all of it)|(?:launch|run|apply|start) (?:all )?(?:the )?(?:corrections|fixes)"),
           ("next_shot", r"next(?: shot)?|(?:go to|skip to) the next(?: shot)?"),
           ("previous_shot", r"previous(?: shot)?|(?:go )?(?:back )?to the previous(?: shot)?"),
           ("shot", rf"(?:(?:go|jump|go back)(?: to)? |show(?: me)? )?shot (?:number )?{N}"),
           ("pause", r"pause(?: it| the video)?|paws|stop(?: it| the video)?|hold on|wait|freeze"),
           ("back", rf"(?:go |step |a bit )?back(?: up)?(?: a (?:bit|little))?(?: {N}(?: seconds?)?)?|rewind(?: {N}(?: seconds?)?)?"),
           ("forward", rf"(?:go )?forward(?: a (?:bit|little))?(?: {N}(?: seconds?)?)?|skip(?: ahead)?(?: {N}(?: seconds?)?)?"),
           ("replay", r"replay(?: it| the shot| this shot)?|play (?:it )?again|from the (?:start|beginning)|start over"),
           ("play", r"play(?: it| the video)?|start(?: it| the video)?|go|continue|resume|carry on|keep going|go on|roll it"),
           ("undo", r"undo(?: that| it)?|cancel(?: that| the remark| the last remark)?|forget it|never mind")]}


def plain(text):
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def command(text, language="fr"):
    """A command only if the whole sentence is one. « arrête le vent » stays a remark."""
    words = plain(text)
    order = [language] + [other for other in COMMANDS if other != language]
    for lang in order:
        polite = POLITE[lang]
        core = re.sub(rf"^(?:{polite} )+|(?: {polite})+$", "", words)
        for candidate in dict.fromkeys((words, core)):
            for name, pattern in COMMANDS[lang]:
                found = re.fullmatch(pattern, candidate)
                if found:
                    last = [w for w in candidate.split() if w.isdigit() or w in NUMBERS and (name == "shot" or w not in ("un", "une"))]
                    number = last[-1] if last else None
                    return {"name": name, **({"n": NUMBERS.get(number) or int(number)} if number else {})}
    return None


def is_film(text, dialogues):
    """The microphone heard the film itself."""
    said = plain(text)
    return bool(said) and any(difflib.SequenceMatcher(None, said, plain(line)).ratio() > 0.7 or
                              (len(said) > 8 and said in plain(line)) for line in dialogues if line)


# --- Whisper -----------------------------------------------------------------------------------
class Recognizer:
    """Two models: a small fast one for commands, a better one for remarks."""

    def __init__(self):
        self.models, self.lock = {}, threading.Lock()

    def installed(self):
        return importlib.util.find_spec("faster_whisper") is not None

    def status(self):
        if not self.installed():
            return {"ready": False, "reason": "not_installed"}
        return {"ready": True, "loaded": sorted(self.models)}

    @staticmethod
    def cached(name):
        from faster_whisper.utils import download_model
        try:
            return bool(download_model(name, local_files_only=True))
        except Exception:
            return False

    def names(self):
        choice = settings().get("dictation", {})
        good = choice.get("model") or next((n for n in ("large-v3-turbo", "small") if self.cached(n)), "small")
        return {"fast": choice.get("fast_model", "base"), "good": good}

    def load(self, role):
        with self.lock:
            if role in self.models:
                return self.models[role]
            self.nvidia_folders()
            import numpy
            from faster_whisper import WhisperModel
            name = self.names()[role]
            # The graphics card is left to the picture AIs unless the user asks otherwise.
            device = settings().get("dictation", {}).get("device", "cpu")
            model = WhisperModel(name, device=device, compute_type="int8_float16" if device == "cuda" else "int8",
                                 cpu_threads=min(8, os.cpu_count() or 4), local_files_only=self.cached(name))
            list(model.transcribe(numpy.zeros(16000, dtype="float32"), language="fr")[0])
            self.models[role] = model
            return model

    @staticmethod
    def nvidia_folders():
        """Libraries of the graphics card, when the pip packages of NVIDIA are installed."""
        if sys.platform != "win32":
            return
        for base in Path(sys.prefix, "Lib/site-packages/nvidia").glob("*/bin"):
            os.add_dll_directory(str(base))
            os.environ["PATH"] = f"{base}{os.pathsep}{os.environ['PATH']}"

    @staticmethod
    def samples(raw):
        import numpy
        with wave.open(io.BytesIO(raw)) as sound:
            if sound.getframerate() != 16000 or sound.getnchannels() != 1 or sound.getsampwidth() != 2:
                raise ValueError("16 kHz mono expected")
            return numpy.frombuffer(sound.readframes(sound.getnframes()), dtype="<i2").astype("float32") / 32768

    def transcribe(self, role, samples, language):
        started = time.perf_counter()
        segments, _ = self.load(role).transcribe(samples, language=language, beam_size=1, condition_on_previous_text=False,
                                                 initial_prompt=HINTS.get(language), without_timestamps=True)
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.7).strip()
        return text, round(time.perf_counter() - started, 3)

    def can_listen(self):
        """Only with a model already on this computer: nothing is downloaded for the subtitles."""
        return self.installed() and any(self.cached(name) for name in self.names().values())

    def moments(self, raw, language):
        """[(start, end, word)] of a sound, given by `media.sound_of`."""
        import numpy
        names = self.names()
        role = "good" if self.cached(names["good"]) else "fast"
        samples = numpy.frombuffer(raw, dtype="<i2").astype("float32") / 32768
        segments, _ = self.load(role).transcribe(samples, language=language, beam_size=5, condition_on_previous_text=False,
                                                 word_timestamps=True)
        return sharpen([(float(w.start), float(w.end), w.word) for s in segments for w in s.words or []], samples, 16000)

    def hear(self, raw, language, only_command=False, dialogues=()):
        """A short sentence is first tried as a command; anything else is written down carefully."""
        samples = self.samples(raw)
        result = {"text": "", "command": None, "film": False, "seconds": 0}
        if len(samples) < 16000 * 4:
            result["text"], result["seconds"] = self.transcribe("fast", samples, language)
            if is_film(result["text"], dialogues):
                return {**result, "film": True}
            result["command"] = command(result["text"], language)
        if result["command"] or only_command:
            return result
        text, seconds = self.transcribe("good", samples, language)
        return {"text": text, "command": command(text, language), "film": is_film(text, dialogues),
                "seconds": round(result["seconds"] + seconds, 3)}


HINTS = {"fr": "Lance, pause, recule, continue, corrige tout, plan suivant.",
         "en": "Play, pause, back, continue, fix everything, next shot."}
recognizer = Recognizer()
