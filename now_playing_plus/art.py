"""Covers for Now Playing Plus: the colours each look is drawn in, picked from the
cover, and made-up covers for the demo and for anything Spotify has no picture of.

Nothing here holds state between imports: the settings page reloads the main file,
and this one stays imported.
"""

import math

SIZE = 128


def hsv(r, g, b):
    # h, s and v, each 0 to 1, from 0-255 channels
    top = max(r, g, b)
    if top == 0:
        return 0.0, 0.0, 0.0
    spread = top - min(r, g, b)
    if spread == 0:
        return 0.0, 0.0, top / 255
    if top == r:
        h = ((g - b) / spread) % 6
    elif top == g:
        h = (b - r) / spread + 2
    else:
        h = (r - g) / spread + 4
    return h / 6, spread / top, top / 255


def rgb(h, s, v):
    # 0-255 channels from h, s and v, each 0 to 1
    h = (h % 1) * 6
    i = int(h)
    f = h - i
    p = v * (1 - s)
    q = v * (1 - f * s)
    t = v * (1 - (1 - f) * s)
    r, g, b = ((v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q))[i % 6]
    return int(r * 255), int(g * 255), int(b * 255)


def mix(a, b, t):
    # between two (r, g, b), t 0 is a and 1 is b
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def pen(c, alpha=255):
    return color.rgb(c[0], c[1], c[2], alpha)


class Palette:
    """The colours a look is drawn in, as (r, g, b) tuples. accent is the cover's
    most vivid colour made bright enough to glow on the panel, second another vivid
    one of a different hue, and the rest are darker and paler shades of accent."""

    def __init__(self, accent, second, mono):
        self.mono = mono
        h, s, _v = hsv(*accent)
        if mono:
            s = 0.08
        self.accent = accent
        self.second = second
        self.bg = rgb(h, min(s, 0.7), 0.12)        # backgrounds
        self.deep = rgb(h, min(s, 0.75), 0.26)     # shadows of the accent, the cassette shell
        self.mid = rgb(h, min(s, 0.7), 0.5)
        self.light = rgb(h, min(s, 0.22), 1.0)     # text over dark
        self.ink = rgb(h, min(s, 0.8), 0.16)       # text over light

    def blend(self, other, t):
        # a palette part way to other, for crossfades
        out = Palette(self.accent, self.second, other.mono if t > 0.5 else self.mono)
        for name in ("accent", "second", "bg", "deep", "mid", "light", "ink"):
            setattr(out, name, mix(getattr(self, name), getattr(other, name), t))
        return out


DEFAULT = Palette((235, 235, 235), (160, 160, 170), True)


def palette_of(cover):
    """Picks a Palette from a cover image. Shrinks it to 16 x 16 and weighs each
    pixel's hue by how vivid it is, so a small bright sticker on a grey sleeve
    still gives the colour."""
    half = image(32, 32)
    half.blit(cover, rect(0, 0, cover.width, cover.height), rect(0, 0, 32, 32), image.BILINEAR)
    small = image(16, 16)
    small.blit(half, rect(0, 0, 32, 32), rect(0, 0, 16, 16), image.BILINEAR)
    pixels = memoryview(small)

    weights = [0.0] * 12
    sums = [[0.0, 0.0, 0.0] for _ in range(12)]
    for i in range(0, 16 * 16 * 4, 4):
        r = pixels[i]
        g = pixels[i + 1]
        b = pixels[i + 2]
        h, s, v = hsv(r, g, b)
        if s < 0.18 or v < 0.14:
            continue
        w = s * s * v
        k = int(h * 12) % 12
        weights[k] += w
        bucket = sums[k]
        bucket[0] += r * w
        bucket[1] += g * w
        bucket[2] += b * w

    # each hue with half of each neighbour's weight, so a colour on a bin edge counts once
    smooth = [weights[k] + (weights[k - 1] + weights[(k + 1) % 12]) / 2 for k in range(12)]
    best = max(range(12), key=lambda k: smooth[k])
    if weights[best] < 2.0:
        # a grey, black or white cover, or nearly
        return Palette((230, 230, 235), (150, 155, 165), True)

    def bright(k, v):
        w = weights[k]
        h, s, _ = hsv(sums[k][0] / w, sums[k][1] / w, sums[k][2] / w)
        return rgb(h, max(s, 0.55), v)

    accent = bright(best, 0.95)
    # the next strongest hue at least three bins round from the first
    others = [k for k in range(12) if min((k - best) % 12, (best - k) % 12) >= 3 and weights[k] > weights[best] * 0.12]
    if others:
        second = bright(max(others, key=lambda k: weights[k]), 0.85)
    else:
        h, s, _ = hsv(*accent)
        second = rgb(h + 0.09, s, 0.8)
    return Palette(accent, second, False)


