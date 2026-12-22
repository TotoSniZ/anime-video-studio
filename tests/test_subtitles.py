"""The subtitles: cut, placed on the voice, drawn without any background."""
import asyncio
import tempfile
import unittest
from pathlib import Path

from studio import media, subtitles


class Subtitles(unittest.TestCase):
    def test_long_lines_are_cut_at_the_punctuation(self):
        text = "Je t'attends ici depuis si longtemps ! Maintenant, montre-moi enfin ce que tu sais faire."
        pieces = subtitles.cut(text, 46)
        self.assertEqual(" ".join(pieces), text)
        self.assertEqual(pieces[0], "Je t'attends ici depuis si longtemps !")
        self.assertTrue(all(len(piece) <= 46 for piece in pieces))
        self.assertEqual(subtitles.cut("Viens.", 46), ["Viens."])

    def test_moments_follow_the_voice_not_its_spelling(self):
        words = "Tu es en retard , Kaen .".split()
        heard = [(1, 1.2, " Tu"), (1.2, 1.4, " es"), (1.4, 1.6, " en"), (1.6, 2.2, " retard,"), (3, 3.5, " Kaïn.")]
        spans = subtitles.follow(words, heard)
        self.assertEqual(spans[0], [1, 1.2])
        self.assertEqual(spans[3][1], 2.2)
        self.assertGreaterEqual(spans[5][0], 3)
        self.assertEqual(sorted(spans), spans)
        self.assertIsNone(subtitles.follow(words, [(0, 1, " Bonjour"), (1, 2, " monsieur")]))
        self.assertIsNone(subtitles.follow(words, []))

    def test_never_two_at_once(self):
        found = subtitles.tidy([[0, 1, "a"], [1.1, 1.2, "b"], [1.6, 2, "c"], [9, 10, "d"]], 3)
        self.assertEqual([text for *_, text in found], ["a", "b", "c"])
        self.assertTrue(all(one[1] <= two[0] for one, two in zip(found, found[1:])))
        self.assertLessEqual(found[-1][1], 3)

    def test_only_letters(self):
        async def draw(folder):
            await media.letters_alone([[0, 1, "Viens."]], (320, 240), 0.5, folder / "s.mov", folder)
            return await media.execute("ffmpeg", "-v", "error", "-i", folder / "s.mov", "-frames:v", "1", "-pix_fmt", "rgba", "-f", "rawvideo", "-")
        with tempfile.TemporaryDirectory() as folder:
            raw = asyncio.run(draw(Path(folder)))
        dots = [raw[i:i + 4] for i in range(0, len(raw), 4)]
        solid = [dot for dot in dots if dot[3] > 240]
        self.assertGreater(sum(dot[3] < 5 for dot in dots), len(dots) * 0.9)             # transparent nearly everywhere
        self.assertTrue(any(min(dot[:3]) > 240 for dot in solid) and any(max(dot[:3]) < 16 for dot in solid))


if __name__ == "__main__":
    unittest.main()
