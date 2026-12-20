# artsound: background sounds for Art Matrix plugins, played by a Pimoroni Tiny FX W
# plugged into a Qw/ST port and running the Sound Box program.
#
#   snd = artsound.Sound("on")              # the plugin's own Sound setting: on or off
#   each frame:
#       snd.bed(0, "s_sea", 0.6)            # keep a loop playing in slot 0 (0 to 3)
#       snd.bed(1, None)                    # slot 1 silent
#       snd.play("s_gull2", 0.5, 300)       # a one-off, 300 ms from now
#       snd.update()                        # sends what changed; call it every frame
#
# How loud is the Art Matrix's own Sound volume setting (its settings page, custom
# firmware), read as it runs so a change is heard at once; Medium without one.
#
# Only changes are sent, plus a "still here" every 400 ms. When update() stops being
# called (another plugin's turn, the display off) the Tiny FX fades out by itself. When
# it starts again after a gap, everything is sent afresh: the beds this plugin wants, and
# a fade out for every other slot, so nothing another plugin left playing carries on
# (its "still here" would have kept the Tiny FX from fading it).
# With no Tiny FX on the port this costs a failed look every 15 seconds and nothing else.
#
# The sounds' master copy is on the SD card, in /sd/sounds (WAV files and index.txt,
# made by the sound bank tool). Whatever the Tiny FX is missing or has an old copy of
# is copied across, a piece each frame, the first time a plugin with sound is showing.
import binascii
import struct
import time

try:
    from machine import I2C, Pin
except ImportError:  # a simulator on a computer: no sound, and no harm
    I2C = None

ADDRESS = 0x2A
ID = 0xA5
VERSION = 1
PACKET = 0x40
VOLUME = 60  # the Art Matrix's Sound volume (0-100) when it has no such setting
LOOK_EVERY = 15000  # ms between looks for a Tiny FX that isn't answering
KEEP_EVERY = 400
SLOTS = 4  # the Tiny FX's bed slots
RESUME_MS = 1000  # no update() for this long: the next one starts afresh
ACK_WAIT = 300  # ms: give up waiting for a packet to be taken
SD_DIR = "/sd/sounds"
CHUNK = 256  # bytes of a file a packet, while copying
SYNC_US = 8000  # time a frame may spend copying

_bus = None
log = None  # a test's function(kind, body): it then stands in for the Tiny FX
try:  # on a computer, ARTSOUND_LOG=1 prints the packets (MicroPython has no getenv)
    import os as _os
    if _os.getenv("ARTSOUND_LOG"):
        def log(kind, body):
            print("artsound %.2f %s %s" % (time.ticks_ms() / 1000, chr(kind), bytes(body).decode().replace("\n", " | ")))
except (ImportError, AttributeError):
    pass


_config = None


def volume():
    # the Art Matrix's Sound volume setting, 0 to 100
    global _config
    if _config is None:
        try:
            import config as _config
        except ImportError:
            _config = False
    try:
        return max(0, min(100, int(getattr(_config, "sound_volume", VOLUME))))
    except (TypeError, ValueError):
        return VOLUME


def bus():
    global _bus
    if _bus is None:
        if I2C is None:
            raise OSError("no I2C here")
        _bus = I2C(1, sda=Pin(14), scl=Pin(15), freq=400_000)
    return _bus


