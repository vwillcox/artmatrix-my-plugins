# a maze chase that plays itself. a hedgehog gathers the berries in a hedge maze while four
# foxes hunt it. an acorn makes it bristle for a while, when the foxes run from it and one
# it touches is sent back to the den. each wave is a new maze, grown at random, with
# quicker foxes. the hedgehog is steered by a pilot of the chosen skill
import random
import time
from array import array

import micropython
from plugin_config import plugin_config

cfg = plugin_config("hedge_run", {
    "skill": "average",  # one of SKILLS
    "speed": "normal",  # one of SPEEDS
    "score": "on",  # on or off: the score, the wave and the lives left
})
skill = cfg["skill"]
speed = cfg["speed"]
score_shown = cfg["score"]

# each pilot's
#   cells away, as the crow flies, they notice a fox from
#   steps sooner than any fox they want to get to each cell on their way
#   steps ahead along their way they think about that
#   share of their turns taken without a thought for the foxes
#   whether they chase the foxes when they've had an acorn
#   whether they head for an acorn when the foxes are close
SKILLS = {
    "beginner": (3, 0, 2, 0.4, False, False),
    "average": (6, 0, 4, 0.15, False, False),
    "skilled": (12, 1, 6, 0.03, False, True),
    "expert": (40, 1, 8, 0.0, True, True),
}
if skill not in SKILLS:
    skill = "average"
SIGHT, MARGIN, HORIZON, SLIP, HUNTS, SHELTERS = SKILLS[skill]

# each speed's share of real time
SPEEDS = {
    "slow": 0.7,
    "normal": 1.0,
    "fast": 1.35,
}
if speed not in SPEEDS:
    speed = "normal"
PACE = SPEEDS[speed]

# the maze in cells across and down, px per cell and where its top left is. hedge and
# path take turns, so the paths' crossings are on the odd columns and rows
WIDE = const(21)
HIGH = 19
CELL = 6
LEFT = 1
TOP = 9
# tries at knocking an extra gap in the left half's hedges
GAPS = 16
# where the hedgehog starts and where the foxes' den is, as cells
START = (9, 17)
DEN = (10, 9)
ACORNS = ((1, 3), (19, 3), (1, 15), (19, 15))
# cells a second: the hedgehog, a fox on the first wave, how much quicker each wave and the
# quickest, a fox that's running away and one going back to the den
PACE_HOG = 6.5
PACE_FOX = 4.2
PACE_MORE = 0.3
PACE_MOST = 7.3
PACE_SCARED = 3.2
PACE_HOME = 11.0
# seconds an acorn lasts on the first wave, how much less each wave, and the least
BRISTLE = 6.0
BRISTLE_LESS = 0.4
BRISTLE_LEAST = 1.6
# seconds between one fox leaving the den and the next, and that a caught one stays in
LEAVE = 2.2
STAY = 2.5
# every so often the foxes lose the scent and wander: seconds hunting, then wandering
HUNT_FOR = 16.0
WANDER_FOR = 4.0
LIVES = 3
# another life for every this many points, up to this many lives at once
BONUS = 4000
MOST_LIVES = 5
# seconds: a caught hedgehog's wait, a cleared wave's pause, and how long the end shows
CAUGHT = 1.6
CLEARED = 1.8
OVER = 4.0

# the ways to go as cells across and down, and as steps through the maze's cells. each
# one's opposite is the one it's paired with
WAYS = ((1, 0), (-1, 0), (0, 1), (0, -1))
STEPS = (1, -1, WIDE, -WIDE)
CELLS = WIDE * HIGH
FAR = bytes([255]) * CELLS
NONE = bytes(CELLS)

FLOOR = color.rgb(12, 8, 4)
HEDGE = color.rgb(30, 120, 50)
HEDGE_LIGHT = color.rgb(90, 190, 80)
BERRY = color.rgb(230, 60, 120)
TEXT_INK = color.rgb(235, 235, 245)
DIM_INK = color.rgb(120, 130, 170)
INK = {
    # the hedgehog: spines, face, eye and nose, legs
    "t": color.rgb(150, 100, 60), "f": color.rgb(250, 225, 180), "e": color.rgb(20, 15, 10), "l": color.rgb(200, 150, 110),
    # and its spines when it bristles
    "T": color.rgb(255, 215, 70),
    # a fox: coat, cheeks, eye, nose
    "o": color.rgb(255, 120, 30), "w": color.rgb(255, 250, 240), "n": color.rgb(30, 20, 20),
    # the other foxes' coats, and a scared one's, and that about to get its nerve back
    "1": color.rgb(170, 180, 200), "2": color.rgb(200, 70, 60), "3": color.rgb(215, 180, 110),
    "4": color.rgb(120, 110, 170), "5": color.rgb(230, 225, 250),
    # an acorn: nut and cap
    "a": color.rgb(250, 200, 90), "c": color.rgb(140, 90, 50),
    "d": color.rgb(150, 140, 130),
}


