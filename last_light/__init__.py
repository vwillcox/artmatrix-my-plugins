# Last Light: a harbour town at night under a sky of falling meteor fragments, and three
# lighthouses that send up flares to bloom into rings of light and burst them before they
# land. it plays itself. no words on screen: flares left are pips under each lighthouse,
# the wave is a row of pips, and between waves the lit windows are counted up as dots.
# when the last light goes out, a tower for each recent game shows how long it lasted
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "last_light"
SKILLS = ("beginner", "average", "skilled", "expert")
PACES = {"calm": 0.8, "normal": 1.0, "fierce": 1.3}
SKY_CHOICES = ("mixed", "night", "dusk", "aurora")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "pace": "normal",  # how fast the game runs
    "glow": "on",  # long glowing trails and echoing rings
    "sky": "mixed",  # the colours the sky takes, a new one each wave
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] != "off"
sky = cfg["sky"] if cfg["sky"] in SKY_CHOICES else "mixed"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/last_light")
        except OSError:
            pass
        return "/sd/last_light/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "town"), ("game", "pilot"), ("art",))
LADDER_TIME = 5.5

parts = {}
loading = 0
game = None
pilot = None
art = None
history = []  # the wave each recent game reached, oldest first
ladder_t = -1.0
last = None
crashes = []


def error_log():
    return SAVE[:SAVE.rfind("/")] + "/errors.txt"


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            return [int(x) for x in json.load(f).get("waves", [])][-30:]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"waves": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(step):
    # three lamps lighting while the game loads
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    for k in range(step):
        v.glow(screen, v.params, 24 + k * 40, 64, 4, v.rgb(255, 232, 160), 255)


def new_game():
    global game, pilot
    game = parts["game"].Game()
    pilot = parts["pilot"].Pilot(skill)
    art.new_game()


def build():
    global art, history
    G, P, A, Tn, V = parts["game"], parts["pilot"], parts["art"], parts["town"], parts["vec"]
    G.setup(Tn)
    P.setup(G, Tn, V)
    A.setup(V, G, Tn)
    art = A.Art(glow, sky)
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
            with open(error_log(), "a") as f:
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
                history.append(e[1])
                del history[:-30]
                save_history()
        seen = len(g.events)
    art.draw(screen, g, dt * PACES[pace])
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("pace", tuple(PACES)), ("glow", ("on", "off")),
                         ("sky", SKY_CHOICES)):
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
        return "<tr><td>No games yet: the first starts when Last Light is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(waves)),
        ("Longest", "%d waves" % max(waves)),
        ("Last game", "%d waves" % waves[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(waves[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
