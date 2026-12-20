# Stack Clock: the time built from falling blocks. each digit is built piece by piece, each
# piece steered and turned into place as if someone were playing; under the time a
# falling-block well plays itself. before each minute it keeps a column open, and as the
# minute turns a long bar drops down it and clears the rows, which knocks out the digit
# that changes; it is rebuilt from new pieces. on the hour a bigger clear rebuilds the
# whole time in a new set of colours. no words on screen. optionally the time is built in
# shades of the CheerLights colour (read over the internet while the clock is on screen)
import gc
import json
import os
import sys
import time

import timezones
from plugin_config import plugin_config

NAME = "stack_clock"
COLOUR_NAMES = ("hourly", "fixed")
PACE_NAMES = ("calm", "normal", "busy")

# a set of colours for each hour (the hour picks one), the first also the fixed set
PALETTES = (
    (0xFF5E3A, 0xFFA028, 0x50D2FF, 0x5AF078, 0xC878FF, 0xFFE650),
    (0x3A5EFF, 0x28D2DC, 0x78FFA0, 0x50A0FF, 0xB4DCFF, 0x2878C8),
    (0x46E66E, 0x78C828, 0x5AF0DC, 0xD2F05A, 0x3CC8A0, 0xAAFFAA),
    (0xC864FF, 0xFF6EC8, 0x78B4FF, 0xFFAA5A, 0xFFE678, 0x96FFC8),
    (0x3CA0FF, 0x5AFFB4, 0xFF5AC8, 0xAA6EFF, 0x78FF78, 0xDCB4FF),
    (0x7850FF, 0xFF5078, 0xFF8C3C, 0xFFC85A, 0xB45ADC, 0xFFAAAA),
)

cfg = plugin_config(NAME, {
    "hours": "24",  # 24 or 12
    "colours": "hourly",  # a new set of colours each hour, or always the same
    "pace": "normal",  # how fast the well below plays
    "cheer": "off",  # on: the time is built in shades of the CheerLights colour
})
twelve = cfg["hours"] == "12"
colours = cfg["colours"] if cfg["colours"] in COLOUR_NAMES else "hourly"
pace = cfg["pace"] if cfg["pace"] in PACE_NAMES else "normal"
cheer = cfg["cheer"] == "on"

LOAD_ORDER = (("vec", "font"), ("face", "well"), ("art",))

parts = {}
loading = 0
face = None
well = None
art = None
last = None
crashes = []
tick = None
tick_at = 0
pending = None  # the minute the well's bar will change: [due ticks_ms, hour, new text]
missed = 0
on_at = 0  # ticks_ms the clock came on screen
cheer_seen = 0  # the CheerLights colour (its feed's serial) the time was last built in


# main.py drops this module from sys.modules when its settings are saved, so the
# CheerLights feed is kept on an object under a key of its own, which main.py lets go
# when the plugin is switched off
class Keep:
    pass


KEY = "plugins." + NAME + ".keep"
K = sys.modules.get(KEY)
if K is None:
    K = Keep()
    K.feed = None
    sys.modules[KEY] = K


def part(name):
    return __import__(__name__ + "/" + name)


def clock():
    # the local time in whole seconds, and how far into this second we are
    global tick, tick_at
    now = time.time()
    local = now + timezones.utc_offset(now) * 60
    ms = time.ticks_ms()
    if local != tick or time.ticks_diff(ms, tick_at) >= 1000:
        tick, tick_at = local, ms
    return local, min(999, time.ticks_diff(ms, tick_at)) / 1000.0


def digits(local):
    # the four characters shown; dashes until the board's clock has been set
    tm = time.gmtime(local)
    if tm[0] < 2025:
        return "----"
    h, m = tm[3], tm[4]
    if twelve:
        return "%2d%02d" % (h % 12 or 12, m)
    return "%02d%02d" % (h, m)


def palette(local):
    if colours == "fixed":
        return PALETTES[0]
    return PALETTES[time.gmtime(local)[3] % len(PALETTES)]


def face_colours(pal):
    # the digits' colours: shades of the CheerLights colour once it's known, if it's wanted
    global cheer_seen
    f = K.feed
    if cheer and f is not None and f.known:
        cheer_seen = f.serial
        return shades(f.colour)
    return pal


def error_log():
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/" + NAME)
        except OSError:
            pass
        return "/sd/" + NAME + "/errors.txt"
    except OSError:
        return __name__ + "/errors.txt"


