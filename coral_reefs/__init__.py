"""Coral Reefs: the world's coral reefs as they are today, alive underwater.

Each reef's state comes from NOAA Coral Reef Watch, fetched by noaa.py: the sea
temperature, how much heat stress has built up over the last 12 weeks (Degree
Heating Weeks) and NOAA's bleaching alert level. reefs.py turns that into how pale
and how dead the corals look, and which fish stay. scene.py draws the reef, its
fish, schools and visitors (turtles, rays, sharks, whale sharks, manatees...).

Show a tour of the reefs (all of them, a region, or just the healthy or bleaching
ones), one reef, or a demo that steps through every alert level.
"""

import random
import time

from plugin_config import plugin_config

HERE = __name__
reefs = __import__(HERE + "/reefs")
noaa = __import__(HERE + "/noaa")
scene_module = __import__(HERE + "/scene")
artsound = __import__(HERE + "/artsound")

SHOWS = ("tour", "one", "demo")
SECONDS = (20, 30, 60, 120)
LABELS = ("arrival", "always", "off")

cfg = plugin_config("coral_reefs", {
    "show": "tour",          # one of SHOWS
    "reef": "gbr_northern",  # the reef for "one"
    "region": "all",         # the tour's region, one of reefs.REGIONS
    "kind": "any",           # the tour's reefs, one of reefs.KINDS
    "seconds": 30,           # each reef in the tour, one of SECONDS
    "labels": "arrival",     # one of LABELS
    "units": "celsius",      # or fahrenheit
    "sound": "on",       # through a Tiny FX W on the Qw/ST port; how loud is the Art Matrix's own setting
})
show = cfg["show"] if cfg["show"] in SHOWS else "tour"
reef = cfg["reef"] if cfg["reef"] in reefs.BY_ID else "gbr_northern"
region = cfg["region"] if cfg["region"] in [r[0] for r in reefs.REGIONS] else "all"
kind = cfg["kind"] if cfg["kind"] in [k[0] for k in reefs.KINDS] else "any"
seconds = cfg["seconds"] if cfg["seconds"] in SECONDS else 30
labels = cfg["labels"] if cfg["labels"] in LABELS else "arrival"
units = cfg["units"] if cfg["units"] in ("celsius", "fahrenheit") else "celsius"
sound_level = "off" if cfg.get("sound") == "off" else "on"  # (older settings said quiet, normal or loud)

DEMO_SECONDS = 15
CARD_SECONDS = 6      # the name and state show this long when a reef comes on
CARD_FADE = 1.5
FADE_TIME = 1.2       # a new reef fades in over the old
FADE_GAP_MS = 1000    # a longer gap means we were off screen
WAIT_MS = 12000       # longest to wait for the first reading before diving in anyway
WAIT_LONG_MS = 40000  # or, with a filter, to find a reef that matches it

WHITE = color.rgb(255, 255, 255)
PALE_TEXT = color.rgb(190, 235, 245)
DIM_TEXT = color.rgb(215, 230, 235)
CARD_PEN = color.rgb(0, 12, 30, 165)
DOT_EDGE = color.rgb(0, 0, 0, 170)


def reading_of(reef_id):
    # (dhw, baa, sst) for a reef, or None if there's no reading yet
    if show == "demo":
        for rid, dhw, baa in reefs.DEMO:
            if rid == reef_id:
                return dhw, baa, None
        return None
    got = noaa.readings.get(reef_id)
    if got is None:
        return None
    return got[5], got[6], got[3]


_tour_cache = [None, -1, None]


def tour_list():
    # the reefs the tour visits, in order, and whether the kind filter found none.
    # worked out again when a reading comes in, or after a second
    key = (len(noaa.readings), noaa.busy())
    if _tour_cache[0] is not None and key == _tour_cache[2] and clock_ms - _tour_cache[1] < 1000:
        return _tour_cache[0]
    _tour_cache[0] = _work_out_tour()
    _tour_cache[1] = clock_ms
    _tour_cache[2] = key
    return _tour_cache[0]


def _work_out_tour():
    if show == "demo":
        return [r[0] for r in reefs.DEMO], False
    if show == "one":
        return [reef], False
    inside = [r[0] for r in reefs.REEFS if region == "all" or r[3] == region]
    if kind == "any":
        return inside, False
    chosen = []
    for rid in inside:
        got = reading_of(rid)
        if got is not None and reefs.matches(kind, got[0], got[1]):
            chosen.append(rid)
    if chosen:
        return chosen, False
    # nothing matches (or nothing has been read yet): the whole region instead
    return inside, not noaa.busy()


