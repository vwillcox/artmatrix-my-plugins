"""Video Player: plays video clips, and video streamed from a computer.

A clip is an .amv file: a short header, then each frame as a JPEG with its length
in front. tools/amv.py makes them from any video ffmpeg can read. Clips are looked
for on the SD card in /sd/video_player and on the board in this plugin's videos
folder, and play one after another.

The same tool streams: it connects to PORT here and sends the same bytes a clip
holds, a frame at a time as each falls due. A stream shows instead of the clips for
as long as it keeps coming. While another plugin has the screen nothing is read,
so the sender waits, and carries on from there.

The settings page adds clips too: the browser shrinks a video to .amv itself and
posts it here a piece at a time, as Art Matrix Show's page posts pictures. They go
on the SD card if there is one, or else on the board.

There's no sound: the board has no speaker.
"""
import json
import os
import random
import socket
import struct
import time

import machine
import ubinascii
import wifi
from plugin_config import plugin_config

# These values are exposed to the web interface
cfg = plugin_config("video_player", {
    "order": "in_order",  # in_order or shuffle
    "turn": "resume",  # each turn on screen: resume the clip, restart it, or play the next
    "stream": "on",  # on listens for a stream from tools/amv.py
})
order = cfg["order"] if cfg["order"] in ("in_order", "shuffle") else "in_order"
turn = cfg["turn"] if cfg["turn"] in ("resume", "restart", "next") else "resume"
stream = cfg["stream"] if cfg["stream"] in ("on", "off") else "on"

FOLDERS = ("/sd/video_player", "/lib/plugins/video_player/videos")
SETTINGS = ("order", "turn", "stream")
# main.py mounts the card at /sd during boot, if there is one. clips added from the
# settings page go on it, or else on the board
sd_present = "sd" in os.listdir("/")
store = FOLDERS[0] if sd_present else FOLDERS[1]
store_name = "the SD card" if sd_present else "the board's own storage"
# main.py runs the card's SPI bus at about 1.3 MHz, which reads some 85 kB a second:
# less than video takes. at this speed it reads over 200 kB a second
CARD_BAUD = 8_000_000
SLOW_BAUD = 1_320_000


# sets the speed of the bus the card is on. the driver main.py made uses the same bus,
# so it follows
def card_speed(baud):
    pin = machine.Pin
    machine.SPI(0, baudrate=baud, polarity=0, phase=0, sck=pin.board.SD_SCLK, mosi=pin.board.SD_CMD, miso=pin.board.SD_SD0)


if sd_present:
    try:
        card_speed(CARD_BAUD)
        os.statvfs("/sd")
        os.listdir("/sd")
    except (OSError, AttributeError, ValueError):
        # a card that can't keep up goes back to how it was
        try:
            card_speed(SLOW_BAUD)
        except (OSError, AttributeError, ValueError):
            pass