# a picture from rows of letters, each letter one of INK and a dot for nothing. the
# letters in swap are changed for others, and flip turns it to face the other way
def sprite(rows, swap=None, flip=False):
    tile = image(len(rows[0]), len(rows))
    memoryview(tile)[:] = bytes(len(rows[0]) * len(rows) * 4)
    for y, line in enumerate(rows):
        if flip:
            line = "".join(reversed(line))
        for x, mark in enumerate(line):
            if mark != ".":
                tile.pen = INK[swap.get(mark, mark) if swap else mark]
                tile.rectangle(x, y, 1, 1)
    return tile


HOG = (
    (".t.t.t.",
     "ttttt..",
     "tttttf.",
     "ttttfef",
     "tttfffe",
     ".fffff.",
     ".l..l.."),
    (".t.t.t.",
     "ttttt..",
     "tttttf.",
     "ttttfef",
     "tttfffe",
     ".fffff.",
     "..l..l."),
)
FOX = (
    "o.....o",
    "oo...oo",
    "ooooooo",
    "oeoooeo",
    "wwoooww",
    ".wwnww.",
    "..www..",
)
ACORN = (
    ".cc.",
    "cccc",
    "aaaa",
    ".aa.",
)
PUFF = (
    "d.d",
    ".d.",
    "d.d",
)
SMALL_HOG = (
    ".ttt.",
    "ttttf",
    ".l.l.",
)
# the hedgehog facing right then left, each with its two steps, plain then bristling
HOGS = [[[sprite(rows, swap, flip) for rows in HOG] for flip in (False, True)] for swap in (None, {"t": "T"})]
FOXES = [sprite(FOX, swap) for swap in (None, {"o": "1"}, {"o": "2"}, {"o": "3"})]
SCARED = [sprite(FOX, {"o": "4"}), sprite(FOX, {"o": "5"})]
ACORN_TILE = sprite(ACORN)
PUFF_TILE = sprite(PUFF)
SMALL_TILE = sprite(SMALL_HOG)

# 1 where there's hedge, and what's on each cell of path: 1 for a berry, 2 for an acorn
walls = bytearray(CELLS)
food = bytearray(CELLS)
# steps from each cell to the den, to the nearest fox the pilot has noticed, and the
# pilot's working: where it's hunting, the first way of the route to each cell and how
# far along it is, and the cells still to look at
homeward = bytearray(CELLS)
danger = bytearray(CELLS)
prey = bytearray(CELLS)
first = bytearray(CELLS)
depth = bytearray(CELLS)
queue = array("H", [0] * (CELLS + 4))
# the maze and its berries, drawn once a wave, with each berry rubbed out as it's eaten
board = image(screen.width, screen.height)

# the last game's score and wave, and how many games there have been
last_score = 0
last_wave = 0
games = 0


# fills far with the steps from the nearest of the cells already in the queue, which
# are 0 in it, to every cell of path
@micropython.viper
def spread(walls: ptr8, far: ptr8, queue: ptr16, count: int):  # noqa: F821
    head = 0
    while head < count:
        cell = int(queue[head])
        head += 1
        steps = int(far[cell]) + 1
        if steps < 250:
            way = 0
            while way < 4:
                step = 1
                if way == 1:
                    step = -1
                elif way == 2:
                    step = WIDE
                elif way == 3:
                    step = -WIDE
                next = cell + step
                if int(walls[next]) == 0:
                    if int(far[next]) > steps:
                        far[next] = steps
                        queue[count] = next
                        count += 1
                way += 1