# state of the show
current = None        # the reef on screen
shown_reading = None  # the reading its scene was built from
scene = None
on_since = 0          # clock_ms when it came on
clock_ms = 0
last_ticks = time.ticks_ms()
started = time.ticks_ms()
previous = image(128, 128)
fade_left = 0.0
last_screen = None
card = None           # (top picture, bottom picture, alert colour)
none_match = False
upcoming = None       # (reef, reading, scene) being built ahead of its turn
PREPARE_MS = 4000     # start building the next reef this long before it's due


def pick_next():
    # the reef after the current one in the tour
    order, empty = tour_list()
    if current in order:
        return order[(order.index(current) + 1) % len(order)], empty
    return order[0], empty


def describe(reef_id, got):
    # the lines for the card: name, place, condition, alert, temperature
    _id, name, place, _region, _look, _visitors = reefs.BY_ID[reef_id]
    if got is None:
        return name, place, "No reading yet", "Waiting for NOAA", None, (150, 160, 170)
    dhw, baa, sst = got
    alert = reefs.alert_words(dhw, baa)
    temp = None
    if sst is not None:
        temp = f"{sst * 9 / 5 + 32:.0f}°F" if units == "fahrenheit" else f"{sst:.1f}°C"
    return name, place, reefs.condition(dhw), f"{alert}  DHW {dhw:.1f}", temp, reefs.ALERT_COLOURS[reefs.severity(dhw, baa)]


def make_card(reef_id, got, note):
    name, place, state, alert, temp, chip = describe(reef_id, got)
    top = image(128, 31)
    top.pen = brush.gradient(brush.LINEAR, 0, 0, 0, 31, ((0.0, color.rgb(0, 12, 30, 190)), (0.75, color.rgb(0, 12, 30, 150)),
                                                         (1.0, color.rgb(0, 12, 30, 0))))
    top.clear()
    top.font = rom_font.smart
    title = name.upper()
    w = top.measure_text(title, 1)[0]
    if w > 126:
        top.font = rom_font.sins
        w = top.measure_text(title, 1)[0]
    top.pen = WHITE
    top.text(title, vec2(int((128 - w) / 2), 2), 1)
    top.font = rom_font.sins
    line = note or place
    w = top.measure_text(line, 1)[0]
    top.pen = PALE_TEXT
    top.text(line, vec2(int((128 - w) / 2), 17), 1)

    bottom = image(128, 30)
    bottom.pen = brush.gradient(brush.LINEAR, 0, 0, 0, 30, ((0.0, color.rgb(0, 12, 30, 0)), (0.3, color.rgb(0, 12, 30, 150)),
                                                            (1.0, color.rgb(0, 12, 30, 190))))
    bottom.clear()
    bottom.font = rom_font.sins
    w = bottom.measure_text(state, 1)[0]
    chip_w = w + 10
    x = int((128 - chip_w) / 2)
    bottom.pen = color.rgb(chip[0], chip[1], chip[2])
    bottom.shape(shape.rounded_rectangle(x, 3, chip_w, 13, 4))
    # dark text on the light chips, white on the dark ones
    light = chip[0] * 3 + chip[1] * 6 + chip[2] > 1500
    bottom.pen = color.rgb(10, 20, 30) if light else WHITE
    bottom.text(state, vec2(x + 5, 3), 1)
    bottom.font = rom_font.winds
    detail = alert + ("   " + temp if temp else "")
    w = bottom.measure_text(detail, 1)[0]
    if w > 124:
        detail = alert.replace("Heat easing", "Easing").replace("  ", " ") + ("  " + temp if temp else "")
        w = bottom.measure_text(detail, 1)[0]
    bottom.pen = DIM_TEXT
    bottom.text(detail, vec2(int((128 - w) / 2), 18), 1)
    return top, bottom, chip


