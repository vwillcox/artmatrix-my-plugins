"""The sprites, cut out of their sheets once, and the recolouring that bleaches,
kills and hazes a coral.

Like noaa.py, this stays imported when the settings reload the plugin, so the
sheets are only read and cut up the first time.
"""

from array import array

import micropython

atlas = __import__(__name__.rsplit("/", 1)[0] + "/atlas")

HERE = __name__.rsplit("/", 1)[0]

# name: [frames facing right], and for creatures [frames facing left]
right = {}
left = {}


@micropython.viper
def _mirror(src: ptr32, dst: ptr32, w: int, h: int):
    y = 0
    while y < h:
        row = y * w
        x = 0
        while x < w:
            dst[row + w - 1 - x] = src[row + x]
            x += 1
        y += 1


@micropython.viper
def _recolour(buf: ptr8, n: int, k: ptr32):
    # in place, over premultiplied rgba. k: pale, dead (0-256), haze (0-256) and
    # the haze colour r, g, b. bleached coral goes white, keeping its shading; dead
    # coral goes the olive brown of the algae that grows over it, flecked green;
    # haze is the water between us and it
    pale = k[0]
    dead = k[1]
    haze = k[2]
    hr = k[3]
    hg = k[4]
    hb = k[5]
    i = 0
    while i < n:
        a = buf[i + 3]
        if a:
            r = buf[i]
            g = buf[i + 1]
            b = buf[i + 2]
            lum = (r * 77 + g * 150 + b * 29) >> 8
            if pale:
                s = (a * 170 + lum * 86) >> 8
                r += (((s * 240) >> 8) - r) * pale >> 8
                g += (((s * 246) >> 8) - g) * pale >> 8
                b += (((s * 252) >> 8) - b) * pale >> 8
            if dead:
                s = (a * 80 + lum * 176) >> 8
                idx = i >> 2
                if ((idx * 37 + (idx >> 3) * 11) & 7) == 0:
                    dr = (s * 95) >> 8
                    dg = (s * 125) >> 8
                    db = (s * 55) >> 8
                else:
                    dr = (s * 125) >> 8
                    dg = (s * 115) >> 8
                    db = (s * 72) >> 8
                r += (dr - r) * dead >> 8
                g += (dg - g) * dead >> 8
                b += (db - b) * dead >> 8
            if haze:
                r += (((hr * a) >> 8) - r) * haze >> 8
                g += (((hg * a) >> 8) - g) * haze >> 8
                b += (((hb * a) >> 8) - b) * haze >> 8
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b
        i += 4


_k = array("i", [0] * 6)


def recoloured(picture, pale=0.0, dead=0.0, haze=0.0, water=(0, 0, 0)):
    # a copy of picture, pale and dead 0 to 1, hazed toward the water colour
    out = image(picture.width, picture.height)
    view = memoryview(out)
    view[:] = memoryview(picture)
    _k[0] = int(pale * 256)
    _k[1] = int(dead * 256)
    _k[2] = int(haze * 256)
    _k[3], _k[4], _k[5] = water
    if _k[0] or _k[1] or _k[2]:
        _recolour(view, len(view), _k)
    return out


def mirrored(picture):
    out = image(picture.width, picture.height)
    _mirror(memoryview(picture), memoryview(out), picture.width, picture.height)
    return out


def _load():
    sheets = {}
    for name, (sheet, x, y, w, h, frames) in atlas.SPRITES.items():
        if sheet not in sheets:
            with open(f"{HERE}/{sheet}.png", "rb") as file:
                sheets[sheet] = image.load(file.read())
        src = sheets[sheet]
        cut = []
        for i in range(frames):
            picture = image(w, h)
            picture.blit(src, rect(x + i * w, y, w, h), rect(0, 0, w, h))
            cut.append(picture)
        right[name] = cut
        if sheet in ("fish", "big"):
            left[name] = [mirrored(p) for p in cut]


_load()
