# Rock Clock: the time, kept by a little ship in a glowing vector rock-blasting game. the
# ship clears the rocks drifting above and below the digits; as each minute turns it
# shoots the changing digit apart and the pieces spin back together as the new one. before
# each hour a saucer comes to fight it, and its blast on the hour breaks the whole time.
# no words on screen
import gc
import json
import os
import sys
import time

import timezones
from plugin_config import plugin_config

NAME = "rock_clock"
LOOK_NAMES = ("neon", "white")
ROCK_NAMES = ("calm", "some", "lots")

cfg = plugin_config(NAME, {
    "hours": "24",  # 24 or 12
    "look": "neon",  # neon colours, or all white like an old vector screen
    "rocks": "some",  # how many rocks drift about
    "glow": "on",  # moving lines leave a fading glow
})
twelve = cfg["hours"] == "12"
look = cfg["look"] if cfg["look"] in LOOK_NAMES else "neon"
rocks = cfg["rocks"] if cfg["rocks"] in ROCK_NAMES else "some"
glow = cfg["glow"] != "off"

LOAD_ORDER = (("vec",), ("face", "world"), ("art",))

parts = {}
loading = 0
face = None
world = None
art = None
last = None
crashes = []
tick = None
tick_at = 0


def part(name):
    return __import__(__name__ + "/" + name)


def clock():
    # the local time in whole seconds, and how far into this second we are (from the ms
    # since it ticked over: right to within a frame, after the first second on screen)
    global tick, tick_at
    now = time.time()
    local = now + timezones.utc_offset(now) * 60
    ms = time.ticks_ms()
    if local != tick or time.ticks_diff(ms, tick_at) >= 1000:
        tick, tick_at = local, ms
    return local, min(999, time.ticks_diff(ms, tick_at)) / 1000.0


def digits(local):
    # the four characters the clock shows. the board's clock starts in 2021 until it has
    # been set: dashes until then
    tm = time.gmtime(local)
    if tm[0] < 2025:
        return "----"
    h, m = tm[3], tm[4]
    if twelve:
        return "%2d%02d" % (h % 12 or 12, m)
    return "%02d%02d" % (h, m)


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
    v = parts.get("vec")
    if v is None:
        return
    ink = v.ink(110, 215, 255)
    for k in range(step):
        v.ring(screen, v.params, 64, 64, 4 + k * 6, ink)


def build():
    global face, world, art
    F, W, A = parts["face"], parts["world"], parts["art"]
    W.F = F
    A.setup(parts["vec"], F, W)
    local, _ = clock()
    face = F.Face()
    face.assemble(digits(local))
    world = W.World(face, rocks)
    if art is None:
        art = A.Art(look, glow)


def update():
    # a crash is written to a log and the game starts again, unless it keeps happening,
    # when it's passed on to the firmware
    global world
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
        if all(parts.get(n) is not None for n in ("face", "world", "art")):
            build()


def run():
    global loading, last
    now = time.ticks_ms()
    if world is None:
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
    if gap > 1500:
        # back on screen: the time flies in afresh
        world.came_back()
        face.assemble(shown)
    dt = min(gap / 1000, 0.05)
    world.schedule(now, left, shown, digits(local - sec + 60))
    face.step(dt)
    world.step(dt)
    art.draw(screen, world, face, dt, frac)


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("hours", ("24", "12")), ("look", LOOK_NAMES), ("rocks", ROCK_NAMES),
                         ("glow", ("on", "off"))):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
