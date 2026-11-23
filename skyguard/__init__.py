# Skyguard: a side-scrolling planet-defence shooter that plays itself. a ship flies left
# and right over a long planet that wraps round, guarding little domed pods on the ground
# from raiders that snatch them and climb away. lose every pod and the planet cracks apart.
# no words on screen: lives, shockwaves and the minimap are little pictures and dots.
# after a game, a bar for each recent game
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "skyguard"
SKILLS = ("beginner", "average", "skilled", "expert")
SPEEDS = {"normal": 1.0, "fast": 1.3}
LOOKS = ("varied", "violet", "emerald", "ember", "ice", "coral", "acid")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "speed": "normal",  # how fast the game runs
    "look": "varied",  # a new look for each planet, or always the one named
    "trails": "on",  # the ship's exhaust leaves a fading trail
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
speed = cfg["speed"] if cfg["speed"] in SPEEDS else "normal"
look = cfg["look"] if cfg["look"] in LOOKS else "varied"
trails = cfg["trails"] != "off"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/skyguard")
        except OSError:
            pass
        return "/sd/skyguard/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "planet"), ("game", "pilot"), ("art",))
LADDER_TIME = 5.5

parts = {}
loading = 0
built = 0
game = None
pilot = None
art = None
history = []  # the wave each recent game reached, oldest first
ladder_t = -1.0
last = None
crashes = []


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            return [int(x) for x in json.load(f).get("waves", [])][-30:]
    except (OSError, ValueError, TypeError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"waves": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(step):
    # a planet's edge rising while the game loads
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    ink = v.ink(255, 120, 240)
    v.ring(screen, v.params, 64, 64 + 190 - step * 14, 150, ink)


def new_game():
    global game, pilot
    game = parts["game"].Game()
    pilot = parts["pilot"].Pilot(skill)


def build(step):
    # the last of loading, over two frames: the pictures, then the first planet
    global history
    G, P, A = parts["game"], parts["pilot"], parts["art"]
    if step == 0:
        G.setup(parts["planet"])
        P.setup(G)
        A.setup(parts["vec"], G, parts["planet"])
        return A.Art(trails, look)
    history = load_history()
    new_game()
    return None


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
    global loading, last, ladder_t, art, built
    now = time.ticks_ms()
    if game is None:
        if loading < len(LOAD_ORDER):
            for name in LOAD_ORDER[loading]:
                parts[name] = part(name)
            loading += 1
            gc.collect()
            loader(loading)
            return
        if built == 0:
            art = build(0)
            built = 1
            loader(loading + 1)
            return
        build(1)
        last = now
    dt = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    dt = min(dt, 0.05)
    G = parts["game"]
    g = game
    if ladder_t >= 0:
        ladder_t += dt
        art.ladder(screen, g, history, ladder_t, LADDER_TIME)
        if ladder_t >= LADDER_TIME:
            ladder_t = -1.0
            new_game()
        return
    left = dt * SPEEDS[speed]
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
    for key, choices in (("skill", SKILLS), ("speed", tuple(SPEEDS)), ("look", LOOKS), ("trails", ("on", "off"))):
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
    waves = load_history()
    if not waves:
        return "<tr><td>No games yet: the first starts when Skyguard is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(waves)),
        ("Best", "wave %d" % max(waves)),
        ("Last game", "wave %d" % waves[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(waves[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
