"""Pages with their real styling: the Python side of render/pagehost.

pagehost does the layout and the painting, locked away from files and network.
This side fetches what it asks for, checks where that comes from, and keeps the
painted strips. A StyledLayout looks like page.Layout to the rest of the browser.
"""

import base64
import functools
import os
import platform
import queue
import re
import shlex
import struct
import subprocess
import threading
import time
import urllib.parse
from collections import OrderedDict

import cache
import engine
import memory
import net
import sdl
from page import resolve

HERE = os.path.dirname(os.path.realpath(__file__))
STRIP = 212                     # height of one painted strip
MAX_STRIPS = 14
MAX_CSS = 3 * 1024 * 1024
MAX_PICTURES = 160              # per page
MAX_GIF = 8 * 1024 * 1024       # one moving picture
MAX_GIFS = 24 * 1024 * 1024     # all of a page
MAX_FONT = 600 * 1024           # one font file; those with Chinese or Japanese letters are larger
MAX_FONTS = 1536 * 1024         # all of a page
# Google Fonts goes by the name of the browser, and sends unknown ones files five times the size.
WOFF2_AGENT = "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36 HandheldBrowser/1.0"
PLAYING = 3                     # so many move at the same time
MOVERS = 1 << 30                 # numbers from here on are not pictures; as in pagehost.cpp
MAX_PIXELS = 48 * 1024 * 1024   # bytes of decoded pictures per page


TOP = 30000                     # letters of a long page that are laid out first, and shown while the rest is on its way
SILENT = re.compile(r"<(script|style|svg|template)\b|<!--", re.I)     # takes no room on the screen, or hardly any
CLOSED = re.compile(r"</(?:p|div|li|tr|section|article|h[1-6])\s*>", re.I)


def top_of(source):
    """The beginning of a long page, cut after the end of something. None if the page is short."""
    body = re.search(r"<body\b", source, re.I)
    if not body or len(source) - body.start() < 3 * TOP:
        return None
    at, room = body.start(), TOP
    while True:
        quiet = SILENT.search(source, at)
        cut = CLOSED.search(source, at + room, quiet.start() if quiet else len(source)) if not quiet or quiet.start() - at > room else None
        if cut:
            return source[:cut.end()] if len(source) - cut.end() >= TOP else None
        if not quiet:
            return None
        room = max(0, room - (quiet.start() - at))
        end = re.compile("</" + quiet.group(1) if quiet.group(1) else "-->", re.I).search(source, quiet.end())
        if not end:
            return None
        at = end.end()


def started(source):
    """The page as its first script leaves it: many say "no-js" on <html> until then, and look different for so long."""
    tag = re.search(r"<html\b[^>]*>", source[:5000], re.I)
    if not tag or "documentElement" not in source[:30000]:
        return source
    return source[:tag.start()] + re.sub(r"(?<![\w-])(client-)?no-?js(?![\w-])", r"\1js", tag.group()) + source[tag.end():]


class Cache:
    """Recently fetched files, by address; shared by all pages."""

    def __init__(self, limit):
        self.limit, self.size, self.items, self.lock = limit, 0, OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
        return None

    def put(self, key, value):
        with self.lock:
            if key in self.items or len(value) > self.limit // 4:
                return
            self.items[key] = value
            self.size += len(value)
            while self.size > self.limit:
                self.size -= len(self.items.popitem(last=False)[1])


CSS, PICTURES, FONTS = Cache(6 * 1024 * 1024), Cache(16 * 1024 * 1024), Cache(4 * 1024 * 1024)


def command():
    override = os.environ.get("BROWSER_PAGEHOST")
    if override:
        return shlex.split(override)
    path = os.path.join(HERE, "render", "pagehost-" + platform.machine())
    return [path] if os.path.exists(path) else None


class Rect:
    """Same fields as page.Box, as far as moving around needs them."""
    __slots__ = ("x", "y", "w", "h")

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h


def asked_about(body, at=20):
    """What pagehost tells about the elements that scripts ask for: number, box, and where there are any, the 12
    widths of borders, padding and margins, then how it looks. See measure in pagehost.cpp."""
    found = []
    while at < len(body):
        number, *box, size = struct.unpack_from("<I16fH", body, at)
        at += 70 + size
        looks = body[at - size:at].decode("utf-8", "replace")
        found.append([number] + (box + [looks] if looks else box if any(box[4:]) else box[:4]))
    return found


