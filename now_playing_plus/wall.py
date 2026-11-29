"""The record wall Now Playing Plus shows while nothing is playing: a 4 x 4 wall of
covers of what's been played, dimmed, with one turning over to another now and
then. The tiles fill in one by one when the wall comes up.

The covers come from the cache, a path each, read small as they're needed, so the
wall needs no storage of its own. A whole number instead of a path is the seed of a
made-up cover, for the demo and for a board with no covers yet.
"""

import random

from easing import easeOutCubic

art = __import__(__name__.rsplit("/", 1)[0] + "/art")

TILE = 32
TILES = 16
FLIP = 0.6            # seconds a tile takes to turn over
EVERY = 2.4           # seconds between turns, once the wall is full
FILL = 0.16           # seconds between tiles filling in at the start
NOTE = 6.0            # seconds "Nothing playing" shows for


class Wall:
    def __init__(self):
        self.sources = []
        self.tiles = [None] * TILES
        self.showing = [None] * TILES   # the source each tile shows
        self.flips = {}                 # tile: (start, old image)
        self.order = []
        self.next_source = 0
        self.next_turn = 0.0
        self.started = 0.0

    def start(self, sources, t):
        # (re)starts the wall from sources, a list of paths and seeds, at t
        self.sources = list(sources)
        for i in range(len(self.sources) - 1, 0, -1):
            j = random.randint(0, i)
            self.sources[i], self.sources[j] = self.sources[j], self.sources[i]
        self.tiles = [None] * TILES
        self.showing = [None] * TILES
        self.flips = {}
        self.order = list(range(TILES))
        for i in range(TILES - 1, 0, -1):
            j = random.randint(0, i)
            self.order[i], self.order[j] = self.order[j], self.order[i]
        self.next_source = 0
        self.next_turn = t
        self.started = t

    def load(self, source):
        try:
            if isinstance(source, int):
                return art.scaled(art.make_cover(source), TILE)
            return image.load(source, TILE, TILE)
        except (OSError, ValueError):
            return None

    def turn(self, tile, t):
        # turns tile over to the next cover not already on the wall
        if not self.sources:
            return
        for _ in range(len(self.sources)):
            source = self.sources[self.next_source % len(self.sources)]
            self.next_source += 1
            if source not in self.showing or len(self.sources) <= TILES:
                break
        img = self.load(source)
        if img is None:
            return
        self.flips[tile] = (t, self.tiles[tile])
        self.tiles[tile] = img
        self.showing[tile] = source

    def draw(self, t):
        screen.pen = color.rgb(8, 8, 10)
        screen.clear()

        if t >= self.next_turn and self.sources:
            if self.order:
                self.turn(self.order.pop(), t)
                self.next_turn = t + FILL
            else:
                candidates = [k for k in range(TILES) if k not in self.flips]
                if candidates:
                    self.turn(random.choice(candidates), t)
                self.next_turn = t + EVERY

        for k in range(TILES):
            x = (k % 4) * TILE
            y = (k // 4) * TILE
            flip = self.flips.get(k)
            img = self.tiles[k]
            if flip is None:
                if img is not None:
                    screen.blit(img, vec2(x, y))
                continue
            s = (t - flip[0]) / FLIP
            if s >= 1:
                del self.flips[k]
                screen.blit(img, vec2(x, y))
                continue
            # the old cover narrows to its edge, then the new one widens from it
            if s < 0.5:
                img = flip[1]
                w = 1 - s * 2
            else:
                w = s * 2 - 1
            w = int(TILE * easeOutCubic(w))
            if img is not None and w > 0:
                screen.blit(img, rect(0, 0, TILE, TILE), rect(x + (TILE - w) // 2, y + 1, w, TILE - 2))

        # dimmed, so the wall sits quietly in the room
        screen.pen = brush.darken(70)
        screen.rectangle(0, 0, 128, 128)

        age = t - self.started
        if age < NOTE:
            fade = min(1.0, age / 0.4, (NOTE - age) / 0.8)
            screen.font = font.sins
            text = "Nothing playing"
            tw, th = screen.measure_text(text)
            w = tw + 14
            screen.pen = color.rgb(0, 0, 0, int(180 * fade))
            screen.shape(shape.rounded_rectangle((128 - w) / 2, 56, w, th + 6, (th + 6) / 2))
            screen.pen = color.rgb(255, 255, 255, int(255 * fade))
            screen.text(text, vec2((128 - tw) // 2, 59))
