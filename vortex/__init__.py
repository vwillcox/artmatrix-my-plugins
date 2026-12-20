# Vortex: a tube shooter that plays itself. a claw-shaped ship rides the rim of a glowing
# wireframe tube, shooting down its lanes at the things that climb up them; each level
# is a new tube, reached by diving down the last one. no words on screen: lives, level
# and powers are little pictures and dots. after a game, a bar for each recent game.
# optionally the tube takes the CheerLights colour (from the custom firmware's CheerLights
# service the moment it changes, or else polled over plain HTTP only while Vortex is on
# screen, every 15 s, and a poll only starts in the dive between tubes or on the scoreboard
# after a game: see cheer.py)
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
    "cheer": "off",  # the tube in the CheerLights colour
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "average"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] != "off"
cheer = cfg["cheer"] == "on"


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
on_at = 0  # when Vortex came on screen
crashes = []


# ---------------------------------------------------------- the CheerLights colour
# main.py only drops this module from sys.modules when its settings are saved, so the feed
# is kept on an object under a key of its own. The key reads as this plugin's, so main.py
# lets it go when the plugin is switched off.
class Keep:
    pass


KEY = "plugins." + NAME + ".keep"
K = sys.modules.get(KEY)
if K is None:
    K = Keep()
    K.feed = None
    sys.modules[KEY] = K

# how each CheerLights colour shows on the panel (the feed's own web colours are dim or
# muddy as light), as in the CheerLights Scenes plugin
VIVID = {
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 48, 255), "cyan": (0, 255, 230),
    "white": (255, 255, 255), "warmwhite": (255, 190, 110), "oldlace": (255, 190, 110),
    "purple": (150, 0, 255), "magenta": (255, 0, 200), "yellow": (255, 220, 0),
    "orange": (255, 100, 0), "pink": (255, 80, 150),
}
MIN_LUMA = 100  # dark colours are lifted towards white to this, about as bright as Vortex's own blue


pair_for = None
pair = None


def cheer_pair(rgb):
    # the tube in the CheerLights colour, lifted if it's dark; the ship and its lane in the
    # contrast colour of whichever of Vortex's own tube colours is nearest, so they never
    # vanish into the tube
    global pair_for, pair
    if rgb is pair_for:
        return pair
    r, g, b = rgb
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    if luma < MIN_LUMA:
        k = (MIN_LUMA - luma) / (255 - luma)
        r, g, b = (int(c + (255 - c) * k + 0.5) for c in (r, g, b))
    best = None
    for t in parts["tubes"].TUBES:
        tube, lit = t[4]
        d = abs(tube[0] - r) + abs(tube[1] - g) + abs(tube[2] - b)
        if best is None or d < best:
            best, partner = d, lit
    pair_for, pair = rgb, ((r, g, b), partner)
    return pair


def poll(g, now):
    # cheer.py reads the colour while Vortex is on screen; a read is only started in the dive
    # between tubes or on the scoreboard after a game (the first read can stall a frame for
    # DNS), never in the seconds it fades in (main.py's fades want short frames)
    global cheer
    f = K.feed
    if f is None:
        try:
            f = K.feed = part("cheer").Cheer(NAME)
        except Exception as e:  # noqa: BLE001
            print(NAME + ": no cheerlights:", repr(e))
            cheer = False
            return
    f.update((ladder_t >= 0 or g.state == parts["game"].HYPER) and time.ticks_diff(now, on_at) > 2500)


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
    global loading, last, ladder_t, on_at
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
        last = on_at = now
    elif last is None or time.ticks_diff(now, last) > 1500:
        on_at = now  # on screen again
    dt = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    dt = min(dt, 0.05)
    G = parts["game"]
    g = game
    tint = None
    if cheer:
        poll(g, now)
        f = K.feed
        rgb = VIVID.get(f.name) if f is not None else None
        if rgb is not None:
            tint = cheer_pair(rgb)
            g.colours = tint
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
    if tint is not None:
        g.colours = tint  # each new level puts back its tube's own colours
    art.draw(screen, g, dt)
    if g.state == G.OVER and g.state_t >= G.OVER_TIME:
        ladder_t = 0.0


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("pace", tuple(PACES)), ("glow", ("on", "off"))):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    out["cheer"] = "on" if form.get("cheer") == "on" else "off"  # a switch that's off isn't posted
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
