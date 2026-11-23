# Coast Road: a road race that drives itself. A little electric roadster with a glowing
# tail-light strip races the clock down an endless coast road: cliffs and surf,
# lighthouses, wind farms, fishing villages, forests, tunnels and bridges, from dawn to
# night. Gate arches top up the time bar; when it runs out the game is over. No words on
# screen: time, speed and stages are bars and pips. After a game, a bar for each recent
# game, then the next one starts
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "coast_road"
SKILLS = ("beginner", "average", "skilled", "expert")
SCENERY = ("mixed", "coast", "forest", "night")
TRAFFIC = ("light", "normal", "heavy")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the driver drives
    "scenery": "mixed",  # which roads, or always night
    "traffic": "normal",  # how busy the road is
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
scenery = cfg["scenery"] if cfg["scenery"] in SCENERY else "mixed"
traffic = cfg["traffic"] if cfg["traffic"] in TRAFFIC else "normal"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/coast_road")
        except OSError:
            pass
        return "/sd/coast_road/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "atlas"), ("track", "game"), ("pilot", "art"))
LADDER_TIME = 5.5

parts = {}
loading = 0
game = None
pilot = None
art = None
history = []  # the stages each recent game reached, oldest first
ladder_t = -1.0
last = None
crashes = []


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            return [int(x) for x in json.load(f).get("stages", [])][-30:]
    except (OSError, ValueError, TypeError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"stages": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(step):
    # a road's lane dashes running in while the game loads
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    for k in range(step + 1):
        v.fill(screen, v.params, 62, 100 - k * 26, 66, 116 - k * 26, v.ink(120, 244, 206))


def new_game():
    global game, pilot
    game = parts["game"].Game(scenery, traffic)
    pilot = parts["pilot"].Pilot(skill)


def build():
    global art, history
    Tr, G, P, A = parts["track"], parts["game"], parts["pilot"], parts["art"]
    Tr.setup(parts["atlas"])
    G.setup(Tr, parts["atlas"])
    P.setup(G, Tr)
    A.setup(parts["vec"], G, Tr, parts["atlas"])
    art = A.Art()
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
    left = dt
    while left > 1e-6:
        h = min(left, 1 / 30)
        left -= h
        pilot.update(g, h)
        g.step(h)
        for e in g.events:
            if e[0] == "over":
                history.append(e[1])
                del history[:-30]
                save_history()
        art.events(g)
        g.events = []
    art.draw(screen, g, dt)
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("scenery", SCENERY), ("traffic", TRAFFIC)):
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
    stages = load_history()
    if not stages:
        return "<tr><td>No games yet: the first starts when Coast Road is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(stages)),
        ("Most stages", "%d" % max(stages)),
        ("Last game", "%d stages" % stages[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(stages[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
