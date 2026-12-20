# Seaside: a calm shore in the sun. Small waves roll in, break and run up golden sand in a
# lacy line of foam, then slide back, leaving the sand dark and glossy to dry slowly in
# the glare. A new scene each time it comes on screen: the sun, the sky, the colour of the
# sea and sand, the shape of the shore and the waves, and sometimes a headland, an islet,
# a sail or a gull. Nothing to read, just the place.
#
# Only what moves is drawn each frame (the sea, the shore band and two little sprites);
# the sky and dry sand are built once per scene, a step a frame, and the next scene is
# built in the background while this one shows.
#
# The sun setting: the midday look, or the real day where the board is (sun.py), from
# sunrise to sunset and through the night. Then every half a minute the scene is lit
# again, a step a frame, by colours worked out for the light, so nothing is added per
# pixel. A big change (coming back on screen after a while, the clock being set) is made
# behind a fade.
import gc
import json
import random
import sys
import time

from plugin_config import plugin_config

NAME = "seaside"
CHANGES = {"visit": 0, "5": 5, "15": 15, "60": 60}  # minutes; 0: each time it comes on
PACES = ("normal", "calm")
SUNS = ("midday", "local")

cfg = plugin_config(NAME, {
    "change": "visit",  # when to move to a new scene
    "pace": "normal",  # how slowly the waves come in
    "sun": "midday",  # the midday look, or "local": the real day where the board is
    "sound": "on",  # through a Tiny FX W on the Qw/ST port; how loud is the Art Matrix's own setting
})
scene_change = str(cfg["change"]) if str(cfg["change"]) in CHANGES else "visit"
change = CHANGES[scene_change]
pace = cfg["pace"] if cfg["pace"] in PACES else "normal"
sun_mode = cfg["sun"] if cfg["sun"] in SUNS else "midday"
sound_level = "off" if cfg.get("sound") == "off" else "on"  # (older settings said quiet, normal or loud)
# (the light reads cfg["sun"] itself each time, so a test can switch it after import)

STAGES = ("kern", "scene", "tex", "tex", "tex", "tex", "a", "b")
FADE = 14  # frames to fade out, and in, when the scene changes on screen
BACK = 1500  # ms without a frame that means it went off screen and came back
LIGHT_EVERY = 30000  # ms between looks at the real sun

TEX = None
SND = None  # artsound.Sound, made as it loads
sound_said = False  # a sound error is printed once
K = None
S = None
SUN = None
loading = 0
scenes = []
cur = None  # the scene showing
nxt = None  # the one being built for next time
gen = None  # building nxt (or the very first scene)
last = None
last_screen = None
shown_at = 0
fade = 0
slow_us = 0  # how long frames are taking, smoothed
idle = 0  # frames since a step of the next scene
sprites = [0, 0, 0, 0]  # where the gull and sail were drawn, to put the picture back
crashes = []
weather = False  # the weather plugin's place, or None; False until it's been read
where = None  # (lat, lng) from SUN.place, found once: a settings change re-imports the plugin
light_at = None  # when the light was last looked at
light_n = 0  # counts the looks
force = None  # the sun.FORCE seen then
rgen = None  # relighting a scene
rscene = None  # which
dark = False  # the screen is black while the scene is relit for a big change
fade_swap = False  # a fade out ends with the next scene (else the same one, relit)


def part(name):
    return __import__(__name__ + "/" + name)


def load(step):
    global K, S, SUN, TEX
    what = STAGES[step]
    if what == "kern":
        global SND
        K = part("kern")
        SND = part("artsound").Sound(sound_level)
    elif what == "scene":
        S = part("scene")
        SUN = part("sun")
        TEX = bytearray(65536)
    elif what == "tex":
        k = step - 2
        with open(__name__ + "/tex.bin", "rb") as f:
            f.seek(k * 16384)
            f.readinto(memoryview(TEX)[k * 16384:(k + 1) * 16384])
        if k == 3:
            S.setup(K, TEX, SUN)
    else:
        scenes.append(S.Scene())
    gc.collect()


