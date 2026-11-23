"""One reef, underwater, as the scene shows it.

Built once when a reef comes on (Scene()), then drawn every frame (Scene.draw).
From the back:

  backdrop   water, the far reef slope, distant corals in the haze, the sand. a
             picture made once and copied in each frame
  caustics   the dancing light on the sand
  far fish   a school out in the blue, hazy
  mid layer  the back row of corals and what lies on the sand, made once
  sways      soft corals, fans and weed in the back row, swaying
  fish       the reef's own fish, then a school, then the big visitor of the moment
  front      the near row of corals, made once, and its swaying things
  near fish  clownfish over their anemone, and the odd fish passing close
  light      the rippling surface, rays of sun, and specks drifting in the water

How healthy the corals look comes from pale and dead (0 to 1, from reefs.health):
each coral is recoloured once, by art.recoloured, by how hardy its kind is.
"""

import math
import random
import time

art = __import__(__name__.rsplit("/", 1)[0] + "/art")
reefs = __import__(__name__.rsplit("/", 1)[0] + "/reefs")
atlas = __import__(__name__.rsplit("/", 1)[0] + "/atlas")

W = 128
H = 128
MID_TOP = 52      # the mid layer covers rows MID_TOP to the bottom
FRONT_TOP = 84    # and the front layer from here
SAND_FAR = 86     # where the sand meets the far reef
CAUSTIC_Y = 104
SWAY_MS = 140     # each sway frame shows this long

RAYS = 4
RAY_LEVELS = 8
SNOW = 22


def mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


class Rand:
    # a small random number source of our own, so a reef is laid out the same way
    # every time it comes round
    def __init__(self, seed):
        self.s = (seed * 2654435761 + 1) & 0x7FFFFFFF or 1

    def random(self):
        s = self.s
        s ^= (s << 13) & 0x7FFFFFFF
        s ^= s >> 17
        s ^= (s << 5) & 0x7FFFFFFF
        self.s = s & 0x7FFFFFFF or 1
        return self.s / 0x7FFFFFFF

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def pick(self, weighted):
        total = 0
        for item in weighted:
            total += item[1]
        r = self.random() * total
        for item in weighted:
            r -= item[1]
            if r <= 0:
                return item[0]
        return weighted[-1][0]


def hardiness(name, rng):
    heat = atlas.HEAT.get(name)
    if heat is None:
        return None
    return max(0.0, heat + rng.uniform(-0.1, 0.1))


def coral_state(heat, pale, dead):
    # how pale and how dead one coral is, from the reef's and its own hardiness
    if heat is None:
        # sponges, rock and weed don't bleach, but a dead reef's weed and silt dull them
        return 0.0, dead * 0.35
    p = min(1.0, max(0.0, pale * 1.5 - heat * 1.2))
    d = min(1.0, max(0.0, dead * 1.4 - heat * 0.8))
    return p, d


# how each visitor moves: px a second, swim frames a second, the band of water it
# keeps to (top and bottom of its middle), and how far it rises and falls
VISITOR_WAYS = {
    "green_turtle": (7, 3, 30, 72, 4), "hawksbill": (7, 3, 30, 72, 4), "manta": (9, 4, 18, 56, 5),
    "eagle_ray": (10, 5, 26, 70, 4), "blacktip": (12, 5, 32, 78, 3), "grey_reef_shark": (11, 5, 28, 74, 3),
    "nurse_shark": (6, 3, 70, 90, 2), "hammerhead": (11, 5, 24, 64, 3), "whale_shark": (5, 2.5, 24, 52, 3),
    "manatee": (4, 2.5, 36, 70, 3), "dugong": (5, 3, 50, 82, 3), "monk_seal": (11, 6, 26, 70, 6),
    "sea_lion": (19, 8, 20, 70, 12), "dolphin": (22, 7, 18, 60, 8), "mola": (4, 3, 22, 56, 3),
    "marine_iguana": (8, 6, 64, 86, 2), "jellyfish": (0, 4, 0, 0, 0),
}


