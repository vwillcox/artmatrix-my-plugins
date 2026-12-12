# CheerLights Scenes: scenes for the 128 x 128 Art Matrix that follow the CheerLights
# colour, the one colour that anyone in the world can set and every CheerLights light
# then shows (cheerlights.com). Coloured snow that piles up in layers of the recent
# colours, strings of lights, a tree, a snow globe, a winter street, fire, fireworks, a lava
# lamp, a plain glow, the Earth at night or a disco ball; or a tour of them all. When the colour changes it glides to the new one and its name shows.
import time

from plugin_config import plugin_config


def _mod(name):
    return __import__(__name__ + "/" + name)


K = _mod("kern")
C = _mod("common")
FONT = _mod("font")
FEED = _mod("feed").get()

THEMES = ("snow", "lights", "bulbs", "tree", "globe", "street", "fire", "fireworks", "lava", "glow", "earth", "disco", "skyline", "stained", "wheel", "bauble", "lighthouse", "forest", "fountain")
MODULES = {"bulbs": "lights"}  # bulbs is the lights scene showing the recent colours
# scenes being made: they run if the setting names them, but aren't on the settings page or
# the tour until they are finished
WIP = ()
TOURS = (30, 60, 120, 300)

cfg = plugin_config("cheerlights", {
    "theme": "snow",  # one of THEMES, or tour
    "tour": "60",  # seconds a scene shows on the tour
    "name": "change",  # show the colour's name: change, always or never
    "countdown": "on",  # the tree's countdown to Christmas Day: on or off
})
theme_choice = cfg["theme"] if cfg["theme"] in THEMES or cfg["theme"] in WIP or cfg["theme"] == "tour" else "snow"
try:
    tour_seconds = int(cfg["tour"])
except ValueError:
    tour_seconds = 60
if tour_seconds not in TOURS:
    tour_seconds = 60
tour_choice = str(tour_seconds)
name_choice = cfg["name"] if cfg["name"] in ("change", "always", "never") else "change"
countdown_choice = "off" if cfg["countdown"] == "off" else "on"

BACK = 1500  # ms without a frame that means it went off screen and came back
FADE = 1200  # ms to fade from one scene to the next
GLIDE = 1600  # ms for the colour to glide to a new one
BANNER = 6000  # ms the name shows after a change
BANNER_EDGE = 400  # ms to fade it in and out
WAITING = (255, 190, 110)  # the colour until the first reading: warm white


class Ctx:
    # what a scene gets each frame
    def __init__(self):
        self.K = K
        self.C = C
        self.rgb = WAITING  # the colour now, gliding to target
        self.target = WAITING
        self.hist = [WAITING]  # recent colours, newest first, never empty
        self.serial = 0  # goes up with each new colour
        self.fresh = False  # the newest colour is news
        self.t = 0  # ms on screen
        self.back = True  # just came on screen
        self.countdown = countdown_choice == "on"  # the tree counts down to Christmas


ctx = Ctx()
modules = {}
active = None  # the scene showing
active_mod = None
last = None
seen = -1
glide_from = WAITING
glide_left = 0
banner_left = 0
fade_left = 0
tour_at = 0
tour_n = 0


def scene(name):
    m = MODULES.get(name, name)
    mod = modules.get(m)
    if mod is None:
        mod = _mod(m)
        modules[m] = mod
    return mod


def pick():
    global tour_at, tour_n
    if theme_choice != "tour":
        return theme_choice
    if ctx.t - tour_at >= tour_seconds * 1000:
        tour_at = ctx.t
        tour_n = (tour_n + 1) % len(THEMES)
    return THEMES[tour_n]


def colours(dt):
    global seen, glide_from, glide_left, banner_left
    if FEED.serial != seen:
        first = seen == -1
        seen = FEED.serial
        if FEED.history:
            ctx.hist = [h[0] for h in FEED.history]
            if ctx.hist[0] != ctx.target or first:
                glide_from = ctx.rgb
                ctx.target = ctx.hist[0]
                glide_left = GLIDE
            ctx.serial += 1
            ctx.fresh = FEED.fresh
            if FEED.fresh:
                banner_left = BANNER
    if glide_left > 0:
        glide_left = max(0, glide_left - dt)
        k = 256 - glide_left * 256 // GLIDE
        k = k * k * (768 - 2 * k) >> 16  # ease in and out
        ctx.rgb = C.blend(glide_from, ctx.target, k)
    else:
        ctx.rgb = ctx.target


def banner(fb, dt):
    global banner_left
    if name_choice == "never" or not FEED.history:
        return
    if name_choice == "always":
        a = 256
    else:
        if banner_left <= 0:
            return
        banner_left -= dt
        edge = min(BANNER - banner_left, banner_left)
        a = 256 if edge >= BANNER_EDGE else max(0, edge) * 256 // BANNER_EDGE
    text = FEED.history[0][1]
    s = 2 if FONT.width(text, 2) <= 124 else 1
    w = FONT.width(text, s)
    h = 7 * s
    y = 122 - h
    K.dim(fb, y - 4, y + h + 4, 256 - (a * 170 >> 8))
    rgb = C.lighten(ctx.target, 70)
    FONT.draw(K, fb, text, (128 - w) // 2, y, s, C.word(rgb, a), C.word((0, 0, 0)))


def update():
    global last, active, active_mod, fade_left
    now = time.ticks_ms()
    gap = time.ticks_diff(now, last) if last is not None else BACK + 1
    last = now
    ctx.back = gap > BACK
    dt = 33 if ctx.back else min(gap, 100)
    if ctx.back:
        FEED.now()
    ctx.t += dt
    try:
        FEED.update()
    except Exception as e:  # never let the network stop the picture
        print("cheerlights:", repr(e))
    colours(dt)

    fb = memoryview(screen)
    want = pick()
    if want != active:
        if active is not None and not ctx.back:
            C.PREV[:] = fb
            fade_left = FADE
        active = want
        active_mod = scene(want)
        active_mod.start(ctx, want)
    active_mod.frame(ctx, fb, dt)
    if fade_left > 0:
        fade_left = max(0, fade_left - dt)
        K.mix(fb, C.PREV, fade_left * 256 // FADE)
    banner(fb, dt)
    ctx.back = False
