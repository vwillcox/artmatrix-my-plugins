# Vortex: a tube shooter that plays itself. a claw-shaped ship rides the rim of a glowing
# wireframe tube, shooting down its lanes at the things that climb up them; each level
# is a new tube, reached by diving down the last one. no words on screen: lives, level
# and powers are little pictures and dots. after a game, a bar for each recent game
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "vortex"
SKILLS = ("beginner", "average", "skilled", "expert")
PACES = {"slow": 0.8, "normal": 1.0, "fast": 1.25}

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "pace": "normal",  # how fast the game runs
    "glow": "on",  # trails behind moving lines
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] != "off"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/vortex")
        except OSError:
            pass
        return "/sd/vortex/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "tubes"), ("game", "pilot"), ("art",))
LADDER_TIME = 5.5

parts = {}
loading = 0
game = None
pilot = None
art = None
history = []  # the level each recent game reached, oldest first
ladder_t = -1.0
last = None
crashes = []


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


def loader(step):
    # rings closing in while the game loads
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    ink = v.ink(50, 90, 255)
    for k in range(step + 1):
        v.ring(screen, v.params, 64, 64, 60 - k * 14, ink)


def new_game():
    global game, pilot
    game = parts["game"].Game()
    pilot = parts["pilot"].Pilot(skill)


def build():
    global art, history
    G, P, A = parts["game"], parts["pilot"], parts["art"]
    G.setup(parts["tubes"])
    P.setup(G)
    A.setup(parts["vec"], G)
    art = A.Art(glow)
    history = load_history()
    new_game()


def update():
    # a crash is written to a log and a new game starts, unless it keeps happening, when
    # it's passed on to the firmware
    global game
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
        if parts.get("game") is not None and art is not None:
            new_game()


def run():
    global loading, last, ladder_t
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
    dt = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    dt = min(dt, 0.05)
    G = parts["game"]
    g = game
    if ladder_t >= 0:
        ladder_t += dt
        art.ladder(screen, history, ladder_t, LADDER_TIME, g.colours)
        if ladder_t >= LADDER_TIME:
            ladder_t = -1.0
            new_game()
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
    art.draw(screen, g, dt)
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("pace", tuple(PACES)), ("glow", ("on", "off"))):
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
        return "<tr><td>No games yet: the first starts when Vortex is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(levels)),
        ("Best level", "%d" % max(levels)),
        ("Last game", "level %d" % levels[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(levels[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