# the first way to go from start to reach the nearest goal, getting to each cell on the way
# margin steps before any fox can, for the first horizon steps, or -1 if there's no such
# route. quick is the foxes' speed in sixteenths of the hedgehog's
@micropython.viper
def seek(walls: ptr8, goals: ptr8, danger: ptr8, first: ptr8, depth: ptr8, queue: ptr16,  # noqa: F821
         start: int, margin: int, horizon: int, quick: int) -> int:
    head = 0
    count = 1
    queue[0] = start
    first[start] = 4
    depth[start] = 0
    while head < count:
        cell = int(queue[head])
        head += 1
        begun = int(first[cell])
        steps = int(depth[cell]) + 1
        way = 0
        while way < 4:
            step = 1
            if way == 1:
                step = -1
            elif way == 2:
                step = WIDE
            elif way == 3:
                step = -WIDE
            next = cell + step
            if int(walls[next]) == 0:
                if int(first[next]) == 255:
                    safe = 1
                    if steps <= horizon:
                        if int(danger[next]) * 16 <= (steps + margin) * quick:
                            safe = 0
                    if safe:
                        by = begun
                        if by == 4:
                            by = way
                        if int(goals[next]) != 0:
                            return by
                        first[next] = by
                        depth[next] = steps if steps < 250 else 250
                        queue[count] = next
                        count += 1
            way += 1
    return -1


# the first way to go from start to get as far from the foxes as can be, through cells the
# hedgehog gets to before any fox can, or -1 if there's nowhere to go
@micropython.viper
def escape(walls: ptr8, danger: ptr8, first: ptr8, depth: ptr8, queue: ptr16, start: int, quick: int) -> int:  # noqa: F821
    head = 0
    count = 1
    queue[0] = start
    first[start] = 4
    depth[start] = 0
    best = -1
    furthest = 0
    while head < count:
        cell = int(queue[head])
        head += 1
        begun = int(first[cell])
        steps = int(depth[cell]) + 1
        way = 0
        while way < 4:
            step = 1
            if way == 1:
                step = -1
            elif way == 2:
                step = WIDE
            elif way == 3:
                step = -WIDE
            next = cell + step
            if int(walls[next]) == 0:
                if int(first[next]) == 255:
                    if int(danger[next]) * 16 > (steps + 1) * quick:
                        by = begun
                        if by == 4:
                            by = way
                        if int(danger[next]) > furthest:
                            furthest = int(danger[next])
                            best = by
                        first[next] = by
                        depth[next] = steps if steps < 250 else 250
                        queue[count] = next
                        count += 1
            way += 1
    return best


class Runner:
    def __init__(self, coat):
        self.coat = coat
        # the cell it's leaving, the way it's going, and how far to the next it's got
        self.x = 0
        self.y = 0
        self.way = -1
        self.along = 0.0
        # a fox is "hunting", "scared", going "home" or "in" the den for clock seconds
        self.state = "in"
        self.clock = 0.0


hog = Runner(0)
foxes = [Runner(coat) for coat in range(4)]


def open_way(x, y, way):
    return not walls[(y + WAYS[way][1]) * WIDE + x + WAYS[way][0]]


# grows a maze: the left half is dug at random from crossing to crossing and the right is
# its mirror, joined through the middle, with every dead end opened up so there's always
# another way round
def grow():
    for cell in range(CELLS):
        walls[cell] = 1
    walls[1 * WIDE + 1] = 0
    trail = [(1, 1)]
    while trail:
        x, y = trail[-1]
        ways = [(ax, ay) for ax, ay in WAYS
                if 0 < x + 2 * ax < 10 and 0 < y + 2 * ay < HIGH and walls[(y + 2 * ay) * WIDE + x + 2 * ax]]
        if not ways:
            trail.pop()
            continue
        ax, ay = random.choice(ways)
        walls[(y + ay) * WIDE + x + ax] = 0
        walls[(y + 2 * ay) * WIDE + x + 2 * ax] = 0
        trail.append((x + 2 * ax, y + 2 * ay))
    # through the middle at the den and on a few other rows
    for y in [DEN[1]] + [random.choice((1, 3, 5)), random.choice((13, 15, 17))]:
        walls[y * WIDE + 10] = 0
    for y in range(1, HIGH, 2):
        for x in range(1, 10, 2):
            ways = [(ax, ay) for ax, ay in WAYS if 0 < x + 2 * ax < WIDE - 1 and 0 < y + 2 * ay < HIGH - 1]
            shut = [(ax, ay) for ax, ay in ways if walls[(y + ay) * WIDE + x + ax]]
            if len(ways) - len(shut) < 2 and shut:
                ax, ay = random.choice(shut)
                walls[(y + ay) * WIDE + x + ax] = 0
    # and a few more gaps, so no path runs long without a turning off it
    for _ in range(GAPS):
        x = random.randrange(1, 10)
        y = random.randrange(1, HIGH - 1)
        if (x + y) & 1:
            walls[y * WIDE + x] = 0
    for y in range(HIGH):
        for x in range(10):
            walls[y * WIDE + WIDE - 1 - x] = walls[y * WIDE + x]