def go_to(reef_id, step):
    # show reef_id's scene, fading over whatever is on screen. a scene built ahead
    # by prepare() is used if it was built from the same reading
    global current, shown_reading, scene, on_since, fade_left, card, none_match, upcoming
    got = reading_of(reef_id)
    if upcoming is not None and upcoming[0] == reef_id and upcoming[1] == got:
        built = upcoming[2]
    else:
        pale, dead = reefs.health(got[0], got[1]) if got else (0.0, 0.0)
        built = scene_module.Scene(reef_id, pale, dead)
    upcoming = None
    built.finish()
    if scene is not None and screen is last_screen and step < FADE_GAP_MS:
        memoryview(previous)[:] = memoryview(screen)
        fade_left = FADE_TIME
    if current != reef_id:
        on_since = clock_ms
    current = reef_id
    shown_reading = got
    scene = built
    note = None
    if none_match:
        note = "None " + ("healthy" if kind == "healthy" else "bleaching" if kind == "bleaching" else "stressed") + " today"
    card = make_card(reef_id, got, note) if labels != "off" else None


def prepare(reef_id):
    # start building reef_id's scene, to be finished a little at a time
    global upcoming
    got = reading_of(reef_id)
    pale, dead = reefs.health(got[0], got[1]) if got else (0.0, 0.0)
    upcoming = (reef_id, got, scene_module.Scene(reef_id, pale, dead))


def draw_waiting():
    # before the first reading: just water, a word, and how many reefs are in
    screen.pen = color.rgb(20, 110, 160)
    screen.clear()
    screen.font = rom_font.sins
    screen.pen = WHITE
    for text, y in (("Diving in...", 52), (f"{len(noaa.readings)} of {len(reefs.IDS)} reefs read", 66)):
        w = screen.measure_text(text, 1)[0]
        screen.text(text, vec2(int((128 - w) / 2), y), 1)
        screen.pen = PALE_TEXT


def draw_card(elapsed):
    if card is None:
        return
    top, bottom, chip = card
    if labels == "always":
        a = 255
    else:
        left = CARD_SECONDS + CARD_FADE - elapsed
        a = int(255 * min(1.0, left / CARD_FADE)) if left > 0 else 0
    if a > 0:
        screen.alpha = a
        screen.blit(top, 0, 0)
        screen.blit(bottom, 0, 98)
        screen.alpha = 255
    if a < 255:
        # once the card has gone, a small dot in the alert's colour, top right
        screen.alpha = 255 - a
        screen.pen = DOT_EDGE
        screen.rectangle(121, 2, 5, 5)
        screen.pen = color.rgb(chip[0], chip[1], chip[2])
        screen.rectangle(122, 3, 3, 3)
        screen.alpha = 255


def update():
    global clock_ms, last_ticks, fade_left, last_screen, none_match

    ticks = time.ticks_ms()
    step = time.ticks_diff(ticks, last_ticks)
    last_ticks = ticks
    # time only runs while we're on screen, so each reef gets its full turn
    clock_ms += min(step, 100)
    dt = min(step, 100) / 1000

    if show != "demo":
        noaa.step(reefs.IDS)
        if current is None:
            # the first reef's reading first, or with a filter, the tour's
            order, _ = tour_list()
            noaa.want(order if kind != "any" and show == "tour" else order[:1])

    if current is None:
        order, empty = tour_list()
        first = order[0]
        waited = time.ticks_diff(ticks, started)
        # with a filter, wait until a reef matches or every reef has been read
        unsure = show == "tour" and kind != "any" and noaa.busy() and not empty and \
            not any(reading_of(r) is not None and reefs.matches(kind, reading_of(r)[0], reading_of(r)[1]) for r in order)
        if show != "demo" and (reading_of(first) is None or unsure) and waited < (WAIT_LONG_MS if unsure else WAIT_MS):
            draw_waiting()
            last_screen = screen
            hear(dt)
            return
        none_match = tour_list()[1]
        go_to(first, step)
    else:
        limit = (DEMO_SECONDS if show == "demo" else seconds) * 1000
        order, empty = tour_list()
        due = clock_ms - on_since
        if len(order) > 1 and due >= limit - PREPARE_MS:
            nxt, empty_next = pick_next()
            if upcoming is None or upcoming[0] != nxt:
                prepare(nxt)
            upcoming[2].step()
        if len(order) > 1 and due >= limit:
            nxt, none_match = pick_next()
            go_to(nxt, step)
        elif current not in order and order:
            none_match = empty
            go_to(order[0], step)
        elif reading_of(current) != shown_reading:
            # its reading came in, or changed
            go_to(current, step)

    scene.draw(clock_ms, dt)
    draw_card((clock_ms - on_since) / 1000)

    if fade_left > 0:
        fade_left -= dt
        screen.alpha = int(255 * max(fade_left, 0) / FADE_TIME)
        screen.blit(previous, 0, 0)
        screen.alpha = 255
    last_screen = screen
    hear(dt)


