"""The looks Now Playing Plus can show a track in: a record on a turntable, a
cassette, the cover itself, and the cover over a glow of its own colours.

Each look draws a whole frame from f, the Frame the main file fills in. A look keeps
what it needs from one frame to the next (how far the record has turned, where the
tonearm is), but nothing about the plugin's settings or the network.
"""

import math

from easing import easeInCubic, easeInOutCubic, easeOutCubic

art = __import__(__name__.rsplit("/", 1)[0] + "/art")

W = 128
H = 128
FULL = rect(0, 0, W, H)

# titles in the bigger font, everything else in the smaller one
TITLE_FONT = font.sins
SMALL_FONT = font.ark

WHITE = color.rgb(255, 255, 255)
SHADOW = color.rgb(0, 0, 0, 90)


def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def stage(t, start, length):
    # how far through a step of an animation that starts at start and lasts length, 0 to 1
    return clamp01((t - start) / length)


def clock_text(ms):
    s = int(ms) // 1000
    return f"{s // 60}:{s % 60:02d}"


def marquee(text, x, y, width, t, speed, centre=True):
    """Draws text in the current pen and font from x to x + width. Text that fits
    sits still, centred or on the left. Longer text waits, then scrolls round and
    round, a pass every so often, t seconds after it first appeared."""
    tw = screen.measure_text(text)[0]
    if tw <= width:
        tx = x + (width - tw) // 2 if centre else x
        screen.text(text, vec2(int(tx), int(y)))
        return
    gap = 28
    loop = tw + gap
    hold = 2.0
    period = hold + loop / speed
    phase = t % period
    shift = 0 if phase < hold else int((phase - hold) * speed)
    screen.clip = rect(int(x), int(y) - 2, int(width), 18)
    screen.text(text, vec2(int(x) - shift, int(y)))
    if shift > loop - width:
        screen.text(text, vec2(int(x) - shift + loop, int(y)))
    screen.clip = FULL


def pause_badge(x, y, r, t, fade=1.0):
    # a round pause sign, its bars glowing gently
    screen.pen = color.rgb(0, 0, 0, int(150 * fade))
    screen.shape(shape.circle(x, y, r))
    screen.pen = color.rgb(255, 255, 255, int((205 + 50 * math.sin(t * 3)) * fade))
    w = r * 0.3
    h = r * 0.95
    gap = r * 0.16
    screen.shape(shape.rounded_rectangle(x - gap - w, y - h / 2, w, h, w / 3))
    screen.shape(shape.rounded_rectangle(x + gap, y - h / 2, w, h, w / 3))


def backdrop(pal, top=None):
    # a soft glow from the top left fading into the palette's background
    top = top or pal.deep
    screen.pen = brush.gradient(brush.RADIAL, 24, 10, 170, 10, ((0.0, art.pen(top)), (1.0, art.pen(pal.bg))))
    screen.rectangle(0, 0, W, H)


class Caption:
    """The title and artist over the bottom of the record and cover looks.
    "always" is a strip with both on one scrolling line. "change" is a card of two
    lines that slides up when a track starts or playback resumes, then away again."""

    CARD = 27
    SLIDE = 0.4
    HOLD = 9.0

    def draw(self, f):
        if f.caption == "off":
            return
        track = f.track
        if f.caption == "always":
            screen.pen = color.rgb(0, 0, 0, 160)
            screen.rectangle(0, H - 13, W, 13)
            screen.pen = WHITE
            screen.font = TITLE_FONT
            text = f"{track.title} - {track.artist}" if track.artist else track.title
            marquee(text, 2, H - 12, W - 4, f.since, f.speed)
            return

        # "change": up for HOLD seconds, longer if a line needs to scroll through once
        age = f.card
        screen.font = TITLE_FONT
        tw = screen.measure_text(track.title)[0]
        hold = self.HOLD
        if tw > W - 8:
            hold = min(18.0, max(hold, 2.0 + (tw + 28) / f.speed + 1.0))
        if age >= hold:
            return
        # for a new track, once its record or tape is in place
        delay = 1.5 if abs(age - f.since) < 0.05 else 0.15
        slide = min(stage(age, delay, self.SLIDE), 1 - stage(age, hold - self.SLIDE, self.SLIDE))
        top = H - int(self.CARD * easeOutCubic(slide))
        if top >= H:
            return
        screen.pen = color.rgb(0, 0, 0, 175)
        screen.rectangle(0, top, W, self.CARD)
        screen.pen = art.pen(f.pal.accent, 220)
        screen.rectangle(0, top, W, 1)
        screen.pen = WHITE
        marquee(track.title, 3, top + 2, W - 6, age, f.speed)
        if track.artist:
            screen.font = SMALL_FONT
            screen.pen = art.pen(f.pal.light, 230)
            marquee(track.artist, 3, top + 15, W - 6, age, f.speed)


