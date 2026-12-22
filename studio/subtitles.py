"""Subtitles in the way of anime fans: white letters, each with its black edge, nothing behind them, at the moment they are said."""
import difflib
import unicodedata
from pathlib import Path

EARLY_S, LATE_S, LEAST_S = 0.05, 0.3, 0.9                   # shown a little before, kept a little after
FONT = "Trebuchet MS"


def room(size):
    """How many letters on the screen at once: two lines."""
    return 80 if size[0] > size[1] else 46


def cut(text, most):
    """A long line becomes several subtitles, cut at the punctuation when possible."""
    words = text.split()
    text = " ".join(words)
    if len(text) <= most or len(words) < 2:
        return [text] if text else []
    best, position = None, 0
    for index in range(1, len(words)):
        position += len(words[index - 1]) + 1
        if not any(letter.isalnum() for letter in words[index]):          # « Non ! » stays together
            continue
        before = words[index - 1]
        better = 0.4 if before[-1] in ".!?…" else 0.3 if before[-1] in ",;:" else -0.1 if len(before) < 4 else 0       # not after « le »
        cost = abs(position - len(text) / 2) - len(text) * better
        if best is None or cost < best[0]:
            best = cost, index
    if best is None:
        return [text]
    return cut(" ".join(words[:best[1]]), most) + cut(" ".join(words[best[1]:]), most)


def letters(text):
    return [c for c in unicodedata.normalize("NFKD", text.lower()) if c.isalnum()]


def follow(words, heard):
    """When each written word is said. heard: [(start, end, text)] from the recognition, which may contain mistakes.

    The written text always wins; the recognition only gives the moments. None if what is said has little to do with it.
    """
    said, moments = [], []
    for start, end, text in heard:
        found = letters(text)
        said += found
        moments += [(start + (end - start) * i / len(found), start + (end - start) * (i + 1) / len(found)) for i in range(len(found))]
    written = [(letter, index) for index, word in enumerate(words) for letter in letters(word)]
    if not written or not said:
        return None
    spans, matched = [None] * len(words), 0
    for block in difflib.SequenceMatcher(None, [letter for letter, _ in written], said, autojunk=False).get_matching_blocks():
        matched += block.size
        for step in range(block.size):
            index, (start, end) = written[block.a + step][1], moments[block.b + step]
            spans[index] = [min(start, (spans[index] or [start])[0]), end]
    if matched < 0.5 * len(written):
        return None
    for index, word in enumerate(words):                                   # a « ! » alone takes no time
        if index and spans[index - 1] and not letters(word):
            spans[index] = [spans[index - 1][1]] * 2
    index = 0
    while index < len(words):                                              # words not recognised: between their neighbours
        if spans[index]:
            index += 1
            continue
        last = index
        while last < len(words) and not spans[last]:
            last += 1
        begin = spans[index - 1][1] if index else heard[0][0]
        end = max(begin, spans[last][0] if last < len(words) else heard[-1][1])
        for step in range(index, last):
            spans[step] = [begin + (end - begin) * (step - index) / (last - index), begin + (end - begin) * (step + 1 - index) / (last - index)]
        index = last
    return [[round(start, 3), round(end, 3)] for start, end in spans]


def sharpen(heard, samples, rate):
    """The recognition often starts a word too early, in the silence before it: the sound itself tells better."""
    import numpy
    step = rate // 50
    count = len(samples) // step
    if not count:
        return heard
    loud = numpy.sqrt((samples[:count * step].reshape(count, step) ** 2).mean(axis=1))
    loud = loud > max(0.004, float(numpy.percentile(loud, 95)) * 0.06)
    found = []
    for start, end, text in heard:
        first, last = int(start * 50), min(count, max(int(start * 50) + 1, round(end * 50)))
        inside = numpy.flatnonzero(loud[first:last])
        if len(inside):
            start, end = max(start, (first + int(inside[0])) / 50), min(end, (first + int(inside[-1]) + 1) / 50)
        found.append((start, max(start, end), text))
    return found


def tidy(captions, total):
    """A little margin around each subtitle, never two at once."""
    found = []
    for index, (start, end, text) in enumerate(captions):
        begin = max(0, start - EARLY_S)
        stop = max(end + LATE_S, begin + LEAST_S)
        if index + 1 < len(captions):
            stop = min(stop, max(captions[index + 1][0] - EARLY_S, begin + 0.1))
        if begin < total - 0.05:
            found.append([round(begin, 3), round(min(stop, total), 3), text])
    return found


def moment(seconds):
    hundredths = round(seconds * 100)
    return f"{hundredths // 360000}:{hundredths // 6000 % 60:02d}:{hundredths // 100 % 60:02d}.{hundredths % 100:02d}"


def write(captions, size, path):
    """An .ass file, the format of the fans. On a tall film, away from the buttons of mobile applications."""
    width, height = size
    letter = round(min(width, height) * 0.066)
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,{FONT},{letter},&H00FFFFFF,&H00000000,&HFF000000,-1,1,{max(2, letter * 0.075):.1f},0,2,"
            f"{width // 14},{width // 14},{round(height * (0.2 if height > width else 0.06))},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Text\n")
    rows = []
    for start, end, text in captions:
        clean = text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")
        rows.append(f"Dialogue: 0,{moment(start)},{moment(end)},Default,{clean}\n")
    Path(path).write_text(head + "".join(rows), encoding="utf-8")
