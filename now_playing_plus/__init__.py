"""Now Playing Plus: what's playing on Spotify, animated.

The bundled Now Playing plugin, taken further. A track can show as a record on a
turntable, its tonearm following the song; as a cassette whose reels wind the tape
across; as the cover itself, glinting; or as the cover over a glow of its own
colours. Mix gives each new track the next of the four. Every look takes its colours
from the cover, slows to a stop when Spotify is paused, and has its own way of
changing to the next track. When nothing is playing, a wall of the covers that have
played turns over one at a time.

Podcasts show too. It signs in the way Now Playing does, and when Now Playing is
already signed in it uses that, so there's nothing to set up. Covers already saved by
Now Playing are used from where they are rather than fetched again.

With show set to "demo" it plays made-up tracks with made-up covers instead, without
the network.
"""

import gc
import json
import os
import time

from fetch import AsyncFetch
from plugin_config import plugin_config
from qr_screen import draw_qr_screen

# loaded by path the way the host loads this file, so they aren't run twice
art = __import__(__name__ + "/art")
looks = __import__(__name__ + "/looks")
walls = __import__(__name__ + "/wall")

DATA_PATH = "/lib/plugins/now_playing_plus"
# the bundled plugin, whose sign-in and saved covers can be shared
NOW_PLAYING = "/lib/plugins/now_playing"
TOKENS = "spotify_tokens.json"
TOKEN_KEYS = ("access_token", "refresh_token", "client_id")

API_HOST = "api.spotify.com"
API_PATH = "/v1/me/player/currently-playing"
POLL = 5                       # seconds between asking what's playing
TOKEN_HOST = "accounts.spotify.com"
TOKEN_PATH = "/api/token"
TOKEN_EVERY = 1800             # an access token lasts an hour, so renew it every half
TOKEN_RETRY = 30
FORM = {"Content-Type": "application/x-www-form-urlencoded"}
COVER_HOST = "i.scdn.co"
MAX_COVERS = 40                # covers kept in our own folder
COVER_WAIT = 8000              # ms to wait for a cover before showing a made-up one
LONG_PAUSE = 600               # seconds paused before the wall comes up

LOOKS = ("vinyl", "cassette", "cover", "glow")
FADE = 0.8                     # seconds a change between looks, the wall and the rest fades over

cfg = plugin_config("now_playing_plus", {
    "look": "vinyl",           # one of LOOKS, or mix
    "record": "picture",       # picture: the cover all over the record. black: on its label
    "rpm": 33,                 # 16, 33 or 45
    "caption": "change",       # change: a card when a track starts. always, or off
    "scroll_speed": 30,
    "show_pause_screen": True,
    "idle": "wall",            # nothing playing: wall, last (the last track, paused), or dark
    "podcasts": True,
    "show": "live",            # live, or demo
    "album_art_dir": f"{DATA_PATH}/albums",
})
look = cfg["look"] if cfg["look"] in LOOKS or cfg["look"] == "mix" else "vinyl"
record = cfg["record"] if cfg["record"] in ("picture", "black") else "picture"
rpm = cfg["rpm"] if cfg["rpm"] in (16, 33, 45) else 33
caption = cfg["caption"] if cfg["caption"] in ("change", "always", "off") else "change"
speed = cfg["scroll_speed"] if cfg["scroll_speed"] > 0 else 30
show_paused = cfg["show_pause_screen"]
idle = cfg["idle"] if cfg["idle"] in ("wall", "last", "dark") else "wall"
podcasts = cfg["podcasts"]
show = cfg["show"] if cfg["show"] in ("live", "demo") else "live"
album_dir = cfg["album_art_dir"].rstrip("/") or f"{DATA_PATH}/albums"


def read_tokens(folder):
    try:
        with open(f"{folder}/{TOKENS}") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    return data if data.get("refresh_token") else None


# our own sign-in, or else Now Playing's
tokens = read_tokens(DATA_PATH)
borrowed = False
if tokens is None:
    tokens = read_tokens(NOW_PLAYING)
    borrowed = tokens is not None
