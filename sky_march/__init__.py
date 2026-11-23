# a shoot-em-up that plays itself. ranks of machines march across the sky a step at a time,
# drop a little at each edge and quicken as their numbers thin, dropping bombs as they come.
# the ship below shelters behind four rocks, which shots from either side chew away. it's
# flown by a pilot of the chosen skill. the game's lost when the ships run out or the march
# gets down to the ground
import math
import random
import time

from plugin_config import plugin_config

cfg = plugin_config("sky_march", {
    "skill": "average",  # one of SKILLS
    "speed": "normal",  # one of SPEEDS
    "score": "on",  # on or off: the score, the wave and the ships left
})
skill = cfg["skill"]
speed = cfg["speed"]
score_shown = cfg["score"]

# each pilot's
#   px a second the ship moves
#   seconds between looks at what's going on
#   seconds ahead they see a bomb coming
#   share of the bombs they notice at all
#   px they misjudge where one will land, either way
#   px off their target they'll still shoot from
#   share of the march's movement they allow for when aiming
#   seconds between shots at the quickest
#   share of the time they hold a shot that would only hit their own rock
SKILLS = {
    "beginner": (40, 0.32, 0.6, 0.72, 4, 5, 0.2, 0.55, 0.0),
    "average": (46, 0.22, 0.8, 0.85, 3, 4, 0.5, 0.45, 0.5),
    "skilled": (58, 0.12, 1.2, 0.96, 1, 3, 0.9, 0.3, 0.9),
    "expert": (72, 0.05, 1.8, 1.0, 0, 2, 1.0, 0.2, 1.0),
}
if skill not in SKILLS:
    skill = "average"
SHIP_SPEED, LOOK, AHEAD, NOTICED, MISJUDGE, LOOSE, LEAD, RELOAD, MINDS = SKILLS[skill]

# each speed's share of real time
SPEEDS = {
    "slow": 0.7,
    "normal": 1.0,
    "fast": 1.35,
}
if speed not in SPEEDS:
    speed = "normal"
PACE = SPEEDS[speed]

# the ranks: columns and rows, px between them, px a step across and px a drop
COLUMNS = 9
ROWS = 5
ACROSS = 11
DOWN = 9
STEP = 2
DROP = 5
# the row the middle of the top rank starts on, and how much lower each wave starts, up to
# this many waves
TOP = 23
LOWER = 4
LOWEST = 6
# seconds between steps with one machine left, and how much longer with all of them. each
# wave is this much quicker, down to this share
QUICKEST = 0.05
SLOWEST = 0.45
QUICKER = 0.93
QUICK_MOST = 0.55
# the march has landed when the bottom of it gets to this row
GROUND = 109
# the rocks: how many, their size, the row their tops are on and the left of each
ROCKS = 4
ROCK_WIDE = 15
ROCK_HIGH = 9
ROCK_Y = 95
ROCK_X = (11, 41, 72, 102)
# the row the ship's middle is on, and how near the edges it goes
SHIP_Y = 116
SHIP_MIN = 6
SHIP_MAX = 121
# px a second the ship's one shot flies
SHOT_SPEED = 190
SHIPS = 3
# the courier that crosses the top now and then: its row, px a second, and the least and
# most seconds between one and the next
COURIER_Y = 13
COURIER_SPEED = 28
COURIER_GAP = (14, 26)
# seconds: a lost ship's wait for the next, how long that one can't be hurt, a cleared
# wave's pause, and how long the end of a game shows
RESPAWN = 1.8
SAFE = 1.2
CLEARED = 1.8
OVER = 4.0

INK = {
    # the cog
    "a": color.rgb(120, 220, 120), "b": color.rgb(230, 255, 200),
    # the owl
    "c": color.rgb(255, 150, 60), "d": color.rgb(255, 245, 225), "e": color.rgb(40, 20, 60), "f": color.rgb(255, 220, 90),
    # the kite
    "g": color.rgb(240, 100, 200), "h": color.rgb(255, 225, 250),
    # the courier
    "i": color.rgb(235, 235, 245), "j": color.rgb(255, 140, 40), "k": color.rgb(80, 170, 255),
    # the ship
    "p": color.rgb(110, 200, 255), "q": color.rgb(255, 235, 120), "s": color.rgb(50, 100, 170),
}
ROCK_INKS = (color.rgb(70, 150, 140), color.rgb(95, 185, 165))
SHOT_INK = color.rgb(220, 250, 255)
BOMB_INK = color.rgb(255, 110, 80)
BOMB_CORE = color.rgb(255, 235, 190)
TEXT_INK = color.rgb(235, 235, 245)
DIM_INK = color.rgb(120, 130, 170)
GROUND_INK = color.rgb(40, 70, 90)
BURST_INKS = (color.rgb(255, 255, 255), color.rgb(255, 235, 120), color.rgb(255, 150, 40),
              color.rgb(230, 60, 30), color.rgb(120, 30, 40))


