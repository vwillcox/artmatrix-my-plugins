# Stack Clock: the time built from falling blocks. each digit is built piece by piece, each
# piece steered and turned into place as if someone were playing; under the time a
# falling-block well plays itself. before each minute it keeps a column open, and as the
# minute turns a long bar drops down it and clears the rows, which knocks out the digit
# that changes; it is rebuilt from new pieces. on the hour a bigger clear rebuilds the
# whole time in a new set of colours. no words on screen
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
})
twelve = cfg["hours"] == "12"
colours = cfg["colours"] if cfg["colours"] in COLOUR_NAMES else "hourly"
pace = cfg["pace"] if cfg["pace"] in PACE_NAMES else "normal"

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
    global face, well, art, pending
    Fm, Wm, A = parts["face"], parts["well"], parts["art"]
    Fm.FONT = parts["font"]
    A.setup(parts["vec"], Fm, Wm)
    local, _ = clock()
    pal = palette(local)
    face = Fm.Face(pal)
    face.assemble(digits(local))
    well = Wm.Well(pal, pace)
    art = A.Art()
    pending = None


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
        rebuild(new, pal)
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
    global loading, last, pending, missed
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


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("hours", ("24", "12")), ("colours", COLOUR_NAMES), ("pace", PACE_NAMES)):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