authenticated = tokens is not None
access = tokens.get("access_token") if tokens else None
refresh = tokens["refresh_token"] if tokens else None
client_id = tokens.get("client_id", "") if tokens else ""
started_with = refresh
# True once Spotify has taken the sign-in since this file loaded
connected = False


def process_config(form):
    # the settings page: tokens from the Spotify sign-in, or the settings
    tokens = {}
    settings = {}
    for key, value in form.items():
        if key in TOKEN_KEYS:
            tokens[key] = value
        else:
            settings[key] = value
    if tokens:
        with open(f"{DATA_PATH}/{TOKENS}", "w") as file:
            json.dump(tokens, file)
    if settings:
        with open(f"{DATA_PATH}/config.json", "w") as file:
            json.dump(settings, file)


def quote(text):
    safe = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-"
    return "".join(c if c in safe else "%%%02X" % ord(c) for c in text)


def refresh_body():
    return f"grant_type=refresh_token&refresh_token={quote(refresh)}&client_id={quote(client_id)}"


def save_tokens():
    # ours, and Now Playing's too when its sign-in is the one this started from, as
    # Spotify may have just replaced it, and the old one would no longer work there
    data = {"access_token": access, "refresh_token": refresh, "client_id": client_id}
    folders = [DATA_PATH]
    if borrowed:
        shared = read_tokens(NOW_PLAYING)
        if shared and shared.get("refresh_token") == started_with:
            folders.append(NOW_PLAYING)
    for folder in folders:
        try:
            with open(f"{folder}/{TOKENS}", "w") as file:
                json.dump(data, file)
        except OSError as e:
            print("now playing plus: couldn't save the sign-in:", repr(e))


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


try:
    os.mkdir(album_dir)
except OSError:
    pass


# characters the fonts can't draw are dropped, after the usual curly ones are swapped
# for straight. a title in a script the fonts don't have comes out empty, and is shown
# as the artist or "Untitled"
SWAPS = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
         "…": "...", " ": " ", "·": "-"}
ruler = image(1, 1)
drawable = {}


def printable(text):
    if not text:
        return ""
    out = []
    for ch in text:
        ch = SWAPS.get(ch, ch)
        ok = drawable.get(ch)
        if ok is None:
            ok = True
            if len(ch) == 1 and ord(ch) > 126:
                for face in (looks.TITLE_FONT, looks.SMALL_FONT):
                    ruler.font = face
                    if ruler.measure_text(ch)[0] <= 0:
                        ok = False
            drawable[ch] = ok
        if ok:
            out.append(ch)
    return " ".join("".join(out).split())


class Track:
    """A track or podcast episode: what to call it, how long it is, and once it has
    been fetched its cover and the colours picked from it."""

    def __init__(self, key, title, artist, duration, url=None):
        self.key = key
        self.title = printable(title)
        self.artist = printable(artist)
        if not self.title:
            self.title, self.artist = (self.artist or "Untitled"), ""
        self.duration = duration
        self.name = None
        if url:
            parts = url.split("/")
            if len(parts) > 4 and parts[2] == COVER_HOST:
                self.name = parts[4]
        self.cover = None
        self.palette = None
        self.sizes = {}

    def ready(self, cover):
        self.cover = cover
        self.palette = art.palette_of(cover)

    def made_up(self, style=None, words=""):
        self.ready(art.make_cover(art.seed_of(self.key), style, words))

    def cached(self, size):
        img = self.sizes.get(size)
        if img is None:
            img = art.scaled(self.cover, size)
            self.sizes[size] = img
        return img


class Frame:
    # what the looks draw from, filled in afresh each frame
    caption = caption
    speed = speed
    record = record
    rpm = rpm
    progress = 0.0


frame = Frame()

# what's on screen, what it replaced and when (seconds on the animation clock), and a
# track waiting for its cover
shown = None
before = None
before_progress = 0.0
changed = 0.0
card_from = 0.0
pending = None
pending_ticks = 0
held = None          # how far through shown is held while pending's cover comes