caption = Caption()


class Vinyl:
    """The cover on a record on a turntable. It turns at the chosen speed and slows
    to a stop when paused. The tonearm follows the song from the edge in towards
    the label. For a new track the arm lifts, the record rolls away, the next rolls
    in and the arm comes back down."""

    CX = 58          # the record's centre and radius
    CY = 67
    R = 56
    LABEL = 40       # a black record's label
    SQUARE = 70      # the cover on that label: a little smaller than the label, so
                     # its round edge takes only the corners
    PX = 118         # the tonearm's pivot
    PY = 14
    ARM = 68         # pivot to stylus
    REST = 90.0      # the parked arm points straight down
    OUTER = R - 3    # where the stylus lands
    INNER = LABEL + 4
    SWAP = 2.6       # seconds a change of record takes

    def __init__(self):
        self.overlays = {}
        self.angle = 0.0       # the record on the platter, degrees
        self.arm = self.REST
        self.lift = 1.0        # 1 up, 0 resting on the record
        self.rolled = None     # the incoming record's turn as it rolls in
        self.parts = None

    def build(self):
        a = self.ARM
        tube = shape.line(vec2(-4, 0), vec2(a - 9, 0), 2.2)
        head = shape.rounded_rectangle(a - 11, -2.8, 14, 5.6, 1.4)
        weight = shape.rounded_rectangle(-17, -3.8, 10, 7.6, 2)
        self.parts = (tube, head, weight)

    def label_art(self, track):
        """What's printed on a black record's label: the cover, with each edge's own
        pixels carried on out to the label's edge, so the bits of label beside the
        cover carry on its colours. Made once per track."""
        img = track.sizes.get("label")
        if img is not None:
            return img
        size = self.SQUARE
        full = 2 * self.LABEL + 2
        m = (full - size) // 2
        img = image(full, full)
        img.blit(track.cached(size), vec2(m, m))
        last = m + size - 1
        for k in range(m):
            # the top and bottom rows upward and downward...
            img.blit(img, rect(m, m, size, 1), rect(m, k, size, 1), image.BILINEAR)
            img.blit(img, rect(m, last, size, 1), rect(m, last + 1 + k, size, 1), image.BILINEAR)
        for k in range(m):
            # ...then the side columns outward, the full height, corners and all
            img.blit(img, rect(m, 0, 1, full), rect(k, 0, 1, full), image.BILINEAR)
            img.blit(img, rect(last, 0, 1, full), rect(last + 1 + k, 0, 1, full), image.BILINEAR)
        track.sizes["label"] = img
        return img

    def overlay(self, kind):
        """The grooves, the shine on them and the rim, drawn once and laid over the
        record every frame. The shine stays put while the record turns under it, as
        a light catching real grooves does."""
        img = self.overlays.get(kind)
        if img is not None:
            return img
        r_out = self.R
        size = 2 * r_out + 2
        c = vec2(r_out + 1, r_out + 1)
        img = image(size, size)
        memoryview(img)[:] = bytes(size * size * 4)
        img.antialias = image.X4
        picture = kind == "picture"
        inner = (7 if picture else self.LABEL) + 3
        rings = []
        r = inner
        k = 1
        while r < r_out - 2.5:
            # a wider groove every so often, the gap between two songs
            half = 0.45 if k % 9 else 0.95
            rings.append(shape.arc(c, r - half, r + half, 0, 360))
            r += 1.7
            k += 1
        img.pen = color.rgb(0, 0, 0, 46) if picture else color.rgb(255, 255, 255, 16)
        img.shape(rings)
        glint = color.rgb(255, 255, 255, 40 if picture else 52)
        none = color.rgb(255, 255, 255, 0)
        img.pen = brush.gradient(brush.CONICAL, c.x, c.y, c.x + 1, c.y - 1,
                                 ((0.0, none), (0.06, glint), (0.14, none), (0.5, none), (0.56, glint), (0.64, none), (1.0, none)))
        img.shape(shape.arc(c, inner - 1, r_out - 1, 0, 360))
        img.pen = color.rgb(0, 0, 0, 130)
        img.shape(shape.arc(c, r_out - 1.3, r_out, 0, 360))
        if not picture:
            img.pen = color.rgb(0, 0, 0, 110)
            img.shape(shape.arc(c, self.LABEL - 0.3, self.LABEL + 1.2, 0, 360))
        self.overlays[kind] = img
        return img

    def arm_for(self, r):
        # the arm's angle, in degrees, with the stylus r from the record's centre
        dx = self.CX - self.PX
        dy = self.CY - self.PY
        d = math.sqrt(dx * dx + dy * dy)
        c = (self.ARM * self.ARM + d * d - r * r) / (2 * self.ARM * d)
        c = -1.0 if c < -1 else 1.0 if c > 1 else c
        return math.degrees(math.atan2(dy, dx) - math.acos(c))

    def record(self, track, x, angle, kind):
        cy = self.CY
        r = self.R
        screen.pen = SHADOW
        screen.shape(shape.circle(x + 2, cy + 3, r))
        if kind == "picture":
            screen.pen = brush.image(track.cover, mat3().translate(x, cy).rotate(angle).scale(2 * r / 128).translate(-64, -64), image.BILINEAR)
            screen.shape(shape.circle(x, cy, r))
            screen.blit(self.overlay(kind), vec2(int(x) - r - 1, cy - r - 1))
            screen.pen = color.rgb(0, 0, 0, 120)
            screen.shape(shape.circle(x, cy, 4))
        else:
            screen.pen = color.rgb(17, 17, 19)
            screen.shape(shape.circle(x, cy, r))
            screen.blit(self.overlay(kind), vec2(int(x) - r - 1, cy - r - 1))
            # a round label, the cover on it with only its corners cut off by the
            # label's edge, and its edges' colours carried on round it
            printed = self.label_art(track)
            h = printed.width / 2
            screen.pen = brush.image(printed, mat3().translate(x, cy).rotate(angle).translate(-h, -h), image.BILINEAR)
            screen.shape(shape.circle(x, cy, self.LABEL))
        screen.pen = color.rgb(200, 200, 206)
        screen.shape(shape.circle(x, cy, 1.8))

    def tonearm(self, angle, lift, pal):
        px = self.PX
        py = self.PY
        # the arm's rest, then its shadow, which falls further away as it lifts
        rest = math.radians(self.REST)
        screen.pen = color.rgb(30, 30, 34)
        screen.shape(shape.circle(px + math.cos(rest) * self.ARM, py + math.sin(rest) * self.ARM, 2.6))
        screen.pen = color.rgb(0, 0, 0, 80)
        moved = mat3().translate(px + 1.5 + 3 * lift, py + 2 + 4 * lift).rotate(angle)
        for part in self.parts:
            part.transform = moved
            screen.shape(part)
        screen.pen = color.rgb(48, 48, 54)
        screen.shape(shape.circle(px, py, 7))
        on = mat3().translate(px, py).rotate(angle)
        tube, head, weight = self.parts
        for part in self.parts:
            part.transform = on
        screen.pen = color.rgb(205, 205, 212)
        screen.shape(tube)
        screen.pen = color.rgb(74, 74, 80)
        screen.shape(weight)
        screen.pen = art.pen(pal.accent)
        screen.shape(head)
        screen.pen = color.rgb(170, 170, 178)
        screen.shape(shape.circle(px, py, 4.2))
        screen.pen = color.rgb(40, 40, 44)
        screen.shape(shape.circle(px, py, 1.6))

    def draw(self, f):
        if self.parts is None:
            self.build()
        pal = f.pal
        kind = f.record
        spin = f.rpm * 6 * f.dt        # degrees this frame at full speed
        # a new track swaps records. a look just come on has no old one to roll away,
        # so its record rolls straight in
        s = f.since if f.prev is not None else f.since + 0.8
        swapping = s < self.SWAP
        target = self.arm_for(self.OUTER - f.progress * (self.OUTER - self.INNER))

        if f.fresh:
            # a look just switched to, or the first frame: no swap, the arm where it belongs
            self.arm = target if not swapping else self.REST
            self.lift = 0.0 if not swapping else 1.0

        backdrop(pal)
        screen.antialias = image.X4

        # the platter, its rim just showing round the record
        screen.pen = color.rgb(36, 36, 40)
        screen.shape(shape.circle(self.CX, self.CY, self.R + 2))

        if swapping:
            # the arm lifts and parks, then comes back to the new record's first groove
            if s < 0.6:
                k = easeInOutCubic(stage(s, 0, 0.6))
                self.arm += (self.REST - self.arm) * k
                self.lift = k
            elif s > 1.8:
                k = easeInOutCubic(stage(s, 1.8, 0.6))
                self.arm = self.REST + (target - self.REST) * k
                self.lift = 1 - stage(s, 2.25, 0.35)
            # rolling, a record turns by its distance over its radius
            out = stage(s, 0.3, 0.8)
            if out < 1 and f.prev is not None:
                x = self.CX - easeInCubic(out) * (self.CX + self.R + 6)
                self.record(f.prev, x, self.angle + math.degrees((x - self.CX) / self.R), kind)
            come = stage(s, 0.9, 0.95)
            if come > 0:
                x = self.CX + (1 - easeOutCubic(come)) * (W - self.CX + self.R + 6)
                self.rolled = math.degrees((x - self.CX) / self.R)
                self.record(f.track, x, self.rolled, kind)
        else:
            if self.rolled is not None:
                # the new record has rolled into place: it carries on turning from there
                self.angle = self.rolled
                self.rolled = None
            if f.motion > 0:
                self.angle += spin * f.motion
            # follow the song, smoothly, so a skip back or forward swings the arm over
            self.arm += (target - self.arm) * min(1.0, f.dt * 3)
            self.lift += (0 - self.lift) * min(1.0, f.dt * 4)
            self.record(f.track, self.CX, self.angle, kind)

        self.tonearm(self.arm, self.lift, pal)

        if f.paused:
            pause_badge(16, 15, 10, f.t, stage(f.pause_t, 0, 0.5))
        caption.draw(f)


