# Starlane: a space trader that plays itself, in green wireframe. a commander trades
# between the stars of a procedural galaxy, fights pirates, mines rocks, docks at
# spinning stations and slowly buys a better ship, with a director choosing the shots.
# there are no words on screen: everything is shown by the pictures, gauges and radar.
# the career is saved after every visit to a station. with "cheer" on, the green
# phosphor takes the CheerLights colour, read over plain HTTP while the game is on screen,
# at most every 30 s and only while docked at a station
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
    "cheer": "off",  # the phosphor in the CheerLights colour
})
skill = cfg["skill"] if cfg["skill"] in SKILLS else "capable"
personality = cfg["personality"] if cfg["personality"] in PERSONALITIES else "trader"
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
glow = cfg["glow"] == "on"
cheer = cfg["cheer"] == "on"


# main.py drops this module from sys.modules when its settings are saved, so the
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

# how each CheerLights colour shows on the panel (the feed's web colours are dim or muddy
# as light), as the CheerLights Scenes plugin has them
VIVID = {
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 48, 255), "cyan": (0, 255, 230),
    "white": (255, 255, 255), "warmwhite": (255, 190, 110), "oldlace": (255, 190, 110),
    "purple": (150, 0, 255), "magenta": (255, 0, 200), "yellow": (255, 220, 0),
    "orange": (255, 100, 0), "pink": (255, 80, 150),
}
POLL_MS = 30000
RETRY_MS = 60000


class Feed:
    # the latest colour from ThingSpeak channel 1417 over plain HTTP (no TLS handshake to
    # stall a frame); as the Gingerbread Clock reads it
    def __init__(self):
        from fetch import AsyncFetch

        self.AsyncFetch = AsyncFetch
        self.api = AsyncFetch("api.thingspeak.com", use_tls=False, timeout=10)
        self.api.on_complete(self._done)
        self.api.on_error(self._failed)
        self.busy = False
        self.next_at = None
        self.colour = None
        self.known = False  # a colour has been read
        self.serial = 0  # goes up when the colour changes

    def due(self):
        return self.next_at is None or time.ticks_diff(time.ticks_ms(), self.next_at) >= 0

    def update(self):
        t = time.ticks_ms()
        if not self.busy:
            if not self.due():
                return
            try:
                self.api.fetch("/channels/1417/feeds.json?results=1", interval=0)
            except Exception:  # noqa: BLE001
                self.api.reset()
                self.next_at = time.ticks_add(t, RETRY_MS)
                return
            self.busy = True
        try:
            status = self.api.update()
        except Exception as e:  # noqa: BLE001
            print(NAME + ": cheerlights poll failed:", repr(e))
            self.busy = False
            self.next_at = time.ticks_add(t, RETRY_MS)
            return
        if status == self.AsyncFetch.DONE or status == self.AsyncFetch.ERROR:
            self.busy = False

    def _failed(self, fetch):
        self.next_at = time.ticks_add(time.ticks_ms(), RETRY_MS)
        return True

    def _done(self, fetch):
        self.next_at = time.ticks_add(time.ticks_ms(), POLL_MS)
        try:
            name = (fetch.to_json()["feeds"][-1].get("field1") or "").strip().lower()
        except Exception:  # noqa: BLE001
            return
        rgb = VIVID.get(name)
        if rgb is not None and (not self.known or rgb != self.colour):
            self.colour = rgb
            self.known = True
            self.serial += 1


def cheer_colour():
    f = K.feed
    return f.colour if cheer and f is not None and f.known else None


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
    ink = w.ink(*w.tint((60, 200, 110), cheer_colour()))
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
    # the modules outlive a settings save, so they may still be in the last colour
    vi.paint(cheer_colour(), sc)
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
    K.painted = K.feed.serial if K.feed is not None else 0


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
    global loading, last, game, shown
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
        last = shown = now
    gap = time.ticks_diff(now, last) / 1000 if last is not None else 0.033
    last = now
    if gap > 0.5:
        # we've been off screen: carry on from something worth seeing
        game.resume()
        gap = 0.033
        shown = now
    game.frame(min(gap, 0.05))
    if cheer:
        poll(now)


shown = 0  # when the game last came on screen


def poll(now):
    # the feed is read, and a new colour painted on, only while docked at a station, where
    # the screens are calm, and not as the game fades in (main.py's fades want quick
    # frames). on the board the first read stalls a frame about 280 ms (DNS) and a
    # repaint about 190 ms, which would show in flight
    f = K.feed
    g = game
    quiet = g.mode == "docked" and time.ticks_diff(now, shown) > 2500
    if f is None:
        if not quiet:
            return
        try:
            f = K.feed = Feed()
        except Exception as e:  # noqa: BLE001
            print(NAME + ": no cheerlights:", repr(e))
            return
    if f.busy or (quiet and f.due()):
        f.update()
    if f.serial != K.painted and quiet:
        # a new colour: repaint everything that holds the old one
        K.painted = f.serial
        parts["view"].paint(f.colour, parts["screens"])
        g.v.repaint()
        g.s.repaint()


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    for key, choices in (("skill", SKILLS), ("personality", PERSONALITIES), ("pace", tuple(PACES)),
                         ("glow", ("on", "off"))):
        value = form.get(key, cfg[key])
        out[key] = value if value in choices else cfg[key]
    out["cheer"] = "on" if form.get("cheer") == "on" else "off"  # an unticked box isn't posted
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