# where Spotify says playback is: position ms into the track at position_ticks
heard = False          # any answer yet
nothing = False        # nothing playing at all
playing = False
position = 0
position_ticks = 0
paused_ticks = None    # when it paused, for LONG_PAUSE
pause_from = 0.0       # the clock when it paused, for the pause sign fading in
motion = 0.0           # 0 stopped to 1 at full speed, so things slow down and speed up

look_index = 0
views = {}
wall = walls.Wall()


def view(name):
    v = views.get(name)
    if v is None:
        v = looks.LOOKS[name]()
        views[name] = v
    return v


def look_now():
    return LOOKS[look_index % len(LOOKS)] if look == "mix" else look


def where(track, ticks=None):
    # ms into track now, by Spotify's last word and the time since
    if track is None or not track.duration:
        return 0
    at = position
    if playing:
        at += time.ticks_diff(ticks or time.ticks_ms(), position_ticks)
    return max(0, min(at, track.duration))


def put_on(track):
    """Shows track, now its cover is ready. The look being shown changes it over
    with its own animation, or in mix the next look takes over."""
    global shown, before, before_progress, changed, card_from, pending, look_index, held
    held = None
    if shown is not None and shown.cover is not None:
        before = shown
        # as last drawn: Spotify's position is already the new track's
        before_progress = frame.progress
        if look == "mix":
            look_index += 1
    else:
        before = None
    shown = track
    changed = clock
    card_from = clock
    pending = None
    gc.collect()


# ---------------------------------------------------------------------------- spotify

# the poll's reply is read a little each frame: in one go it held up a frame every
# POLL seconds, a visible tick in the record's turn
api = AsyncFetch(API_HOST, step_bytes=256)
token_fetch = AsyncFetch(TOKEN_HOST)
cover_fetch = AsyncFetch(COVER_HOST)
polling = False
api_path = API_PATH + ("?additional_types=episode" if podcasts else "")


def cover_url(images):
    # Spotify's 300 px cover, or the nearest to it that's big enough
    best = None
    for img in images or ():
        width = img.get("width") or 0
        if width == 300:
            return img.get("url")
        if best is None or (width >= 128 and width < (best.get("width") or 0)):
            best = img
    return best.get("url") if best else None


def find_cover(track):
    # the saved cover, ours or Now Playing's, or None
    if track.name is None:
        return None
    for folder in (album_dir, f"{NOW_PLAYING}/albums"):
        path = f"{folder}/{track.name}.jpg"
        if exists(path):
            return path
    return None


def load_cover(track, path):
    try:
        track.ready(image.load(path, 128, 128))
        return True
    except (OSError, ValueError, MemoryError) as e:
        print("now playing plus: bad cover", path, repr(e))
        if path.startswith(album_dir):
            try:
                os.remove(path)
            except OSError:
                pass
        return False


def want(track):
    # puts track on as soon as its cover is ready: saved, fetched, or made up
    global pending, pending_ticks, held
    path = find_cover(track)
    if path and load_cover(track, path):
        put_on(track)
        return
    if track.name is None or path:
        # no picture to fetch, or the saved one was bad and a fetch could be the same
        track.made_up(words=track.artist[:18])
        put_on(track)
        return
    if pending is None and shown is not None:
        # Spotify's position is already the new track's: until its cover comes, the
        # one on screen stays where it got to, rather than jumping back to its start
        held = frame.progress
    pending = track
    pending_ticks = time.ticks_ms()
    if cover_fetch.status != AsyncFetch.IDLE:
        cover_fetch.reset()
    try:
        cover_fetch.fetch(f"image/{track.name}", file=f"{album_dir}/{track.name}.jpg")
    except (OSError, RuntimeError) as e:
        print("now playing plus: couldn't fetch the cover:", repr(e))
        track.made_up(words=track.artist[:18])
        put_on(track)


