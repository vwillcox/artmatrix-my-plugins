# Delve: a cave digger that plays itself. a little miner digs through each cave for gems,
# with boulders and gems falling and rolling round it, glowmites that burst into gems
# when a boulder lands on them, red hunters that chase it, and crystal moss creeping
# through the open spaces; once it has enough gems the exit opens and it's on to the next,
# harder cave in new colours. no words on screen: lives, gems needed and the time left
# are little pictures and bars. after a game, a bar for each recent game
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "delve"
SKILLS = ("beginner", "average", "skilled", "expert")
PACES = {"slow": 0.75, "normal": 1.0, "fast": 1.3}
SIZES = ("small", "normal", "large")
DARK = ("never", "some", "always")

cfg = plugin_config(NAME, {
    "skill": "average",  # how well the pilot plays
    "pace": "normal",  # how fast the game runs
    "size": "normal",  # how big the caves are
    "dark": "some",  # caves lit only by the digger's lamp
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
size = cfg["size"] if cfg["size"] in SIZES else "normal"
dark = cfg["dark"] if cfg["dark"] in DARK else "some"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/delve")
        except OSError:
            pass
        return "/sd/delve/games.json"
    except OSError:
        return __name__ + "/games.json"


SAVE = save_path()
LOAD_ORDER = (("vec", "cave"), ("tiles", "pilot"), ("game",), ("art",))
LADDER_TIME = 5.5
MAX_TICKS = 2  # ticks a frame at most, if a frame ran long

parts = {}
loading = 0
game = None
art = None
history = []  # the caves each recent game cleared, oldest first
ladder_t = -1.0
last = None
acc = 0
crashes = []
upcoming = [None]  # the next game, being made during the bars after a game


def part(name):
    return __import__(__name__ + "/" + name)


def load_history():
    try:
        with open(SAVE) as f:
            return [int(x) for x in json.load(f).get("caves", [])][-30:]
    except (OSError, ValueError, TypeError):
        return []


def save_history():
    try:
        with open(SAVE, "w") as f:
            json.dump({"caves": history[-30:], "skill": skill}, f)
    except OSError:
        pass


def loader(step):
    # an upright crystal growing while the game loads
    screen.pen = color.black
    screen.clear()
    v = parts.get("vec")
    if v is None:
        return
    c = v.ink(255, 178, 40)
    hi = v.ink(255, 238, 170)
    lo = v.ink(190, 96, 10)
    h = 6 + step * 7
    w = 3 + step * 2
    for y in range(-h, h + 1):
        half = w if abs(y) < h - w else h - abs(y)
        v.rect(screen, 64 - half, 64 + y, half, 1, hi)
        v.rect(screen, 64, 64 + y, half + 1, 1, c if y < h // 2 else lo)


def new_game(lazy=False):
    # lazy: the first cave is made a step a frame (see run), else all at once
    global game, acc
    game = parts["game"].Game(skill, size, lazy=lazy)
    acc = 0
    if game.s is not None:
        art.snap(game)


def made(g):
    # a step more of a lazy game's first cave and colours: True once it has started
    g.work(1)
    if art.prefetch(0) and g.made is not None:
        g.start()
        art.snap(g)
        return True
    return False


def build():
    global art, history
    G, A = parts["game"], parts["art"]
    G.setup(parts["cave"], parts["pilot"])
    A.setup(parts["vec"], parts["tiles"], parts["cave"], G)
    art = A.Art(dark)
    history = load_history()
    new_game(True)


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
    global loading, last, ladder_t, acc, game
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
    dt = time.ticks_diff(now, last) if last is not None else 33
    last = now
    if dt > 100:
        dt = 100  # back on screen after a while: carry on from where it was
    G = parts["game"]
    g = game
    if g.s is None:  # the first cave is still being made
        if not made(g):
            loader(len(LOAD_ORDER))
            return
    if ladder_t >= 0:
        # the next game's first cave is made while the bars show
        ladder_t += dt / 1000
        art.ladder(screen, history, ladder_t, LADDER_TIME)
        if upcoming[0] is None:
            upcoming[0] = G.Game(skill, size, lazy=True)
        ok = upcoming[0].s is not None or made(upcoming[0])
        if ladder_t >= LADDER_TIME and ok:
            ladder_t = -1.0
            game = upcoming[0]
            upcoming[0] = None
            acc = 0
        return
    tick = int(G.TICK / PACES[pace])
    acc += dt
    n = 0
    while acc >= tick and n < MAX_TICKS:
        acc -= tick
        g.tick()
        n += 1
    if acc > tick:
        acc = tick
    if n == 0:
        g.decide()  # the pilot thinks between ticks, so the work is spread out
        g.work(1)  # and the next cave is made a step at a time, while the iris is shut
    art.draw(screen, g, acc / tick, dt)
    if g.done:
        history.append(g.cleared)
        del history[:-30]
        save_history()
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("pace", tuple(PACES)), ("size", SIZES), ("dark", DARK)):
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
    caves = load_history()
    if not caves:
        return "<tr><td>No games yet: the first starts when Delve is shown.</td></tr>"
    rows = (
        ("Games", "%d" % len(caves)),
        ("Most caves cleared", "%d" % max(caves)),
        ("Last game", "%d caves" % caves[-1]),
        ("Recent", ", ".join("%d" % x for x in reversed(caves[-10:]))),
    )
    return "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