def loader(step):
    screen.pen = color.black
    screen.clear()


def build():
    global face, well, art, pending, on_at
    Fm, Wm, A = parts["face"], parts["well"], parts["art"]
    Fm.FONT = parts["font"]
    A.setup(parts["vec"], Fm, Wm)
    local, _ = clock()
    pal = palette(local)
    face = Fm.Face(face_colours(pal))
    face.assemble(digits(local))
    well = Wm.Well(pal, pace)
    art = A.Art()
    pending = None
    on_at = time.ticks_ms()


def update():
    # a crash is written to a log and the clock starts again, unless it keeps happening,
    # when it's passed on to the firmware
    try:
        run()
    except Exception as e:
        now = time.ticks_ms()
        recent = [t for t in crashes if time.ticks_diff(now, t) < 120000]
        recent.append(now)
        crashes[:] = recent
        try:
            with open(error_log(), "a") as f:
                f.write("--- crash %d\n" % len(recent))
                sys.print_exception(e, f)
        except Exception:
            pass
        if len(recent) > 3:
            raise
        if all(parts.get(n) is not None for n in ("face", "well", "art")):
            build()


def change(p, rows):
    # the bar has landed (or the minute passed without it): the digits that change are
    # knocked out, nearest the clear first, and rebuilt
    global pending
    pending = None
    due, hour, new = p
    F = parts["face"]
    if hour:
        local, _ = clock()
        pal = palette(local)
        well.palette = pal
        rebuild(new, face_colours(pal))
    else:
        changing = [i for i in range(4) if face.chars[i] != new[i]]
        for n, i in enumerate(reversed(changing)):
            face.change(i, new[i], 0.15 * n)
    # sparks rise from the cleared rows to the time
    W = parts["well"]
    for r in rows or [W.TOP + W.WROWS - 1]:
        for k in range(4):
            face.fx.append(("rise", (W.LEFT + 1 + k * 4) * F.CELL, r * F.CELL, 0xFFFFFF, 3, 150))


def rebuild(new, pal=None):
    # the whole time, colon and all, is cleared and built again (on the hour, and when
    # the time moves sideways in 12-hour mode)
    F = parts["face"]
    for (c, r) in F.COLON:
        for dc, dr in ((0, 0), (1, 0), (0, 1), (1, 1)):
            face.fx.append(("burst", (c + face.shift + dc) * F.CELL + 2, (r + dr) * F.CELL + 2, 0xFFFFFF, 2, 35))
    face.shift = F.shift_for(new)
    for i in range(4):
        face.change(i, new[i], 0.12 * i, pal)
    face.new_colon(0.9)


def run():
    global loading, last, pending, missed, on_at
    now = time.ticks_ms()
    if art is None:
        if loading < len(LOAD_ORDER):
            for name in LOAD_ORDER[loading]:
                parts[name] = part(name)
            loading += 1
            gc.collect()
            loader(loading)
            return
        build()
        last = now
    gap = time.ticks_diff(now, last)
    last = now
    local, frac = clock()
    sec = local % 60
    left = 60 - sec - frac  # seconds to the next minute
    shown = digits(local)
    nxt = digits(local - sec + 60)
    W = parts["well"]
    if gap > 1500:
        # back on screen: the time rains in afresh, and any bar that was due is forgotten
        face.assemble(shown)
        pending = None
        on_at = now
        well.plan = None
        well.keep = None
        if well.piece is not None and well.piece.bar:
            well.piece = None
    dt = min(gap / 1000, 0.05)
    if pending is None:
        if not face.busy() and face.text() != shown:
            # the clock jumped (set for the first time, or the clocks went forward)
            if parts["face"].shift_for(shown) != face.shift:
                rebuild(shown)
            else:
                for n, i in enumerate([i for i in range(4) if face.chars[i] != shown[i]]):
                    face.change(i, shown[i], 0.15 * n)
        elif nxt != shown and well.over is None:
            hour = nxt[:2] != shown[:2]
            if left <= well.setup:
                pending = [time.ticks_add(now, int(left * 1000)), hour, nxt]
                well.plan_bar(pending[0], hour)
    to_bar = left
    if pending is not None:
        to_bar = time.ticks_diff(pending[0], now) / 1000
        if to_bar < -1.2:
            # the bar never came (the well topped out): change anyway
            missed += 1
            well.plan = None
            well.keep = None
            change(pending, [])
    well.step(dt, to_bar)
    for e in well.events:
        if e[0] == "bar" and pending is not None:
            change(pending, e[2])
    well.events = []
    face.step(dt)
    art.draw(screen, face, well, dt, frac, to_bar if pending is not None else left)
    if cheer:
        cheer_step(now, left)


