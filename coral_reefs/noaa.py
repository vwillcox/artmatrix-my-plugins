"""Today's reading for each reef, from NOAA Coral Reef Watch.

Each reef's station has a text file going back to 1985, a line a day, over a
megabyte in all. Only the end is wanted, so each request asks for its last few
hundred bytes (an HTTP Range request), and they all go down one kept-alive
connection, one after another. NOAA updates the files once a day.

This module stays imported when the plugin's settings change and its main file is
loaded again, so the readings are kept.
"""

import time

from fetch import AsyncFetch

HOST = "coralreefwatch.noaa.gov"
PATH = "/product/vs/data/{}.txt"
# enough for the last two or three lines
TAIL = {"Range": "bytes=-330"}
# fetch them all again this often
REFRESH_MS = 6 * 3600 * 1000
# give up on a reef for this round after this many failed tries
TRIES = 3

# id: (year, month, day, sst °c, sst anomaly °c, dhw, baa)
readings = {}

_order = []          # ids still to fetch this round, the most wanted first
_current = None      # the id being fetched
_failures = {}
_round_started = None
_fetcher = None


def _parse(body):
    # the last complete line: YYYY MM DD SST_MIN SST_MAX SST@90 SSTA@90 HS>0 DHW BAA
    text = bytes(body).decode()
    for line in reversed(text.split("\n")):
        parts = line.split()
        if len(parts) == 10 and len(parts[0]) == 4 and parts[0].isdigit():
            try:
                return (int(parts[0]), int(parts[1]), int(parts[2]), float(parts[5]), float(parts[6]),
                        float(parts[8]), int(float(parts[9])))
            except ValueError:
                continue
    return None


def _done(fetch):
    # a 206 (part of the file) is what's asked for; on_error hears of it
    global _current
    got = _parse(fetch.body) if fetch.http_status in (200, 206) else None
    if got is not None:
        readings[_current] = got
    else:
        print("coral reefs:", _current, "HTTP", fetch.http_status)
    _current = None
    return True


def _new_fetcher():
    global _fetcher
    # small max_bytes: a server that ignored the range would send a megabyte
    _fetcher = AsyncFetch(HOST, max_bytes=4096, timeout=15)
    _fetcher.on_complete(_done)
    _fetcher.on_error(_done)


def want(ids):
    # fetch these, in this order, before the rest of the round
    for i in reversed(ids):
        if i in _order:
            _order.remove(i)
            _order.insert(0, i)


def start_round(ids):
    global _round_started
    _round_started = time.ticks_ms()
    _order[:] = [i for i in ids if i != _current]
    _failures.clear()


def busy():
    return _current is not None or bool(_order)


def step(all_ids):
    """Call every frame: moves the current fetch along, a little at a time."""
    global _current
    if _fetcher is None:
        _new_fetcher()
    if _round_started is None or (not busy() and time.ticks_diff(time.ticks_ms(), _round_started) > REFRESH_MS):
        start_round(all_ids)
    if _current is None:
        if not _order:
            return
        _current = _order.pop(0)
        _fetcher.fetch(PATH.format(_current), interval=0, headers=TAIL)
    try:
        _fetcher.update()
    except Exception as e:  # noqa: BLE001
        # no connection, a timeout, or a reply too big. AsyncFetch tries the same
        # file again after 30 s; after TRIES, move on to the next reef
        count = _failures.get(_current, 0) + 1
        _failures[_current] = count
        print("coral reefs: fetching", _current, "failed:", repr(e))
        if count >= TRIES:
            _current = None
            _new_fetcher()