class Cassette:
    """The cover as the label of a cassette, the title on its strip. The reels turn
    and the tape winds across from one to the other as the song plays. For a new
    track the tape slides up and away as the next follows it up into place."""

    X = 4            # the shell
    Y = 27
    SW = 120
    SH = 76
    HOLES = ((39, 61), (89, 61))
    HOLE = 10
    WINDOW = (51, 54, 26, 14)
    HUB = 6.5        # an empty reel
    LEAST = 7.6      # a reel with its last turns of tape
    REEL = 21        # a full one
    TAPE = 22        # how fast the tape moves, px a second
    SWAP = 0.9       # seconds a change of tape takes
    TRAVEL = 108     # how far the tapes slide, enough to take one right off

    def __init__(self):
        self.fronts = {}
        self.turns = [0.0, 0.0]
        self.hub = None
        self.current = None    # the track whose tape is in
        self.s = 0.0           # how far into its swap, by this look's own clock
        self.started = 0.0
        self.prev_started = 0.0

    def build(self):
        ring = shape.arc(vec2(0, 0), 3.6, self.HUB, 0, 360)
        teeth = []
        for k in range(6):
            tooth = shape.rectangle(-0.9, -4.6, 1.8, 2.2)
            tooth.transform = mat3().rotate(k * 60)
            teeth.append(tooth)
        self.hub = shape.combine([ring] + teeth)

    def front(self, track, pal):
        """Everything on the cassette that doesn't move: the shell, the label with
        the cover on it, the strip and the screws, drawn once per track, with the
        holes and window left clear for the reels behind."""
        img = self.fronts.get(track.key)
        if img is not None:
            return img
        img = image(W, H)
        memoryview(img)[:] = bytes(W * H * 4)
        img.antialias = image.X4
        x, y, w, h = self.X, self.Y, self.SW, self.SH

        img.pen = brush.gradient(brush.LINEAR, 0, y, 0, y + h, ((0.0, art.pen(art.mix(pal.deep, (255, 255, 255), 0.12))), (1.0, art.pen(art.mix(pal.deep, (0, 0, 0), 0.35)))))
        img.shape(shape.rounded_rectangle(x, y, w, h, 5))
        img.pen = color.rgb(255, 255, 255, 40)
        img.shape(shape.rounded_rectangle(x + 2, y, w - 4, 1, 0.5))

        # the label: the middle of the cover, with the holes and window cut out
        lx, ly, lw, lh = 11, 32, 106, 50
        outline = [vec2(lx, ly), vec2(lx + lw, ly), vec2(lx + lw, ly + lh), vec2(lx, ly + lh)]
        holes = []
        for cx, cy in self.HOLES:
            holes.append([vec2(cx + math.cos(a * math.pi / 12) * self.HOLE, cy - math.sin(a * math.pi / 12) * self.HOLE) for a in range(24)])
        wx, wy, ww, wh = self.WINDOW
        holes.append([vec2(wx, wy), vec2(wx, wy + wh), vec2(wx + ww, wy + wh), vec2(wx + ww, wy)])
        label = shape.custom(outline, *holes)
        scale = lw / 128
        img.fill_rule = image.EVEN_ODD
        img.pen = brush.image(track.cover, mat3().translate(lx + lw / 2, ly + lh / 2 + 6).scale(scale).translate(-64, -64), image.BILINEAR)
        img.shape(label)
        img.fill_rule = image.NON_ZERO

        # the strip along the top of the label, with a side "A" box
        img.pen = art.pen(art.mix(pal.light, (255, 255, 255), 0.4), 236)
        img.rectangle(lx, ly, lw, 12)
        img.pen = art.pen(pal.accent)
        img.rectangle(lx + 2, ly + 2, 8, 8)
        img.font = SMALL_FONT
        img.pen = art.pen(pal.ink)
        aw = img.measure_text("A")[0]
        img.text("A", vec2(lx + 6 - aw // 2, ly + 1))

        # clear the holes and window, then rim them
        img.pen = brush.erase()
        for cx, cy in self.HOLES:
            img.shape(shape.circle(cx, cy, self.HOLE))
        img.shape(shape.rounded_rectangle(wx, wy, ww, wh, 2))
        img.pen = color.rgb(0, 0, 0, 120)
        for cx, cy in self.HOLES:
            img.shape(shape.arc(vec2(cx, cy), self.HOLE, self.HOLE + 1.2, 0, 360))
        img.shape(shape.rounded_rectangle(wx - 1, wy - 1, ww + 2, wh + 2, 2).stroke(1.1))

        # the bottom, where the heads go in
        bottom = y + h
        img.pen = art.pen(art.mix(pal.deep, (0, 0, 0), 0.5))
        img.shape(shape.custom([vec2(30, bottom), vec2(36, bottom - 15), vec2(92, bottom - 15), vec2(98, bottom)]))
        img.pen = color.rgb(8, 8, 10)
        img.shape(shape.circle(45, bottom - 7, 2.4))
        img.shape(shape.circle(83, bottom - 7, 2.4))
        img.rectangle(60, bottom - 11, 8, 6)

        # screws
        for sx, sy in ((x + 4, y + 4), (x + w - 4, y + 4), (x + 4, bottom - 4), (x + w - 4, bottom - 4)):
            img.pen = color.rgb(30, 30, 34)
            img.shape(shape.circle(sx, sy, 1.9))
            img.pen = color.rgb(150, 150, 156, 160)
            img.shape(shape.circle(sx - 0.4, sy - 0.4, 0.7))
        self.fronts[track.key] = img
        return img

    def tape(self, track, pal, progress, dy, turning):
        x, y = self.X, self.Y + dy
        bottom = y + self.SH
        screen.pen = SHADOW
        screen.shape(shape.rounded_rectangle(x + 2, y + 3, self.SW, self.SH, 5))
        screen.pen = color.rgb(22, 19, 17)
        screen.rectangle(x + 14, y + 20, self.SW - 28, 36)

        # the tape on each reel: the same length of tape in all, so the areas add up
        full = self.REEL * self.REEL
        least = self.LEAST * self.LEAST
        radii = (math.sqrt(full - progress * (full - least)), math.sqrt(least + progress * (full - least)))
        for k in (0, 1):
            cx, cy = self.HOLES[k]
            cy += dy
            r = radii[k]
            screen.pen = color.rgb(86, 60, 42)
            screen.shape(shape.circle(cx, cy, r))
            screen.pen = color.rgb(58, 39, 28)
            screen.shape(shape.circle(cx, cy, r - 1))
            # the tape moves at the same speed on both reels, so the small one turns faster.
            # both turn anticlockwise as side A plays
            self.turns[k] -= math.degrees(turning * self.TAPE / r)
            self.hub.transform = mat3().translate(cx, cy).rotate(self.turns[k])
            screen.pen = color.rgb(236, 230, 214)
            screen.shape(self.hub)

        screen.blit(self.front(track, pal), vec2(0, dy))
        screen.pen = color.rgb(70, 48, 34)
        screen.rectangle(32, bottom - 1, 64, 1)

        screen.font = SMALL_FONT
        screen.pen = art.pen(pal.ink)
        return y

    def draw(self, f):
        if self.hub is None:
            self.build()
        prev = f.prev
        if f.track is not self.current:
            # a new tape. keep only its front and the outgoing one's, and make them now,
            # before anything moves, so the work can't make a moving tape skip
            self.current = f.track
            keep = (f.track.key, prev.key if prev is not None else None)
            for key in list(self.fronts):
                if key not in keep:
                    del self.fronts[key]
            self.front(f.track, f.pal)
            if prev is not None:
                self.front(prev, prev.palette or f.pal)
            # a look just come on has no old tape: the new one slides up into place alone
            self.s = f.since
            # when each track came, so the old artist's name scrolls on as it was
            self.prev_started = self.started
            self.started = f.t - f.since
        else:
            # the swap's own clock, a short step at most each frame, so a slow frame
            # slows the tape for a moment instead of making it jump
            self.s += min(f.dt, 0.035)
        s = self.s
        swapping = s < self.SWAP

        # the colours shift from the old tape's to the new one's as they change over
        pal = f.pal
        if swapping and prev is not None and prev.palette is not None:
            pal = prev.palette.blend(f.pal, easeInOutCubic(stage(s, 0.1, self.SWAP - 0.2)))
        screen.antialias = image.X4
        backdrop(pal, art.mix(pal.deep, pal.bg, 0.4))

        # the time above and the artist below, behind the tape as it comes and goes.
        # in a swap, the old track's until its tape has gone, then the new one's,
        # fading across
        info = f.track
        position = f.position
        duration = f.duration
        scroll = f.since
        fade = 1.0
        if swapping and prev is not None:
            half = self.SWAP / 2
            if s < half:
                info = prev
                duration = prev.duration
                position = int(f.prev_progress * duration)
                scroll = f.t - self.prev_started
            fade = clamp01(abs(s - half) / 0.2)
        if f.caption != "off":
            screen.font = SMALL_FONT
            if f.paused and int(f.pause_t * 2) % 2 == 0:
                screen.pen = art.pen(pal.accent, int(255 * fade))
                marquee("PAUSED", 0, 9, W, 0, f.speed)
            elif not f.paused:
                screen.pen = art.pen(pal.light, int(210 * fade))
                marquee(f"{clock_text(position)} / {clock_text(duration)}", 0, 9, W, 0, f.speed)
            if info.artist:
                screen.pen = art.pen(pal.accent, int(255 * fade))
                marquee(info.artist, 4, 109, W - 8, scroll, f.speed)
        elif f.paused:
            pause_badge(64, 13, 9, f.t, stage(f.pause_t, 0, 0.5))

        titled = f.caption != "off"
        if swapping:
            # one smooth slide: the old tape goes up and off the top as the new one
            # follows it up from below and comes to rest
            k = easeInOutCubic(stage(s, 0, self.SWAP))
            if prev is not None:
                y = self.tape(prev, prev.palette or f.pal, f.prev_progress, int(-k * self.TRAVEL), 0)
                if titled:
                    marquee(prev.title, 23, y + 6, 92, 0, f.speed, centre=False)
            y = self.tape(f.track, f.pal, f.progress, int((1 - k) * self.TRAVEL), 0)
            if titled:
                marquee(f.track.title, 23, y + 6, 92, 0, f.speed, centre=False)
        else:
            y = self.tape(f.track, f.pal, f.progress, 0, f.motion * f.dt)
            if titled:
                marquee(f.track.title, 23, y + 6, 92, f.since, f.speed, centre=False)


class Cover:
    """The cover itself, edge to edge. A light glints across it now and then, a
    thin bar along the bottom shows how far through the song it is, and a new
    track turns the old cover over like a card."""

    FLIP = 0.8
    SHINE_EVERY = 13.0
    SHINE = 1.3

    def __init__(self):
        self.shine_t = 0.0

    def draw(self, f):
        pal = f.pal
        screen.antialias = image.X4
        # a look just come on turns its cover up from edge on
        s = f.since / self.FLIP if f.prev is not None else 0.5 + f.since / self.FLIP
        if s < 1:
            screen.pen = art.pen(pal.bg)
            screen.clear()
            if s < 0.5:
                img = f.prev.cover
                k = math.cos(s * math.pi)
            else:
                img = f.track.cover
                k = -math.cos(s * math.pi)
            w = max(1, int(W * k))
            h = H - int(14 * (1 - k))
            dst = rect((W - w) // 2, (H - h) // 2, w, h)
            screen.blit(img, rect(0, 0, img.width, img.height), dst)
            # the side turning away is in shade
            screen.pen = color.rgb(0, 0, 0, int(140 * (1 - k)))
            screen.rectangle(dst.x, dst.y, dst.w, dst.h)
            return

        screen.blit(f.track.cover, vec2(0, 0))

        # the glint, only while playing
        self.shine_t += f.dt * (1 if f.motion > 0.9 else 0)
        phase = self.shine_t % self.SHINE_EVERY
        if f.since > 2 and phase < self.SHINE:
            k = easeInOutCubic(phase / self.SHINE)
            c = -50 + 230 * k
            glow = color.rgb(255, 255, 255, 95)
            none = color.rgb(255, 255, 255, 0)
            screen.pen = brush.gradient(brush.LINEAR, c - 40, c - 40, c + 40, c + 40, ((0.0, none), (0.4, none), (0.5, glow), (0.6, none), (1.0, none)))
            screen.rectangle(0, 0, W, H)

        if f.paused:
            fade = stage(f.pause_t, 0, 0.6)
            screen.pen = brush.saturation(int(-170 * fade))
            screen.rectangle(0, 0, W, H)
            screen.pen = brush.darken(int(60 * fade))
            screen.rectangle(0, 0, W, H)
            pause_badge(64, 56, 15, f.t, fade)

        if f.caption != "always":
            screen.pen = color.rgb(0, 0, 0, 130)
            screen.rectangle(0, H - 2, W, 2)
            screen.pen = art.pen(pal.accent)
            screen.rectangle(0, H - 2, int(W * f.progress), 2)
        caption.draw(f)


class Glow:
    """The cover over soft lights in its own colours that drift slowly round
    behind it, with the title and artist below. A new track's colours seep in as
    its cover grows into place."""

    ART = 76
    AX = 26
    AY = 8
    # each light's colour, how fast it wanders in x and y, and where it starts
    LIGHTS = (("accent", 0.11, 0.07, 0.0), ("second", 0.08, 0.13, 2.1), ("mid", 0.05, 0.09, 4.2))
    SEEP = 1.6

    def __init__(self):
        self.clock = 0.0

    def draw(self, f):
        pal = f.pal
        if f.prev is not None and f.prev.palette is not None and f.since < self.SEEP:
            pal = f.prev.palette.blend(pal, easeInOutCubic(f.since / self.SEEP))
        screen.antialias = image.X4
        # the lights slow to a crawl when paused
        self.clock += f.dt * (0.15 + 0.85 * f.motion)
        t = self.clock

        screen.pen = art.pen(pal.bg)
        screen.clear()
        for name, fx, fy, start in self.LIGHTS:
            x = 64 + 52 * math.sin(t * fx * 6.283 / 4 + start)
            y = 60 + 46 * math.sin(t * fy * 6.283 / 4 + start * 1.7)
            r = 70
            c = getattr(pal, name)
            screen.pen = brush.gradient(brush.RADIAL, x, y, x + r, y, ((0.0, art.pen(c, 200)), (0.5, art.pen(c, 90)), (1.0, art.pen(c, 0))))
            screen.shape(shape.circle(x, y, r))
        screen.pen = color.rgb(0, 0, 0, 25)
        screen.rectangle(0, 0, W, H)

        a = self.ART
        screen.pen = color.rgb(0, 0, 0, 110)
        screen.shape(shape.rounded_rectangle(self.AX + 2, self.AY + 3, a, a, 3))
        grow = stage(f.since, 0, 0.7)
        if grow < 1:
            if f.prev is not None:
                screen.alpha = int(255 * (1 - grow))
                screen.blit(f.prev.cached(a), vec2(self.AX, self.AY))
            k = 0.82 + 0.18 * easeOutCubic(grow)
            size = int(a * k)
            screen.alpha = int(255 * clamp01(grow * 1.6))
            screen.blit(f.track.cached(a), rect(0, 0, a, a), rect(self.AX + (a - size) // 2, self.AY + (a - size) // 2, size, size), image.BILINEAR)
            screen.alpha = 255
        else:
            screen.blit(f.track.cached(a), vec2(self.AX, self.AY))

        if f.paused:
            fade = stage(f.pause_t, 0, 0.6)
            screen.pen = brush.saturation(int(-150 * fade))
            screen.rectangle(self.AX, self.AY, a, a)
            pause_badge(self.AX + a // 2, self.AY + a // 2, 13, f.t, fade)

        bar = self.AY + a + 4
        screen.pen = color.rgb(255, 255, 255, 50)
        screen.rectangle(self.AX, bar, a, 2)
        screen.pen = art.pen(pal.accent)
        screen.rectangle(self.AX, bar, int(a * f.progress), 2)

        if f.caption != "off":
            screen.font = TITLE_FONT
            screen.pen = WHITE
            marquee(f.track.title, 4, bar + 5, W - 8, f.since, f.speed)
            if f.track.artist:
                screen.font = SMALL_FONT
                screen.pen = art.pen(pal.light, 220)
                marquee(f.track.artist, 4, bar + 19, W - 8, f.since, f.speed)


LOOKS = {"vinyl": Vinyl, "cassette": Cassette, "cover": Cover, "glow": Glow}