class Fish:
    # one reef fish wandering its band of water
    def __init__(self, species, top, bottom, near, rng):
        self.species = species
        self.right = art.right[species]
        self.left = art.left[species]
        size = self.right[0].width
        self.w2 = size // 2
        self.h2 = self.right[0].height // 2
        self.top, self.bottom = top, bottom
        self.near = near
        # small fish dart, big ones cruise
        self.speed = random.uniform(9, 14) if size <= 9 else random.uniform(6, 10) if size <= 14 else random.uniform(3.5, 6.5)
        self.x = rng.uniform(0, W)
        self.y = rng.uniform(top, bottom)
        self.ty = self.y
        self.dir = 1 if rng.random() < 0.5 else -1
        self.phase = rng.uniform(0, 4)
        self.wait = 0.0
        self.pause = 0.0

    def update(self, dt):
        if self.wait > 0:
            self.wait -= dt
            if self.wait <= 0:
                # come back in from one side or the other
                self.dir = 1 if random.random() < 0.5 else -1
                self.x = -self.w2 * 2 if self.dir > 0 else W + self.w2 * 2
                self.y = self.ty = random.uniform(self.top, self.bottom)
            return
        if self.pause > 0:
            # hanging still over the reef, nibbling, fins still going
            self.pause -= dt
            self.phase += dt * 3
            return
        self.x += self.speed * self.dir * dt
        self.y += (self.ty - self.y) * min(1.0, dt * 0.7)
        self.phase += dt * (2 + self.speed * 0.45)
        r = random.random()
        if r < dt * 0.18:
            self.ty = random.uniform(self.top, self.bottom)
        elif r < dt * 0.24 and 8 < self.x < W - 8:
            self.dir = -self.dir
        elif r < dt * 0.3:
            self.pause = random.uniform(0.6, 2.5)
        if self.x < -self.w2 * 3 or self.x > W + self.w2 * 3:
            self.wait = random.uniform(0.5, 5)

    def draw(self):
        if self.wait > 0:
            return
        frames = self.right if self.dir > 0 else self.left
        screen.blit(frames[int(self.phase) & 3], int(self.x) - self.w2, int(self.y) - self.h2)


class Clownfish:
    # never far from its anemone
    def __init__(self, x, y):
        self.right = art.right["clownfish"]
        self.left = art.left["clownfish"]
        self.cx, self.cy = x, y
        self.x, self.y = x + random.uniform(-5, 5), y + random.uniform(-3, 1)
        self.tx, self.ty = self.x, self.y
        self.dir = 1
        self.phase = random.uniform(0, 4)

    def update(self, dt):
        if random.random() < dt * 0.8:
            self.tx = self.cx + random.uniform(-7, 7)
            self.ty = self.cy + random.uniform(-4, 1.5)
        dx = (self.tx - self.x) * min(1.0, dt * 1.5)
        if abs(dx) > 0.02:
            self.dir = 1 if dx > 0 else -1
        self.x += dx
        self.y += (self.ty - self.y) * min(1.0, dt * 1.5)
        self.phase += dt * 7

    def draw(self):
        frames = self.right if self.dir > 0 else self.left
        screen.blit(frames[int(self.phase) & 3], int(self.x) - 4, int(self.y) - 2)


class School:
    # small fish moving as one, turning together with a ripple through them
    def __init__(self, species, count, top, bottom, haze, water, rng):
        right = art.right[species]
        if haze:
            right = [art.recoloured(p, haze=haze, water=water) for p in right]
            left = [art.mirrored(p) for p in right]
        else:
            left = art.left[species]
        self.right, self.left = right, left
        self.w2 = right[0].width // 2
        self.h2 = right[0].height // 2
        self.top, self.bottom = top, bottom
        self.members = []
        spread = 8 + count * 1.2
        for _ in range(count):
            self.members.append([rng.uniform(-spread, spread), rng.uniform(-spread * 0.35, spread * 0.35),
                                 rng.uniform(0, 6.28), rng.uniform(0, 4), rng.uniform(0.1, 0.9)])
        self.spread = spread
        self.speed = random.uniform(5, 9)
        self.dir = 1 if rng.random() < 0.5 else -1
        self.x = rng.uniform(20, W - 20)
        self.y = rng.uniform(top, bottom)
        self.ty = self.y
        self.since_turn = 10.0
        self.t = 0.0

    def update(self, dt):
        self.t += dt
        self.since_turn += dt
        self.x += self.speed * self.dir * dt
        self.y += (self.ty - self.y) * min(1.0, dt * 0.4)
        if random.random() < dt * 0.1:
            self.ty = random.uniform(self.top, self.bottom)
        edge = self.spread + 10
        turn = random.random() < dt * 0.05 and 30 < self.x < W - 30
        if turn or (self.x > W + edge and self.dir > 0) or (self.x < -edge and self.dir < 0):
            self.dir = -self.dir
            self.since_turn = 0.0
        for m in self.members:
            m[3] += dt * 8

    def draw(self):
        t = self.t
        st = self.since_turn
        d = self.dir
        x0, y0 = self.x, self.y
        w2, h2 = self.w2, self.h2
        for dx, dy, ph, frame, lag in self.members:
            # each member turns a moment after the one ahead of it
            facing = d if st > lag else -d
            k = min(1.0, st / (lag + 0.6))
            ease = -d + 2 * d * k if st < lag + 0.6 else d
            x = x0 + dx * ease + math.sin(t * 1.3 + ph) * 1.5
            y = y0 + dy + math.sin(t * 0.9 + ph * 2) * 1.2
            frames = self.right if facing > 0 else self.left
            screen.blit(frames[int(frame) & 3], int(x) - w2, int(y) - h2)


