import time
import micropython
from array import array

from plugin_config import plugin_config

# the mandelbrot set. it dives into one place after another while its colours
# flow, or shows each place still with only the colours moving.
#
# a frame of the set is too much to work out fresh every frame, so it's worked
# out a slice at a time between frames, into frames twice the screen's size,
# each half the width of the one before. the screen zooms smoothly through
# those, only ever going as deep as they're done, and the colours are put on as
# it's shown. the counts are kept, so the way back out needs no working out
#
# the sum itself is in kernel.py, in the board's floating point hardware. it's
# imported by its path, as the plugin is, so this file isn't run a second time
kernel = __import__(__name__ + "/kernel")
render = kernel.render
CONSTANTS = kernel.CONSTANTS
AT = kernel.AT
TOTAL = kernel.TOTAL

cfg = plugin_config("mandelbrot", {
    "colours": "classic",  # one of SCHEMES
    "animation": "dive",  # dive, or still
    "speed": 2,  # 1 slow, 2 medium, 3 fast
    "place": "tour",  # tour, or one of PLACES
})

# dark to light and round again, so the colours flow without a seam
SCHEMES = {
    "classic": [(0, 7, 100), (32, 107, 203), (237, 255, 255), (255, 170, 0), (0, 2, 0)],
    "fire": [(20, 0, 0), (140, 10, 0), (240, 90, 0), (255, 200, 40), (255, 250, 200), (240, 90, 0), (140, 10, 0)],
    "ice": [(0, 10, 40), (0, 60, 140), (60, 170, 230), (220, 250, 255), (60, 170, 230), (0, 60, 140)],
    "rainbow": [(255, 0, 0), (255, 160, 0), (255, 255, 0), (0, 220, 0), (0, 160, 255), (60, 0, 255), (200, 0, 220)],
    "neon": [(10, 0, 40), (255, 0, 160), (40, 0, 90), (0, 240, 255), (10, 0, 40), (180, 0, 255)],
    "mono": [(0, 0, 0), (110, 110, 110), (240, 240, 240), (110, 110, 110)],
}

# where each dive heads, x 2^28, the most halvings it's worth going, and the
# halvings for its still picture. the mini mandelbrot and the scepter run into
# solid set any deeper
PLACES = {
    "seahorse": (-199620627, 35386572, 12, 10),
    "starfish": (-100394861, 177086870, 12, 9),
    "elephant": (78537638, -4025914, 12, 10),
    "lightning": (-27138825, 256704827, 12, 8),
    "spiral": (-204433464, -22752482, 12, 11),
    "minibrot": (-471071387, 0, 6, 6),
    "scepter": (-337154933, 102542344, 9, 7),
}
TOUR = ("seahorse", "starfish", "elephant", "lightning", "spiral", "minibrot", "scepter")

# the settings page reads these
colours = cfg["colours"] if cfg["colours"] in SCHEMES else "classic"
animation = cfg["animation"] if cfg["animation"] in ("dive", "still") else "dive"
speed = cfg["speed"] if cfg["speed"] in (1, 2, 3) else 2
place = cfg["place"] if cfg["place"] == "tour" or cfg["place"] in PLACES else "tour"
places = TOUR if place == "tour" else (place,)

# seconds to zoom in twice as far, how much faster the way back out goes, and
# palette steps a second
DOUBLING = {1: 9, 2: 6, 3: 4}[speed]
RISE = 3
FLOW = {1: 12, 2: 24, 3: 48}[speed]
# seconds at the bottom of a dive and back at the top, on each still picture,
# and fading between still pictures
HOLD = 4
TOP_HOLD = 2
STILL = 20
FADE = 1.5

# a dive's frames are 256 px across, the first 3.2 wide around the middle of the
# set, the same for every place. a frame's pixels are STEP0 >> depth apart,
# which halves exactly down to 12 halvings
BIG = const(256)
STEP0 = 819 << 12
MIDDLE = (-201326592, 0)
# palette steps per iteration, and iterations at the top of a dive and added for
# each halving. counts are kept in bytes, with 255 meaning not worked out yet
BAND = const(3)
ITERATIONS = 64
MORE_PER_HALVING = 16
MOST_ITERATIONS = 254
NOT_YET = const(255)
OPAQUE = const(-16777216)

# ms of working out each frame, in pieces of CHUNK iterations
WORK_MS = 8
CHUNK = 6000


def palette(stops):
    stops = stops + stops[:1]
    spans = len(stops) - 1
    out = array("i", [0] * 256)
    for i in range(256):
        at = i * spans / 256
        k = int(at)
        f = at - k
        low, high = stops[k], stops[k + 1]
        red = int(low[0] + (high[0] - low[0]) * f)
        green = int(low[1] + (high[1] - low[1]) * f)
        blue = int(low[2] + (high[2] - low[2]) * f)
        # packed like the screen keeps a pixel, 0xaabbggrr
        out[i] = OPAQUE | (blue << 16) | (green << 8) | red
    return out