@cover_fetch.on_complete
def cover_done(fetch):
    track = pending
    if track is None:
        return
    if not load_cover(track, fetch.destination):
        track.made_up(words=track.artist[:18])
    put_on(track)
    prune()


@cover_fetch.on_error
def cover_error(fetch):
    print("now playing plus: cover HTTP", fetch.http_status)
    if pending is not None:
        pending.made_up(words=pending.artist[:18])
        put_on(pending)
    return True


def prune():
    # keeps our cover folder to MAX_COVERS, never one on screen
    try:
        names = os.listdir(album_dir)
    except OSError:
        return
    keep = {f"{t.name}.jpg" for t in (shown, before) if t is not None and t.name}
    excess = len(names) - MAX_COVERS
    for name in names:
        if excess <= 0:
            break
        if name in keep:
            continue
        try:
            os.remove(f"{album_dir}/{name}")
            excess -= 1
        except OSError:
            pass


def gone_quiet():
    global nothing, playing
    nothing = True
    playing = False


@api.on_complete
def heard_back(fetch):
    global heard, nothing, playing, position, position_ticks, paused_ticks, pause_from, card_from, pending, held
    try:
        data = fetch.to_json()
    except (OSError, ValueError):
        return
    heard = True
    kind = data.get("currently_playing_type")
    item = data.get("item")
    if kind == "ad":
        # an advert: carry on showing what's there until the music's back
        return
    if item is None or kind not in ("track", "episode") or (kind == "episode" and not podcasts):
        gone_quiet()
        return
    try:
        if kind == "episode":
            show_info = item.get("show") or {}
            title = item["name"]
            artist = show_info.get("name", "")
            url = cover_url(item.get("images") or show_info.get("images"))
        else:
            title = item["name"]
            artist = ", ".join(a["name"] for a in item.get("artists", ())[:2])
            url = cover_url(item["album"].get("images"))
        key = item.get("id") or f"{title}|{artist}"
        duration = item.get("duration_ms") or 0
        now_playing = bool(data.get("is_playing"))
        at = data.get("progress_ms") or 0
    except (KeyError, TypeError, AttributeError):
        return

    if now_playing and not playing:
        card_from = clock
    if not now_playing and (playing or paused_ticks is None):
        paused_ticks = time.ticks_ms()
        pause_from = clock
    if now_playing:
        paused_ticks = None
    # playing on as expected: Spotify's figure is a moment old by the time it's here,
    # so taking it would set things back a little every few seconds
    steady = (shown is not None and shown.key == key and pending is None and playing
              and now_playing and abs(at - where(shown)) < 1500)
    nothing = False
    playing = now_playing
    if not steady:
        position = at
        position_ticks = time.ticks_ms()

    if shown is not None and shown.key == key:
        shown.duration = duration
        if pending is not None:
            # skipped back before the next cover came: stay on this one
            cover_fetch.reset()
            pending = None
            held = None
        return
    if pending is not None and pending.key == key:
        return
    want(Track(key, title, artist, duration, url))


@api.on_error
def api_error(fetch):
    status = fetch.http_status
    if status == 204:
        # nothing has played for a while
        gone_quiet()
    elif status == 401:
        # the access token ran out: renew it now
        token_fetch._last_update = None  # noqa: SLF001
    else:
        print("now playing plus: HTTP", status)
    return True


@token_fetch.on_complete
def token_done(fetch):
    global access, refresh, connected, polling
    try:
        data = fetch.to_json()
        access = data["access_token"]
    except (OSError, ValueError, KeyError):
        return
    refresh = data.get("refresh_token", refresh)
    connected = True
    save_tokens()
    bearer = f"Bearer {access}"
    if polling:
        api._headers["Authorization"] = bearer  # noqa: SLF001
    else:
        api.fetch(api_path, headers={"Authorization": bearer}, interval=POLL)
        polling = True
    # the stored request carries the refresh token, which may have just changed
    token_fetch.fetch(TOKEN_PATH, data=refresh_body(), headers=FORM, method="POST", interval=TOKEN_EVERY)


