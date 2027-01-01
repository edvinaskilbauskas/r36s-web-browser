"""Streams in pieces (HLS, .m3u8): what live broadcasts and many video sites use.

ffmpeg could open these by itself, but it would check neither the certificates of the
pieces nor where they come from. So we fetch them, and hand ffmpeg the bytes.
"""

import os
import queue
import re
import threading
import time
import urllib.parse

import engine
import net

MAX_LIST = 2 * 1024 * 1024
MAX_PIECE = 40 * 1024 * 1024
BEST = 480                      # lines; the screen has no more
ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')


def is_stream(url):
    return urllib.parse.urlsplit(url).path.lower().endswith((".m3u8", ".m3u"))


def attributes(line):
    return {k: v.strip('"') for k, v in ATTRIBUTE.findall(line.partition(":")[2])}


def number(text, other=0.0):
    try:
        return float(text)
    except (TypeError, ValueError):
        return other


def variants(text, base):
    """[(lines, bits a second, codecs, sound group, address)] from a list of versions."""
    out, about = [], None
    for line in map(str.strip, text.splitlines()):
        if line.startswith("#EXT-X-STREAM-INF:"):
            about = attributes(line)
        elif line and not line.startswith("#") and about is not None:
            wide, _, high = about.get("RESOLUTION", "").lower().partition("x")
            lines = min(number(wide), number(high))         # upright films have them across
            out.append((lines, number(about.get("BANDWIDTH")), about.get("CODECS", "").lower(),
                        about.get("AUDIO"), urllib.parse.urljoin(base, line)))
            about = None
    return out


def choose(found, best=BEST):
    """The version that suits the console."""
    pictures = [v for v in found if v[0] or not v[2] or re.search("avc|hvc|hev|av01|vp0?9", v[2])] or found
    easy = [v for v in pictures if not re.search("hvc|hev|av01|vp0?9|dvh", v[2])] or pictures    # H.264
    fits = [v for v in easy if (v[0] <= best if v[0] else v[1] <= 1800000)]
    return max(fits, key=lambda v: v[:2]) if fits else min(easy, key=lambda v: v[:2])


class Track:
    """The pieces of one list: pictures, sound, or both."""

    def __init__(self, url, load):
        self.url, self.load = url, load
        self.pieces = []                # (number, address, (from, size) or None, seconds, time it starts, head)
        self.live, self.target = True, 6.0

    def read(self, text=None, base=None, cancelled=lambda: False):
        if text is None:
            text, base = self.load(self.url, cancelled)
        if not text.lstrip("\ufeff").startswith("#EXTM3U"):
            raise net.FetchError("This is not a video stream.")
        n, at, long, part, head, ends, pieces = 0, 0.0, 0.0, None, None, 0, []
        for line in map(str.strip, text.splitlines()):
            name, _, value = line.partition(":")
            if name == "#EXTINF":
                long = max(0.0, number(value.split(",")[0]))
            elif name == "#EXT-X-MEDIA-SEQUENCE":
                n = int(number(value))
            elif name == "#EXT-X-TARGETDURATION":
                self.target = min(30.0, max(1.0, number(value, 6.0)))
            elif name == "#EXT-X-BYTERANGE":
                size, _, start = value.partition("@")
                start = int(number(start)) if start else ends
                part, ends = (start, int(number(size))), start + int(number(size))
            elif name == "#EXT-X-MAP":
                a = attributes(line)
                size, _, start = a.get("BYTERANGE", "").partition("@")
                head = urllib.parse.urljoin(base, a.get("URI", "")), (int(number(start)), int(number(size))) if size else None
            elif name in ("#EXT-X-KEY", "#EXT-X-SESSION-KEY") and attributes(line).get("METHOD", "NONE") != "NONE":
                raise net.FetchError("This video is protected, and cannot be played here.")
            elif line and not line.startswith("#"):
                pieces.append((n, urllib.parse.urljoin(base, line), part, long, at, head))
                n, at, part = n + 1, at + long, None
                if len(pieces) > 50000:
                    break
        self.pieces, self.live = pieces, "#EXT-X-ENDLIST" not in text
        self.length = 0.0 if self.live else at

    def first(self, start):
        """The number of the piece to begin with."""
        if not self.pieces:
            return 0
        if self.live:                   # a little behind, as the standard asks
            return self.pieces[max(0, len(self.pieces) - 3)][0]
        return next((p[0] for p in self.pieces if p[4] + p[3] > start), self.pieces[-1][0])