def update():
    # a crash is written to a log and the scenes start over, unless it keeps happening,
    # when it's passed on to the firmware
    global cur, nxt, gen, fade, rgen, rscene, dark, fade_swap
    try:
        run()
    except Exception as e:
        now = time.ticks_ms()
        recent = [t for t in crashes if time.ticks_diff(now, t) < 120000]
        recent.append(now)
        crashes[:] = recent
        try:
            with open(__name__ + "/errors.txt", "a") as f:
                f.write("--- crash %d\n" % len(recent))
                sys.print_exception(e, f)
        except Exception:
            pass
        if len(recent) > 3:
            raise
        cur = nxt = gen = rgen = rscene = None
        fade = 0
        dark = fade_swap = False
    hear()


# ---------------------------------------------------------------- the sounds
WAVE_LEAD = 250  # ms into a wave sound that it crashes
GULLS = ("s_gull1", "s_gull2", "s_gull3", "s_gull4")


def hear():
    # the sea, each wave breaking and sliding back, the gulls. Played by a Tiny FX W on
    # the Qw/ST port (artsound); without one this costs nothing
    global sound_said
    if SND is None:
        return
    try:
        c = cur
        if c is not None and not dark:
            night = c.night
            SND.bed(0, "s_sea", (0.38 if night else 0.55) * (0.85 if pace == "calm" else 1.0), 1500)
            for break_ms, up_ms, _down_ms, reach, amp in c.events:
                big = (amp - 70) / 100
                name = "s_wave1" if reach < 11 else "s_wave2" if reach < 18 else "s_wave3"
                SND.play(name, 0.3 + 0.35 * big, max(0, break_ms - WAVE_LEAD))
                SND.play("s_wash", 0.14 + 0.24 * min(1.0, reach / 25), break_ms + up_ms - 100)
            if c.gull_new:
                c.gull_new = False
                SND.play(random.choice(GULLS), 0.35, random.randint(0, 600))
            elif c.gull_at is not None and random.random() < 0.004:
                SND.play(random.choice(GULLS), 0.28)
        else:
            SND.bed(0, None)
        if c is not None:
            c.events.clear()
        SND.update()
    except Exception as e:  # never let the sound spoil the picture
        if not sound_said:
            sound_said = True
            print("seaside: sound:", repr(e))


def read_location(saved):
    # lat and lng as floats, or None if either is missing or isn't a number
    try:
        return float(saved["lat"]), float(saved["lng"])
    except (TypeError, ValueError):
        return None


def light_now():
    # the light for now: the midday look, or the real day's once the clock is set. The
    # place is the weather plugin's, or the board's time zone's
    global weather, where
    if cfg["sun"] != "local":
        return SUN.DAY
    try:
        if SUN.FORCE:
            t, lat, lng = SUN.FORCE
        else:
            if weather is False:
                weather = read_location(plugin_config("weather", {"lat": None, "lng": None}))
            # once only: place() can import config and timezones, over 100 ms on the board
            # when they aren't loaded already, which was a stutter every LIGHT_EVERY
            if where is None:
                where = SUN.place(weather)
            lat, lng = where
            t = time.time()
        return SUN.light(t, lat, lng) or SUN.DAY
    except Exception:
        return S.LIGHT


def relight(scene, live):
    # start lighting a scene for the light now, giving up on any other
    global rgen, rscene
    if rscene is not None and rscene is not scene:
        rscene.checked = -1
    rgen = scene.relight(S.LIGHT, live)
    rscene = scene


def go_dark():
    # black, while the scene showing is relit; then it fades in
    global dark, fade
    relight(cur, False)
    dark = True
    fade = 0
    relight_dark()


def relight_dark():
    global dark, rgen, rscene, fade
    screen.pen = color.black
    screen.clear()
    t0 = time.ticks_us()
    while rgen is not None:
        try:
            next(rgen)
        except StopIteration:
            rgen = rscene = None
        if time.ticks_diff(time.ticks_us(), t0) > 12000:
            break
    if rgen is None:
        dark = False
        fade = FADE