class Sound:
    def __init__(self, level="on"):
        self.on = level != "off"  # older settings said quiet, normal or loud: all on
        self.master = 0  # the Tiny FX's master, of 255: Medium (60) is 100
        self.present = False
        self.look_at = time.ticks_ms()
        self.beds = {}  # slot: [name, gain 0-255, fade ms]
        self.sent = {}  # slot: (name, gain) as the Tiny FX has it
        self.events = []  # (name, gain, delay ms, asked at)
        self.sent_master = -1
        self.seq = 0
        self.waiting = -1  # the seq sent and not yet taken
        self.sent_at = 0
        self.kept_at = 0
        self.sync = None
        self.synced = False
        self.head = bytearray(16)
        self.one = bytearray(1)
        self.quiet = True  # nothing playing that needs stopping
        self.updated_at = None  # the last update(), None before the first

    # ---------------------------------------------------- what the plugin asks for
    def level(self, level):
        self.on = level != "off"

    def bed(self, slot, name, gain=1.0, fade_ms=1000):
        if not name or gain <= 0:
            self.beds.pop(slot, None)
            return
        g = min(255, int(gain * 255))
        b = self.beds.get(slot)
        if b is None:
            self.beds[slot] = [name, g, fade_ms]
        else:
            b[0], b[1], b[2] = name, g, fade_ms

    def play(self, name, gain=1.0, delay_ms=0):
        if self.master and self.present and not self.sync and len(self.events) < 8:
            self.events.append((name, min(255, int(gain * 255)), delay_ms, time.ticks_ms()))

    # ---------------------------------------------------- once a frame
    def update(self):
        now = time.ticks_ms()
        if self.updated_at is None or time.ticks_diff(now, self.updated_at) > RESUME_MS:
            self.afresh()
        self.updated_at = now
        self.master = volume() * 5 // 3 if self.on else 0
        if not self.present:
            if time.ticks_diff(now, self.look_at) < 0:
                return
            self.look_at = time.ticks_add(now, LOOK_EVERY)
            if not self.look():
                return
        try:
            if self.sync is not None:
                self.copy_some()
                return
            if self.master == 0:
                if not self.quiet and self.ready(now):
                    self.send(0x43, b"x")
                    self.quiet = True
                    self.sent = {}
                return
            self.cues(now)
        except OSError as e:
            print("artsound: Tiny FX stopped answering:", e)
            self.present = False
            if self.sync is not None:
                self.sync = None
                self.synced = False  # try the copy again when it's back
            self.look_at = time.ticks_add(now, 5000)

    def afresh(self):
        # on screen again: the Tiny FX may have faded this plugin's beds out, or still
        # play another plugin's, so send every slot as if it held something else
        self.sent = {slot: ("", -1000) for slot in range(SLOTS)}
        self.sent_master = -1
        self.events = []

    def cues(self, now):
        lines = []
        if self.sent_master != self.master:
            lines.append("v %d" % self.master)
        for slot, (name, g, fade) in self.beds.items():
            had = self.sent.get(slot)
            if had is None or had[0] != name or abs(had[1] - g) >= 4:
                lines.append("b %d %s %d %d" % (slot, name, g, fade))
        for slot in self.sent:
            if slot not in self.beds:
                lines.append("b %d - 0 1000" % slot)
        for name, g, delay, at in self.events:
            late = time.ticks_diff(now, at)
            lines.append("p %s %d %d" % (name, g, max(0, delay - late)))
        if not lines:
            if time.ticks_diff(now, self.kept_at) < KEEP_EVERY:
                return
            lines.append("k")
        if not self.ready(now):
            return
        self.send(0x43, "\n".join(lines).encode())
        self.sent_master = self.master
        self.sent = {slot: (b[0], b[1]) for slot, b in self.beds.items()}
        self.events = []
        self.kept_at = now
        self.quiet = False

    # ---------------------------------------------------- talking to it
    def look(self):
        if log is not None:
            self.present = self.synced = True
            return True
        try:
            bus().readfrom_mem_into(ADDRESS, 0, self.head, addrsize=16)
        except OSError:
            return False
        if self.head[0] != ID or self.head[1] != VERSION:
            print("artsound: something at", hex(ADDRESS), "but not a Sound Box", self.head[0], self.head[1])
            return False
        self.present = True
        self.seq = (self.head[2] + 1) & 0xFF
        self.waiting = -1
        self.sent = {}
        self.sent_master = -1
        if not self.synced:
            self.synced = True
            self.sync = self.syncing()
        return True

    def ready(self, now):
        # whether the last packet has been taken (or given up on)
        if self.waiting < 0 or log is not None:
            return True
        bus().readfrom_mem_into(ADDRESS, 2, self.one, addrsize=16)
        if self.one[0] == self.waiting or time.ticks_diff(now, self.sent_at) > ACK_WAIT:
            self.waiting = -1
            return True
        return False

    def send(self, kind, body):
        if log is not None:
            log(kind, body)
            return
        n = len(body)
        pkt = bytearray(4 + n)
        pkt[0] = self.seq
        pkt[1] = kind
        pkt[2] = n & 0xFF
        pkt[3] = n >> 8
        pkt[4:] = body
        bus().writeto_mem(ADDRESS, PACKET, pkt, addrsize=16)
        self.waiting = self.seq
        self.sent_at = time.ticks_ms()
        self.seq = (self.seq + 1) & 0xFF

    def status(self):
        # (flags, supply volts, free kB, last error, bank id)
        bus().readfrom_mem_into(ADDRESS, 0, self.head, addrsize=16)
        h = self.head
        return h[3], h[4] / 20, h[5] | (h[6] << 8), h[7], struct.unpack_from("<I", h, 8)[0]

    # ---------------------------------------------------- copying sounds from the SD card
    def copy_some(self):
        start = time.ticks_us()
        try:
            while time.ticks_diff(time.ticks_us(), start) < SYNC_US:
                next(self.sync)
        except StopIteration:
            self.sync = None
            self.sent = {}
            self.sent_master = -1

    def ask(self, kind, body=b""):
        # a generator: send a packet, wait (yielding) until it is taken, return the reply
        while not self.ready(time.ticks_ms()):
            yield
        self.send(kind, body)
        while self.waiting >= 0:
            yield
            if time.ticks_diff(time.ticks_ms(), self.sent_at) > 3000:
                raise OSError("no answer")
            try:
                bus().readfrom_mem_into(ADDRESS, 2, self.one, addrsize=16)
            except OSError:
                continue  # busy writing its flash, which holds the bus a while: ask again
            if self.one[0] == self.waiting:
                self.waiting = -1
        reply = bytearray(8)
        bus().readfrom_mem_into(ADDRESS, 0x10, reply, addrsize=16)
        return reply

    def syncing(self):
        try:
            with open(SD_DIR + "/index.txt") as f:
                text = f.read()
        except OSError:
            return  # no card, or no sounds on it: play what the Tiny FX has
        bank = binascii.crc32(text.encode()) & 0xFFFFFFFF
        if self.status()[4] == bank:
            return
        files = []
        for line in text.split("\n"):
            w = line.split()
            if len(w) == 3:
                files.append((w[0], int(w[1]), int(w[2])))
        print("artsound: checking", len(files), "sounds against the SD card")
        yield from self.ask(0x53)
        need = []
        for name, size, crc in files:
            r = yield from self.ask(0x51, struct.pack("<II", size, crc) + name.encode())
            if r[0] != 1:
                need.append((name, size, crc))
        yield from self.ask(0x58)
        for name, size, crc in need:
            print("artsound: copying", name, size, "bytes")
            r = yield from self.ask(0x4F, struct.pack("<II", size, crc) + name.encode())
            if r[0] != 1:
                print("artsound: the Tiny FX has no room for", name)
                yield from self.ask(0x41)
                return
            with open(SD_DIR + "/" + name + ".wav", "rb") as f:
                buf = bytearray(4 + CHUNK)
                mv = memoryview(buf)
                off = 0
                while off < size:
                    n = f.readinto(mv[4:])
                    if not n:
                        break
                    struct.pack_into("<I", buf, 0, off)
                    r = yield from self.ask(0x44, mv[:4 + n])
                    if r[0] != 1:
                        print("artsound: copy of", name, "went wrong at", off)
                        yield from self.ask(0x41)
                        return
                    off += n
            r = yield from self.ask(0x46)
            if r[0] != 1:
                print("artsound:", name, "arrived damaged")
        yield from self.ask(0x45, struct.pack("<I", bank))
        print("artsound: sounds up to date")