@token_fetch.on_error
def token_error(fetch):
    global authenticated
    print("now playing plus: sign-in HTTP", fetch.http_status)
    if fetch.http_status == 400:
        # Spotify turned down the sign-in: only connecting again fixes that
        authenticated = False
    else:
        fetch.fetch(TOKEN_PATH, data=refresh_body(), headers=FORM, method="POST", interval=TOKEN_RETRY)
    return True


if authenticated and show == "live":
    token_fetch.fetch(TOKEN_PATH, data=refresh_body(), headers=FORM, method="POST", interval=TOKEN_EVERY)


def network():
    for fetch, what in ((token_fetch, "sign-in"), (cover_fetch, "cover"), (api, "now playing")):
        try:
            fetch.update()
        except OSError as e:
            # no connection, or it dropped. tried again in 30 seconds
            print(f"now playing plus: {what} fetch failed:", repr(e))
            if fetch is cover_fetch and pending is not None:
                # show the track now with a made-up cover rather than wait for a retry
                cover_fetch.reset()
                pending.made_up(words=pending.artist[:18])
                put_on(pending)
    if pending is not None and time.ticks_diff(time.ticks_ms(), pending_ticks) > COVER_WAIT:
        # the cover is taking too long: show the track with a made-up one
        print("now playing plus: cover too slow, making one up")
        cover_fetch.reset()
        pending.made_up(words=pending.artist[:18])
        put_on(pending)


# ------------------------------------------------------------------------------- demo

# made-up tracks: title, artist, seconds long, the cover's style
DEMO = (
    ("Neon Harbour", "The Night Shifts", 34, "sun"),
    ("Paper Satellites", "Mira Vale", 30, "rings"),
    ("Glasshouse", "Juniper & the Moths", 32, "blocks"),
    ("Low Tide Radio", "Coastal Static", 30, "hills"),
    ("Slow Orbit", "Kepler Kids", 30, "stripes"),
)
DEMO_PAUSE = (1, 11, 5)    # the second track pauses 11 s in, for 5 s
DEMO_REST = 14             # seconds of nothing at the end of a round
demo_tracks = {}


def demo_step():
    global nothing, playing, position, position_ticks, paused_ticks, pause_from, card_from, heard
    heard = True
    total = sum(d[2] for d in DEMO) + DEMO_PAUSE[2] + DEMO_REST
    t = clock % total
    for i, entry in enumerate(DEMO):
        length = entry[2] + (DEMO_PAUSE[2] if i == DEMO_PAUSE[0] else 0)
        if t < length:
            break
        t -= length
    else:
        gone_quiet()
        return
    title, artist, seconds, style = DEMO[i]
    elapsed = t
    now_playing = True
    if i == DEMO_PAUSE[0]:
        at, pause = DEMO_PAUSE[1], DEMO_PAUSE[2]
        if at <= t < at + pause:
            now_playing = False
        elapsed = t if t < at else at if t < at + pause else t - pause
    if now_playing and not playing:
        card_from = clock
    if not now_playing and playing:
        paused_ticks = time.ticks_ms()
        pause_from = clock
    nothing = False
    playing = now_playing
    position = int(elapsed * 1000)
    position_ticks = time.ticks_ms()
    track = demo_tracks.get(i)
    if track is None:
        track = Track(f"demo{i}", title, artist, seconds * 1000)
        track.made_up(style, artist)
        demo_tracks[i] = track
    if shown is not track:
        put_on(track)


def wall_sources():
    if show == "demo":
        return list(range(500, 524))
    found = []
    seen = set()
    for folder in (album_dir, f"{NOW_PLAYING}/albums"):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.endswith(".jpg") and name not in seen:
                seen.add(name)
                found.append(f"{folder}/{name}")
    # nothing saved yet: made-up covers, so the wall isn't empty
    return found or list(range(500, 516))


# ------------------------------------------------------------------------------ drawing

# the animation clock, seconds since import, kept in whole ms so it never wraps
clock_ms = 0
clock = 0.0
last_ticks = time.ticks_ms()
spinner = 0.0