class Stream:
    def __init__(self, url, referer, best=BEST):
        self.url, self.referer, self.best = url, referer, best
        self.tracks = []
        self.length, self.separate = 0.0, False

    def check(self, url):
        if engine.private(url) and not engine.private(self.referer or self.url):
            raise net.FetchError("blocked: a website may not reach into your home network")
        return url

    def get(self, url, limit, part=None, cancelled=lambda: False):
        headers = {"Accept": "*/*"}
        if part:
            headers["Range"] = "bytes=%d-%d" % (part[0], part[0] + part[1] - 1)
        with net.request(self.check(url), headers=headers, referer=self.referer, timeout=20, cookies=False) as resp:
            final = self.check(resp.geturl())
            whole = part and resp.status != 206         # the server sent all of it
            raw = net.read_limited(resp, part[0] + part[1] if whole else limit, cancelled)
            return (raw[part[0]:] if whole else raw), final

    def load(self, url, cancelled=lambda: False):
        raw, final = self.get(url, MAX_LIST, None, cancelled)
        return raw.decode("utf-8", "replace"), final

    def open(self, cancelled=lambda: False):
        text, base = self.load(self.url, cancelled)
        found = variants(text, base)
        if found:
            _, _, _, group, url = choose(found, self.best)
            self.tracks = [Track(url, self.load)]
            self.tracks[0].read(cancelled=cancelled)
            sounds = [a for a in map(attributes, re.findall(r"^#EXT-X-MEDIA:.*", text, re.M))
                      if a.get("TYPE") == "AUDIO" and a.get("GROUP-ID") == group and a.get("URI")]
            if group and sounds:
                sound = next((a for a in sounds if a.get("DEFAULT") == "YES"), sounds[0])
                self.tracks.append(Track(urllib.parse.urljoin(base, sound["URI"]), self.load))
                self.tracks[1].read(cancelled=cancelled)
                self.separate = True
        else:
            self.tracks = [Track(base, self.load)]
            self.tracks[0].read(text, base)
        if not all(t.pieces for t in self.tracks):
            raise net.FetchError("There is nothing in this stream right now.")
        self.length = self.tracks[0].length

    def piece(self, item, head, cancelled):
        """Bytes of a piece, after the head its kind of file needs, unless ffmpeg has that already."""
        raw = self.get(item[1], MAX_PIECE, item[2], cancelled)[0]
        if item[5] and item[5] != head:
            raw = self.get(item[5][0], MAX_PIECE, item[5][1], cancelled)[0] + raw
        return raw

    def sample(self, cancelled=lambda: False):
        track = self.tracks[0]
        n = track.first(0)
        return self.piece(next(p for p in track.pieces if p[0] == n), None, cancelled)

    def begins(self, start):
        """When the piece starts that holds this time."""
        track = self.tracks[0]
        n = track.first(start)
        return 0.0 if track.live else next(p[4] for p in track.pieces if p[0] == n)

    def feed(self, track, start, pipe, alive):
        """Write a track into a pipe, from some time on. Two threads, so that the next piece is ready in time."""
        ready = queue.Queue(2)

        def put(item):
            while alive():
                try:
                    return ready.put(item, timeout=0.2)
                except queue.Full:
                    pass

        def fetch():
            n, head, fails = track.first(start), None, 0
            read = time.time()
            try:
                while alive():
                    item = next((p for p in track.pieces if p[0] >= n), None)
                    if item is None:
                        if not track.live:
                            return
                        time.sleep(0.2)
                        if time.time() - read > track.target / 2:
                            read = time.time()
                            try:
                                track.read(cancelled=lambda: not alive())
                                fails = 0
                            except (OSError, net.FetchError):
                                fails += 1
                                if fails > 5:
                                    raise
                        continue
                    for turn in range(3):
                        try:
                            put(self.piece(item, head, lambda: not alive()))
                            break
                        except OSError as exc:      # a bad moment, or this piece is gone already
                            print("stream: piece failed:", exc)
                            time.sleep(0.5 * turn)
                    n, head = item[0] + 1, item[5]
            except net.Cancelled:
                pass
            except Exception as exc:                # any site, any failure
                print("stream failed:", type(exc).__name__, exc)
            finally:
                put(None)

        def write():
            try:
                with os.fdopen(pipe, "wb", 0) as out:
                    while alive():
                        try:
                            data = ready.get(timeout=0.2)
                        except queue.Empty:
                            continue
                        if data is None:
                            return
                        view = memoryview(data)
                        while view and alive():
                            view = view[out.write(view[:65536]):]
            except OSError:                         # ffmpeg is gone
                pass
        for job in (fetch, write):
            threading.Thread(target=job, daemon=True).start()