# the sounds ------------------------------------------------------------------
# played by a Tiny FX W on the Qw/ST port (artsound); without one this costs nothing.
# A healthy reef is noisy: snapping shrimp crackle all through it and fish grunt and
# pop. A bleached one goes quiet. Slot 0 the water, slot 1 the shrimp
snd = artsound.Sound(sound_level)
FISH = ("r_fish1", "r_fish2", "r_fish3")
BUBBLES = ("r_bubble1", "r_bubble2", "r_bubble3")
DOLPHINS = ("r_dolphin1", "r_dolphin2")
WHALES = ("r_whale1", "r_whale2")
CALLERS = {"dolphin": DOLPHINS}  # (no sea lion recording free to share was found)
heard_visitor = None
fish_in = 3.0
bubble_in = 6.0
whale_in = 45.0
sound_said = False


def hear(dt):
    global heard_visitor, fish_in, bubble_in, whale_in, sound_said
    try:
        if scene is None:
            snd.bed(0, None)
            snd.bed(1, None)
            snd.update()
            return
        pale, dead = scene.pale, scene.dead
        snd.bed(0, "r_bed", 0.5, 2500)
        snd.bed(1, "r_shrimp", 0.62 * (1 - 0.85 * dead) * (1 - 0.3 * pale), 2500)
        fish_in -= dt * (0.4 + len(scene.fish) / 10) * (1 - 0.7 * dead)
        if fish_in <= 0:
            fish_in = random.uniform(2, 7)
            snd.play(random.choice(FISH), 0.22 + 0.15 * random.random())
        bubble_in -= dt
        if bubble_in <= 0:
            bubble_in = random.uniform(4, 12)
            snd.play(random.choice(BUBBLES), 0.28)
        # dolphins whistle as they come by, and now and then while they pass
        v = scene.visitor
        calls = CALLERS.get(v.kind) if v is not None else None
        if calls:
            if v is not heard_visitor:
                snd.play(random.choice(calls), 0.42, random.randint(0, 800))
            elif random.random() < dt * 0.25:
                snd.play(random.choice(calls), 0.32)
        heard_visitor = v
        # whale song, far off, now and then
        whale_in -= dt
        if whale_in <= 0:
            whale_in = random.uniform(60, 150)
            snd.play(random.choice(WHALES), 0.22)
        snd.update()
    except Exception as e:  # never let the sound spoil the picture
        if not sound_said:
            sound_said = True
            print("coral reefs: sound:", repr(e))


# for the settings page ------------------------------------------------------

def reef_options():
    # the reef list, grouped by region, with the chosen one selected
    out = []
    for key, label in reefs.REGIONS[1:]:
        out.append(f'<optgroup label="{label}">')
        for rid, name, place, r, _look, _v in reefs.REEFS:
            if r == key:
                sel = " selected" if rid == reef else ""
                out.append(f'<option value="{rid}"{sel}>{name} ({place})</option>')
        out.append("</optgroup>")
    return "".join(out)


def status_table():
    # every reef's latest reading, for the settings page
    rows = []
    for rid, name, place, _r, _look, _v in reefs.REEFS:
        got = noaa.readings.get(rid)
        if got is None:
            rows.append(f"<tr><td>{name}<br><small>{place}</small></td><td colspan=\"3\"><small>not read yet</small></td></tr>")
            continue
        year, month, day, sst, ssta, dhw, baa = got
        r, g, b = reefs.ALERT_COLOURS[reefs.severity(dhw, baa)]
        temp = f"{sst * 9 / 5 + 32:.0f}°F" if units == "fahrenheit" else f"{sst:.1f}°C"
        rows.append(f"<tr><td>{name}<br><small>{place}</small></td>"
                    f"<td><span style=\"display:inline-block;width:0.8em;height:0.8em;border-radius:50%;"
                    f"background:rgb({r},{g},{b});margin-right:0.3em\"></span>{reefs.alert_words(dhw, baa)}</td>"
                    f"<td>{reefs.condition(dhw)}<br><small>DHW {dhw:.1f}</small></td><td>{temp}<br><small>"
                    f"{day}/{month}</small></td></tr>")
    return "".join(rows)


def readings_count():
    got = len(noaa.readings)
    if got == 0:
        return "none yet: they are fetched while the reefs are on screen"
    return f"{got} of {len(reefs.IDS)} read so far"
