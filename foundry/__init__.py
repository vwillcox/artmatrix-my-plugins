# Foundry: a first-person corridor shooter that plays itself, drawn in textured 3D by
# pico3d. a small maintenance robot works its way through a half-abandoned automated
# foundry overrun by rogue machines: molten channels, conveyor halls, crucible chambers.
# it finds key cogs, opens their doors and rides each level's exit lift, fighting spark
# drones, crusher drums, welding arms and press-walkers with its arc welder. no words
# on screen: health, charge, keys, spare robots and progress are bars, pips and cogs.
# after a game, a bar for each recent game
import gc
import json
import math
import os
import random
import sys
import time

from plugin_config import plugin_config

NAME = "foundry"
SKILLS = ("beginner", "average", "skilled", "expert")
PACES = {"slow": 0.8, "normal": 1.0, "fast": 1.25}
GLOWS = {"dim": 0.55, "normal": 1.0, "bright": 1.5}
ORDERS = ("order", "shuffle")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "pace": "normal",  # how fast the game runs
    "glow": "normal",  # how much light the molten metal throws
    "order": "order",  # levels in order, or shuffled each time round
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] if cfg["glow"] in GLOWS else "normal"
order = cfg["order"] if cfg["order"] in ORDERS else "order"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/foundry")
        except OSError:
            pass
        return "/sd/foundry/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "cells", "atlas"), ("level", "game"), ("pilot",), ("view",), ("art",))
LADDER_TIME = 6.0
LEVELS = sorted(f for f in os.listdir(__name__ + "/data") if f.startswith("lv") and f.endswith(".bin"))

parts = {}
loading = 0
game = None
pilot = None
view = None
art = None
history = []  # levels cleared in each recent game, oldest first
ladder_t = -1.0
last = None
crashes = []
cache = {}


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            return [int(x) for x in json.load(f).get("levels", [])][-30:]
    except (OSError, ValueError, TypeError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"levels": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(n):
    # one level kept at a time: the one being played
    if n not in cache:
        cache.clear()
        gc.collect()
        cache[n] = parts["level"].Level(__name__ + "/data/" + LEVELS[n])
    return cache[n]


def loading_screen(step, total):
    # cogs lighting up while the game loads or a level is built
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    for k in range(total):
        ink = v.ink(255, 140, 30) if k < step else v.ink(50, 30, 20)
        v.rect(screen, 40 + k * 10, 60, 7, 7, ink)


def new_game():
    global game, pilot
    n = len(LEVELS)
    seq = list(range(n))
    if order == "shuffle":
        for i in range(n - 1, 0, -1):
            j = random.randrange(i + 1)
            seq[i], seq[j] = seq[j], seq[i]
    game = parts["game"].Game(loader, n, seq)
    pilot = parts["pilot"].Pilot(skill)


def build():
    global view, art, history
    P = parts
    P["level"].setup(P["cells"])
    P["game"].setup(P["vec"], P["cells"])
    P["pilot"].setup(P["game"], P["vec"], P["cells"], P["level"])
    P["view"].setup(P["vec"], P["cells"], P["atlas"], P["level"], P["game"])
    P["art"].setup(P["vec"], P["game"], P["atlas"], P["view"])
    P["view"].engine_cores()
    view = P["view"].View(__name__, GLOWS[glow])
    art = P["art"].Art(view)
    history = load_history()
    new_game()


def update():
    # a crash is written to a log and a new game starts, unless it keeps happening, when
    # it's passed on to the firmware
    try:
        run()
    except Exception as e:
        now = time.ticks_ms()
        recent = [t for t in crashes if time.ticks_diff(now, t) < 120000]
        recent.append(now)
        crashes[:] = recent
        try:
            with open(SAVE[:SAVE.rfind("/")] + "/errors.txt", "a") as f:
                f.write("--- crash %d\n" % len(recent))
                sys.print_exception(e, f)
        except Exception:
            pass
        if len(recent) > 3:
            raise
        if parts.get("game") is not None and view is not None:
            new_game()


def run():
    global loading, last, ladder_t
    now = time.ticks_ms()
    if view is None:
        if loading < len(LOAD_ORDER):
            for name in LOAD_ORDER[loading]:
                parts[name] = part(name)
            loading += 1
            gc.collect()
            loading_screen(loading, len(LOAD_ORDER) + 1)
            return
        build()
        loading_screen(len(LOAD_ORDER) + 1, len(LOAD_ORDER) + 1)
        last = now
        return
    dt = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    dt = min(dt, 0.05)
    G = parts["game"]
    g = game
    if ladder_t >= 0:
        ladder_t += dt
        art.ladder(screen, history, ladder_t, LADDER_TIME)
        if ladder_t >= LADDER_TIME:
            ladder_t = -1.0
            new_game()
        return
    if view.level is not g.level or view.meshes is None:
        # a new level: build its meshes a slice at a time, the game waiting
        if view.level is not g.level:
            view.begin(g.level)
        view.build(48)
        lv = g.level
        loading_screen(1 + (view.k * 7) // max(1, lv.nopen), 8)
        return
    left = dt * PACES[pace]
    seen = len(g.events)  # the events stay in the list until drawn: count each once
    while left > 1e-6:
        h = min(left, 1 / 30)
        left -= h
        pilot.update(g, h)
        g.step(h)
        for e in g.events[seen:]:
            if e[0] == "over":
                history.append(e[1])
                del history[:-30]
                save_history()
        seen = len(g.events)
        if g.level is not view.level:
            break
    if g.level is not view.level:
        g.events = []
        return
    view.animate(dt)
    ex, ey, ez, yaw, pitch = camera(G, g)
    view.draw(g, ex, ey, ez, yaw, pitch)
    art.frame(screen, g, dt, 0)
    g.events = []
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


def camera(G, g):
    # the robot's eye: a little bob as it walks, shaken when hit, slumping when scrapped,
    # rising on the exit lift
    ey = 0.45 + 0.012 * abs(math.sin(g.walked * 7.0))
    yaw = g.yaw
    pitch = 0.0
    if g.hurt_t > 0:
        yaw += (random.random() - 0.5) * 0.05
    if g.state == G.DYING:
        f = min(1.0, g.state_t / 0.9)
        ey = 0.45 - 0.3 * f
        pitch = 0.45 * f
        yaw += 0.25 * f
    elif g.state == G.EXITING:
        ey = 0.45 + 0.7 * g.state_t / G.EXIT_TIME
        pitch = 0.15
    return g.x, ey, g.z, yaw, pitch


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("pace", tuple(PACES)), ("glow", tuple(GLOWS)), ("order", ORDERS)):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
    if form.get("forget") == "yes":
        try:
            os.remove(SAVE)
        except OSError:
            pass


def games_rows():
    levels = load_history()
    if not levels:
        return "<tr><td>No games yet: the first starts when Foundry is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(levels)),
        ("Most levels cleared", "%d" % max(levels)),
        ("Last game", "%d levels cleared" % levels[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(levels[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