# ---------------------------------------------------------------- the CheerLights colour
# how each CheerLights colour shows on the panel (the feed's web colours are dim or muddy
# as light), as in the CheerLights Scenes plugin
VIVID = {
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 48, 255), "cyan": (0, 255, 230),
    "white": (255, 255, 255), "warmwhite": (255, 190, 110), "oldlace": (255, 190, 110),
    "purple": (150, 0, 255), "magenta": (255, 0, 200), "yellow": (255, 220, 0),
    "orange": (255, 100, 0), "pink": (255, 80, 150),
}
# the digits' shades of it: (brightness of 256, then towards white of 256), so pieces
# side by side still read apart and the blocks keep their bevels
SHADES = ((256, 0), (176, 0), (216, 0), (256, 100), (150, 0), (236, 45))
POLL_MS = 30000
RETRY_MS = 60000


def shades(rgb):
    out = []
    for k, w in SHADES:
        c = 0
        for i in range(3):
            v = (rgb[i] * k) >> 8
            c |= (v + (((255 - v) * w) >> 8)) << (8 * i)
        out.append(c)
    return tuple(out)


class Feed:
    # the latest colour from ThingSpeak channel 1417 over plain HTTP (no TLS handshake to
    # stall a frame), at most every 30 seconds
    def __init__(self):
        from fetch import AsyncFetch

        self.AsyncFetch = AsyncFetch
        self.api = AsyncFetch("api.thingspeak.com", use_tls=False, timeout=10)
        self.api.on_complete(self._done)
        self.api.on_error(self._failed)
        self.busy = False
        self.next_at = None
        self.colour = None
        self.known = False  # a colour has been read
        self.serial = 0  # goes up each time the colour changes

    def due(self):
        return self.next_at is None or time.ticks_diff(time.ticks_ms(), self.next_at) >= 0

    def update(self):
        t = time.ticks_ms()
        if not self.busy:
            if not self.due():
                return
            try:
                self.api.fetch("/channels/1417/feeds.json?results=1", interval=0)
            except Exception:  # noqa: BLE001
                self.api.reset()
                self.next_at = time.ticks_add(t, RETRY_MS)
                return
            self.busy = True
        try:
            status = self.api.update()
        except Exception as e:  # noqa: BLE001
            print(NAME + ": cheerlights poll failed:", repr(e))
            self.busy = False
            self.next_at = time.ticks_add(t, RETRY_MS)
            return
        if status == self.AsyncFetch.DONE or status == self.AsyncFetch.ERROR:
            self.busy = False

    def _failed(self, fetch):
        self.next_at = time.ticks_add(time.ticks_ms(), RETRY_MS)
        return True

    def _done(self, fetch):
        self.next_at = time.ticks_add(time.ticks_ms(), POLL_MS)
        try:
            feeds = fetch.to_json()["feeds"]
            name = (feeds[-1].get("field1") or "").strip().lower()
        except Exception:  # noqa: BLE001
            return
        rgb = VIVID.get(name)
        if rgb is not None and (not self.known or rgb != self.colour):
            self.colour = rgb
            self.known = True
            self.serial += 1


def cheer_step(now, left):
    # the feed is read only while the clock is on screen and at a quiet moment: no digit
    # being built or cleared, no bar on its way, not in the seconds before the minute (the
    # first read can stall for a DNS lookup) and not as the clock comes on screen. a new
    # colour rebuilds the whole time in it, as the hour does
    quiet = (pending is None and well.over is None and left > 5 and not face.busy()
             and time.ticks_diff(now, on_at) > 2500)
    f = K.feed
    if f is None:
        if not quiet:
            return
        try:
            f = K.feed = Feed()
        except Exception as e:  # noqa: BLE001
            print(NAME + ": no cheerlights:", repr(e))
            return
    if quiet and f.known and f.serial != cheer_seen:
        rebuild(face.text(), face_colours(None))  # the frame after the read, not with it
    elif f.busy or (quiet and f.due()):
        f.update()


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("hours", ("24", "12")), ("colours", COLOUR_NAMES), ("pace", PACE_NAMES)):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    out["cheer"] = "on" if form.get("cheer") == "on" else "off"  # a switch that's off isn't posted
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
