"""A tiny drawing tool, without any library, for the simulator's pictures."""
import hashlib
import struct
import zlib


class Canvas:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.rows = [bytearray(width * 3) for _ in range(height)]

    def span(self, y, left, right, color):
        left, right = max(0, int(left)), min(self.width, int(right))
        if 0 <= y < self.height and right > left:
            self.rows[y][left * 3:right * 3] = bytes(color) * (right - left)

    def gradient(self, top, bottom):
        for y in range(self.height):
            part = y / self.height
            self.span(y, 0, self.width, [int(a + (b - a) * part) for a, b in zip(top, bottom)])

    def ellipse(self, cx, cy, rx, ry, color):
        for y in range(int(cy - ry), int(cy + ry) + 1):
            inside = 1 - ((y - cy) / ry) ** 2
            if inside > 0:
                half = rx * inside ** 0.5
                self.span(y, cx - half, cx + half, color)

    def polygon(self, points, color):
        for y in range(int(min(p[1] for p in points)), int(max(p[1] for p in points)) + 1):
            cuts = []
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                if (y1 <= y) != (y2 <= y):
                    cuts.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            cuts.sort()
            for left, right in zip(cuts[::2], cuts[1::2]):
                self.span(y, left, right, color)

    def png(self):
        raw = b"".join(b"\0" + bytes(row) for row in self.rows)

        def chunk(name, data):
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


SKIES = [((36, 52, 92), (72, 96, 146)), ((94, 44, 56), (150, 78, 82)), ((26, 72, 84), (54, 118, 124)),
         ((48, 38, 84), (92, 74, 132)), ((84, 58, 40), (168, 118, 72))]
CLOTHES = [(228, 88, 46), (236, 238, 242), (86, 170, 255), (255, 205, 72), (150, 110, 220), (80, 192, 140)]


def number(text):
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def scene(width, height, place, people, seed):
    """Mountains, a moon and one figure for each character: the same name gives the same colour."""
    canvas = Canvas(width, height)
    sky = SKIES[number(place) % len(SKIES)]
    canvas.gradient(*sky)
    chance = number(f"{place}{seed}")
    short = min(width, height)
    canvas.ellipse(width * (0.25 + chance % 50 / 100), height * 0.17, short * 0.09, short * 0.09, (243, 236, 212))
    hills = tuple(int(c * 0.72) for c in sky[1])
    for index in range(4):
        x = width * (index / 3 - 0.05 + (chance >> index * 3) % 10 / 100)
        top = height * (0.34 + (chance >> index * 2) % 12 / 100)
        canvas.polygon([(x - width * 0.34, height * 0.75), (x, top), (x + width * 0.34, height * 0.75)], hills)
    canvas.ellipse(width / 2, height * 1.02, width * 0.9, height * 0.3, (222, 229, 240))
    size = height * (0.42 if len(people) == 1 else 0.3)
    for index, name in enumerate(people):
        x = width * (index + 1) / (len(people) + 1) + (chance >> 5) % 21 - 10
        base, color = height * 0.86, CLOTHES[number(name) % len(CLOTHES)]
        dark = tuple(int(c * 0.6) for c in color)
        canvas.polygon([(x - size * 0.13, base - size * 0.62), (x + size * 0.13, base - size * 0.62),
                        (x + size * 0.22, base), (x - size * 0.22, base)], color)
        canvas.polygon([(x - size * 0.16, base - size * 0.36), (x + size * 0.16, base - size * 0.36),
                        (x + size * 0.18, base - size * 0.29), (x - size * 0.18, base - size * 0.29)], dark)
        canvas.ellipse(x, base - size * 0.78, size * 0.14, size * 0.17, (236, 190, 155))
        canvas.polygon([(x - size * 0.16, base - size * 0.8), (x - size * 0.08, base - size * 1.02), (x, base - size * 0.93),
                        (x + size * 0.09, base - size * 1.03), (x + size * 0.16, base - size * 0.8)], dark)
    return canvas.png()