PALETTE = palette(SCHEMES[colours])


# a dive starts on the whole set and ends on its place, so each frame's middle
# is this far from the place, in its own pixels. halving it each frame brings
# the place to the middle of the screen as the dive goes in. after the first
# frame they're kept even, so every other pixel of a frame is one of the frame
# before's. none of the places is more than 84 from the middle, which is as far
# as a frame's view can be without running off the frame before
def offsets(name):
    target_r, target_i = PLACES[name][:2]
    across = (MIDDLE[0] - target_r) / STEP0
    down = (target_i - MIDDLE[1]) / STEP0
    out = [(across, down)]
    for _ in range(13):
        across = round(across / 4) * 2
        down = round(down / 4) * 2
        out.append((across, down))
    return out


OFFSETS = {name: offsets(name) for name in places}


# where frame depth + 1 sits in frame depth, in frame depth's pixels
def seed_offsets(name, depth):
    (across, down), (next_across, next_down) = OFFSETS[name][depth:depth + 2]
    return 64 + next_across // 2 - across, 64 + next_down // 2 - down


# a frame's points from the frame before: every other pixel each way is one of
# its points, starting across, down pixels into it. points in the set are
# marked not worked out yet, as a deeper frame tries them for longer
@micropython.viper
def seed(before: ptr8, out: ptr8, across: int, down: int):  # noqa: F821
    y = 0
    while y < 256:
        row_from = ((y >> 1) + down) << 8
        row_to = y << 8
        x = 0
        while x < 256:
            n = before[row_from + (x >> 1) + across]
            if n == 0:
                n = NOT_YET
            out[row_to + x] = n
            x += 2
        y += 2


# a quarter of each count's colour this frame, with the flow added, for adding
# up four samples. in the set, and not worked out yet, are black
@micropython.viper
def tint(table: ptr32, colours: ptr32, flowed: int):  # noqa: F821
    table[0] = 0
    table[255] = 0
    n = 1
    while n < 255:
        table[n] = (colours[(n * BAND + flowed) & 255] >> 2) & 0x3F3F3F
        n += 1


# viper takes four arguments at most, so the view's numbers ride together
FROM_X = const(0)  # x 65536, where in the frame screen pixel 0's first sample is
FROM_Y = const(1)
PACE = const(2)  # x 65536, frame pixels per screen pixel
ALPHA = const(3)  # 256 covers, less blends over what's there
VIEW = array("i", [0] * 4)
TABLE = array("i", [0] * 256)


# each screen pixel is four samples of the frame, a quarter and three quarters
# of the way across it each way, so the detail doesn't sparkle as it zooms.
# show(frame, pixels, table, view) is in kernel.py, in assembler: it's the
# biggest part of every frame
show = kernel.show


# the frames' buffers, made now. the heap is slow to find room for this much
# memory, and would stall the animation if it was done as it went
spare = []
if animation == "dive":
    needed = 1 + max(PLACES[name][2] for name in places) + (2 if len(places) > 1 else 0)
else:
    needed = 3 if len(places) > 1 else 1
for _ in range(needed):
    spare.append(bytearray(BIG * BIG))