class Rand:
    # a small seeded generator, so a made-up cover is the same each time and the
    # global random isn't disturbed
    def __init__(self, seed):
        self.state = (seed * 2654435761 + 1) & 0x7FFFFFFF or 1

    def random(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def pick(self, items):
        return items[int(self.random() * len(items)) % len(items)]


def seed_of(text):
    # a number from a string, the same on every board
    n = 5381
    for ch in text:
        n = (n * 33 + ord(ch)) & 0xFFFFFF
    return n


STYLES = ("sun", "rings", "stripes", "blocks", "hills")


def make_cover(seed, style=None, words=""):
    """A made-up album cover, 128 x 128: a sunset, rings, stripes, shapes or hills
    in a scheme chosen by seed, with words small in a corner."""
    rnd = Rand(seed)
    style = style or rnd.pick(STYLES)
    hue = rnd.random()
    img = image(SIZE, SIZE)
    img.antialias = image.X4

    if style == "sun":
        img.pen = brush.gradient(brush.LINEAR, 0, 0, 0, 80, ((0.0, pen(rgb(hue + 0.72, 0.7, 0.22))), (1.0, pen(rgb(hue + 0.95, 0.75, 0.75)))))
        img.rectangle(0, 0, SIZE, 80)
        img.pen = pen(rgb(hue + 0.7, 0.8, 0.12))
        img.rectangle(0, 80, SIZE, SIZE - 80)
        img.pen = brush.gradient(brush.LINEAR, 0, 30, 0, 80, ((0.0, pen(rgb(hue + 0.13, 0.75, 1.0))), (1.0, pen(rgb(hue + 0.97, 0.8, 0.95)))))
        img.shape(shape.circle(64, 64, 32))
        # the sun cut by bands, wider lower down
        img.pen = pen(rgb(hue + 0.95, 0.75, 0.75))
        y = 58
        gap = 1
        while y < 80:
            img.rectangle(30, y, 68, gap)
            y += 5
            gap += 1
        img.pen = pen(rgb(hue + 0.7, 0.8, 0.12))
        img.rectangle(0, 80, SIZE, SIZE - 80)
        img.pen = pen(rgb(hue + 0.85, 0.85, 0.95), 200)
        for k in range(-6, 7):
            img.shape(shape.line(vec2(64 + k * 4, 80), vec2(64 + k * 30, SIZE), 1))
        y = 82.0
        step = 2.0
        while y < SIZE:
            img.shape(shape.line(vec2(0, y), vec2(SIZE, y), 1))
            y += step
            step *= 1.45

    elif style == "rings":
        img.pen = pen(rgb(hue, 0.55, 0.1))
        img.clear()
        cx = rnd.uniform(30, 98)
        cy = rnd.uniform(30, 98)
        colours = (rgb(hue, 0.8, 0.95), rgb(hue + 0.08, 0.7, 0.6), rgb(hue + 0.5, 0.6, 0.85), rgb(hue, 0.5, 0.25))
        r = 120
        k = 0
        while r > 4:
            img.pen = pen(colours[k % len(colours)])
            img.shape(shape.circle(cx, cy, r))
            r -= rnd.uniform(6, 16)
            k += 1

    elif style == "stripes":
        img.pen = pen(rgb(hue, 0.6, 0.15))
        img.clear()
        colours = [rgb(hue + k * 0.06, 0.75, 0.5 + k * 0.12) for k in range(4)]
        turn = rnd.pick((30, 45, -30, -45, 60))
        bands = []
        for k in range(-6, 7):
            band = shape.rectangle(-120, k * 18, 240, 10)
            band.transform = mat3().translate(64, 64).rotate(turn)
            bands.append((band, colours[k % 4]))
        for band, c in bands:
            img.pen = pen(c)
            img.shape(band)
        img.pen = pen(rgb(hue + 0.5, 0.3, 0.97))
        img.shape(shape.circle(rnd.uniform(36, 92), rnd.uniform(36, 92), 16))

    elif style == "blocks":
        img.pen = pen(rgb(hue + 0.1, 0.12, 0.92))
        img.clear()
        a = rgb(hue, 0.85, 0.85)
        b = rgb(hue + 0.33, 0.8, 0.55)
        c = rgb(hue + 0.6, 0.85, 0.3)
        img.pen = pen(a)
        img.shape(shape.pie(0, SIZE, 84, 0, 90))
        img.pen = pen(c)
        img.rectangle(70, 12, 46, 46)
        img.pen = pen(b)
        img.shape(shape.pie(92, 96, 30, 180, 360))
        img.pen = pen(c)
        img.shape(shape.circle(30, 30, 12))
        img.pen = pen((20, 20, 24))
        img.rectangle(12, 66, 52, 4)

    else:  # hills
        img.pen = brush.gradient(brush.LINEAR, 0, 0, 0, SIZE, ((0.0, pen(rgb(hue, 0.35, 0.95))), (1.0, pen(rgb(hue + 0.05, 0.5, 0.6)))))
        img.clear()
        img.pen = pen(rgb(hue + 0.1, 0.15, 1.0))
        img.shape(shape.circle(rnd.uniform(30, 98), 30, 12))
        for layer in range(4):
            base = 60 + layer * 18
            amp = rnd.uniform(6, 14)
            freq = rnd.uniform(0.03, 0.07)
            phase = rnd.uniform(0, 6)
            points = [vec2(0, SIZE)]
            for x in range(0, SIZE + 8, 8):
                points.append(vec2(x, base + amp * math.sin(x * freq + phase)))
            points.append(vec2(SIZE, SIZE))
            img.pen = pen(rgb(hue + 0.02 * layer, 0.55 + 0.1 * layer, 0.75 - 0.17 * layer))
            img.shape(shape.custom(points))

    if words:
        img.font = font.ark
        light = style not in ("blocks", "hills")
        img.pen = color.rgb(255, 255, 255, 230) if light else color.rgb(20, 20, 24, 230)
        img.text(words, vec2(6, 5))
    return img


def scaled(cover, size):
    # cover at size x size, smoothed. blitting a pre-scaled copy is much quicker than
    # scaling it every frame
    out = image(size, size)
    out.blit(cover, rect(0, 0, cover.width, cover.height), rect(0, 0, size, size), image.BILINEAR)
    return out