class Visitor:
    def __init__(self, kind):
        self.kind = kind
        self.right = art.right[kind]
        self.left = art.left[kind]
        self.frames = len(self.right)
        self.w = self.right[0].width
        self.h = self.right[0].height
        speed, fps, top, bottom, bob = VISITOR_WAYS[kind]
        self.speed, self.fps, self.bob = speed, fps, bob
        self.phase = random.uniform(0, 8)
        self.t = random.uniform(0, 10)
        if kind == "jellyfish":
            # a few drifting up from below
            self.jellies = [[random.uniform(10, W - 20), H + random.uniform(0, 40), random.uniform(0, 8)] for _ in range(4)]
            self.dir = 1
            return
        self.dir = 1 if random.random() < 0.5 else -1
        self.x = -self.w if self.dir > 0 else W
        self.y = random.uniform(top, bottom) - self.h / 2

    def update(self, dt):
        # False once it has gone
        self.t += dt
        self.phase += dt * self.fps
        if self.kind == "jellyfish":
            alive = False
            for j in self.jellies:
                j[1] -= dt * (2.5 + 2.5 * max(0.0, math.sin(self.t * 1.6 + j[2])))
                j[0] += math.sin(self.t * 0.3 + j[2]) * dt * 1.5
                j[2] += dt * 4
                if j[1] > -14:
                    alive = True
            return alive
        self.x += self.speed * self.dir * dt
        return -self.w - 4 <= self.x <= W + 4

    def draw(self):
        if self.kind == "jellyfish":
            frames = self.right
            for x, y, ph in self.jellies:
                screen.blit(frames[int(ph) % self.frames], int(x), int(y))
            return
        frames = self.right if self.dir > 0 else self.left
        y = self.y + math.sin(self.t * 0.5) * self.bob
        screen.blit(frames[int(self.phase) % self.frames], int(self.x), int(y))


