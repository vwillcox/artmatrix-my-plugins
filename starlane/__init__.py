# Starlane: a space trader that plays itself, in green wireframe. a commander trades
# between the stars of a procedural galaxy, fights pirates, mines rocks, docks at
# spinning stations and slowly buys a better ship, with a director choosing the shots.
# there are no words on screen: everything is shown by the pictures, gauges and radar.
# the career is saved after every visit to a station
import gc
import json
import os
import sys
import time

from plugin_config import plugin_config

NAME = "starlane"
SKILLS = ("rookie", "capable", "veteran", "ace")
PERSONALITIES = ("trader", "hunter", "miner", "pirate", "explorer")
PACES = {"slow": 0.75, "normal": 1.0, "fast": 1.4}

cfg = plugin_config(NAME, {
    "skill": "capable",  # how well the commander flies and fights
    "personality": "trader",  # what they do with their life
    "pace": "normal",  # how fast the game runs
    "glow": "off",  # phosphor afterglow behind moving lines
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "capable"
personality = cfg["personality"] if cfg["personality"] in PERSONALITIES else "trader"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] == "on"


def save_path():
    # the SD card if there is one, else beside the plugin
    try:
        os.stat("/sd")
        try:
            os.mkdir("/sd/starlane")
        except OSError:
            pass
        return "/sd/starlane/career.json"
    except OSError:
        return __name__ + "/career.json"


SAVE = save_path()

# the game is loaded a piece at a time over the first few frames, so the screen never
# stalls for long
parts = {}
game = None
loading = 0
last = None
crashes = []  # when the game last fell over, to give up if it keeps doing so
LOAD_ORDER = (("wire", "galaxy", "market", "ships"), ("hulls",), ("space", "career", "starmap"),
              ("view", "screens", "director"))


def part(name):
    return __import__(__name__ + "/" + name)


def loader(step):
    # rings while the game loads
    screen.pen = color.black
    screen.clear()
    w = parts.get("wire")
    if w is None:
        return
    w.frame(128, 128)
    ink = w.ink(60, 200, 110)
    for k in range(step + 1):
        w.ring(screen, w.params, 64, 64, 8 + k * 12, ink)


def build():
    global game
    g, mk, sh, hu = parts["galaxy"], parts["market"], parts["ships"], parts["hulls"]
    sp, ca, wi, vi, sc, di = (parts["space"], parts["career"], parts["wire"], parts["view"], parts["screens"],
                              parts["director"])
    mk.setup(g)
    ca.setup(g, mk, sh)
    sp.S, sp.H, sp.G = sh, hu, g
    vi.setup(wi, hu, sp, sh, g)
    sc.setup(wi, g, mk, sh, hu, parts["starmap"])
    di.setup(sp, vi, ca)
    career, found = ca.load(SAVE, personality, skill)
    sp.CAREER = career
    world = sp.World()
    pilot = sp.Pilot(skill, personality)
    view = vi.View()
    screens = sc.Screens(view)

    def save(c):
        ca.save(c, SAVE)

    game = di.Director(world, view, screens, pilot, career, {"pace": PACES[pace], "glow": glow}, save)
    game.dock(arrived=False, resume=found)


def update():
    # a crash mid-game is written to a log and the game picks up again from the last save,
    # unless it keeps happening, when it's passed on to the firmware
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
        game = None


def run():
    global loading, last, game
    now = time.ticks_ms()
    if game is None:
        if loading < len(LOAD_ORDER):
            for name in LOAD_ORDER[loading]:
                parts[name] = part(name)
            loading += 1
            gc.collect()
            loader(loading)
            return
        build()
        last = now
    gap = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    if gap > 0.5:
        # we've been off screen: carry on from something worth seeing
        game.resume()
        gap = 0.033
    game.frame(min(gap, 0.05))


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("personality", PERSONALITIES), ("pace", tuple(PACES)),
                         ("glow", ("on", "off"))):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
    if form.get("restart") == "yes":
        try:
            os.remove(SAVE)
        except OSError:
            pass


def career_rows():
    # the commander's record, for the settings page
    try:
        with open(SAVE) as f:
            c = json.load(f)
    except (OSError, ValueError):
        return "<tr><td>No commander yet: one starts when Starlane is first shown.</td></tr>"
    ranks = ((0, "Greenhorn"), (6, "Spacer"), (18, "Navigator"), (45, "Veteran"), (110, "Ace"), (260, "Legend"))
    rank = ranks[0][1]
    for need, label in ranks:
        if c.get("kills", 0) >= need:
            rank = label
    legal = ("Clean", "Offender", "Fugitive")
    points = c.get("legal_points", 0)
    law = legal[2 if points >= 60 else 1 if points >= 20 else 0]
    rows = (
        ("Commander", "%s (%s)" % (c.get("name", "?"), "generation %d" % c.get("generation", 1))),
        ("Rank", "%s, %d kills" % (rank, c.get("kills", 0))),
        ("Credits", "%d" % c.get("credits", 0)),
        ("Ship", c.get("ship", "?")[:1].upper() + c.get("ship", "?")[1:]),
        ("Fittings", ", ".join(c.get("equipment", [])) or "none"),
        ("Day", "%d, %d jumps" % (c.get("day", 1), c.get("jumps", 0))),
        ("Legal status", law),
        ("Ships lost", "%d" % c.get("deaths", 0)),
    )
    out = "".join("<tr><td>%s</td><td>%s</td></tr>" % r for r in rows)
    for line in reversed(c.get("log", [])[-6:]):
        out += "<tr><td></td><td><small>%s</small></td></tr>" % line
    fame = c.get("fame", [])
    if fame:
        out += "<tr><td>Before them</td><td><small>%s</small></td></tr>" % "<br>".join(
            "%s, %s, %d cr, %d days" % tuple(f) for f in reversed(fame))
    return out