def draw_board():
    board.pen = FLOOR
    board.clear()
    for y in range(HIGH):
        for x in range(WIDE):
            px = LEFT + x * CELL
            py = TOP + y * CELL
            if walls[y * WIDE + x]:
                # a hedge two px thick down the middle of its cells, joined to its neighbours
                board.pen = HEDGE
                board.rectangle(px + 2, py + 2, 2, 2)
                if x + 1 < WIDE and walls[y * WIDE + x + 1]:
                    board.rectangle(px + 4, py + 2, 4, 2)
                    board.pen = HEDGE_LIGHT
                    board.rectangle(px + 2, py + 2, 6, 1)
                    board.pen = HEDGE
                if y + 1 < HIGH and walls[(y + 1) * WIDE + x]:
                    board.rectangle(px + 2, py + 4, 2, 4)
                    board.pen = HEDGE_LIGHT
                    board.rectangle(px + 2, py + 2, 1, 6)
            elif food[y * WIDE + x] == 1:
                board.pen = BERRY
                board.rectangle(px + 2, py + 2, 2, 2)


def places():
    global scare, caught, hunt_clock
    hog.x, hog.y = START
    hog.way = -1
    hog.along = 0.0
    for index, fox in enumerate(foxes):
        fox.x, fox.y = DEN
        fox.way = -1
        fox.along = 0.0
        fox.state = "in"
        fox.clock = 0.5 + index * LEAVE
    # seconds of bristling left, foxes caught in them, and where the foxes' hunt has got to
    scare = 0.0
    caught = 0
    hunt_clock = 0.0


def new_wave():
    global phase, phase_clock, left, facing
    grow()
    left = 0
    for y in range(HIGH):
        for x in range(WIDE):
            cell = y * WIDE + x
            food[cell] = 0
            if not walls[cell] and (x, y) != START and (x, y) != DEN:
                food[cell] = 2 if (x, y) in ACORNS else 1
                left += 1
    draw_board()
    homeward[:] = FAR
    den = DEN[1] * WIDE + DEN[0]
    homeward[den] = 0
    queue[0] = den
    spread(walls, homeward, queue, 1)
    places()
    facing = 0
    phase = "play"
    phase_clock = 0.0


def new_game():
    global score, wave, lives, bonus_at
    score = 0
    bonus_at = BONUS
    wave = 1
    lives = LIVES
    new_wave()


# cells a second the foxes hunt at on this wave
def fox_pace():
    return min(PACE_MOST, PACE_FOX + PACE_MORE * (wave - 1))


# the pilot's choice of way at a cell
def steer():
    x = hog.x
    y = hog.y
    here = y * WIDE + x
    ways = [way for way in range(4) if not walls[here + STEPS[way]]]
    if random.random() < SLIP:
        onward = [way for way in ways if way != hog.way ^ 1]
        return random.choice(onward or ways)

    # the steps from each cell to the nearest fox the pilot has noticed and has to mind
    danger[:] = FAR
    count = 0
    near = 99
    for fox in foxes:
        if fox.state == "hunting" or (fox.state == "scared" and scare < 0.8):
            away = abs(fox.x - x) + abs(fox.y - y)
            if away <= SIGHT:
                for cell in (fox.y * WIDE + fox.x, fox.y * WIDE + fox.x + (STEPS[fox.way] if fox.way >= 0 else 0)):
                    danger[cell] = 0
                    queue[count] = cell
                    count += 1
                near = min(near, away)
    if count:
        spread(walls, danger, queue, count)

    # after the foxes if they're scared for long enough yet, for an acorn if they're
    # close, and otherwise for the nearest berry
    quick = int(16 * fox_pace() / PACE_HOG) + 1
    goals = food
    if HUNTS and scare > 2.2:
        prey[:] = NONE
        for fox in foxes:
            if fox.state == "scared":
                prey[fox.y * WIDE + fox.x] = 1
                goals = prey
    elif SHELTERS and near < 6 and scare <= 0:
        prey[:] = NONE
        for ax, ay in ACORNS:
            if food[ay * WIDE + ax]:
                prey[ay * WIDE + ax] = 1
                goals = prey
    for margin in (MARGIN, 0) if count else (0,):
        first[:] = FAR
        way = seek(walls, goals, danger, first, depth, queue, here, margin, HORIZON, quick)
        if way >= 0:
            return way
        if goals is prey:
            first[:] = FAR
            way = seek(walls, food, danger, first, depth, queue, here, margin, HORIZON, quick)
            if way >= 0:
                return way
    # nowhere's safe to go for: away from the foxes, by a way they can't cut off
    first[:] = FAR
    way = escape(walls, danger, first, depth, queue, here, quick)
    if way >= 0:
        return way
    return max(ways, key=lambda way: danger[here + STEPS[way]] * 2 + (way != hog.way ^ 1))