previous = None
fade_left = 0.0
last_scene = None
last_look = None
last_screen = None


def draw_connecting(t):
    screen.pen = color.rgb(10, 10, 12)
    screen.clear()
    screen.antialias = image.X4
    screen.pen = color.rgb(22, 22, 25)
    screen.shape(shape.circle(64, 54, 22))
    screen.pen = color.rgb(255, 255, 255, 60)
    a = (t * 200) % 360
    screen.shape(shape.arc(vec2(64, 54), 9, 21, a, a + 50))
    screen.shape(shape.arc(vec2(64, 54), 9, 21, a + 180, a + 230))
    screen.pen = color.rgb(200, 200, 206)
    screen.shape(shape.circle(64, 54, 3))
    screen.font = looks.TITLE_FONT
    screen.pen = color.rgb(255, 255, 255, 200)
    text = "Spotify..." if show == "live" else "Loading..."
    tw = screen.measure_text(text)[0]
    screen.text(text, vec2((128 - tw) // 2, 86))


def update():
    global clock_ms, clock, last_ticks, motion, before, fade_left, previous
    global last_scene, last_look, last_screen

    ticks = time.ticks_ms()
    step = time.ticks_diff(ticks, last_ticks)
    last_ticks = ticks
    # a long gap is time off screen: the animations carry on from where they were
    dt = min(step, 100) / 1000
    clock_ms += min(step, 100)
    clock = clock_ms / 1000

    if show == "demo":
        demo_step()
    elif not authenticated:
        draw_qr_screen("Now Playing Plus", "Setup needed", "now_playing_plus")
        last_scene = "setup"
        return
    else:
        network()

    # what to show: the track, the wall, or neither
    long_paused = (not playing and paused_ticks is not None
                   and time.ticks_diff(ticks, paused_ticks) > LONG_PAUSE * 1000)
    if shown is None and (not heard or pending is not None):
        # still signing in, or the first track's cover is on its way
        scene = "connecting"
    elif shown is None or ((nothing or long_paused) and (idle != "last")):
        scene = "dark" if idle == "dark" and heard else "wall"
    else:
        scene = look_now()

    if scene != last_scene:
        # keep the last frame to fade out over the new scene, but not on a surface
        # that may hold something else
        if last_scene is not None and screen is last_screen and step < 1000:
            if previous is None:
                previous = image(128, 128)
            memoryview(previous)[:] = memoryview(screen)
            fade_left = FADE
        if scene == "wall":
            wall.start(wall_sources(), clock)
        last_scene = scene
    last_screen = screen

    if scene == "connecting":
        draw_connecting(clock)
    elif scene == "wall":
        wall.draw(clock)
    elif scene == "dark":
        screen.pen = color.rgb(0, 0, 0)
        screen.clear()
    else:
        if playing and not nothing:
            motion = min(1.0, motion + dt / 0.8)
        else:
            motion = max(0.0, motion - dt / 1.6)
        since = clock - changed
        if before is not None and since > 4:
            # done with the old track's pictures
            before = None
        f = frame
        f.t = clock
        f.dt = dt
        f.track = shown
        f.pal = shown.palette or art.DEFAULT
        f.since = since
        f.prev = before if scene == last_look else None
        f.prev_progress = before_progress
        f.motion = motion
        f.paused = show_paused and not playing
        f.pause_t = clock - pause_from
        f.duration = shown.duration
        if held is not None:
            f.progress = held
            f.position = int(held * shown.duration)
        else:
            f.position = where(shown, ticks)
            f.progress = f.position / shown.duration if shown.duration else 0.0
        f.card = clock - card_from
        f.fresh = scene != last_look
        view(scene).draw(f)
        last_look = scene

    if scene not in LOOKS:
        last_look = None

    if fade_left > 0:
        fade_left -= dt
        screen.alpha = int(255 * max(fade_left, 0) / FADE)
        screen.blit(previous, vec2(0, 0))
        screen.alpha = 255
