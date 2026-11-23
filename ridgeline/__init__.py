# Ridgeline: a tank battle that plays itself, seen through the periscope of a tank on
# an open plain. enemy machines come over the ridges (slow heavy tanks, fast skimmers,
# hopping mortar walkers and the odd homing drone) and the pilot turns, drives, dodges
# and fires among crystals, broken pylons and wrecks, all in glowing wireframe lines.
# no words on screen: life pips, a reload bar, rank chevrons and a little tank for
# each kill. after a game, a bar for each recent game
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "ridgeline"
SKILLS = ("beginner", "average", "skilled", "expert")
PACES = {"slow": 0.8, "normal": 1.0, "fast": 1.25}
PALETTES = ("shifting", "dusk", "storm", "ice", "ember")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "palette": "shifting",  # each battle its own sky, or always one
    "glow": "on",  # lines leave a fading glow
    "pace": "normal",  # how fast the game runs
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
palette = cfg["palette"] if cfg["palette"] in PALETTES else "shifting"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] != "off"


def save_path():
    # the SD card if there is one, else beside the plugin (and when run from a computer
    # over mpremote mount, always beside it, so the board's card isn't touched)
    if __name__.startswith("/remote"):
        return __name__ + "/games.json"
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/ridgeline")
        except OSError:
            pass
        return "/sd/ridgeline/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec",), ("shapes", "game"), ("pilot",), ("art",))
LADDER_TIME = 6.0

parts = {}
loading = 0
game = None
pilot = None
art = None
history = []  # [battle reached, kills] for each recent game, oldest first
ladder_t = -1.0
last = None
crashes = []


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            out = []
            for g in json.load(f).get("games", [])[-30:]:
                out.append([int(g[0]), int(g[1])])
            return out
    except (OSError, ValueError, TypeError, IndexError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"games": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(step):
    # the visor's shutter opening a notch for each part loaded
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    gap = step * 10
    ink = v.ink(80, 215, 255)
    v.line(screen, v.SCREEN, 14, 56 - gap, 113, 56 - gap, ink)
    v.line(screen, v.SCREEN, 14, 57 + gap, 113, 57 + gap, ink)


def new_game():
    global game, pilot
    game = parts["game"].Game()
    pilot = parts["pilot"].Pilot(skill)


def build():
    global art, history
    G, P, A = parts["game"], parts["pilot"], parts["art"]
    P.setup(G)
    A.setup(parts["vec"], G, parts["shapes"])
    art = A.Art(glow, palette)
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
        art.ladder(screen, history, ladder_t, LADDER_TIME)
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
                history.append([e[1], e[2]])
                del history[:-30]
                save_history()
        seen = len(g.events)
    art.draw(screen, g, dt * PACES[pace], pilot.target)
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("palette", PALETTES), ("pace", tuple(PACES)),
                         ("glow", ("on", "off"))):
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
    games = load_history()
    if not games:
        return "<tr><td>No games yet: the first starts when Ridgeline is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(games)),
        ("Most kills", "%d" % max(k for b, k in games)),
        ("Furthest battle", "%d" % max(b for b, k in games)),
        ("Last game", "battle %d, %d kills" % (games[-1][0], games[-1][1])),
        ("Recent kills", ", ".join("%d" % k for b, k in reversed(games[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