# a fox's choice of way at a cell
def prowl(fox, index):
    here = fox.y * WIDE + fox.x
    ways = [way for way in range(4) if not walls[here + STEPS[way]]]
    if fox.state == "home":
        return min(ways, key=lambda way: homeward[here + STEPS[way]])
    onward = [way for way in ways if way != fox.way ^ 1] or ways
    # each has its own idea of where to go: the first at the hedgehog, the second ahead
    # of it, the third wherever it likes half the time, and the fourth at an acorn that's
    # left, to guard it, until the hedgehog comes near
    wanders = fox.state == "scared" or hunt_clock >= HUNT_FOR or (index == 2 and random.random() < 0.5)
    if wanders or random.random() < 0.08:
        return random.choice(onward)
    tx = hog.x
    ty = hog.y
    if index == 1 and hog.way >= 0:
        tx += WAYS[hog.way][0] * 3
        ty += WAYS[hog.way][1] * 3
    elif index == 3 and abs(fox.x - hog.x) + abs(fox.y - hog.y) > 7:
        for ax, ay in ACORNS:
            if food[ay * WIDE + ax]:
                tx = ax
                ty = ay
                break
    return min(onward, key=lambda way: (fox.x + WAYS[way][0] - tx) ** 2 + (fox.y + WAYS[way][1] - ty) ** 2)


def step(dt):
    global phase, phase_clock, scare, caught, hunt_clock, left, score, wave, lives, facing
    global last_score, last_wave, games, bonus_at
    phase_clock += dt
    if score >= bonus_at:
        bonus_at += BONUS
        lives = min(MOST_LIVES, lives + 1)
    if phase == "caught":
        if phase_clock >= CAUGHT:
            if lives > 0:
                places()
                phase = "play"
                phase_clock = 0.0
            else:
                phase = "over"
                phase_clock = 0.0
                last_score = score
                last_wave = wave
                games += 1
        return
    if phase == "cleared":
        if phase_clock >= CLEARED:
            wave += 1
            new_wave()
        return
    if phase == "over":
        if phase_clock >= OVER:
            new_game()
        return

    hunt_clock += dt
    if hunt_clock >= HUNT_FOR + WANDER_FOR:
        hunt_clock = 0.0
    if scare > 0:
        scare -= dt
        if scare <= 0:
            for fox in foxes:
                if fox.state == "scared":
                    fox.state = "hunting"

    # the hedgehog
    if hog.way < 0:
        hog.way = steer()
        hog.along = 0.0
    hog.along += PACE_HOG * dt
    while hog.along >= 1:
        hog.along -= 1
        hog.x += WAYS[hog.way][0]
        hog.y += WAYS[hog.way][1]
        cell = hog.y * WIDE + hog.x
        if food[cell]:
            if food[cell] == 2:
                score += 50
                scare = max(BRISTLE_LEAST, BRISTLE - BRISTLE_LESS * (wave - 1))
                caught = 0
                for fox in foxes:
                    if fox.state == "hunting":
                        fox.state = "scared"
                        # and it turns tail
                        if fox.way >= 0:
                            fox.x += WAYS[fox.way][0]
                            fox.y += WAYS[fox.way][1]
                            fox.way ^= 1
                            fox.along = 1 - fox.along
            else:
                score += 10
                board.pen = FLOOR
                board.rectangle(LEFT + hog.x * CELL + 2, TOP + hog.y * CELL + 2, 2, 2)
            food[cell] = 0
            left -= 1
            if left == 0:
                phase = "cleared"
                phase_clock = 0.0
                hog.way = -1
                return
        hog.way = steer()
    if hog.way < 2:
        facing = hog.way
    hog_x = hog.x + WAYS[hog.way][0] * hog.along
    hog_y = hog.y + WAYS[hog.way][1] * hog.along

    # the foxes
    pace = fox_pace()
    for index, fox in enumerate(foxes):
        state = fox.state
        if state == "in":
            fox.clock -= dt
            if fox.clock > 0:
                continue
            fox.state = state = "scared" if scare > 0 else "hunting"
            fox.way = prowl(fox, index)
            fox.along = 0.0
        fox.along += (PACE_HOME if state == "home" else PACE_SCARED if state == "scared" else pace) * dt
        while fox.along >= 1:
            fox.along -= 1
            fox.x += WAYS[fox.way][0]
            fox.y += WAYS[fox.way][1]
            if state == "home" and (fox.x, fox.y) == DEN:
                fox.state = "in"
                fox.clock = STAY
                fox.way = -1
                fox.along = 0.0
                break
            fox.way = prowl(fox, index)
        if fox.state == "in":
            continue
        if abs(fox.x + WAYS[fox.way][0] * fox.along - hog_x) + abs(fox.y + WAYS[fox.way][1] * fox.along - hog_y) < 0.7:
            if state == "scared":
                caught += 1
                score += 100 * caught
                fox.state = "home"
            elif state == "hunting":
                lives -= 1
                phase = "caught"
                phase_clock = 0.0
                return