class StyledLayout:
    lines = ()
    serial = 0                          # of the page in pagehost that it is about
    whole = True                        # False: only the top of a long page so far
    sides = ()                          # [(Rect, how far it is moved, how far it can be)]: parts that scroll sideways
    wells = ()                          # the same of those that scroll up and down by themselves: lists in a bar at the bottom
    bars = ()                           # [(Rect, top, end)]: headers that stay in sight, see Painter.stuck
    measured = None                     # (zoom, width, height, page height, [[number, x, y, w, h]]), for scripts

    def __init__(self, page, height, targets, anchors, ready=True, zoom=0):
        self.zoom = zoom                # it was made with
        self.ready = ready              # False: a stand-in until pagehost is through
        self.page, self.height, self.targets, self.anchors = page, height, targets, anchors


class Painter:
    """One visited page. Loads can be repeated, when scripts change the page."""

    def __init__(self, url, screen, body, pictures, motion=True, fonts=True, dark=False, pack=None):
        self.fonts, self.font_bytes = fonts, 0      # the ones a site brings along
        self.pack = pack                    # of a kept page: where everything comes from, see kept.py
        self.font_urls = set()
        self.motion = motion                # GIF pictures move
        self.movies = {}                    # number -> [time of the next frame, of the last one, asked, where it was not seen from, where we asked]
        self.movie_bytes = 0
        self.moved = set()                  # numbers that were sent as such
        self.frames = {}                    # number -> (epoch, [(texture, x, y, w, h)])
        self.fresh_frames = queue.Queue()
        self.fresh_movies = []              # numbers, from the threads that fetch
        self.movers = ()                    # numbers of what the style sheets keep moving, from the last layout
        self.played = 0.0                   # when the last frame came
        self.url, self.scr, self.body, self.pictures = url, screen, body, pictures
        self.alive = True
        self.layouts = queue.Queue()        # for the main loop
        self.painted = queue.Queue()
        self.search = 0                     # number of the last find()
        self.found = queue.Queue()          # and what came of it
        self.wanted = {}                    # pictures to fetch: number -> (base, src)
        self.sources = {}                   # the same, for all there are
        self.held = {}                      # number -> bytes that pagehost has of it
        self.full = set()                   # numbers of those shown in several sizes
        self.where = None                   # number -> places and size, once there is a layout
        self.scroll = self.fetched = 0
        self.upwards = False        # the way it scrolled last
        self.told = None
        self.again = set()                  # strips that look different since something is pointed at
        self.hovering = False
        self.turn = threading.Condition()   # guards these four
        self.out = queue.Queue()            # bytes for pagehost
        self.sheets = {}                    # url -> [event, text]
        self.sheet_lock = threading.Lock()
        self.early, self.brought = set(), set()     # pictures of a page being laid out: how large they are shown is not known yet; those that are here
        self.pages = {}                     # serial -> (Page, zoom)
        self.ghost = None                   # strips from before a zoom, until there are new ones
        self.ghost_epoch = 0
        self.serial = 0
        self.measured = None                # from the last layout, see StyledLayout
        self.rest = None                    # (serial, message) of a page whose top is being laid out
        self.sent = self.took = 0.0         # time of the last load, and how long it took
        self.epoch = 0                      # goes up with every new layout
        self.page_bars = self.page_sides = self.page_wells = ()       # from the last layout, see StyledLayout
        self.sliding = 0.0                  # since when a part is being moved sideways
        self.bars = {}                      # number -> (texture, w, h, epoch)
        self.fresh_bars = queue.Queue()
        self.asked_bars = {}                # number -> epoch
        self.strips = OrderedDict()         # number -> (texture, h, epoch)
        self.asked = {}                     # number -> epoch
        self.pixels = 0
        self.proc = subprocess.Popen(command() + [os.path.join(HERE, "fonts")] + ["dark"] * dark + ["still"] * (not motion), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, close_fds=True, cwd="/")
        memory.first(self.proc, 500)
        threading.Thread(target=self.writer, daemon=True).start()
        threading.Thread(target=self.reader, daemon=True).start()
        for _ in range(4):
            threading.Thread(target=self.fetcher, daemon=True).start()

    # ------------------------------------------------------------ main thread
    def load(self, page, zoom, scripts, whole=True):
        """whole=False: the reader is at the top, and may see that before the rest is there."""
        self.serial += 1
        self.pages[self.serial] = (page, zoom)
        self.sent = time.time()
        source = page.styled_html()
        if scripts and not page.js:
            source = started(source)
        for tag in re.findall(r"<link\b[^>]{0,1000}>", source[:300000], re.I)[:20]:
            href = re.search(r"\bhref\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", tag, re.I)
            if href and re.search(r"\brel\s*=\s*[\"']?stylesheet", tag, re.I) and "print" not in tag:
                url = resolve(page.base, href.group(1).strip("\"'").replace("&amp;", "&"))
                if url:                     # all at once, before pagehost asks one by one
                    threading.Thread(target=self.sheet, args=(url,), daemon=True).start()
        extra = "noscript{display:none!important}" if scripts else ""

        def message(source):
            return (struct.pack("<Ifff", self.serial, self.scr.w, self.body, zoom / 16.0) + page.base.encode("utf-8", "replace") + b"\0" +
                    extra.encode() + b"\0" + source.replace("\0", "").encode("utf-8", "replace"))
        top = None if whole or self.serial > 1 else top_of(source)
        if top:
            first = message(top)
            self.serial += 1
            self.pages[self.serial] = (page, zoom)
            self.rest = (self.serial - 1, message(source))
            self.send(b"L", first)
        else:
            self.rest = None
            self.send(b"L", message(source))

    def set_field(self, target, page):
        self.send(b"V", struct.pack("<ii", page.targets.index(target), int(target.checked)) +
                  target.value.encode("utf-8", "replace"))
        self.repaint()

    questions, asking, under = 0, None, None

    def point(self, x, y, near):
        """Ask what is on top at a place of the page. near: [(target number, x, y)] to try if that is nothing. See self.under."""
        self.questions += 1
        self.asking, self.hovering = (self.questions, time.time()), True
        self.send(b"H", struct.pack("<Iff", self.questions, x, y) + b"".join(struct.pack("<Iff", *n) for n in near[:6]))

    def covered(self, places):
        """The numbers of those of [(target number, Rect)] that something else lies on. Waits for it, but not long."""
        self.questions += 1
        self.hidden = None
        self.send(b"K", struct.pack("<I", self.questions) + b"".join(struct.pack("<Iffff", n, b.x, b.y, b.w, b.h) for n, b in places[:200]))
        end = time.time() + 0.25
        while self.alive and time.time() < end:
            if self.hidden and self.hidden[1] == self.questions:
                return self.hidden
            time.sleep(0.002)
        return None

    hidden = None

    def leave(self):
        """The pointer is gone: nothing is pointed at."""
        if self.hovering:
            self.hovering = False
            self.send(b"H", struct.pack("<Iff", 0, -1, -1))

    def slide(self, n, by, down=False):
        """Move layout.sides[n] sideways, or layout.wells[n] down. Another layout tells what came of it."""
        self.sliding = time.time()
        self.send(b"S", struct.pack("<If", n + (down << 16), by))

    def find(self, words):
        """Look for words on the page; self.found gets [[Rect]], one list for every time they are there."""
        self.search += 1
        self.send(b"F", struct.pack("<I", self.search) + words.encode("utf-8", "replace"))

    def take_found(self, body):
        number, at, found = struct.unpack_from("<I", body)[0], 4, []
        while at < len(body):
            count = struct.unpack_from("<I", body, at)[0]
            found.append([Rect(*box) for box in struct.iter_unpack("<ffff", body[at + 4:at + 4 + 16 * count])])
            at += 4 + 16 * count
        if number == self.search:
            self.found.put(found)

    def repaint(self):
        self.epoch += 1

    def newest(self):
        """The latest finished layout, or None."""
        got = None
        while True:
            try:
                got = self.layouts.get_nowait()
            except queue.Empty:
                return got

    def collect(self):
        """Turn painted strips into textures. True if there were any."""
        fresh = self.collect_frames()
        while not self.fresh_bars.empty():
            n, w, h, pixels, epoch = self.fresh_bars.get_nowait()
            if epoch >= self.ghost_epoch:
                self.drop_bar(n)
                self.bars[n], fresh = (self.scr.strip(w, h, pixels), w, h, epoch), True
        self.ask_frames()
        taken = 0
        while True:
            if taken >= 3:                      # a screenful; the rest with the next picture, or this one is late
                return True
            try:
                epoch, y, w, h, pixels = self.painted.get_nowait()
            except queue.Empty:
                return fresh
            if pixels is None:                  # from y to w looks different now
                self.asked_bars.clear()
                for n in range(max(0, y // STRIP), w // STRIP + 1):
                    if self.asked.pop(n, None) == epoch and n in self.strips:
                        self.again.add(n)
                fresh = True
                continue
            if epoch < self.ghost_epoch:        # painted before the zoom
                continue
            n, fresh, taken = y // STRIP, True, taken + 1
            old = self.strips.pop(n, None)
            if old and old[1] == h and w == self.scr.w:
                tex = old[0]
                sdl.UpdateTexture(tex, None, pixels, w * 4)
            else:
                if old:
                    sdl.DestroyTexture(old[0])
                tex = self.scr.strip(w, h, pixels)
            if tex:
                self.strips[n] = (tex, h, epoch)
            while len(self.strips) > MAX_STRIPS:
                gone, old = self.strips.popitem(last=False)
                self.asked.pop(gone, None)
                sdl.DestroyTexture(old[0])

    def collect_frames(self):
        fresh = False
        while True:
            try:
                number, epoch, wait, parts = self.fresh_frames.get_nowait()
            except queue.Empty:
                return fresh
            now, movie = time.time(), self.movies.get(number)
            if movie:
                movie[2] = False
                if wait < 0:
                    del self.movies[number]
                elif wait:
                    movie[0], movie[1] = max(now, movie[0] + wait / 1000.0), movie[0]
                else:
                    movie[3] = movie[4]
            if not parts or epoch < self.ghost_epoch:       # or painted before the zoom
                continue
            self.drop_frame(number)
            made = [(self.scr.strip(w, h, pixels), x, y, w, h) for x, y, w, h, pixels in parts]
            self.frames[number] = (epoch, [f for f in made if f[0]])
            self.played, fresh = now, True

    def ask_frames(self):
        """Ask for the next frame of moving pictures on the screen, a few at a time."""
        if self.ghost or self.where is None:
            return
        now, room = time.time(), PLAYING
        while self.fresh_movies:
            self.movies[self.fresh_movies.pop()] = [now, now, False, None, None]
        movers = self.movers
        for number in [n for n in self.movies if n >= MOVERS and n not in movers]:
            del self.movies[number]
        for number in movers:
            self.movies.setdefault(number, [now, now, False, None, None])
        for number, movie in sorted(self.movies.items()):
            if movie[3] == (self.scroll, self.epoch):   # still out of sight
                continue
            room -= 1
            if room < 0:
                return
            if movie[2] or now < movie[0]:
                continue
            if movie[3]:                                # back in sight: go on, do not catch up
                movie[1], movie[3] = now, None
            movie[0], movie[2], movie[4] = now, True, (self.scroll, self.epoch)
            self.send(b"N", struct.pack("<Iiiii", number, self.scroll, self.scroll + self.body, self.scr.w,
                                        min(1000, int((now - movie[1]) * 1000))))

    def drop_frame(self, number):
        for frame in self.frames.pop(number, (0, ()))[1]:
            sdl.DestroyTexture(frame[0])

    def playing(self):
        return time.time() - self.played < 0.5

    def draw_frames(self, top, scroll):
        """Moving pictures, over the strips they are part of."""
        settled = self.complete(scroll)
        for number, (epoch, parts) in list(self.frames.items()):
            if epoch != self.epoch and settled:         # made for another layout
                self.drop_frame(number)
                continue
            for tex, x, y, w, h in parts:
                if y + h > scroll and y < scroll + self.body:
                    self.scr.picture(tex, x, top + y - scroll, w, h)

    def zoomed(self, scroll, factor):
        """A layout with another zoom is here. Show the old strips, scaled, until it is painted."""
        self.drop_ghost()
        for number in list(self.frames):
            self.drop_frame(number)
        for number in list(self.bars):
            self.drop_bar(number)
        self.ghost, self.ghost_epoch = (self.strips, scroll, factor), self.epoch
        self.strips, self.asked = OrderedDict(), {}

    def drop_ghost(self):
        if self.ghost:
            for tex, _, _ in self.ghost[0].values():
                sdl.DestroyTexture(tex)
        self.ghost = None

    def draw_scaled(self, strips, top, scroll, factor):
        """A quick preview of a zoom, around the middle of the screen."""
        mid_x, mid_y = self.scr.w / 2.0, self.body / 2.0
        for n, (tex, h, _) in strips.items():
            y, end = ((n * STRIP + d - scroll - mid_y) * factor + mid_y for d in (0, h))
            if end > 0 and y < self.body:
                self.scr.picture(tex, mid_x - mid_x * factor, top + int(y), self.scr.w * factor, int(end) - int(y))

    def draw(self, top, scroll, height, bars=()):
        """Draw what is painted, ask for what is not, then for what comes next."""
        if scroll != self.scroll:
            self.upwards = scroll < self.scroll
            with self.turn:
                self.scroll = scroll
                self.turn.notify_all()
        if self.ghost:
            if self.complete(scroll):
                self.drop_ghost()
            else:
                self.draw_scaled(self.ghost[0], top, *self.ghost[1:])
        first, last = scroll // STRIP, (scroll + self.body - 1) // STRIP
        if first != self.told:      # so that it paints what is on the screen first
            self.told = first
            self.send(b"Y", struct.pack("<ii", first * STRIP, (last - first + 1) * STRIP))
        for n in list(range(first, last + 1)) + ([first - 1, first - 2, last + 1] if self.upwards else [last + 1, last + 2, first - 1]):
            if n < 0 or n * STRIP >= max(height, self.body):
                continue
            strip = self.strips.get(n)
            if strip:
                self.strips.move_to_end(n)
                if first <= n <= last:
                    self.scr.picture(strip[0], 0, top + n * STRIP - scroll, self.scr.w, strip[1])
            if (not strip or strip[2] != self.epoch or n in self.again) and self.asked.get(n) != self.epoch:
                self.asked[n] = self.epoch
                self.again.discard(n)
                self.send(b"T", struct.pack("<iii", n * STRIP, self.scr.w, STRIP))
        if not self.ghost:
            self.draw_frames(top, scroll)
            self.draw_bars(top, scroll, bars)

    # ------------------------------------------------------------ headers that stay
    @staticmethod
    def stuck(bars, scroll, body):
        """[(number, y on the screen, how far from its place on the page)] of the bars that do not scroll now.
        And of all menus at the side: the page is painted without them."""
        out = []
        for n, (box, top, end, foot, start, side) in enumerate(bars):
            y = box.y - scroll
            if foot >= 0:
                y = max(min(y, body - foot - box.h), start - scroll)
            else:
                y = min(max(y, top), max(y, end - box.h - scroll))
            if (side or abs(y - box.y + scroll) > 0.5) and -box.h < y < body:
                out.append((n, int(round(y)), y + scroll - box.y))
        return out

    def draw_bars(self, top, scroll, bars):
        for n, y, _ in sorted(self.stuck(bars, scroll, self.body), key=lambda s: -bars[s[0]][5]):    # headers over menus
            if self.asked_bars.get(n) != self.epoch:
                self.asked_bars[n] = self.epoch
                self.send(b"B", struct.pack("<I", n))
            bar = self.bars.get(n)
            if bar and bar[0]:
                self.scr.picture(bar[0], int(bars[n][0].x), top + y, bar[1], bar[2])

    def drop_bar(self, n):
        old = self.bars.pop(n, None)
        if old and old[0]:
            sdl.DestroyTexture(old[0])

    def complete(self, scroll):
        return all((self.strips.get(n) or (0, 0, -1))[2] == self.epoch
                   for n in range(scroll // STRIP, (scroll + self.body - 1) // STRIP + 1))

    def stop(self):
        self.alive = False
        try:
            self.proc.kill()
        except OSError:
            pass
        self.out.put(None)
        with self.turn:
            self.turn.notify_all()
        self.drop_ghost()
        for number in list(self.frames):
            self.drop_frame(number)
        for number in list(self.bars):
            self.drop_bar(number)
        for tex, _, _ in self.strips.values():
            sdl.DestroyTexture(tex)
        self.strips.clear()

    # ------------------------------------------------------------ pipes
    def send(self, kind, body):
        self.out.put(struct.pack("<I", len(body)) + kind + body)

    def writer(self):
        while True:
            data = self.out.get()
            try:
                if data is None:
                    self.proc.stdin.close()
                    return
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                return

    def reader(self):
        try:
            while self.alive:
                head = self.proc.stdout.read(5)
                if len(head) < 5:
                    break
                size, kind = struct.unpack("<I", head[:4])[0], head[4:]
                if size > 64 * 1024 * 1024:
                    break
                body = self.proc.stdout.read(size)
                if len(body) < size:
                    break
                if kind == b"t":
                    y, w, h = struct.unpack_from("<iii", body)
                    if 0 < w <= 4096 and 0 < h <= 4096 and len(body) == 12 + w * h * 4:
                        self.painted.put((self.epoch, y, w, h, body[12:]))
                elif kind == b"e":
                    serial, y, end = struct.unpack("<Iii", body)
                    self.painted.put((self.epoch, max(y, 0), min(end, 400000), 0, None))
                elif kind == b"m":
                    number, *sizes = struct.unpack_from("<Iffff", body)
                    self.measured = number, sizes + [asked_about(body)]
                elif kind == b"b":
                    self.page_bars = [(Rect(*b[:4]),) + b[4:] for b in struct.iter_unpack("<9f", body)]
                elif kind == b"o":
                    self.page_sides = [(Rect(*s[:4]), s[4], s[5]) for s in struct.iter_unpack("<ffffff", body)]
                elif kind == b"u":
                    self.page_wells = [(Rect(*s[:4]), s[4], s[5]) for s in struct.iter_unpack("<ffffff", body)]
                elif kind == b"p":
                    n, w, h = struct.unpack_from("<Iii", body)
                    if 0 < w <= 4096 and 0 < h <= 1024 and len(body) == 12 + w * h * 4:
                        self.fresh_bars.put((n, w, h, body[12:], self.epoch))
                elif kind == b"f":
                    self.frame(body)
                elif kind == b"c":
                    threading.Thread(target=self.answer_sheet, args=(body,), daemon=True).start()
                elif kind == b"w":
                    threading.Thread(target=self.answer_font, args=(body,), daemon=True).start()
                elif kind == b"i":
                    self.want_picture(body)
                elif kind == b"j":
                    self.want_again(body)
                elif kind == b"l":
                    self.laid_out(body)
                elif kind == b"a":
                    self.movers = struct.unpack("<%dI" % (len(body) // 4), body) if self.motion else ()
                elif kind == b"q":
                    self.under = struct.unpack("<IIi", body)
                elif kind == b"k":
                    self.hidden = struct.unpack("<%dI" % (len(body) // 4), body)
                elif kind == b"h":
                    self.take_found(body)
        except (ValueError, struct.error, UnicodeError) as exc:
            print("pagehost: bad message:", exc)
        wanted = not self.alive
        self.proc.kill()
        code = self.proc.wait()
        if not wanted:
            print("pagehost: stopped by itself, exit status", code)
        self.alive = False

    def frame(self, body):
        number, wait, count = struct.unpack_from("<IiI", body)
        at, parts = 12, []
        for _ in range(count):
            x, y, w, h = struct.unpack_from("<iiii", body, at)
            at += 16
            if not (0 < w <= 4096 and 0 < h <= 4096 and at + w * h * 4 <= len(body)):
                raise ValueError("frame")
            parts.append((x, y, w, h, body[at:at + w * h * 4]))
            at += w * h * 4
        self.fresh_frames.put((number, self.epoch, wait, parts))

    def laid_out(self, body):
        serial, height, count, marked = struct.unpack_from("<IIII", body)
        rest = self.rest
        early = rest and rest[0] == serial
        if early:
            self.rest = None
            if height < self.body:                      # too little to look at
                self.send(b"L", rest[1])
                return
        page, zoom = self.pages.get(serial, (None, 0))
        if page is None:
            return
        for old in [s for s in self.pages if s < serial]:
            del self.pages[old]
        if serial == self.serial and self.sent:
            self.took, self.sent = time.time() - self.sent, 0.0
            print("styled: %.1f s, %d px high" % (self.took, height))
        at, targets = 16, []
        for _ in range(count):
            n, boxes = struct.unpack_from("<II", body, at)
            at += 8
            rects = [Rect(*struct.unpack_from("<ffff", body, at + 16 * i)) for i in range(boxes)]
            at += 16 * boxes
            if n < len(page.targets):
                targets.append((page.targets[n], rects))
        targets.sort(key=lambda t: (int(t[1][0].y) // 8, t[1][0].x))
        anchors = {}
        for _ in range(marked):
            end = body.index(b"\0", at)
            name = body[at:end].decode("utf-8", "replace").replace("\1", "\0")
            anchors.setdefault(name, int(struct.unpack_from("<f", body, end + 1)[0]))
            at = end + 5
        where = {}                              # number -> (places, largest width and height)
        feet = [bar[0] for bar in self.page_bars if bar[3] >= 0]
        for n, y, w, h in struct.iter_unpack("<Ifff", body[at:]):
            places, *most = where.get(n, ((), 0, 0))
            if any(f.y - h < y < f.y + f.h for f in feet):
                y = None                        # in a bar at the bottom of the screen: always near
            where[n] = (*places, y), max(w, most[0]), max(h, most[1])
        with self.turn:
            self.where = where
            self.early.clear()
            self.brought.clear()
            self.turn.notify_all()
        self.epoch += 1
        layout = StyledLayout(page, height, targets, anchors, zoom=zoom)
        layout.bars, layout.sides, layout.wells, layout.serial = self.page_bars, self.page_sides, self.page_wells, serial
        self.sliding = 0.0
        if early:
            print("top: %.1f s" % (time.time() - self.sent))
            layout.whole = False
            for n in range(0, (self.body - 1) // STRIP + 1):    # what is on the screen, before the rest
                self.asked[n] = self.epoch
                self.send(b"T", struct.pack("<iii", n * STRIP, self.scr.w, STRIP))
            self.send(b"L", rest[1])
        elif self.measured and self.measured[0] == serial:
            layout.measured = self.measured[1]
        self.layouts.put(layout)

    # ------------------------------------------------------------ what the page refers to
    def check(self, url):
        if engine.private(url) and not engine.private(self.url):
            raise net.FetchError("blocked: a website may not reach into your home network")
        return url

    def get(self, url, accept, limit, agent=None):
        if self.pack:
            return self.pack.get(url)
        return cache.get(self.check(url), engine.origin(self.url), accept, limit, self.url, 12,
                         engine.same_site(self.url, url), lambda: not self.alive, self.check, agent)

    def parts(self):
        """What the page is made of, for keeping it: [(address, function that gets (bytes, type, final address))]."""
        def text(entry):
            entry[0].wait(15)
            return re.sub(r'\A@charset "[^"]*";?', "", entry[1]).encode("utf-8", "replace"), "text/css", entry[2]

        def picture(url):
            held = PICTURES.get(url)
            return (held, "image/*", url) if held else self.get(url, "image/webp,image/svg+xml,image/png,image/jpeg,image/*;q=0.8", net.MAX_IMAGE)

        def font(url):
            held = FONTS.get(url)
            return (held, "font/*", url) if held else self.get(url, "font/woff2,font/woff,*/*;q=0.1", MAX_FONT)
        with self.sheet_lock:
            out = [(url, functools.partial(text, entry)) for url, entry in list(self.sheets.items())]
        with self.turn:
            sources = [source for _, source in sorted(self.sources.items())]
        seen = set()
        for base, src in sources if self.pictures else ():
            url = None if src.startswith("data:") else resolve(base, src)
            if url and url.startswith("http") and url not in seen:
                seen.add(url)
                out.append((url, functools.partial(picture, url)))
        return out[:400] + [(url, functools.partial(font, url)) for url in sorted(list(self.font_urls))]

    def sheet(self, url):
        """Text of a style sheet. Several threads may ask; one fetches."""
        with self.sheet_lock:
            mine = url not in self.sheets
            entry = self.sheets.setdefault(url, [threading.Event(), "", url])
        if not mine:
            entry[0].wait(15)
            return entry
        try:
            held = CSS.get(url)
            if held is None:
                raw, ctype, final = self.get(url, "text/css,*/*;q=0.1", MAX_CSS,
                                             WOFF2_AGENT if urllib.parse.urlsplit(url).hostname == "fonts.googleapis.com" else None)
                if "html" in ctype:
                    raise net.FetchError("not a style sheet")
                found = re.match(rb'@charset "([\w-]+)"', raw)
                try:
                    held = raw.decode(found.group(1).decode() if found else "utf-8", "replace")
                except LookupError:
                    held = raw.decode("utf-8", "replace")
                held = held.lstrip("\ufeff")
                CSS.put(url, held)
                entry[2] = final
            entry[1] = held
        except Exception as exc:                # any site, any failure
            print("style sheet failed:", url[:200], exc)
        entry[0].set()
        return entry

    def answer_sheet(self, body):
        base, _, href = body.decode("utf-8", "replace").partition("\0")
        text, final = "", base
        if href.startswith("data:"):
            text = (data_url(href) or b"").decode("utf-8", "replace")
        else:
            url = resolve(base, href)
            if url and url.startswith("http"):
                _, text, final = self.sheet(url)
        self.send(b"C", final.encode("utf-8", "replace") + b"\0" + text.replace("\0", "").encode("utf-8", "replace"))

    def answer_font(self, body):
        """Fetch a font file. pagehost checks and unpacks it, behind its lock."""
        base, _, src = body[4:].decode("utf-8", "replace").partition("\0")
        raw = b""
        try:
            if self.fonts and src.startswith("data:"):
                raw = data_url(src) or b""
            elif self.fonts:
                url = resolve(base, src)
                if url and url.startswith("http"):
                    self.font_urls.add(url)
                    raw = FONTS.get(url)
                    if raw is None:
                        raw = self.get(url, "font/woff2,font/woff,*/*;q=0.1", MAX_FONT)[0]
                        FONTS.put(url, raw)
            with self.turn:
                self.font_bytes += len(raw)
                if len(raw) >= MAX_FONT or self.font_bytes > MAX_FONTS:
                    print("font too large:", src[:200], len(raw))
                    raw = b""
        except Exception as exc:                # any site, any failure
            print("font failed:", src[:200], exc)
            raw = b""
        self.send(b"W", body[:4] + raw)

    def want_picture(self, body):
        number = struct.unpack_from("<I", body)[0]
        base, _, src = body[4:].decode("utf-8", "replace").partition("\0")
        with self.turn:
            self.wanted[number] = self.sources[number] = (base, src)
            if self.sent:
                self.early.add(number)
            self.turn.notify()

    def want_again(self, body):
        """pagehost let a picture go, or needs it larger."""
        number, larger = struct.unpack("<II", body)
        with self.turn:
            if number not in self.sources:
                return
            self.pixels -= self.held.get(number, 0)
            self.held[number] = 0
            if larger:
                self.full.add(number)
            self.wanted[number] = self.sources[number]
            self.turn.notify()

    def next_picture(self):
        """Number of the picture to fetch now, or None. What is on the screen goes first."""
        if self.fetched >= MAX_PICTURES or not self.wanted:
            return None
        if self.where is None:                  # no layout yet: the first few are likely at the top
            return min(self.wanted.keys() - self.brought, default=None) if self.fetched < 6 else None
        best = None
        for n in self.wanted.keys() - self.brought:
            places = self.where.get(n, (None,))[0]
            if places is None:                  # backgrounds: no place known, so after the screen
                distance = self.body
            else:
                distance = min(0 if y is None else max(self.scroll - y, y - self.scroll - self.body, 0) for y in places)
                if distance > 2 * self.body:    # far away: when the reader gets closer
                    continue
            if best is None or (distance, n) < best:
                best = (distance, n)
        return best and best[1]

    def fetcher(self):
        while True:
            with self.turn:
                number = self.next_picture()
                while number is None and self.alive:
                    self.turn.wait()
                    number = self.next_picture()
                if not self.alive:
                    return
                base, src = self.wanted.pop(number)
                self.fetched += number not in self.held
                self.held.setdefault(number, 0)
            try:
                if src.startswith("data:"):
                    raw = data_url(src)
                elif not self.pictures:
                    continue
                else:
                    url = resolve(base, src)
                    raw = url and url.startswith("http") and PICTURES.get(url)
                    if url and raw is None:
                        raw = self.get(url, "image/webp,image/svg+xml,image/png,image/jpeg,image/*;q=0.8",
                                       MAX_GIF if urllib.parse.urlsplit(url).path.lower().endswith(".gif") else net.MAX_IMAGE)[0]
                        PICTURES.put(url, raw)
                if not raw:
                    continue
                with self.turn:
                    if number in self.early:        # decoded once it is known how large, which saves much memory
                        self.brought.add(number)
                        self.wanted[number] = base, src
                        continue
                    shown = None if self.where is None or number in self.full else self.where.get(number, (0, 0, 0))[1:]
                head = raw[:2000].lstrip()
                if head.startswith((b"<svg", b"<?xml", b"<!--", b"<!DOCTYPE svg", b"\xef\xbb\xbf<")) and b"<svg" in raw:
                    if len(raw) < 1500000:
                        self.send(b"I", struct.pack("<IIffii", number, 1, 0, 0, 0, 0) + raw.replace(b"\0", b""))
                    continue
                got = sdl.decode_image(raw, 960, 2000, shown if shown and max(shown) >= 1 else None)
                with self.turn:
                    fits = got and self.pixels + len(got[4]) <= MAX_PIXELS
                    if fits:
                        self.pixels += len(got[4]) - self.held[number]
                        self.held[number] = len(got[4])
                if fits:
                    self.send(b"I", struct.pack("<IIffii", number, 0, *got[:4]) + got[4])
                    if self.motion and raw.startswith(b"GIF8") and number not in self.moved and self.movie_bytes + len(raw) <= MAX_GIFS:
                        self.movie_bytes += len(raw)
                        self.moved.add(number)
                        self.send(b"G", struct.pack("<I", number) + raw)
                        self.fresh_movies.append(number)
            except Exception as exc:            # a missing picture is not worth a dialog
                print("picture failed:", src[:200], exc)


def data_url(url):
    head, _, data = url.partition(",")
    raw = urllib.parse.unquote_to_bytes(data)
    if head.lower().endswith(";base64"):
        raw = re.sub(rb"[^A-Za-z0-9+/]", b"", raw)
        return base64.b64decode(raw + b"=" * (-len(raw) % 4))
    return raw