# a picture from rows of letters, each letter one of INK and a dot for nothing
def sprite(rows):
    tile = image(len(rows[0]), len(rows))
    memoryview(tile)[:] = bytes(len(rows[0]) * len(rows) * 4)
    for y, line in enumerate(rows):
        for x, mark in enumerate(line):
            if mark != ".":
                tile.pen = INK[mark]
                tile.rectangle(x, y, 1, 1)
    return tile


COG = (
    ("..a.a.a..",
     ".aaaaaaa.",
     "aaabbbaaa",
     ".aab.baa.",
     "aaabbbaaa",
     ".aaaaaaa.",
     "..a.a.a.."),
    (".a..a..a.",
     ".aaaaaaa.",
     ".aabbbaa.",
     "aaab.baaa",
     ".aabbbaa.",
     ".aaaaaaa.",
     ".a..a..a."),
)
OWL = (
    ("c.......c",
     "ccccccccc",
     "cddcccddc",
     "cdecccdec",
     "cccfffccc",
     ".ccccccc.",
     "..c...c.."),
    ("c.......c",
     "ccccccccc",
     "cddcccddc",
     "cedcccedc",
     "cccfffccc",
     ".ccccccc.",
     ".c.....c."),
)
KITE = (
    ("....g....",
     "...ghg...",
     "..gghgg..",
     ".ggghggg.",
     "..gghgg..",
     "...g.g...",
     "..g...g.."),
    ("....g....",
     "...ghg...",
     "..gghgg..",
     ".ggghggg.",
     "..gghgg..",
     "...g.g...",
     "...g.g..."),
)
COURIER = (
    "..iiiiii...",
    "jiikkiiiii.",
    "jjiiiiiiiii",
    "jiikkiiiii.",
    "..iiiiii...",
)
SHIP = (
    "....q....",
    "...ppp...",
    "..ppppp..",
    "pppqpqppp",
    "ppppppppp",
    ".ss...ss.",
)
SMALL_SHIP = (
    "..q..",
    ".ppp.",
    "ppppp",
)
ROCK = (
    "...ooooooooo...",
    "..ooooooooooo..",
    ".ooooooooooooo.",
    "ooooooooooooooo",
    "ooooooooooooooo",
    "ooooooooooooooo",
    ".ooooooooooooo.",
    "..ooooooooooo..",
    "...ooooooooo...",
)

# each rank's kind from the top: a kite, two of owls, two of cogs. then each kind's two
# pictures and what it's worth
RANKS = (2, 1, 1, 0, 0)
KINDS = (
    tuple(sprite(rows) for rows in COG),
    tuple(sprite(rows) for rows in OWL),
    tuple(sprite(rows) for rows in KITE),
)
WORTH = (10, 20, 30)
COURIER_TILE = sprite(COURIER)
COURIER_WORTH = (50, 100, 150, 300)
SHIP_TILE = sprite(SHIP)
SMALL_TILE = sprite(SMALL_SHIP)