# room is left for the board's other files
KEEP_FREE_KB = 384
try:
    _stat = os.statvfs("/sd" if sd_present else "/")
    free_kb = max(_stat[0] * _stat[3] // 1024 - KEEP_FREE_KB, 0)
except OSError:
    free_kb = 0
# the port a stream is sent to
PORT = 8700
# a file and a stream both start with this: the magic, the frames a second x100, the
# most bytes any frame takes, and how many frames there are, 0 in a stream. each frame
# is then its length and that many bytes of JPEG
MAGIC = b"AMV1"
HEADER = "<4sHHI"
HEADER_BYTES = 12
# no frame can be bigger than this. the tool keeps them under it
BIGGEST = 24 * 1024
# a gap this long between frames means another plugin had the screen
AWAY_MS = 1000
# a stream that sends nothing for this long has gone
SILENT_MS = 4000
# the most time one frame spends reading a stream
READ_MS = 30

# the frame showing, as a JPEG, and how many bytes of it there are. spare takes the
# next one off a stream, and they swap when it's whole
frame = bytearray(BIGGEST)
spare = bytearray(BIGGEST)
frame_bytes = 0

# ---- clips ----------------------------------------------------------------------


def find_clips():
    found = []
    for folder in FOLDERS:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        found += [folder + "/" + name for name in names if name.lower().endswith(".amv")]
    return found


clips = find_clips()
if order == "shuffle":
    for i in range(len(clips) - 1, 0, -1):
        j = random.randint(0, i)
        clips[i], clips[j] = clips[j], clips[i]


def sizes():
    listed = []
    for path in sorted(clips):
        try:
            listed.append([path, os.stat(path)[6] // 1024])
        except OSError:
            pass
    return listed


# for the settings page: each clip's path and kB
clips_json = json.dumps(sizes())

# the clip playing: which of clips, its open file, its frames a second x100, how many
# frames it has, how many have been read, and the clock when its first frame was due
clip_at = -1
clip_file = None
clip_rate = 2500
clip_frames = 0
clip_read = 0
clip_started = 0
lengths = bytearray(2)


# opens clips[index], or the next after it that will open. False if none will
def open_clip(index, now):
    global clip_at, clip_file, clip_rate, clip_frames, clip_read, clip_started
    if clip_file is not None:
        clip_file.close()
        clip_file = None
    for attempt in range(len(clips)):
        at = (index + attempt) % len(clips)
        try:
            opened = open(clips[at], "rb")
            magic, rate, _biggest, frames = struct.unpack(HEADER, opened.read(HEADER_BYTES))
        except (OSError, ValueError):
            continue
        if magic != MAGIC or not rate:
            opened.close()
            continue
        clip_at = at
        clip_file = opened
        clip_rate = rate
        clip_frames = frames
        clip_read = 0
        clip_started = now
        return True
    return False


# reads on to the frame that's due now, skipping any the clock has passed
def play_clip(now):
    global frame_bytes, clip_read, clip_started
    if clip_file is None and not open_clip(clip_at + 1, now):
        return
    due = time.ticks_diff(now, clip_started) * clip_rate // 100000
    while clip_read <= due:
        size = 0
        if clip_file.readinto(lengths) == 2:
            size = lengths[0] | (lengths[1] << 8)
        if not size or size > BIGGEST:
            # the end of the clip, or a file cut short
            if not open_clip(clip_at + 1, now):
                return
            due = 0
            continue
        if clip_read == due:
            frame_bytes = clip_file.readinto(memoryview(frame)[:size])
        else:
            clip_file.seek(size, 1)
        clip_read += 1


# ---- the stream -------------------------------------------------------------------

listener = None
sender = None
# what's being read off the stream: 0 the header, 1 a frame's length, 2 the frame.
# how many bytes of it are wanted and how many have come, and when the last frame did
stage = 0
wanted = HEADER_BYTES
got = 0
heard = 0
streaming = False
small = bytearray(HEADER_BYTES)


def listen():
    global listener
    try:
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", PORT))
        listener.listen(1)
        listener.setblocking(False)
    except OSError:
        listener = None


def hang_up():
    global sender, streaming, stage, wanted, got
    if sender is not None:
        try:
            sender.close()
        except OSError:
            pass
    sender = None
    streaming = False
    stage = 0
    wanted = HEADER_BYTES
    got = 0


# takes what has come off the stream, without waiting for more. a whole frame swaps
# in as the one to show, and if several have come, only the last is kept
def read_stream(now):
    global sender, streaming, stage, wanted, got, heard, frame, spare, frame_bytes
    if sender is None:
        try:
            sender, _address = listener.accept()
        except OSError:
            return
        sender.setblocking(False)
        heard = now
    if time.ticks_diff(now, heard) > SILENT_MS:
        hang_up()
        return
    deadline = time.ticks_add(time.ticks_ms(), READ_MS)
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        into = memoryview(spare if stage == 2 else small)[got:wanted]
        try:
            count = sender.readinto(into)
        except OSError:
            hang_up()
            return
        if count is None:
            return
        if count == 0:
            hang_up()
            return
        got += count
        if got < wanted:
            continue
        got = 0
        if stage == 0:
            if bytes(small[:4]) != MAGIC:
                hang_up()
                return
            stage = 1
            wanted = 2
        elif stage == 1:
            wanted = small[0] | (small[1] << 8)
            if not wanted or wanted > BIGGEST:
                hang_up()
                return
            stage = 2
        else:
            frame, spare = spare, frame
            frame_bytes = wanted
            heard = now
            streaming = True
            stage = 1
            wanted = 2


if stream == "on":
    listen()

# ---- the settings page --------------------------------------------------------------


# a clip's name as the page gave it, made safe to be a file's
def clean(name):
    name = "".join(letter for letter in name if letter.isalpha() or letter.isdigit() or letter in "-_.")
    name = name.strip(".")
    return name if name.lower().endswith(".amv") and len(name) > 4 else None


def size_of(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return -1


# main.py gives each post to the page here, then loads the plugin afresh. so this lets
# go of the port and the open clip first, for the new copy to take
def process_config(form):
    global clip_file, listener
    hang_up()
    if listener is not None:
        listener.close()
        listener = None
    if clip_file is not None:
        clip_file.close()
        clip_file = None

    if "delete" in form:
        if form["delete"] in clips:
            os.remove(form["delete"])
        return

    if "chunk" in form:
        # a piece of a clip, in base64url so the post has no %-escapes, which phew
        # decodes slowly. pieces gather in a .part file, named as a clip once whole
        name = clean(form.get("name", ""))
        if not name:
            return
        try:
            os.mkdir(store)
        except OSError:
            pass
        part = store + "/" + name + ".part"
        at = int(form.get("at", "0"))
        if at == 0:
            for other in os.listdir(store):
                if other.endswith(".part"):
                    os.remove(store + "/" + other)
        encoded = form["chunk"].replace("-", "+").replace("_", "/")
        data = ubinascii.a2b_base64(encoded + "=" * (-len(encoded) % 4))
        # a piece sent twice, because its answer was lost, is only kept once
        if size_of(part) == at or at == 0:
            with open(part, "ab") as file:
                file.write(data)
        if form.get("last") and size_of(part) == at + len(data):
            try:
                os.remove(store + "/" + name)
            except OSError:
                pass
            os.rename(part, store + "/" + name)
        return

    with open("/lib/plugins/video_player/config.json", "w") as file:
        json.dump({key: form[key] for key in SETTINGS if key in form}, file)

# ---- drawing ----------------------------------------------------------------------

BACKGROUND = color.rgb(8, 10, 18)
TITLE = color.rgb(255, 255, 255)
DIM = color.rgb(130, 140, 165)
last_ms = None


def centred(text, y, pen):
    screen.pen = pen
    width = screen.measure_text(text, 1)[0]
    screen.text(text, vec2(round((screen.width - width) / 2), y), 1)


# nothing to play: say where a stream can be sent
def draw_waiting():
    screen.pen = BACKGROUND
    screen.clear()
    screen.font = font.smart
    centred("Video Player", 30, TITLE)
    centred("No clips yet", 52, DIM)
    if listener is not None:
        address = wifi.ipv4() if wifi.is_connected() else None
        centred("Stream to", 74, DIM)
        centred(address or "(no Wi-Fi)", 86, TITLE)


def update():
    global last_ms, clip_started, frame_bytes, heard
    now = time.ticks_ms()
    away = last_ms is None or time.ticks_diff(now, last_ms) > AWAY_MS
    last_ms = now
    was_streaming = streaming

    if listener is not None:
        if away and sender is not None:
            # what waited while the screen was away is still to come, so give it time
            heard = now
        read_stream(now)

    if not streaming and clips:
        if away or was_streaming:
            if clip_file is None or turn == "next":
                open_clip(clip_at + 1, now)
            elif turn == "restart":
                open_clip(clip_at, now)
            else:
                # carry on from the frame it had reached
                clip_started = time.ticks_add(now, -(clip_read * 100000 // clip_rate))
        play_clip(now)

    if not streaming and not clips:
        frame_bytes = 0
    if frame_bytes:
        try:
            screen.load_into(memoryview(frame)[:frame_bytes])
            return
        except (OSError, ValueError, RuntimeError):
            frame_bytes = 0
    draw_waiting()