def words(text, y, ink):
    width = screen.measure_text(text)[0]
    screen.pen = FLOOR
    screen.rectangle((128 - width) // 2 - 2, y, width + 4, 10)
    screen.pen = ink
    screen.text(text, (128 - width) // 2, y)


def spot(runner):
    way = runner.way
    if way < 0:
        return LEFT + runner.x * CELL, TOP + runner.y * CELL
    return (LEFT + int((runner.x + WAYS[way][0] * runner.along) * CELL),
            TOP + int((runner.y + WAYS[way][1] * runner.along) * CELL))


def draw(now):
    screen.blit(board, 0, 0)
    if (now // 250) & 1 or phase != "play":
        for ax, ay in ACORNS:
            if food[ay * WIDE + ax]:
                screen.blit(ACORN_TILE, LEFT + ax * CELL + 1, TOP + ay * CELL + 1)

    for fox in foxes:
        x, y = spot(fox)
        if fox.state == "home":
            screen.blit(PUFF_TILE, x + 1, y + 1)
        elif fox.state == "scared":
            # it flickers when it's about to get its nerve back
            screen.blit(SCARED[1 if scare < 1.5 and (now // 150) & 1 else 0], x, y)
        elif fox.state == "hunting" or fox.clock < LEAVE:
            screen.blit(FOXES[fox.coat], x, y)

    # a caught hedgehog blinks out
    if phase != "caught" or (phase_clock < 1.0 and (now // 100) & 1):
        x, y = spot(hog)
        screen.blit(HOGS[1 if scare > 0 else 0][facing][(now // 130) & 1 if hog.way >= 0 else 0], x, y)

    screen.font = rom_font.sins
    if score_shown == "on":
        screen.pen = TEXT_INK
        screen.text(str(score), 1, 0)
        label = "W" + str(wave)
        screen.pen = DIM_INK
        screen.text(label, 127 - screen.measure_text(label)[0], 0)
        for spare in range(lives - (1 if phase in ("play", "cleared") else 0)):
            screen.blit(SMALL_TILE, 1 + spare * 7, 124)
    if phase == "over":
        words("GAME OVER", 52, TEXT_INK)
        words(str(score), 64, DIM_INK)
    elif phase == "cleared":
        words("WAVE " + str(wave + 1), 58, TEXT_INK)


new_game()
last_ticks = time.ticks_ms()


def update():
    global last_ticks
    now = time.ticks_ms()
    # the time since the last frame, less if it was a long one, as it is when another
    # plugin has had the screen
    passed = min(50, time.ticks_diff(now, last_ticks))
    last_ticks = now
    step(passed * PACE / 1000)
    draw(now)
