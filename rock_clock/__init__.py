# Rock Clock: the time, kept by a little ship in a glowing vector rock-blasting game. the
# ship clears the rocks drifting above and below the digits; as each minute turns it
# shoots the changing digit apart and the pieces spin back together as the new one. before
# each hour a saucer comes to fight it, and its blast on the hour breaks the whole time.
# no words on screen. an optional switch colours the time in the CheerLights colour (from
# the custom firmware's CheerLights service the moment it changes, or else read over plain
# HTTP only while the clock is on screen, every 15 s, and only when no minute or hour is
# being played out: see cheer.py)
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
    "cheer": "off",  # the time in the CheerLights colour
})
twelve = cfg["hours"] == "12"
look = cfg["look"] if cfg["look"] in LOOK_NAMES else "neon"
rocks = cfg["rocks"] if cfg["rocks"] in ROCK_NAMES else "some"
glow = cfg["glow"] != "off"
cheer = cfg["cheer"] == "on"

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
on_at = 0  # ticks_ms the clock came on screen


# main.py only drops this module from sys.modules when its settings are saved, so the
# CheerLights feed is kept on an object under a key of its own. the key reads as this
# plugin's, so main.py lets it go when the plugin is switched off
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
    global loading, last, on_at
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
        on_at = now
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
        on_at = now
    dt = min(gap / 1000, 0.05)
    world.schedule(now, left, shown, digits(local - sec + 60))
    face.step(dt)
    world.step(dt)
    art.draw(screen, world, face, dt, frac)
    if cheer:
        cheerlights(now, left)


# ---------------------------------------------------------------- the CheerLights colour
VIVID = {
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 48, 255), "cyan": (0, 255, 230),
    "white": (255, 255, 255), "warmwhite": (255, 190, 110), "oldlace": (255, 190, 110),
    "purple": (150, 0, 255), "magenta": (255, 0, 200), "yellow": (255, 220, 0),
    "orange": (255, 100, 0), "pink": (255, 80, 150),
}


def cheerlights(now, left):
    # a new colour goes on while the digits are whole (they flash into it); a read is
    # started only while nothing is being played out, not in the seconds before a minute
    # (the first read can stall for DNS) and not while the clock fades in (main.py's fades
    # want short frames). cheer.py does the rest
    global cheer
    f = K.feed
    if f is None:
        try:
            f = K.feed = part("cheer").Cheer(NAME)
        except Exception as e:
            print(NAME + ": no cheerlights:", repr(e))
            cheer = False
            return
    whole = not face.busy()
    rgb = VIVID.get(f.name)  # a colour off the palette leaves the last one
    if rgb is not None and whole and art.tint(rgb):
        for i in range(4):
            face.flash[i] = 0.8
    f.update(whole and world.event is None and world.saucer is None and left > 9
             and time.ticks_diff(now, on_at) > 2500)


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("hours", ("24", "12")), ("look", LOOK_NAMES), ("rocks", ROCK_NAMES),
                         ("glow", ("on", "off"))):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    out["cheer"] = "on" if form.get("cheer") == "on" else "off"  # a switch that's off isn't posted
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