class Scene:
    def __init__(self, reef_id, pale, dead):
        self.reef = reef_id
        _id, _name, _place, _region, look_name, visitors = reefs.BY_ID[reef_id]
        look = reefs.LOOKS[look_name]
        self.visitors = visitors
        self.pale, self.dead = pale, dead
        rng = Rand(sum(ord(c) * (i + 1) for i, c in enumerate(reef_id)))
        top, deep, sand = look["water"]
        # a dying reef's water goes green and murky with algae and silt
        murk = (70, 112, 92)
        top = mix(top, murk, dead * 0.35)
        deep = mix(deep, mix(murk, (0, 0, 0), 0.5), dead * 0.3)
        self.water = mix(top, deep, 0.55)
        self.light = 1.0 - dead * 0.45 - pale * 0.05

        self.backdrop = image(W, H)
        self.mid = image(W, H - MID_TOP)
        self.front = image(W, H - FRONT_TOP)
        self.sways = []     # [frames, x, y, layer, offset]
        self.ready = False
        # the building is done a piece at a time by step(), so the next reef can be
        # made while this one still swims
        self._steps = self._build(look, rng, top, deep, sand)

    def step(self, budget_ms=6):
        # build for up to budget_ms. True once the scene is ready
        start = time.ticks_ms()
        while not self.ready and time.ticks_diff(time.ticks_ms(), start) < budget_ms:
            try:
                next(self._steps)
            except StopIteration:
                self.ready = True
        return self.ready

    def finish(self):
        while not self.ready:
            self.step(1000)

    def _build(self, look, rng, top, deep, sand):
        dead = self.dead
        yield from self.build_backdrop(look, rng, top, deep, sand)
        yield from self.build_reef(look, rng)
        yield from self.build_life(look, rng)

        # light: brushes for the sun's rays, from faint to bright
        self.ray_brushes = []
        for i in range(RAY_LEVELS):
            a = int((10 + i * 6) * self.light)
            self.ray_brushes.append(brush.gradient(brush.LINEAR, 0, 0, 0, 112,
                                                   ((0.0, color.rgb(235, 255, 255, a)), (0.6, color.rgb(220, 250, 255, a // 3)),
                                                    (1.0, color.rgb(220, 250, 255, 0)))))
        self.rays = [[rng.uniform(-10, W - 10), rng.uniform(3, 8), rng.uniform(0, 6.28), rng.uniform(0.2, 0.5)] for _ in range(RAYS)]
        count = SNOW + int(dead * 18)
        self.snow = [[random.uniform(0, W), random.uniform(0, H), random.uniform(1.2, 3.5), random.uniform(0, 6.28),
                      random.randrange(3)] for _ in range(count)]
        silt = mix((255, 255, 255), (160, 170, 110), dead)
        self.snow_pens = (color.rgb(255, 255, 255, 50), color.rgb(240, 250, 255, 90), color.rgb(silt[0], silt[1], silt[2], 130))
        self.caustics = art.right["caustics"]
        self.surface = art.right["surface"]
        yield

    # building ------------------------------------------------------------

    def build_backdrop(self, look, rng, top, deep, sand):
        b = self.backdrop
        b.antialias = image.X2
        b.pen = brush.gradient(brush.LINEAR, 0, 0, 0, 96, ((0.0, color.rgb(*top)), (1.0, color.rgb(*deep))))
        b.clear()
        yield
        # the far reef slope, a lighter shape in the haze
        far_sand = mix(sand, deep, 0.6)
        for layer in range(2):
            pts = [vec2(-2, SAND_FAR + 4)]
            base = 66 + layer * 9
            x = -2
            while x <= W + 8:
                pts.append(vec2(x, base + rng.uniform(-6, 5)))
                x += rng.uniform(8, 16)
            pts.append(vec2(W + 2, SAND_FAR + 4))
            c = mix(deep, far_sand, 0.18 + layer * 0.14)
            b.pen = brush.gradient(brush.LINEAR, 0, base - 8, 0, SAND_FAR, ((0.0, color.rgb(c[0], c[1], c[2], 140)), (1.0, color.rgb(c[0], c[1], c[2]))))
            b.shape(shape.custom(pts))
            yield
        # distant corals, small and blue with distance
        for i in range(10):
            name = rng.pick(look["back"])
            pic = art.right[name][0]
            heat = hardiness(name, rng)
            p, d = coral_state(heat, self.pale, self.dead)
            far = art.recoloured(pic, p, d, 0.62, mix(deep, top, 0.25))
            w, h = pic.width * 0.5, pic.height * 0.5
            x = (i + 0.5) * W / 10 + rng.uniform(-5, 5) - w / 2
            y = SAND_FAR + 1 + rng.uniform(-2, 1) - h
            b.blit(far, rect(0, 0, pic.width, pic.height), rect(int(x), int(y), int(w), int(h)))
            yield
        # the sand, rising to the far reef, hazier the further off
        pts = [vec2(-1, H), vec2(-1, SAND_FAR + 2)]
        x = 0
        while x <= W:
            pts.append(vec2(x, SAND_FAR + 1 + rng.uniform(-1.5, 1.5)))
            x += 8
        pts.append(vec2(W + 1, H))
        b.pen = brush.gradient(brush.LINEAR, 0, SAND_FAR, 0, H, ((0.0, color.rgb(*mix(sand, deep, 0.5))),
                                                                (1.0, color.rgb(*mix(sand, (0, 0, 0), 0.12)))))
        b.shape(shape.custom(pts))
        yield
        # ripples in the sand
        for row in range(6):
            y0 = SAND_FAR + 6 + row * 6 + row * row * 0.4
            light = row % 2 == 0
            b.pen = color.rgb(255, 250, 230, 34) if light else color.rgb(60, 50, 30, 30)
            x = -4
            y = y0
            while x < W:
                x1 = x + rng.uniform(6, 11)
                y1 = y0 + rng.uniform(-1.2, 1.2)
                b.shape(shape.line(x, y, x1, y1, 0.8 + row * 0.15))
                x, y = x1, y1
            yield
        b.antialias = image.OFF

    def place(self, layer, name, x, bottom, rng):
        heat = hardiness(name, rng)
        p, d = coral_state(heat, self.pale, self.dead)
        haze = 0.16 if layer == 0 else 0.0
        if name in atlas.SWAYING:
            frames = []
            for f in art.right[name]:
                frames.append(art.recoloured(f, p, d, haze, self.water))
                yield
            self.sways.append([frames, int(x - frames[0].width / 2), int(bottom - frames[0].height), layer,
                               int(rng.uniform(0, 8))])
            self.placed = frames[0]
            return
        pic = art.recoloured(art.right[name][0], p, d, haze, self.water)
        target, top = (self.mid, MID_TOP) if layer == 0 else (self.front, FRONT_TOP)
        target.blit(pic, int(x - pic.width / 2), int(bottom - pic.height - top))
        self.placed = pic
        yield

    def build_reef(self, look, rng):
        dead = self.dead
        # what stands where: the back row along the sand's far edge, things lying on
        # the sand, the front row at our feet. sorted far to near so near covers far
        spots = []
        n = 9
        for i in range(n):
            x = (i + 0.5) * W / n + rng.uniform(-5, 5)
            bottom = rng.uniform(95, 103)
            sway = rng.random() < 0.25
            spots.append((bottom, 0, rng.pick(look["sway"] if sway else look["back"]), x))
        for i in range(2):
            spots.append((rng.uniform(97, 105), 0, rng.pick(look["sway"]), rng.uniform(4, W - 4)))
        # a middle row, nearer, with gaps
        for i in range(5):
            x = (i + 0.5) * W / 5 + rng.uniform(-8, 8)
            sway = rng.random() < 0.3
            spots.append((rng.uniform(108, 116), 0, rng.pick(look["sway"] if sway else look["back"]), x))
        # what lies on the sand
        for i in range(3):
            spots.append((rng.uniform(108, 118), 0, rng.pick(look["floor"]), rng.uniform(6, W - 6)))
        if dead > 0.3:
            for i in range(1 + int(dead * 4)):
                spots.append((rng.uniform(106, 120), 0, "rubble", rng.uniform(10, W - 10)))
        # a reef gone to weed
        for i in range(int(dead * 7 + 0.5)):
            layer = 0 if i % 2 == 0 else 1
            spots.append((rng.uniform(100, 108) if layer == 0 else rng.uniform(120, 128), layer, "seaweed",
                          rng.uniform(4, W - 4)))
        # the front row: a few big corals, leaving gaps to see the reef through
        self.anemone = None
        anemones = look["anemone"]
        slots = (8, 40, 88, 120)
        for i, x in enumerate(slots):
            x += rng.uniform(-6, 6)
            if anemones and i == 2:
                spots.append((124, 1, rng.pick([(a, 1) for a in anemones]), x))
                self.anemone = (x, 124)
                continue
            if rng.random() < 0.25 and look["sway"]:
                spots.append((rng.uniform(124, 130), 1, rng.pick(look["sway"]), x))
            else:
                spots.append((rng.uniform(126, 136), 1, rng.pick(look["front"]), x))
        spots.sort()
        for bottom, layer, name, x in spots:
            yield from self.place(layer, name, x, bottom, rng)
            if self.anemone and name.startswith("anemone"):
                # the clownfish hover just over its tentacles
                self.anemone = (x, bottom - self.placed.height + 3)

    def build_life(self, look, rng):
        pale, dead = self.pale, self.dead
        weighted = []
        for species, weight, need in look["fish"]:
            if need > 0:
                weight *= max(0.0, 1 - need * dead) * (1 - 0.5 * need * pale)
            elif need < 0:
                weight *= 1 + dead
            if weight > 0.01:
                weighted.append((species, weight))
        count = int(10 * (1 - 0.15 * pale - 0.55 * dead) + rng.uniform(0, 2.5))
        self.fish = []
        for i in range(max(3, count)):
            species = rng.pick(weighted)
            near = i < 2 and dead < 0.6
            if near:
                self.fish.append(Fish(species, 96, 118, True, rng))
            else:
                low = species in ("butterflyfish", "damselfish", "parrotfish", "stoplight_parrot", "coral_trout",
                                  "nurse_shark", "humuhumu", "sergeant_major")
                self.fish.append(Fish(species, 62 if low else 22, 100 if low else 88, False, rng))
        schools = look["schools"]
        keep = 1 - 0.6 * dead
        self.schools = []
        yield
        species, n = schools[int(rng.random() * len(schools)) % len(schools)]
        self.schools.append(School(species, max(4, int(n * keep)), 18, 60, 0.0, self.water, rng))
        species, n = schools[-1]
        yield
        self.far = School(species, max(5, int(n * keep)), 16, 70, 0.45, self.water, rng)
        yield
        self.clowns = []
        if self.anemone and "clownfish" in art.right and dead < 0.9:
            ax, ay = self.anemone
            for _ in range(2 if pale < 0.7 else 1):
                self.clowns.append(Clownfish(ax, ay + 1))
        self.visitor = None
        self.next_visit = rng.uniform(4, 9)
        self.last_visitor = None

    # drawing -------------------------------------------------------------

    def draw(self, ms, dt):
        # ms: whole milliseconds since start, dt: seconds since the last frame
        memoryview(screen)[:] = memoryview(self.backdrop)

        # the caustic net on the sand, blended from one frame to the next
        f = ms % 5000 * 16 / 5000
        i = int(f)
        caustics = self.caustics
        screen.alpha = int(200 * self.light)
        screen.blit(caustics[i], 0, CAUSTIC_Y)
        screen.alpha = int(200 * self.light * (f - i))
        screen.blit(caustics[(i + 1) & 15], 0, CAUSTIC_Y)
        screen.alpha = 255

        self.far.update(dt)
        self.far.draw()
        screen.blit(self.mid, 0, MID_TOP)
        sway_frame = ms // SWAY_MS
        for frames, x, y, layer, offset in self.sways:
            if layer == 0:
                screen.blit(frames[(sway_frame + offset) & 7], x, y)

        for fish in self.fish:
            fish.update(dt)
            if not fish.near:
                fish.draw()
        for school in self.schools:
            school.update(dt)
            school.draw()

        self.next_visit -= dt
        if self.visitor is None and self.next_visit <= 0 and self.visitors:
            kinds = [k for k in self.visitors if k != self.last_visitor] or self.visitors
            kind = kinds[int(random.random() * len(kinds)) % len(kinds)]
            self.visitor = Visitor(kind)
            self.last_visitor = kind
        if self.visitor is not None:
            if self.visitor.update(dt):
                self.visitor.draw()
            else:
                self.visitor = None
                self.next_visit = random.uniform(6, 18)

        screen.blit(self.front, 0, FRONT_TOP)
        for frames, x, y, layer, offset in self.sways:
            if layer == 1:
                screen.blit(frames[(sway_frame + offset) & 7], x, y)
        for clown in self.clowns:
            clown.update(dt)
            clown.draw()
        for fish in self.fish:
            if fish.near:
                fish.draw()

        self.draw_light(ms, dt)

    def draw_light(self, ms, dt):
        t = ms % 600000 / 1000
        # the underside of the surface
        f = ms % 4000 * 16 / 4000
        i = int(f)
        screen.alpha = int(255 * self.light)
        screen.blit(self.surface[i], 0, 0)
        screen.alpha = int(255 * self.light * (f - i))
        screen.blit(self.surface[(i + 1) & 15], 0, 0)
        screen.alpha = 255
        # sun rays, swaying and brightening as the surface moves
        for ray in self.rays:
            x0, width, ph, slant = ray
            x = x0 + math.sin(t * 0.11 + ph) * 10
            k = 0.5 + 0.5 * math.sin(t * 0.37 + ph * 2) * math.sin(t * 0.23 + ph)
            level = int(k * (RAY_LEVELS - 0.01))
            if level == 0:
                continue
            screen.pen = self.ray_brushes[level]
            spread = width * 2.4
            reach = 112
            shift = reach * slant
            screen.shape(shape.custom([vec2(x, 0), vec2(x + width, 0), vec2(x + width + shift + spread, reach),
                                       vec2(x + shift, reach)]))
        # specks drifting in the water
        pens = self.snow_pens
        for s in self.snow:
            s[1] += s[2] * dt
            s[3] += dt * 0.7
            x = s[0] + math.sin(s[3]) * 2
            if s[1] > H:
                s[1] = -1
                s[0] = random.uniform(0, W)
            screen.pen = pens[s[4]]
            screen.rectangle(int(x), int(s[1]), 1, 1)