# an explosion's pictures: dots flying out from the middle, cooling as they go
def burst(size, frames, spokes):
    tiles = []
    middle = size // 2
    for frame in range(frames):
        tile = image(size, size)
        memoryview(tile)[:] = bytes(size * size * 4)
        reach = (frame + 1) / frames * middle
        for ring, share in enumerate((1.0, 0.55)):
            tile.pen = BURST_INKS[min(len(BURST_INKS) - 1, frame * len(BURST_INKS) // frames + ring)]
            for spoke in range(spokes):
                angle = (spoke + ring * 0.5) * 2 * math.pi / spokes
                tile.rectangle(int(middle + math.cos(angle) * reach * share),
                               int(middle + math.sin(angle) * reach * share), 1, 1)
        tiles.append(tile)
    return tiles


POP = burst(11, 5, 8)
BOOM = burst(21, 9, 12)
# seconds each of an explosion's pictures shows
POP_TIME = 0.07

# the sky, its stars and the ground
BACKDROP = image(screen.width, screen.height)
BACKDROP.pen = color.rgb(4, 3, 14)
BACKDROP.clear()
for ink, count in ((color.rgb(45, 48, 80), 45), (color.rgb(120, 130, 175), 12)):
    BACKDROP.pen = ink
    for _ in range(count):
        BACKDROP.rectangle(random.randrange(128), random.randrange(GROUND + 10), 1, 1)
BACKDROP.pen = GROUND_INK
BACKDROP.rectangle(0, 121, 128, 1)

# which machines are left, rank by rank from the top
alive = bytearray(COLUMNS * ROWS)
# each rock's cells, row by row, 1 where there's rock. then how many are left in each of
# its columns, and its picture, drawn again when it's hit
rocks = [bytearray(ROCK_WIDE * ROCK_HIGH) for _ in range(ROCKS)]
cover = bytearray(ROCKS * ROCK_WIDE)
ROCK_TILES = [image(ROCK_WIDE, ROCK_HIGH) for _ in range(ROCKS)]
# the bombs as [x, y, noticed] and explosions as [x, y, seconds old, pictures]
bombs = []
bursts = []

# the last game's score and wave, and how many games there have been
last_score = 0
last_wave = 0
games = 0


def draw_rock(index):
    tile = ROCK_TILES[index]
    cells = rocks[index]
    memoryview(tile)[:] = bytes(ROCK_WIDE * ROCK_HIGH * 4)
    for column in range(ROCK_WIDE):
        cover[index * ROCK_WIDE + column] = 0
    # each row's runs of rock, then the lighter flecks on them
    tile.pen = ROCK_INKS[0]
    flecks = []
    for row in range(ROCK_HIGH):
        start = -1
        for column in range(ROCK_WIDE + 1):
            if column < ROCK_WIDE and cells[row * ROCK_WIDE + column]:
                cover[index * ROCK_WIDE + column] += 1
                if start < 0:
                    start = column
                if (column * 7 + row * 3) % 5 == 0:
                    flecks.append((column, row))
            elif start >= 0:
                tile.rectangle(start, row, column - start, 1)
                start = -1
    tile.pen = ROCK_INKS[1]
    for column, row in flecks:
        tile.rectangle(column, row, 1, 1)


# whether there's rock at x, y. if there is, a bite is taken out of it there
def hit_rock(x, y):
    row = int(y) - ROCK_Y
    if row < 0 or row >= ROCK_HIGH:
        return False
    x = int(x)
    for index in range(ROCKS):
        column = x - ROCK_X[index]
        if 0 <= column < ROCK_WIDE:
            cells = rocks[index]
            if not cells[row * ROCK_WIDE + column]:
                return False
            for down in range(-2, 3):
                for across in range(-2, 3):
                    # the bite's ragged at its edge
                    far = abs(down) + abs(across)
                    if far < 2 or (far < 4 and random.random() < 0.5):
                        if 0 <= row + down < ROCK_HIGH and 0 <= column + across < ROCK_WIDE:
                            cells[(row + down) * ROCK_WIDE + column + across] = 0
            draw_rock(index)
            return True
    return False


# whether a shot going up or a bomb coming down at x has rock in its way
def sheltered(x):
    x = int(x)
    for index in range(ROCKS):
        column = x - ROCK_X[index]
        if 0 <= column < ROCK_WIDE:
            return cover[index * ROCK_WIDE + column] > 0
    return False


# the first and last columns with a machine left, the lowest rank with one, and how many
def count():
    global first, last, lowest, left
    first = COLUMNS
    last = -1
    lowest = -1
    left = 0
    for row in range(ROWS):
        for column in range(COLUMNS):
            if alive[row * COLUMNS + column]:
                left += 1
                lowest = row
                if column < first:
                    first = column
                if column > last:
                    last = column


def new_wave():
    global phase, phase_clock, march_x, march_y, heading, step_clock, flap, bomb_clock, shot_y
    for index in range(len(alive)):
        alive[index] = 1
    count()
    for index in range(ROCKS):
        cells = rocks[index]
        for row, line in enumerate(ROCK):
            for column, mark in enumerate(line):
                cells[row * ROCK_WIDE + column] = mark == "o"
        draw_rock(index)
    del bombs[:]
    # where the top left machine's middle is, and which way they're going
    march_x = 64.0 - (COLUMNS - 1) * ACROSS / 2
    march_y = TOP + min(wave - 1, LOWEST) * LOWER
    heading = 1
    step_clock = 0.0
    flap = 0
    bomb_clock = 0.0
    # the ship's shot is off the screen when there isn't one
    shot_y = -100.0
    phase = "play"
    phase_clock = 0.0


def new_game():
    global score, wave, ships, ship_x, goal_x, ship_state, ship_clock, look_clock, reload_clock, aim, shot_x
    global courier_x, courier_way, courier_clock
    score = 0
    wave = 1
    ships = SHIPS
    ship_x = 64.0
    goal_x = 64.0
    # the ship is "flying", "safe" just after it appears, or "gone"
    ship_state = "safe"
    ship_clock = 0.0
    look_clock = 0.0
    reload_clock = 0.0
    # the column the pilot is shooting at, or -1 for the courier or None for nothing
    aim = None
    shot_x = 0.0
    # the courier's off the screen until its clock runs out
    courier_x = -100.0
    courier_way = 1
    courier_clock = random.uniform(*COURIER_GAP)
    del bursts[:]
    new_wave()


# seconds between the march's steps now
def step_time():
    return (QUICKEST + SLOWEST * left / len(alive)) * max(QUICK_MOST, QUICKER ** (wave - 1))


# the lowest machine left in a column, or -1
def bottom(column):
    for row in range(ROWS - 1, -1, -1):
        if alive[row * COLUMNS + column]:
            return row
    return -1


# where the pilot has to be to hit what they're aiming at, and how far up it is
def aimed():
    if aim == -1:
        gap = SHIP_Y - COURIER_Y
        return courier_x + courier_way * COURIER_SPEED * LEAD * gap / SHOT_SPEED, gap
    row = bottom(aim)
    gap = SHIP_Y - (march_y + row * DOWN)
    return march_x + aim * ACROSS + heading * STEP / step_time() * LEAD * gap / SHOT_SPEED, gap


# the pilot's look at what's going on: picks what to shoot at and where to be, away from
# the bombs they've noticed
def look():
    global aim, goal_x
    aim = None
    best = 1e9
    want = ship_x
    pace = heading * STEP / step_time() * LEAD / SHOT_SPEED
    for column in range(first, last + 1):
        row = bottom(column)
        if row < 0:
            continue
        gap = SHIP_Y - (march_y + row * DOWN)
        at = march_x + column * ACROSS + pace * gap
        if at < SHIP_MIN or at > SHIP_MAX:
            continue
        # the lowest are the most pressing, and the end columns are what let the march
        # go further across before it drops
        cost = abs(at - ship_x) - row * 4
        if column == first or column == last:
            cost -= 10 * LEAD
        if sheltered(at):
            cost += 40 * MINDS
        if cost < best:
            best = cost
            aim = column
            want = at
    if courier_x > -50 and LEAD > 0.4:
        at = courier_x + courier_way * COURIER_SPEED * LEAD * (SHIP_Y - COURIER_Y) / SHOT_SPEED
        if SHIP_MIN < at < SHIP_MAX and abs(at - ship_x) + 12 < best and not sheltered(at):
            aim = -1
            want = at

    # the bombs coming: where each will land, the seconds until it gets to the ship's row
    # and until it's gone by. one with rock under it is no worry
    threats = []
    for bomb in bombs:
        if bomb[2]:
            due = (SHIP_Y - 3 - bomb[1]) / bomb_speed
            if -0.15 < due < AHEAD and not (bomb[1] < ROCK_Y and sheltered(bomb[0])):
                threats.append((bomb[0] + random.uniform(-MISJUDGE, MISJUDGE), max(due, 0.0), due + 8 / bomb_speed))
    want = min(SHIP_MAX, max(SHIP_MIN, want))
    if not threats:
        goal_x = want
        return
    best = 1e9
    for spot in range(SHIP_MIN, SHIP_MAX + 1, 4):
        cost = abs(spot - want) * 0.15 + abs(spot - ship_x) * 0.05
        for at, due, gone in threats:
            # a spot the ship can't get to in time is no safer than where it'll be by then
            reach = SHIP_SPEED * gone
            there = spot if abs(spot - ship_x) <= reach else ship_x + (reach if spot > ship_x else -reach)
            clear = abs(there - at) - 5
            # and nor is one on the other side of it, once there's no time to cross
            if due < 0.25 and (ship_x < at) != (there < at):
                clear = -5
            if clear < 4:
                cost += (5 - clear) * 40 / (due + 0.12)
        if cost < best:
            best = cost
            goal_x = spot


def lose_ship():
    global ship_state, ship_clock, ships
    bursts.append([ship_x, SHIP_Y, 0.0, BOOM])
    ship_state = "gone"
    ship_clock = 0.0
    ships -= 1
    del bombs[:]


def step(dt):
    global phase, phase_clock, march_x, march_y, heading, step_clock, flap, bomb_clock, bomb_speed
    global ship_x, ship_state, ship_clock, look_clock, reload_clock, aim, shot_x, shot_y, ships
    global courier_x, courier_way, courier_clock, score, wave, last_score, last_wave, games
    phase_clock += dt
    here = ship_state != "gone"
    bomb_speed = min(92, 40 + 5 * wave)

    # the march stops while a ship is lost
    if phase == "play" and here and left:
        step_clock += dt
        wait = step_time()
        while step_clock >= wait:
            step_clock -= wait
            flap ^= 1
            at = march_x + heading * STEP
            if at + first * ACROSS < 5 or at + last * ACROSS > 122:
                heading = -heading
                march_y += DROP
                low = march_y + lowest * DOWN + 4
                if low >= ROCK_Y:
                    # they trample the rocks as they reach them
                    for index in range(ROCKS):
                        cells = rocks[index]
                        gone = False
                        for cell in range(min(ROCK_HIGH, low - ROCK_Y + 1) * ROCK_WIDE):
                            if cells[cell]:
                                cells[cell] = 0
                                gone = True
                        if gone:
                            draw_rock(index)
                if low >= GROUND:
                    # landed: the game's over whatever ships are left
                    ships = 1
                    lose_ship()
                    break
            else:
                march_x = at

        # a bomb every so often from the bottom of a column, often the one over the ship
        bomb_clock -= dt
        if bomb_clock <= 0 and len(bombs) < min(7, 2 + wave // 2):
            bomb_clock = random.uniform(0.3, 1.0) * max(0.45, 1.25 - 0.1 * wave)
            column = int((ship_x - march_x) / ACROSS + 0.5) if random.random() < 0.4 else random.randrange(first, last + 1)
            if first <= column <= last:
                row = bottom(column)
                if row >= 0:
                    bombs.append([march_x + column * ACROSS, march_y + row * DOWN + 5, random.random() < NOTICED])

    for bomb in bombs:
        bomb[1] += bomb_speed * dt
        x = bomb[0]
        y = bomb[1]
        if hit_rock(x, y + 1):
            bomb[1] = 200.0
        elif ship_state == "flying" and abs(x - ship_x) < 5 and abs(y - SHIP_Y) < 4:
            lose_ship()
            break
    for index in range(len(bombs) - 1, -1, -1):
        if bombs[index][1] > 121:
            del bombs[index]

    # the courier
    if courier_x < -50:
        courier_clock -= dt
        if courier_clock <= 0 and phase == "play" and left > 6 and march_y > COURIER_Y + 8:
            courier_way = random.choice((-1, 1))
            courier_x = -6.0 if courier_way > 0 else 134.0
    else:
        courier_x += courier_way * COURIER_SPEED * dt
        if courier_x < -8 or courier_x > 136:
            courier_x = -100.0
            courier_clock = random.uniform(*COURIER_GAP)

    # the ship's shot, a few px at a time so it can't jump over anything
    if shot_y > -50:
        move = SHOT_SPEED * dt
        while move > 0 and shot_y > -50:
            shot_y -= min(3.0, move)
            move -= 3.0
            if shot_y < 8:
                shot_y = -100.0
            elif hit_rock(shot_x, shot_y):
                shot_y = -100.0
            elif courier_x > -50 and abs(shot_x - courier_x) < 6 and abs(shot_y - COURIER_Y) < 3:
                score += random.choice(COURIER_WORTH)
                bursts.append([courier_x, COURIER_Y, 0.0, POP])
                courier_x = -100.0
                courier_clock = random.uniform(*COURIER_GAP)
                shot_y = -100.0
            else:
                column = int((shot_x - march_x + ACROSS / 2) // ACROSS)
                row = int((shot_y - march_y + DOWN / 2) // DOWN)
                if (0 <= column < COLUMNS and 0 <= row < ROWS and alive[row * COLUMNS + column]
                        and abs(shot_x - march_x - column * ACROSS) < 5 and abs(shot_y - march_y - row * DOWN) < 4):
                    alive[row * COLUMNS + column] = 0
                    count()
                    score += WORTH[RANKS[row]]
                    bursts.append([march_x + column * ACROSS, march_y + row * DOWN, 0.0, POP])
                    shot_y = -100.0
                else:
                    for bomb in bombs:
                        if abs(bomb[0] - shot_x) < 2 and abs(bomb[1] - shot_y) < 4:
                            bomb[1] = 200.0
                            shot_y = -100.0
                            break

    for index in range(len(bursts) - 1, -1, -1):
        bursts[index][2] += dt
        if bursts[index][2] >= POP_TIME * len(bursts[index][3]):
            del bursts[index]

    # the pilot
    ship_clock += dt
    if ship_state == "gone":
        if phase == "play" and ship_clock >= RESPAWN:
            if ships > 0:
                ship_state = "safe"
                ship_clock = 0.0
                look_clock = LOOK
            else:
                phase = "over"
                phase_clock = 0.0
                last_score = score
                last_wave = wave
                games += 1
    elif phase == "play":
        if ship_state == "safe" and ship_clock >= SAFE:
            ship_state = "flying"
        look_clock += dt
        if look_clock >= LOOK:
            look_clock = 0.0
            look()
        move = SHIP_SPEED * dt
        if abs(goal_x - ship_x) <= move:
            ship_x = goal_x
        else:
            ship_x += move if goal_x > ship_x else -move
        reload_clock += dt
        if aim is not None and reload_clock >= RELOAD and shot_y < -50:
            if (aim == -1 and courier_x < -50) or (aim != -1 and bottom(aim) < 0):
                aim = None
            else:
                at, gap = aimed()
                if abs(at - ship_x) <= LOOSE and gap > 6 and not (sheltered(ship_x) and random.random() < MINDS):
                    shot_x = ship_x
                    shot_y = SHIP_Y - 4.0
                    reload_clock = 0.0

    if phase == "play" and left == 0 and here:
        phase = "cleared"
        phase_clock = 0.0
    elif phase == "cleared" and phase_clock >= CLEARED:
        wave += 1
        new_wave()
    elif phase == "over" and phase_clock >= OVER:
        new_game()


def words(text, y, ink):
    screen.pen = ink
    screen.text(text, (128 - screen.measure_text(text)[0]) // 2, y)


def draw(now):
    screen.blit(BACKDROP, 0, 0)

    left_edge = int(march_x) - 4
    for row in range(ROWS):
        tile = KINDS[RANKS[row]][flap]
        y = int(march_y) + row * DOWN - 3
        at = row * COLUMNS
        for column in range(COLUMNS):
            if alive[at + column]:
                screen.blit(tile, left_edge + column * ACROSS, y)

    for index in range(ROCKS):
        screen.blit(ROCK_TILES[index], ROCK_X[index], ROCK_Y)
    if courier_x > -50:
        screen.blit(COURIER_TILE, int(courier_x) - 5, COURIER_Y - 2)

    if shot_y > -50:
        screen.pen = SHOT_INK
        screen.rectangle(int(shot_x), int(shot_y) - 2, 1, 4)
    for bomb in bombs:
        x = int(bomb[0])
        y = int(bomb[1])
        screen.pen = BOMB_INK
        screen.rectangle(x - 1 + ((y >> 1) & 1), y - 2, 2, 2)
        screen.rectangle(x - ((y >> 1) & 1), y, 2, 2)
        screen.pen = BOMB_CORE
        screen.rectangle(x, y - 1, 1, 2)

    # a ship that's just appeared blinks until it can be hurt
    if ship_state == "flying" or (ship_state == "safe" and (now // 110) & 1):
        screen.blit(SHIP_TILE, int(ship_x) - 4, SHIP_Y - 3)

    for x, y, age, tiles in bursts:
        tile = tiles[min(len(tiles) - 1, int(age / POP_TIME))]
        screen.blit(tile, int(x) - tile.width // 2, int(y) - tile.height // 2)

    screen.font = rom_font.sins
    if score_shown == "on":
        screen.pen = TEXT_INK
        screen.text(str(score), 1, 0)
        label = "W" + str(wave)
        screen.pen = DIM_INK
        screen.text(label, 127 - screen.measure_text(label)[0], 0)
        for spare in range(ships - (0 if ship_state == "gone" else 1)):
            screen.blit(SMALL_TILE, 1 + spare * 7, 124)
    if phase == "over":
        words("GAME OVER", 66, TEXT_INK)
        words(str(score), 78, DIM_INK)
    elif phase == "cleared" or (phase == "play" and phase_clock < 1.5):
        words("WAVE " + str(wave + (1 if phase == "cleared" else 0)), 78, TEXT_INK)


bomb_speed = 45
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