def swap():
    # show the scene built in the background, and start building another
    global cur, nxt, gen, shown_at, rgen, rscene
    if rscene is not None:
        rscene.checked = -1
    rgen = rscene = None
    cur, nxt = nxt, cur
    cur.checked = -1
    cur.start(pace)
    gen = nxt.build(pace)
    shown_at = time.ticks_ms()


def run():
    global loading, cur, nxt, gen, last, last_screen, fade, shown_at, slow_us, idle
    global light_at, light_n, force, rgen, rscene, fade_swap
    now = time.ticks_ms()
    t0 = time.ticks_us()
    if loading < len(STAGES):
        load(loading)
        loading += 1
        screen.pen = color.black
        screen.clear()
        last = now
        return
    gap = time.ticks_diff(now, last) if last is not None else 100000
    last = now
    fb = memoryview(screen)
    back = gap > BACK
    # the light: looked at every LIGHT_EVERY, on coming back on screen, and at once when a
    # test forces a time
    if back or light_at is None or SUN.FORCE is not force or time.ticks_diff(now, light_at) >= LIGHT_EVERY:
        light_at = now
        force = SUN.FORCE
        S.LIGHT = light_now()
        light_n += 1

    if cur is None:
        # the first scene, built while it shows
        first = scenes[0]
        if gen is None:
            gen = first.build(pace)
        try:
            next(gen)
            fb[:] = memoryview(first.bg)
            return
        except StopIteration:
            pass
        cur, nxt = first, scenes[1]
        cur.start(pace)
        gen = nxt.build(pace)
        shown_at = now
        gap = 100000
        back = True
        fade = 0

    if back and fade == 0 and change == 0 and nxt.ready:
        swap()
    if dark:
        relight_dark()
        return
    if fade == 0 and change and nxt.ready and time.ticks_diff(now, shown_at) > change * 60000:
        fade = -FADE
        fade_swap = True
    if fade < 0:
        # fading out to change scene on screen, or to relight this one
        screen.pen = color.rgb(0, 0, 0, 64)
        screen.shape(shape.rectangle(0, 0, 128, 128))
        fade += 1
        if fade == 0:
            if fade_swap:
                swap()
                fade_swap = False
            cur.checked = light_n
            if cur.key(S.LIGHT) != cur.lit_key:
                go_dark()
            else:
                fade = FADE
        return
    # a new light for the scene showing: a step at a time, or for a big change, black
    # and then a fade in (straight away when it has only just come on screen)
    if (rgen is None or rscene is not cur) and cur.checked != light_n:
        cur.checked = light_n
        k = cur.key(S.LIGHT)
        if k != cur.lit_key:
            if not S.far(k, cur.lit_key):
                relight(cur, True)
            elif back or fade > 0:
                go_dark()
                return
            else:
                fade = -FADE
                fade_swap = False

    dt = gap if gap < 100 else 33
    c = cur
    T = c.T
    c.step(dt)
    moved = c.clouds_move(dt)
    bg = memoryview(c.bg)
    full = back or fade > 0 or screen is not last_screen or not K.same(fb, bg, 127 * 128 + 2)
    last_screen = screen
    if full:
        fb[:] = bg
    else:
        K.copy_rect(fb, bg, sprites[0] - 4, sprites[1] - 3, 9, 6)
        K.copy_rect(fb, bg, sprites[2] - 1, sprites[3] - 7, 5, 8)
        if moved:
            fb[c.cy0 * 512:c.cy1 * 512] = bg[c.cy0 * 512:c.cy1 * 512]
        if c.sky_dirty:
            fb[0:c.H * 512] = bg[0:c.H * 512]
    c.sky_dirty = False
    T[K.P + K.P_FULL] = 1 if full else 0
    K.fronts(T, c.st, TEX)
    K.water(fb, bg, c.st, T, TEX)
    extras(c, fb, dt)
    if fade > 0:
        fade -= 1
        screen.pen = color.rgb(0, 0, 0, 255 * fade // FADE)
        screen.shape(shape.rectangle(0, 0, 128, 128))
    # if frames run long, rows of water are drawn on alternate frames: first the deep
    # water's, then all of them
    took = time.ticks_diff(time.ticks_us(), t0)
    slow_us = (slow_us * 7 + took) >> 3
    level = T[K.P + K.P_SKIP]
    if slow_us > 18000 and level < 2:
        T[K.P + K.P_SKIP] = level + 1
        slow_us = 14000
    elif slow_us < 10000 and level > 0:
        T[K.P + K.P_SKIP] = level - 1
        slow_us = 14000
    # a step of relighting, or of the next scene, when this frame left time for one, or
    # it's been a while. the next scene is kept in the light too, ready to show
    idle += 1
    if rgen is None and gen is None and nxt.ready and nxt.checked != light_n:
        nxt.checked = light_n
        if nxt.key(S.LIGHT) != nxt.lit_key:
            relight(nxt, False)
    work = rgen if rgen is not None else gen
    if work is not None and (took < 9000 and idle > 1 or idle > 6):
        idle = 0
        try:
            next(work)
        except StopIteration:
            if work is rgen:
                rgen = rscene = None
            else:
                gen = None


def extras(c, fb, dt):
    # a sail far out, and now and then a gull flying over
    T = c.T
    H = c.H
    sprites[0] = sprites[1] = sprites[2] = sprites[3] = -100
    if c.has_sail:
        c.sail_x += c.sail_v * dt
        if c.sail_x < -4000 * 16:
            c.sail_x = 132000 * 16
        elif c.sail_x > 132000 * 16:
            c.sail_x = -4000 * 16
        x = c.sail_x // 16000
        K.sprite(fb, c.sail_px, x, H)
        K.sprite(fb, c.hull_px, x, H)
        sprites[2] = x
        sprites[3] = H
    if not c.has_gull or c.night:
        return
    if c.gull_at is None:
        c.gull_wait -= dt
        if c.gull_wait > 0:
            return
        right = c.frame & 1
        # x (1/1000 px), y, way, ms flying, ms left of this flap or glide, ms into the flap (-1 gliding)
        c.gull_at = [132000 if right else -5000, 6 + c.frame % max(1, H - 16), -1 if right else 1, 0,
                     random.randint(2500, 4000), 0]
        c.gull_new = True
    g = c.gull_at
    g[3] += dt
    g[0] += g[2] * dt * 5  # 1/1000 px: 5 px a second
    t = g[3]
    bob = (T[K.SINE + ((t >> 5) & 255)] * 3) >> 11
    # wingbeats and glides by turns: it comes on flapping, flaps 2-3.5 s at a time and never
    # glides more than 3.5 s, so it can't cross the screen (about 27 s) without a wingbeat
    g[4] -= dt
    if g[4] <= 0:
        if g[5] < 0:
            g[5] = 0
            g[4] = random.randint(2000, 3500)
        else:
            g[5] = -1
            g[4] = random.randint(1500, 3500)
    flap = 0
    if g[5] >= 0:
        g[5] += dt
        flap = (1, 0, 2, 0)[(g[5] // 180) & 3]
    x = g[0] // 1000
    y = g[1] + bob
    K.sprite(fb, c.gull_px[flap], x, y)
    sprites[0] = x
    sprites[1] = y
    if x < -6 or x > 134:
        c.gull_at = None
        c.gull_wait = 15000 + (c.frame * 7919) % 30000


# ---------------------------------------------------------------- the settings page
def process_config(form):
    out = {}
    value = form.get("change", cfg["change"])
    out["change"] = value if value in CHANGES else "visit"
    value = form.get("pace", cfg["pace"])
    out["pace"] = value if value in PACES else "normal"
    value = form.get("sun", cfg["sun"])
    out["sun"] = value if value in SUNS else "midday"
    out["sound"] = "off" if form.get("sound", cfg.get("sound", "on")) == "off" else "on"
    with open(__name__ + "/config.json", "w") as f:
        json.dump(out, f)