# a frame being worked out, for a place or the top of a dive, and where it goes
class Job:
    def __init__(self, name, depth, seeded_from=None):
        self.name = name
        self.out = spare.pop() if spare else bytearray(BIG * BIG)
        target_r, target_i = PLACES[name][:2]
        if animation == "still":
            # the place in the middle, as a dive frame at that depth
            step = STEP0 >> depth
            left = target_r - BIG // 2 * step
            top = target_i + BIG // 2 * step
        elif depth == 0:
            step = STEP0
            left = MIDDLE[0] - BIG // 2 * step
            top = MIDDLE[1] + BIG // 2 * step
        else:
            step = STEP0 >> depth
            across, down = OFFSETS[name][depth]
            left = target_r + (across - BIG // 2) * step
            top = target_i - (down - BIG // 2) * step
        seeded = 0
        if seeded_from is not None:
            across, down = seed_offsets(name, depth - 1)
            seed(seeded_from, self.out, across, down)
            seeded = BIG + 1
        # laid out as kernel.py reads them
        self.numbers = array("i", [left, top, step, 8, min(MOST_ITERATIONS, ITERATIONS + MORE_PER_HALVING * depth),
                                   0, CHUNK, BIG * BIG, BIG - 1, seeded])

    # works for about ms, and says whether it's finished
    def work(self, ms):
        numbers = self.numbers
        started = time.ticks_us()
        while True:
            numbers[AT] = render(self.out, numbers, CONSTANTS)
            if numbers[AT] >= numbers[TOTAL]:
                return True
            if time.ticks_diff(time.ticks_us(), started) >= ms * 1000:
                return False


# the place showing, its finished frames, the next place's, and how far in the
# screen is, in halvings. a dive's first frame is the top, the whole set, which
# every place shares. the next place's first frames are worked out while this
# one rises back out
turn = 0
frames = []
upcoming = []
job = None
depth = 0.0
velocity = 0.0
stage = "dive"
stage_time = 0.0
last = time.ticks_ms()
flowed = 0.0


def current():
    return places[turn % len(places)]


def following():
    return places[(turn + 1) % len(places)]


# picks what to work on: the next frame down this dive, then the next place's
# next two frames, ready for the change over. a still mode works out the next
# place's picture
def plan_work():
    global job
    if job is not None:
        return
    name = current()
    if animation == "still":
        if not frames:
            job = Job(name, PLACES[name][3])
        elif len(places) > 1 and not upcoming:
            job = Job(following(), PLACES[following()][3])
    elif len(frames) <= PLACES[name][2]:
        # the second frame isn't lined up with the top's pixels, so it's
        # worked out whole
        job = Job(name, len(frames), frames[-1] if len(frames) > 1 else None)
    elif len(places) > 1 and len(upcoming) < 2:
        job = Job(following(), len(upcoming) + 1, upcoming[-1] if upcoming else None)


def finish_work():
    global job
    if job.name == current() and (animation == "dive" or not frames):
        frames.append(job.out)
    else:
        upcoming.append(job.out)
    job = None


# on to the next place, keeping the top of the dive
def change_place():
    global turn, frames, upcoming
    turn += 1
    keep = 1 if animation == "dive" else 0
    spare.extend(frames[keep:])
    frames = frames[:keep] + upcoming
    upcoming = []


# the first frame, now, so there's something to show straight away. a slow one
# carries on in update(), filling in on the screen
plan_work()
if job.work(250):
    finish_work()


def draw(frame, name, depth, alpha):
    # zooming from all of frame k to the part that is frame k + 1, about the
    # point that stays still between them. a still is all of its frame
    level = int(depth)
    scale = 2 ** (level - depth)
    across, down = seed_offsets(name, level) if animation == "dive" else (0, 0)
    pace = int(2 * scale * 65536)
    VIEW[FROM_X] = int(2 * across * (1 - scale) * 65536) + pace // 4
    VIEW[FROM_Y] = int(2 * down * (1 - scale) * 65536) + pace // 4
    VIEW[PACE] = pace
    VIEW[ALPHA] = alpha
    tint(TABLE, PALETTE, int(flowed) & 255)
    show(frame, memoryview(screen), TABLE, VIEW)


def update():
    global depth, velocity, stage, stage_time, last, flowed
    now = time.ticks_ms()
    elapsed = min(max(time.ticks_diff(now, last), 0), 250) / 1000
    last = now
    flowed += elapsed * FLOW
    if flowed >= 256:
        flowed -= 256

    plan_work()
    if job is not None and job.work(WORK_MS):
        finish_work()

    name = current()
    if not frames:
        # the first frame, as far as it's got
        draw(job.out, name, 0.0, 256)
        return

    if animation == "still":
        draw(frames[0], name, 0.0, 256)
        stage_time += elapsed
        if len(places) > 1 and stage_time >= STILL and upcoming:
            fade = min(1, (stage_time - STILL) / FADE)
            draw(upcoming[0], following(), 0.0, int(256 * fade))
            if fade >= 1:
                change_place()
                stage_time = 0.0
        return

    bottom = PLACES[name][2] + 0.99
    if stage == "dive":
        # slowing to a stop rather than running into a frame that isn't done
        reach = min(len(frames) - 0.01, bottom)
        wanted = max(0.08, min(1.0, (reach - depth) / 0.4)) / DOUBLING
        velocity += (wanted - velocity) * min(1.0, elapsed * 3)
        depth = max(0.0, min(depth + velocity * elapsed, reach))
        if depth >= bottom - 0.005:
            stage = "hold"
            stage_time = HOLD
            velocity = 0.0
    elif stage == "hold":
        stage_time -= elapsed
        if stage_time <= 0:
            stage = "rise"
    elif stage == "rise":
        # out again, easing off as it reaches the top
        wanted = min(1.0, depth / 0.6 + 0.05) * RISE / DOUBLING
        velocity += (wanted - velocity) * min(1.0, elapsed * 3)
        depth = max(0.0, depth - velocity * elapsed)
        if depth <= 0:
            velocity = 0.0
            stage = "top"
            stage_time = TOP_HOLD
    elif stage == "top":
        # every place shares the top, so the next one takes over unseen
        stage_time -= elapsed
        if stage_time <= 0:
            if len(places) > 1:
                change_place()
            stage = "dive"

    draw(frames[int(depth)], name, depth, 256)
