#!/usr/bin/env python3
"""A small web browser for dArkOS / ArkOS handhelds.

Text, pictures, links, forms, downloads, and JavaScript within reason (see
engine.py). Files are saved into the games partition, in the right folder for
the console.

On a PC:  BROWSER_ROMS=~/browser-test python3 browser.py --window [address]
"""

import tube
import update

if __name__ == "__main__":
    update.finish()         # before anything else is loaded: it may replace all of it

import base64
import bisect
import ctypes
import functools
import html
import http.cookiejar
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import types
import urllib.parse

import apps
import archive
import background
import cache
import downloads
import engine
import frames
import games
import history
import homebrew
import icons
import kept
import listen
import live
import logins
import memory
import net
import phone
import ports
import reader
import report
import saves
import sdl
import splash
import styled
import video
from splash import ease
from page import Field, Layout, Link, Page, clean_url, decimal, film_in, file_type, form_request

def spare_memory():
    """Give memory back once it is free. By itself, the C library keeps a store for each of our many threads.

    That was more than half of what the browser used. Has to happen before the threads start."""
    try:
        libc = ctypes.CDLL(None)
        for what, value in ((-8, 2), (-3, 256 * 1024), (-1, 1024 * 1024)):  # arenas, when to use mmap, when to trim
            libc.mallopt(what, value)
        return libc
    except (OSError, AttributeError):                   # another C library
        return None


LIBC = spare_memory()
APP_DIR = os.path.dirname(os.path.realpath(__file__))
DATA_FILE = os.environ.get("BROWSER_DATA") or os.path.join(APP_DIR, "data.json")
ENGINES = [("DuckDuckGo", "https://html.duckduckgo.com/html/?q="), ("Bing", "https://www.bing.com/search?q="),
           ("Brave", "https://search.brave.com/search?q="), ("Google", "https://www.google.com/search?q=")]
GOOGLE = "https://www.google.com/"
DEFAULTS = {
    "zoom": 11,
    "zoom_since": 6,            # the version that last changed this default; see load_data
    "pointer": True,            # the left stick moves a mouse pointer
    "images": True,
    "motion": True,             # GIF pictures move
    "onward": True,             # music of a website goes on after the reader left it
    "hints": True,              # YouTube suggests words while a search for it is typed
    "lively": True,             # the browser's own menus and pages glide
    "fonts": True,              # letters and icons that a website brings along
    "javascript": True,
    "scriptless": [],           # websites whose scripts stay off, by name
    "ads": False,               # ad and tracking scripts cost more than most pages
    "dark": False,              # ask websites for their dark colors
    "styled": True,             # pages as their makers meant them, not just text
    "engine": "DuckDuckGo",     # one of ENGINES
    "google": "",               # the answer to its question about cookies, the only cookie that is kept
    "elsewhere": False,         # when Google turns a search away, ask the other engine without a question
    "stay": False,              # keep logins on the card
    "placing": False,           # games go to their folder without a question
    "history": True,            # remember visited pages and searches
    "cache": True,              # keep style sheets, scripts and pictures on the card
    "updates": True,            # look for a new version now and then
    "checked": 0,               # when that last worked
    "latest": "",               # and the version it found
    "bookmarks": [],
    "pinned": [],               # sites shown large on the start page, like the bookmarks
    "downloads": [],
}

BG, FG = (250, 250, 247), (32, 33, 36)
COLORS = {"text": FG, "head": (15, 40, 80), "dim": (110, 112, 118), "accent": (120, 50, 20)}
LINK, FOCUS_BG, FOCUS = (20, 80, 190), (255, 214, 130), (240, 130, 10)
DARK_BG, DARK_LINK, DARK_FOCUS_BG = (20, 22, 27), (130, 175, 255), (92, 62, 20)      # simple pages, and before a page is drawn
DARK_COLORS = {"text": (222, 224, 230), "head": (160, 195, 255), "dim": (150, 154, 164), "accent": (240, 170, 120)}
BAR, BAR_FG, BAR_DIM = (22, 26, 36), (242, 244, 248), (150, 160, 178)
PANEL, PANEL_HI, KEY = (30, 36, 50), (56, 182, 255), (50, 58, 76)
PICK, EDGE = (36, 82, 128), (48, 57, 77)      # the chosen row; fine lines
TOP, BOTTOM = 36, 26
ZOOMS = (9, 11, 13, 14, 16, 18, 21, 23, 27, 32, 36)     # text size in pixels; 18 is called 100%
OWN_ZOOM, TEXT_ZOOM = 13, 16        # smallest on our own pages, and as simple text
SNAP = 14                       # the pointer reaches links this many pixels away
MAX_PINNED = 3                  # large on the start page
AGAIN = (10, 20, 40, 60, 120, 300, 300, 300)        # seconds until an interrupted download is tried again
MAX_OPEN = 6                    # pages open next to each other
PATIENCE = 4.0                  # seconds before a page shows as plain text while its styling is worked out


class Later(net.Cancelled):
    """What was begun goes on in the background."""


class Quit(Exception):
    pass


# The buttons as they are on the console: (badge, letter). The others are grey.
BUTTON_COLORS = {"A": ((204, 46, 54), (255, 255, 255)), "B": ((246, 196, 40), (30, 24, 6)),
                 "X": ((44, 104, 220), (255, 255, 255)), "Y": ((30, 130, 70), (255, 255, 255))}
BUTTON = "\x01"           # in a text of our own: the next word is a button


class Visit:
    """One entry of the back history."""

    def __init__(self, url, data=None, referer=None):
        self.url, self.data, self.referer = url, data, referer
        self.page = None
        self.source = None          # HTML, when there are scripts to run
        self.scroll = 0
        self.focus = None
        self.shot = False           # its picture for the start page is taken
        self.goal = None            # #name to jump to, or how far to scroll, once laid out
        self.embedded = self.frames = self.arrived = None       # see collect_frames
        self.kept = None            # number of the page on the shelf, if this is not from the network, see kept.py
        self.private = False        # opened before the history was deleted: not to be written down


class Cell:
    """One choice of the main menu. words: what it does, in full. tint: the color behind its sign. count: a number in its corner."""
    def __init__(self, name, words, sign, act, tint=None, count="", on=False):
        self.name, self.words, self.sign, self.act, self.tint, self.count, self.on = name, words, sign, act, tint, count, on


class Browser:
    def __init__(self, windowed):
        self.scr = sdl.Screen("EddieKBrowser", os.path.join(APP_DIR, "fonts"), windowed)
        self.inp = sdl.Input(self.scr)
        self.data = self.load_data()
        if self.data["google"]:
            net.set_page_cookie(GOOGLE, "SOCS=%s; Domain=.google.com; Path=/; Secure; Max-Age=34000000" % self.data["google"])
        self.logins = logins.Logins(os.path.join(os.path.dirname(DATA_FILE), "logins.json"))
        self.logins.on = self.data["stay"]
        if self.logins.on:
            self.logins.load()
        self.use_cache()
        self.past = history.History(os.path.join(os.path.dirname(DATA_FILE), "history.json"))
        self.icons = icons.Icons(os.path.join(os.path.dirname(DATA_FILE), "icons"))
        self.tube = tube.Helper(os.path.join(os.path.dirname(DATA_FILE), "tube"))
        self.films = tube.Shelf(os.path.join(os.path.dirname(DATA_FILE), "tube.json"))
        self.films.on = self.data["history"]
        self.tubed = {}             # address of a list of YouTube -> (when it came, what yt-dlp said)
        self.shots = icons.Shots(os.path.join(os.path.dirname(DATA_FILE), "shots"))
        self.icons.on = self.shots.on = self.data["history"]
        self.past.on, self.noted = self.data["history"], time.time()
        self.shelf = kept.Shelf(os.path.join(os.path.dirname(DATA_FILE), "kept"))
        self.tuner = listen.Shelf(os.path.join(os.path.dirname(DATA_FILE), "listen.json"))
        self.tuner.on = self.data["history"]
        self.tuned = {}             # address of a list of stations or podcasts -> (when it came, what is in it)
        self.music = None           # what plays besides the page on the screen: listen.Own or listen.Away
        self.session = history.Session(os.path.join(os.path.dirname(DATA_FILE), "open.json"))
        self.session.on = self.data["history"]
        root = os.path.expanduser(os.environ.get("BROWSER_ROMS", "/roms"))
        self.roots = [root]
        if root == "/roms" and os.path.ismount("/roms2"):
            self.roots.append("/roms2")
        self.history = []           # to go back through
        self.ahead = []             # and to go forward to, after going back
        self.view = None            # current Visit
        self.others = []            # further open pages: [their history, their Visit]
        self.finding = None         # [words, places, number of the one shown], see find_words
        self.layout = None
        self.images = {}            # url -> (texture, w, h) or False when it failed
        self.asked = set()
        self.wanted = queue.Queue()
        self.arrived = queue.Queue()
        self.generation = 0
        self.new_games = False
        self.engine = None          # JavaScript of the current page
        self.painter = None         # styling of the current page
        self.plain = True           # showing the simple layout
        self.queued = None          # newer content from the scripts, to style next
        self.refocus = None         # the address of a link to choose once the page is drawn
        self.waiting = False        # a click is being handled by the page's scripts
        self.acted = 0              # when the user last did something
        self.auto = 0               # things scripts did on their own since then
        self.pointer = [self.scr.w / 2.0, self.scr.h / 2.0]
        self.pointed = 0            # when it last moved; 0: the directions are used instead
        self.at_bar = None          # the part of the bar the directions are on
        self.toast = ("", 0)        # a short note, and until when to show it
        self.noticed = (self.toast, 0)      # the one on the screen, and since when
        self.unsettled = False      # the picture was drawn in the middle of a movement
        self.drift, self.drifted = 0.0, 0       # how far the page still seems to be from where it is, and since when
        self.appeared = 0           # when the new page came; -1: it is still being painted
        self.awaited = 0
        self.opened = self.paneled = 0          # when a dialog opened, and was drawn last
        self.deep = False           # it came right after another one
        self.knobs = {}             # where the switches in it stand
        self.flow = 0.0             # how fast the right stick scrolls now, in pixels a second
        self.placed_at, self.rolled = 0, 0             # where the page was when it was painted last, and when that changed
        self.mark, self.marked_at = None, 0     # where the chosen row of a dialog is lit
        self.glows, self.glowed = {}, 0         # part of the bar -> how much it is lit
        self.went = 0               # when the last page was still loading
        self.zoom_at = 0            # when the zoom was changed, until the page follows
        self.found = queue.Queue()  # a newer version, from look_for_update
        self.restart = False
        self.told_to_end = False    # by the system: no time for questions
        self.running = report.Mark(os.path.dirname(os.path.abspath(DATA_FILE)))
        self.looked = 0.0           # when it last looked how much memory is left
        self.tight = 0              # how often in a row that was nearly nothing
        self.lightened = -60.0      # when pages that are not shown were let go
        self.stumbled = 0           # when something last went wrong that nobody expected
        try:
            signal.signal(signal.SIGTERM, self.end_now)     # SDL would make it look like the buttons for closing
        except ValueError:          # not the main thread
            pass
        self.downloads = downloads.Downloads(os.path.join(os.path.dirname(DATA_FILE), "downloads.json"), again=AGAIN)
        self.borrowed = http.cookiejar.CookieJar()      # cookies that only downloads from the background go on with
        self.aside = False          # downloads go on without the browser, once it is closed
        self.unpackings = []        # packed files on their way into their folders
        self.clashes = []           # those of them that found older files there
        self.corner = ""            # what the corner says about them
        self.news = []              # (title, text) to tell once no button is being pressed
        self.unasked = []           # packed files that came in the background, to ask about
        self.shown_downloads = ""   # what the bar at the top says about them
        for _ in range(2):
            threading.Thread(target=self.image_worker, daemon=True).start()

    # ------------------------------------------------------------ settings
    def read_data(self):
        """What was saved. If the file is damaged, as it was at the last good start."""
        for path in (DATA_FILE, DATA_FILE + ".bak"):
            try:
                with open(path, "rb") as fh:
                    raw = fh.read()
                saved = json.loads(raw.decode("utf-8"))
                if not isinstance(saved, dict):
                    raise ValueError("no settings")
            except (OSError, ValueError) as exc:
                if os.path.exists(path):
                    print("cannot read the settings:", os.path.basename(path), type(exc).__name__)
                continue
            try:
                if path == DATA_FILE and not (os.path.exists(path + ".bak") and update._read(path + ".bak") == raw):
                    update._write(path + ".bak", raw)
            except OSError:
                pass
            return saved
        return {}

    def load_data(self):
        data = json.loads(json.dumps(DEFAULTS))
        try:
            saved = self.read_data()
            data.update({k: v for k, v in saved.items()
                         if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
            data["zoom"] = min(ZOOMS[-1], max(ZOOMS[0], data["zoom"]))
            since = saved.get("zoom_since", 0)      # old defaults were saved like a choice
            if since < 5 and data["zoom"] <= 18 or since == 5 and data["zoom"] == 9:
                data["zoom"] = DEFAULTS["zoom"]
            data["zoom_since"] = DEFAULTS["zoom_since"]
        except (OSError, ValueError, AttributeError):
            pass
        return data

    def save_data(self):
        try:
            # Waits until it is on the card: after a power cut the file could be there, but empty.
            update._write(DATA_FILE, json.dumps(self.data, indent=1).encode("utf-8", "replace"))
        except OSError as exc:
            print("cannot save settings:", exc)

    # ------------------------------------------------------------ text helpers
    def px(self, size):
        zoom = self.size()
        if not self.view.url.startswith("about:"):      # 16 to 36: small letters only suit styled pages
            zoom = TEXT_ZOOM + (zoom - ZOOMS[0]) * (ZOOMS[-1] - TEXT_ZOOM) / float(ZOOMS[-1] - ZOOMS[0])
        return max(10, int(zoom * (1, 1.2, 1.4, 1.65)[size] if size >= 0 else zoom * 0.82))

    def measure(self, text, size, bold):
        return self.scr.measure(text, self.px(size), bold)

    def fit(self, text, px, width, bold=False):
        if self.scr.measure(text, px, bold)[0] <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if self.scr.measure(text[:mid] + "...", px, bold)[0] <= width:
                low = mid
            else:
                high = mid - 1
        return text[:low] + "..."

    def broken(self, url, px, width):
        """An address over as many lines as it needs, at most 5."""
        lines = []
        while url and len(lines) < 4:
            line = self.fit(url, px, width)
            if line != url:
                line = line[:-3]                # without its dots
            lines.append(line)
            url = url[len(line):]
        return "\n".join(lines + ([self.fit(url, px, width)] if url else []))

    def wrap(self, text, px, width):
        lines = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                trial = (line + " " + word) if line else word
                if self.scr.measure(trial, px)[0] <= width:
                    line = trial
                else:
                    if line:
                        lines.append(line)
                    line = self.fit(word, px, width)
            lines.append(line)
        return lines

    # ------------------------------------------------------------ input
    def end_now(self, *_):
        self.told_to_end = True

    def events(self, wait=30):
        report.alive()
        out = self.inp.get(wait)
        if "quit" in out or self.told_to_end:
            raise Quit()
        if out:
            self.acted, self.auto = time.time(), 0
        return out

    # ------------------------------------------------------------ dialogs
    def opens(self):
        """A dialog begins."""
        now = time.time()
        self.deep, self.opened, self.mark = now - self.paneled < 0.3, now, None

    def lit(self, goal):
        """Where the light on the chosen row is, on its way to goal."""
        now = time.time()
        if self.mark is None or not self.data["lively"]:
            self.mark = float(goal)
        else:
            self.mark += (goal - self.mark) * (1 - 0.5 ** (min(0.1, now - self.marked_at) / 0.025))
            if abs(goal - self.mark) < 0.7:
                self.mark = float(goal)
            else:
                self.unsettled = True
        self.marked_at = now
        return self.mark

    def panel(self, title, height, hint):
        here = self.backdrop(165)
        s = self.scr
        w, h = min(s.w - 24, 600), min(height, s.h - 16)
        x, y = (s.w - w) // 2, (s.h - h) // 2 + int((1 - here) * (8 if self.deep else 22))
        s.round(x - 1, y - 1, w + 2, h + 2, 17, (66, 76, 98))
        s.round(x, y, w, h, 16, PANEL)
        s.text(x + 18, y + 12, self.fit(title, 19, w - 36, True), 19, BAR_FG, True)
        self.hints(hint, x + 16, y + h - 27, w - 32)
        return x + 18, y + 46, w - 36, h - 78

    def backdrop(self, dark):
        """The page behind a dialog, darkened. Returns how far the dialog has come in, 0 to 1."""
        self.inp.pointing = False               # in here the stick steps through the choices
        s = self.scr
        now = time.time()
        if self.behind[1] != self.opened or self.behind[2] or now - self.behind[3] > (0.1 if self.moving() else 0.5):
            self.behind = [self.behind[0] + 1, self.opened, False, now]
        else:
            self.unsettled = False
        self.paneled = 0                        # so that the page is drawn as it is
        s.kept("behind", self.behind[0], (0, 0, s.w, s.h), self.draw_behind)
        here = ease((time.time() - self.opened) / 0.16) if self.data["lively"] else 1.0
        self.unsettled, self.paneled = self.unsettled or here < 1, time.time()
        s.fill(0, 0, s.w, s.h, (8, 10, 16), dark if self.deep else int(dark * here))
        return here

    behind = [0, 0, False, 0]   # the page under a dialog: how often drawn, for which dialog, does it move, when

    def draw_behind(self):
        self.draw_page()
        self.behind[2] = self.unsettled

    def pointed_at(self, spots):
        """Which of [(x, y, w, h, value)] the pointer is on: its value, or None."""
        px, py = self.pointer
        return next((spot[4] for spot in spots if spot[0] <= px < spot[0] + spot[2] and spot[1] <= py < spot[1] + spot[3]), None)

    def dialog(self):
        """What was pressed in a dialog that is all painted, and whether the pointer moved meanwhile."""
        steered = self.data["pointer"]
        if steered and self.pointed and time.time() - self.pointed < 5:
            self.scr.pointer(*self.pointer)
        self.scr.show()
        self.inp.pointing = steered
        x, y = self.inp.left if steered else (0, 0)
        began = time.time()
        keys = self.events(self.scr.pace() if x or y or self.unsettled else 60)
        push = min(1.0, (x * x + y * y) ** 0.5)
        if any(key in ("up", "down", "left", "right") for key in keys):
            self.pointed = 0
        elif push:
            step = (70 + 530 * push ** 2.2) * min(0.05, max(0.016, time.time() - began)) / push
            self.pointer = [max(2, min(self.scr.w - 4, self.pointer[0] + x * step)), max(2, min(self.scr.h - 4, self.pointer[1] + y * step))]
            self.pointed = time.time()
        return keys, bool(push and self.pointed)

    def badge(self, name, x, y):
        """The name of a button, on its color. Returns how wide it is."""
        back, front = BUTTON_COLORS.get(name, ((74, 84, 106), BAR_FG))
        letters = self.scr.measure(name, 12, True)[0]
        width = max(18, letters + 10)
        self.scr.round(x, y, width, 18, 9, back)
        self.scr.text(x + (width - letters) // 2, y + 2, name, 12, front, True)
        return width

    def note_line(self, line, x, y):
        """A line in a dialog, where words after BUTTON are badges."""
        if BUTTON not in line:
            self.scr.text(x, y, line, 16, BAR_FG)
            return
        for part in re.split("(" + BUTTON + r"\S+)", line):
            if part.startswith(BUTTON):
                x += self.badge(part[1:], x, y + 1)
            elif part:
                self.scr.text(x, y, part, 16, BAR_FG)
                x += self.scr.measure(part, 16)[0]

    def hints(self, hint, x, y, width):
        """Button names on small badges: "A open   L1/R1 page"."""
        s = self.scr
        for part in hint.split("   "):
            name, _, what = part.partition(" ")
            badge = max(18, s.measure(name, 12, True)[0] + 10)
            end = x + badge + 6 + s.measure(what, 13)[0]
            if end > self.scr.w or width and end > x + width:
                return
            self.badge(name, x, y)
            s.text(x + badge + 6, y + 1, what, 13, BAR_DIM)
            width -= end + 16 - x
            x = end + 16

    def menu(self, title, options, note="", start=0, signs=()):
        """Returns the index chosen, or None. options: list of strings. signs: one for each, to go before them."""
        pos = min(start, max(0, len(options) - 1))
        lines = self.wrap(note, 16, min(self.scr.w - 24, 600) - 28)[:9] if note else []
        note_h = len(lines) * 20 + (8 if lines else 0)
        first, steered, turned = -1, False, 0.0
        self.opens()
        while True:
            x, y, w, h = self.panel(title, 80 + note_h + 30 * len(options), "A choose   B back")
            for i, line in enumerate(lines):
                self.note_line(line, x, y + i * 20)
            rows = max(1, (h - note_h) // 30)
            last = max(0, len(options) - rows)
            if not steered or first < 0:
                first = min(max(0, pos - rows // 2), last)
            spots = []
            if options:
                self.draw_pick(x - 12, y + note_h + self.lit((pos - first) * 30), w + 22, 28)
            indent = 30 if signs else 0
            for i in range(first, min(first + rows, len(options))):
                top = y + note_h + (i - first) * 30
                spots.append((x - 8, top, w + 16, 30, i))
                if signs:
                    if signs[i]:
                        self.scr.icon(x + 10, top + 14, signs[i], 15, PANEL_HI if i == pos else BAR_DIM)
                self.scr.text(x + indent, top + 3, self.fit(options[i], 17, w - indent), 17, (255, 255, 255) if i == pos else BAR_FG)
            if len(options) > rows:
                self.scr.round(x + w + 11, y + note_h + (rows * 30 - 24) * pos // max(1, len(options) - 1),
                               4, 24, 2, BAR_DIM)
            keys, moved = self.dialog()
            if moved:                           # the list stays where it is, and goes on at its ends
                steered, over = True, self.pointed_at(spots)
                if over is not None:
                    pos = over
                if time.time() - turned > 0.09 and rows < len(options):
                    turned = time.time()
                    if self.pointer[1] < y + note_h + 15 and self.inp.left[1] < 0:
                        first = max(0, first - 1)
                    elif self.pointer[1] > y + note_h + rows * 30 - 15 and self.inp.left[1] > 0:
                        first = min(last, first + 1)
            elif not self.pointed:
                steered = False
            for key in keys:
                if key in ("a", "l3") and steered and self.pointed_at(spots) is None:
                    if not (x - 18 <= self.pointer[0] <= x + w + 18 and y - 46 <= self.pointer[1] <= y + h + 32):
                        return None             # beside it: closed, as everywhere
                elif key == "up":
                    pos = (pos - 1) % len(options)
                elif key == "down":
                    pos = (pos + 1) % len(options)
                elif key in ("l1", "left"):
                    pos = max(0, pos - rows)
                elif key in ("r1", "right"):
                    pos = min(len(options) - 1, pos + rows)
                elif key in ("a", "l3"):
                    return pos
                elif key == "b":
                    return None

    def board(self, title, rows):
        """A menu over the whole screen. Returns the cell chosen, or None.

        rows: (kind, cells), where kind is "line", "strip", "tiles" or "small".
        """
        s = self.scr
        compact = s.h < 400
        gap, head, foot, side = (6, 30, 24, 10) if compact else (9, 42, 34, 18)
        tall = {"line": 30 if compact else 36, "strip": 42 if compact else 60, "small": 30 if compact else 38}
        count = sum(kind == "tiles" for kind, _ in rows)
        rest = s.h - head - foot - gap * (len(rows) - 1) - sum(tall.get(kind, 0) for kind, _ in rows)
        tall["tiles"] = max(36, min(104, rest // max(1, count)))
        top = head + max(0, (rest - count * tall["tiles"]) // 2)
        boxes = []                              # [[(x, y, w, h)]] as rows
        for kind, cells in rows:
            wide = (s.w - 2 * side + gap) / float(len(cells))
            boxes.append([(int(side + n * wide), top, int((n + 1) * wide) - int(n * wide) - gap, tall[kind]) for n in range(len(cells))])
            top += tall[kind] + gap
        row, at = next((n for n, r in enumerate(rows) if r[0] == "tiles"), 0), 0
        ring, when, steered, middle = None, 0, False, None
        self.opens()
        while True:
            here = self.backdrop(232)
            rise = int((1 - here) * 16)
            s.text(side, (head - 24) // 2, self.fit(title, 17, s.w - 2 * side - 70, True), 17, BAR_FG, True)
            clock = time.strftime("%H:%M")
            s.text(s.w - side - s.measure(clock, 16)[0], (head - 22) // 2, clock, 16, BAR_DIM)
            goal, now = boxes[row][at], time.time()
            if ring is None or not self.data["lively"]:
                ring = list(goal)
            elif ring != list(goal):
                share = 1 - 0.5 ** (min(0.1, now - when) / 0.025)
                ring = [g if abs(g - r) < 0.8 else r + (g - r) * share for r, g in zip(ring, goal)]
                self.unsettled = True
            when = now
            s.round(ring[0] - 2, ring[1] - 2 + rise, ring[2] + 4, ring[3] + 4, 14, PANEL_HI)
            for n, (kind, cells) in enumerate(rows):
                for m, cell in enumerate(cells):
                    x, y, w, h = boxes[n][m]
                    self.draw_cell(cell, kind, x, y + rise, w, h, (n, m) == (row, at))
            cell, y = rows[row][1][at], s.h - foot + (foot - 18) // 2 - 2
            self.hints("A choose   B back", side, y, 180)
            words = self.fit(cell.words, 14, s.w - 190 - side)
            s.text(s.w - side - s.measure(words, 14)[0], y, words, 14, BAR_FG)
            spots = [box + ((n, m),) for n, line in enumerate(boxes) for m, box in enumerate(line)]
            keys, moved = self.dialog()
            if moved:
                steered, middle = True, None
                row, at = self.pointed_at(spots) or (row, at)
            elif not self.pointed:
                steered = False
            for key in keys:
                if key in ("a", "l3"):
                    if not steered or self.pointed_at(spots):
                        return rows[row][1][at]
                elif key in ("up", "down"):
                    if middle is None:          # the column stays the same over rows with fewer cells
                        middle = boxes[row][at][0] + boxes[row][at][2] / 2.0
                    row = (row + (1 if key == "down" else -1)) % len(rows)
                    at = min(range(len(boxes[row])), key=lambda n: abs(boxes[row][n][0] + boxes[row][n][2] / 2.0 - middle))
                elif key in ("left", "right"):
                    middle = None
                    at = (at + (1 if key == "right" else -1)) % len(boxes[row])
                elif key in ("b", "start"):
                    return None

    def draw_cell(self, cell, kind, x, y, w, h, chosen):
        s = self.scr
        ink = (255, 255, 255) if chosen else BAR_FG
        s.round(x, y, w, h, 12, PICK if chosen else PANEL)
        sign = PANEL_HI if cell.on or chosen else BAR_DIM
        if kind in ("line", "small") or kind == "tiles" and h < 62:        # next to each other
            size = 15 if kind == "tiles" else 13
            s.icon(x + 20, y + h // 2, cell.sign, size + 1, cell.tint or sign)
            words = self.fit(cell.name, size, w - 42)
            s.text(x + 36, y + (h - size) // 2 - 2, words, size, ink)
            return
        size = 12 if kind == "strip" else 14
        lines = self.wrap(cell.name, size, w - 6)[:2 if h > 84 else 1]
        lines = lines if kind == "tiles" else [self.fit(cell.name, size, w - 4)]
        big = 0 if kind == "strip" else 38
        high = (big or 20) + 7 + len(lines) * (size + 4)
        up = y + (h - high) // 2
        if big:
            s.round(x + (w - big) // 2, up, big, big, 11, cell.tint or KEY)
            s.icon(x + w // 2, up + big // 2, cell.sign, 18, (255, 255, 255))
        else:
            s.icon(x + w // 2, up + 10, cell.sign, 17, sign)
        for n, line in enumerate(lines):
            s.text(x + (w - s.measure(line, size)[0]) // 2, up + (big or 20) + 5 + n * (size + 4), line, size, ink)
        if cell.count:
            wide = s.measure(cell.count, 12, True)[0] + 12
            s.round(x + w - wide - 6, y + 6, wide, 18, 9, PANEL_HI)
            s.text(x + w - wide, y + 8, cell.count, 12, (6, 32, 47), True)

    tab = 0                     # the group of settings that was open last

    def switches(self, title, rows, grouped=False):
        """A menu that stays open: left and right change a value, and so does A.

        rows: (name, values, chosen number, set(number)), or (name, text, None, open()).
        grouped: rows gives (name, sign, rows) instead, each on a page of its own.
        """
        pos, first, steered = 0, 0, False
        self.opens()
        while True:
            lines, groups = rows(), []
            most = len(lines)
            if grouped:
                groups = lines
                self.tab %= len(groups)
                lines, most = groups[self.tab][2], max(len(g[2]) for g in groups)
            x, y, w, h = self.panel(title, 80 + 34 * most + (46 if groups else 0),
                                    ("L1/R1 group   " if groups else "") + "Left/Right change   " + ("" if groups else "A next   ") + "B done")
            tabs = self.draw_tabs(groups, x - 6, y, w + 12)
            if tabs:
                y, h = y + 46, h - 46
            fits = max(1, h // 34)
            if not steered:
                first = min(max(0, pos - fits // 2), max(0, len(lines) - fits))
            spots = []
            self.draw_pick(x - 12, y + self.lit((pos - first) * 34), w + 24, 32)
            for i in range(first, min(first + fits, len(lines))):
                spots.append((x - 8, y + (i - first) * 34, w + 16, 34, i))
                name, values, chosen, _ = lines[i]
                top, here = y + (i - first) * 34, i == pos
                ink, soft = ((255, 255, 255), (190, 210, 232)) if here else (BAR_FG, BAR_DIM)
                self.scr.text(x, top + 5, name, 17, ink)
                if values == ("off", "on"):
                    self.draw_switch(name, x + w - 40, top + 6, bool(chosen))
                    continue
                value = values if chosen is None else values[chosen]
                size = self.scr.measure(value, 16)[0]
                right = x + w - (0 if chosen is None else 20)
                self.scr.text(right - size, top + 6, value, 16, ink if here else soft)
                if chosen is not None:
                    self.scr.icon(right + 13, top + 14, "chevron-right", 11, soft)
                    self.scr.icon(right - size - 13, top + 14, "chevron-left", 11, soft)
            keys, moved = self.dialog()
            if moved:
                steered, over = True, self.pointed_at(spots)
                pos = pos if over is None else over
                if self.pointed_at(tabs) is not None:
                    pass
                elif self.pointer[1] > y + fits * 34 - 12 and self.inp.left[1] > 0:
                    first = min(max(0, len(lines) - fits), first + 1)
                elif self.pointer[1] < y + 12 and self.inp.left[1] < 0:
                    first = max(0, first - 1)
            elif not self.pointed:
                steered = False
            for key in keys:
                turn = self.pointed_at(tabs) if steered and key in ("a", "l3") else None
                if tabs and (key in ("l1", "r1") or turn is not None):
                    self.tab = (self.tab + (1 if key == "r1" else -1)) % len(groups) if turn is None else turn
                    pos = first = 0
                    break
                if key in ("a", "l3") and steered and self.pointed_at(spots) is None:
                    if x - 18 <= self.pointer[0] <= x + w + 18 and y - (92 if tabs else 46) <= self.pointer[1] <= y + h + 32:
                        continue
                    return
                key = "a" if key == "l3" else key
                if key in ("up", "down"):
                    pos = (pos + (1 if key == "down" else -1)) % len(lines)
                elif key in ("left", "right", "a"):
                    _, values, chosen, act = lines[pos]
                    if chosen is not None:
                        act((chosen + (-1 if key == "left" else 1)) % len(values))
                    elif key != "left":
                        act()
                elif key in ("b", "start"):
                    return
                else:
                    continue
                break                           # what is on the screen has changed

    def draw_tabs(self, groups, x, y, w):
        """The names of the groups, side by side. Returns where they are, for the pointer."""
        spots, wide = [], w / float(len(groups) or 1)
        if groups:
            self.scr.round(x, y, w, 34, 10, (20, 25, 36))
        for n, (name, sign, _) in enumerate(groups):
            left, here = x + int(n * wide), n == self.tab
            if here:
                self.scr.round(left + 3, y + 3, int(wide) - 6, 28, 8, KEY)
            name = self.fit(name, 15, int(wide) - 40)
            start = left + (int(wide) - self.scr.measure(name, 15)[0] - 24) // 2
            self.scr.icon(start + 8, y + 17, sign, 14, PANEL_HI if here else BAR_DIM)
            self.scr.text(start + 24, y + 8, name, 15, (255, 255, 255) if here else BAR_DIM)
            spots.append((left, y, int(wide), 34, n))
        return spots

    def draw_pick(self, x, y, w, h):
        """The light on the chosen row."""
        self.scr.round(x, y, w, h, 8, PICK)
        self.scr.round(x + 2, y + 6, 3, h - 12, 1, PANEL_HI)

    def draw_switch(self, name, x, y, on):
        """Off or on, 40 x 20, with a knob that slides over."""
        now, goal = time.time(), 1.0 if on else 0.0
        at, when = self.knobs.get(name, (goal, now))
        if when < self.opened or not self.data["lively"]:
            at = goal
        elif at != goal:
            step = min(0.05, now - when) / 0.12
            at = min(goal, at + step) if goal > at else max(goal, at - step)
            self.unsettled = self.unsettled or at != goal
        self.knobs[name] = (at, now)
        far = ease(at)
        self.scr.round(x, y, 40, 20, 10, tuple(int(a + (b - a) * far) for a, b in zip((78, 88, 110), PANEL_HI)))
        self.scr.round(x + 3 + 20 * far, y + 3, 14, 14, 7, (255, 255, 255))

    def slide(self, f):
        """Move a slider of the page. Returns the new value as text, or None."""
        low, high, step = f.scale
        high = max(low, high)
        at, step = min(high, max(low, decimal(f.value, (low + high) / 2))), step if step > 0 else (high - low) / 1000 or 1
        jump = max(step, round((high - low) / 20 / step) * step)
        self.opens()
        s = self.scr
        while True:
            x, y, w, h = self.panel(f.hint or "Choose", 150, "Left/Right move   A OK   B cancel")
            part = (at - low) / (high - low) if high > low else 0
            s.round(x, y + 18, w, 8, 4, (50, 58, 76))
            s.round(x, y + 18, max(8, int(w * part)), 8, 4, (250, 152, 32))
            s.round(x + int((w - 22) * part), y + 11, 22, 22, 11, (242, 244, 248))
            text = "%d%%" % round(part * 100)
            s.text(x + (w - s.measure(text, 16)[0]) // 2, y + 42, text, 16, BAR_FG)
            s.show()
            for key in self.events(30):
                if key == "b":
                    return None
                if key == "a":
                    return "%.10g" % at
                if key in ("left", "right", "up", "down"):
                    at = min(high, max(low, low + round((at - low) / step) * step + (jump if key in ("right", "up") else -jump)))

    def message(self, title, text):
        self.menu(title, ["OK"], text)

    def confirm(self, title, text, yes="Yes", no="No"):
        return self.menu(title, [yes, no], text) == 0

    def keyboard(self, title, value="", secret=False, suggest=None, whole=False):
        """On-screen keyboard. Returns the text, or None when cancelled. whole: all of it is marked, and typing replaces it.

        suggest(text) offers [(shown, side note, text)]; they are above the keys.
        """
        letters, others = ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm._/"], ["ąčęėįšųūžł", "äöüßéèêëçñ", "áàâãåæøœíì", "îïóòôõúùûý"]
        pages = [letters, ["!@#$%^&*()", "QWERTYUIOP", "ASDFGHJKL_", "ZXCVBNM:?="],
                 ["1234567890", "~`|\\{}[]<>", "+-=_;:'\",.", "!?@#$%&*/^"],
                 others, [line.replace("ß", "\u1e9e").upper() for line in others]]
        shifted, following = {0: 1, 1: 0, 2: 1, 3: 4, 4: 3}, {0: 2, 1: 2, 2: 3, 3: 0, 4: 0}
        ends, end, ended = self.past.endings(), 0, False        # ended: one was just typed, the next takes its place
        mode, row, col, at = 0, 1, 0, len(value)                # at: where the next letter goes
        offers, asked, steered = [], (None, 0), False
        self.opens()

        def put(text):
            nonlocal value, at, whole
            if whole:
                value, at, whole = "", 0, False
            value, at = value[:at] + text + value[at:], at + len(text)
        while True:
            typed = "" if whole else value
            news = getattr(suggest, "news", 0)          # some come later, but not under the finger of who is choosing one
            if suggest and (asked[0] != typed or asked[1] != news and row >= 0):
                offers, asked = suggest(typed)[::-1], (typed, news)      # the best one next to the keys
            row = max(row, -len(offers))        # the offers are rows -1 and up, nearest the keys first
            x, y, w, h = self.panel(title, 330 + (96 if suggest else 0), "X delete   Y space   L1 shift   R1 !? ąé   L2/R2 move   Start done")
            s = self.scr
            s.round(x, y, w, 34, 9, (74, 92, 124))
            s.round(x + 1, y + 1, w - 2, 32, 8, (19, 24, 35))
            shown = "*" * len(value) if secret else value
            first = 0
            while first < at and s.measure(shown[first:at], 18)[0] > w - 26:
                first += max(1, (at - first) // 40)
            before = s.measure(shown[first:at], 18)[0] if at > first else 0
            shown = shown[first:first + 200]
            while shown and s.measure(shown, 18)[0] > w - 14:
                shown = shown[:-max(1, len(shown) // 40)]
            spots = [(x, y, w, 34, "text")]
            if whole and value:
                s.fill(x + 5, y + 5, s.measure(shown, 18)[0] + 2, 24, (40, 92, 142))
            s.text(x + 6, y + 6, shown, 18, BAR_FG)
            s.fill(x + 6 + before, y + 6, 2, 22, PANEL_HI)
            if suggest:
                for n, (words, note, _) in enumerate(offers):
                    top, here = y + 42 + (3 - len(offers) + n) * 30, row == n - len(offers)
                    spots.append((x, top, w, 30, (n - len(offers), col)))
                    s.round(x, top, w, 27, 8, PICK if here else (40, 47, 63))
                    side = s.measure(note, 13)[0]
                    s.text(x + w - side - 12, top + 6, note, 13, (10, 50, 80) if here else BAR_DIM)
                    s.text(x + 12, top + 4, self.fit(words, 15, w - side - 40), 15, (255, 255, 255) if here else BAR_FG)
                if not offers:
                    s.text(x + 12, y + 74, "Words you search for show up here", 13, BAR_DIM)
                y += 96
            cw = w / 10.0
            for r, line in enumerate(pages[mode]):
                for c, ch in enumerate(line):
                    kx, ky = x + c * cw, y + 44 + r * 38
                    here = (r, c) == (row, col)
                    spots.append((kx, ky, cw, 38, (r, c)))
                    s.round(kx + 2, ky + 2, cw - 4, 34, 7, PANEL_HI if here else KEY)
                    tw = s.measure(ch, 19)[0]
                    s.text(kx + (cw - tw) / 2, ky + 7, ch, 19, (20, 20, 20) if here else BAR_FG)
            extra = ["Shift", "abc" if mode in (3, 4) else "ąé" if mode == 2 else "!?#", "Space", ends[(end + 1) % len(ends) if ended else 0], "Delete", "Done"]
            for c, name in enumerate(extra):
                kw = w / 6.0
                here = row == 4 and col * 6 // 10 == c
                spots.append((x + c * kw, y + 44 + 4 * 38, kw, 38, (4, (0, 2, 4, 5, 7, 9)[c])))
                s.round(x + c * kw + 2, y + 44 + 4 * 38 + 2, kw - 4, 34, 7, PANEL_HI if here else (42, 49, 65))
                tw = s.measure(name, 16)[0]
                s.text(x + c * kw + (kw - tw) / 2, y + 44 + 4 * 38 + 9, name, 16,
                       (20, 20, 20) if here else BAR_FG)
            batch, moved = self.dialog()
            over = self.pointed_at(spots)
            if moved:
                steered = True
                if over and over != "text":
                    row, col = over
            elif not self.pointed:
                steered = False
            batch = ["a" if key == "l3" else key for key in batch]
            if steered and (over is None or over == "text") and "a" in batch:
                batch = [key for key in batch if key != "a"]
                if over:                        # into the text: go on there
                    whole, at = False, first + next((n for n in range(len(shown)) if x + 6 + s.measure(shown[:n + 1], 18)[0] > self.pointer[0] + 4), len(shown))
            typed = [k for k in batch if isinstance(k, tuple)]
            for key in batch:
                was, ended = ended, ended and key not in ("a", "x", "y", "erase") and not isinstance(key, tuple)
                if isinstance(key, tuple):
                    put(key[1])
                elif key == "up":
                    row = row - 1 if row > -len(offers) else 4
                elif key == "down":
                    row = row + 1 if row < 4 else -len(offers)
                elif key in ("left", "right"):
                    step = 1 if key == "right" else -1
                    col = (0, 2, 4, 5, 7, 9)[(col * 6 // 10 + step) % 6] if row == 4 else (col + step) % 10
                elif key == "l1":
                    mode = shifted[mode]
                elif key == "r1":
                    mode = following[mode]
                elif key in ("l2", "r2") and not typed:         # a PC's - and = are these too
                    at, whole = 0 if whole and key == "l2" else max(0, at - 1) if key == "l2" else min(len(value), at + 1), False
                elif key in ("x", "erase") and whole:
                    value, at, whole = "", 0, False
                elif key in ("x", "erase"):
                    value, at = value[:max(0, at - 1)] + value[at:], max(0, at - 1)
                elif key == "y":
                    put(" ")
                elif key == "start":
                    return value
                elif key == "b":
                    return None
                elif key == "a" and not typed:
                    if row < 0:
                        return offers[row][2]
                    if row < 4:
                        put(pages[mode][row][col])
                        if mode in (1, 4) and pages[mode][row][col].isalpha():
                            mode -= 1
                        continue
                    pressed = col * 6 // 10
                    if pressed == 0:
                        mode = shifted[mode]
                    elif pressed == 1:
                        mode = following[mode]
                    elif pressed == 2:
                        put(" ")
                    elif pressed == 3:
                        if was:                 # again: another one instead
                            value, at = value[:at - len(ends[end])] + value[at:], at - len(ends[end])
                            end = (end + 1) % len(ends)
                        else:
                            end = 0
                        put(ends[end])
                        ended = True
                    elif pressed == 4 and whole:
                        value, at, whole = "", 0, False
                    elif pressed == 4:
                        value, at = value[:max(0, at - 1)] + value[at:], max(0, at - 1)
                    else:
                        return value

    def busy(self, title, work, progress=None):
        """Run work(cancelled) in a thread. B cancels. Without progress, the page stays in view."""
        stop = threading.Event()
        box = {}

        def run():
            try:
                box["value"] = work(stop.is_set)
            except BaseException as exc:        # handed to the caller below
                box["error"] = exc
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        began, self.working = time.time(), True
        self.asked_at = began
        try:
            while thread.is_alive():
                if not progress:
                    self.draw_page(title)
                    self.scr.show()
                elif time.time() - began > 0.25:
                    x, y, w, h = self.panel(title, 140, "B " + ("stopping..." if stop.is_set() else "cancel"))
                    share, text = progress()
                    self.scr.text(x, y, self.fit(text or "Please wait...", 16, w - 40), 16, BAR_FG)
                    self.scr.spinner(x + w - 26, y - 2, 26, PANEL_HI, time.time())
                    if share is not None:
                        self.scr.round(x, y + 34, w, 8, 4, KEY)
                        self.scr.round(x, y + 34, max(8, w * share), 8, 4, PANEL_HI)
                    self.scr.show()
                if "b" in self.events(40):
                    stop.set()
                    if not progress:            # a page: no need to wait for the socket
                        raise net.Cancelled()
        except Quit:
            stop.set()
            thread.join(5)                      # let it remove its partial file
            raise
        finally:
            self.working = False
        if "error" in box:
            raise box["error"]
        return box.get("value")

    # ------------------------------------------------------------ pages
    OWN_CSS = """<style>
body{margin:0;padding:20px 22px 26px;box-sizing:border-box;min-height:99vh;font-family:sans-serif;background:linear-gradient(#173049,#101826 210px,#0d1119 420px) no-repeat #0d1119;color:#eef1f7}html{background:#0d1119}
h1{margin:0 0 14px;font-size:27px;letter-spacing:-1px}h1 span{color:#38b6ff;background:linear-gradient(#5cc6ff,#0f7fd6);-webkit-background-clip:text;-webkit-text-fill-color:transparent}h1 small{margin-left:9px;font-size:13px;letter-spacing:0;color:#8f9ab0}
h4{margin:24px 0 10px;font-size:15px;color:#b9c3d6}
a{color:#eef1f7;text-decoration:none}a.card:hover,.tiles a:hover,a.tile:hover{background:#2a3954;border-color:#4d7fae}.more a:hover{background:#3a4a6b}input[type=submit]:hover{background:#6fcbff}small{color:#8f9ab0;font-weight:normal;font-size:13px}
form{display:flex;gap:8px;margin:0}input[type=search]{flex:1;padding:11px 16px;border:1px solid #3d5672;border-radius:22px;font-size:16px;background:#1a2536;color:#eef1f7}input::placeholder{color:#8f9ab0}
input[type=submit]{padding:11px 20px;border:0;border-radius:22px;background:#38b6ff;color:#06202f;font-weight:bold;font-size:15px}
ul{list-style:none;margin:0;padding:0}li{margin:0 0 7px}
.card{display:flex;gap:12px;align-items:center;padding:10px 13px;background:#1d2536;border:1px solid #2b3650;border-radius:14px}
.card b{font-size:15px}.words{flex:1;min-width:0;line-height:1.35}
.icon{width:36px;height:36px;line-height:36px;border-radius:10px;text-align:center;font-weight:bold;font-size:17px;color:#fff}
.real{background:#fff}.real img{display:block;margin:0 auto;padding-top:6px}.big .real img{padding-top:7px;width:32px;height:32px}
.top{display:flex;justify-content:space-between;align-items:baseline}.top small{font-size:16px;font-weight:bold}
.big{background:#222d42;border-color:#3a4a6b}.big b{font-size:16px}.big .icon{width:46px;height:46px;line-height:46px;font-size:22px}
.bar{height:4px;margin-top:7px;border-radius:2px;background:#454f68}.bar div{height:4px;border-radius:2px;background:#38b6ff}
.two{display:grid;grid-template-columns:1fr 1fr;gap:9px}.two .card{padding:9px 10px}.two b{font-size:14px}
.tiles{display:grid;grid-template-columns:1fr 1fr 1fr 1fr 1fr;gap:9px}.tiles a{display:block;padding:13px 6px;background:#1d2536;border:1px solid #2b3650;border-radius:14px;text-align:center;font-size:14px;line-height:1.3}
.pin{margin-top:12px;border-color:#38b6ff}.tiles .icon{margin:0 auto 7px}.new{margin:0 0 16px;background:#12344a;border-color:#2b7fae}
.row{display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:10px}.tile{display:block;background:#1d2536;border:1px solid #2b3650;border-radius:14px;overflow:hidden}
.shot{height:82px;overflow:hidden;background:#fff;text-align:center;font-weight:bold;font-size:34px;line-height:82px;color:#fff}.shot img{display:block;width:100%}
.name{padding:7px 9px 8px;font-size:13px;line-height:1.3}.name b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;overflow:hidden}.name small{font-size:12px}
.wide .shot{width:150px;height:98px;line-height:98px;border-radius:8px}
.game{margin:0 0 9px;align-items:flex-start}.cover{width:120px;min-height:80px;border-radius:8px;overflow:hidden}.cover img{display:block}.game p{margin:5px 0 0;font-size:14px;line-height:1.35}.there{color:#7fd6a0}
.more{margin-top:20px;text-align:center}.more a{padding:8px 16px;margin:0 4px;border-radius:18px;background:#2b3349;font-size:14px}
</style>"""
    TINTS = ("#3b6fe0", "#c2456b", "#2f8f5b", "#8a55d7", "#c06a1f", "#23889c", "#a8433a", "#5b6fa8")

    def own_page(self, url):
        if url.partition("?")[0] == "about:listen":
            return Page(url, listen.page(self, url, self.tuned.get(url, (0, None))[1]))
        if url.startswith("about:report?"):
            return Page(url, self.report_html(url.partition("?")[2]))
        make = {"about:downloads": self.downloads_html, "about:history": self.history_html, "about:kept": self.kept_html, "about:homebrew": self.homebrew_html, "about:apps": self.apps_html}.get(url, self.home_html)
        return Page(url, make())

    @staticmethod
    def short(text, length):
        return html.escape(text if len(text) <= length else text[:length - 1].rstrip() + "\u2026")

    def icon(self, url):
        """The icon of a visited site, else a colored letter."""
        name, picture = history.site(url), self.icons.get(url)
        if picture:
            return '<div class="icon real"><img src="%s" width="24" height="24" alt=""></div>' % picture
        return '<div class="icon" style="background:%s">%s</div>' % (
            self.TINTS[sum(name.encode("utf-8")) % len(self.TINTS)], html.escape(name[:1].upper()))

    def card(self, visit, length, kind="", above="", below=""):
        return '<a class="card %s" href="%s">%s<div class="words">%s<b>%s</b><br><small>%s</small>%s</div></a>' % (
            kind, html.escape(visit["url"]), self.icon(visit["url"]), above, self.short(visit["title"], length),
            self.short(history.host(visit["url"]), 40), below)

    def shot(self, url):
        """The picture of a page, else a colored area with a letter."""
        name, picture = history.site(url), self.shots.get(url)
        if picture:
            return '<div class="shot"><img src="%s" width="%d" height="%d" alt=""></div>' % (picture, icons.Shots.W, icons.Shots.H)
        tint = self.TINTS[sum(name.encode("utf-8")) % len(self.TINTS)]
        return '<div class="shot" style="background:linear-gradient(135deg,%s,#1a2130)">%s</div>' % (tint, html.escape(name[:1].upper()))

    def tile(self, title, url):
        return '<a class="tile" href="%s">%s<div class="name"><b>%s</b><small>%s</small></div></a>' % (
            html.escape(url), self.shot(url), self.short(title, 40), self.short(history.host(url), 20))

    def take_shot(self):
        """A small picture of the page for the start page, once it is all there."""
        view, painter = self.view, self.painter
        if not view or view.shot or not self.shots.on or not painter or self.plain or view.data is not None or not view.url.startswith("http") \
                or not self.layout.ready or not self.layout.whole or not view.page or self.loading() or time.time() - self.times.get("began", 0) < 2 \
                or self.size() != self.layout.zoom or not painter.complete(view.scroll):
            return
        view.shot = True
        if not self.past.find(view.url):
            return
        width = min(self.scr.w, self.body * icons.Shots.W // icons.Shots.H)

        def draw():
            self.scr.fill(0, 0, self.scr.w, self.scr.h, (255, 255, 255))
            painter.draw(TOP, view.scroll, self.layout.height, self.layout.bars)
        got = self.scr.small(draw, (0, TOP, width, width * icons.Shots.H // icons.Shots.W), icons.Shots.W, icons.Shots.H)
        if got:
            self.shots.keep(view.url, got)

    def home_html(self):
        out = ["<title>Start page</title>", self.OWN_CSS,
               '<div class="top"><h1>Eddie<span>K</span>Browser</h1><small>%s</small></div>' % time.strftime("%H:%M")]
        if update.newer(self.data["latest"]):
            out.append('<a class="card new" href="about:update"><div class="words"><b>Version %s is here</b><br><small>'
                       "You have %s. Select this to update.</small></div></a>" % (
                           html.escape(self.data["latest"]), html.escape(update.current())))
        base, _, field = self.engine_url().partition("?")
        out.append('<form action="%s"><input type="search" name="%s" placeholder="Search or type an address">'
                   '<input type="submit" value="Search"></form>' % (html.escape(base), html.escape(field.rstrip("="))))
        for title, url in self.data["pinned"]:
            out.append('<a class="card big pin" href="%s">%s<div class="words"><b>%s</b><br><small>%s</small></div></a>' % (
                html.escape(url), self.icon(url), self.short(title, 60), self.short(history.host(url), 40)))
        jobs = self.downloads.active()
        if jobs:
            out.append('<h4>Downloading now</h4><a class="card big" href="about:downloads"><div class="words"><b>%s</b><br>'
                       "<small>Select to see how far, or to cancel</small></div></a>" % html.escape(
                           ", ".join(d.name for d in jobs[:3]) + (" and %d more" % (len(jobs) - 3) if len(jobs) > 3 else "")))
        visits = self.past.visits if self.data["history"] else []
        left = self.session.left if self.data["history"] else []
        if left:
            last, more = left[-1][-1], len(left) - 1
            out.append('<h4>Continue where you left off</h4><a class="card big wide" href="about:resume">%s<div class="words"><b>%s</b><br><small>%s%s</small></div></a>' % (
                self.shot(last["url"]), self.short(last["title"], 70), self.short(history.host(last["url"]), 40),
                " and %d more open page%s" % (more, "s" if more > 1 else "") if more else ""))
        elif visits:
            last, bar = visits[0], ""
            if last["place"] > 0.01:
                bar = '<div class="bar"><div style="width:%d%%"></div></div>' % max(3, last["place"] * 100)
            out.append('<h4>Continue where you left off</h4><a class="card big wide" href="%s">%s<div class="words"><b>%s</b><br><small>%s</small>%s</div></a>' % (
                html.escape(last["url"]), self.shot(last["url"]), self.short(last["title"], 70), self.short(history.host(last["url"]), 40), bar))
        recent, seen = [], {history.host(v["url"]) for v in visits[:1]}
        for fresh_site in (True, False):            # different sites first, then more pages of the same
            for v in visits[1:60]:
                name = history.host(v["url"])
                if len(recent) < 4 and v not in recent and (name not in seen or not fresh_site):
                    seen.add(name)
                    recent.append(v)
        if recent:
            out.append('<h4>Recently visited</h4><div class="row">%s</div>' % "".join(self.tile(v["title"], v["url"]) for v in recent))
        out.append('<a class="card" style="margin-top:14px" href="about:homebrew"><div class="icon" style="background:#2f8f5b">%d</div><div class="words"><b>Free games</b><br>'
                   "<small>Homebrew for Game Boy, GBA and NES, on the card with one press</small></div></a>" % len(homebrew.GAMES))
        out.append('<a class="card" style="margin-top:8px" href="about:apps"><div class="icon" style="background:#c06a1f">%d</div><div class="words"><b>Apps and ports</b><br>'
                   "<small>Readers, music players, games and more for the Ports menu</small></div></a>" % len(apps.APPS))
        out.append('<a class="card" style="margin-top:8px" href="about:listen"><div class="icon" style="background:#8a55d7">\u266a</div><div class="words"><b>Radio and podcasts</b><br>'
                   "<small>They go on playing while you browse</small></div></a>")
        if self.data["bookmarks"]:
            out.append('<h4>Bookmarks</h4><div class="tiles">%s</div>' % "".join(
                '<a href="%s">%s%s</a>' % (html.escape(u), self.icon(u), self.short(t, 26)) for t, u in self.data["bookmarks"]))
        elif not self.data["pinned"] and not visits:
            out.append("<p><small>Open a website and press Start to bookmark it or to pin it here.</small></p>")
        out.append('<div class="more"><a href="about:phone">Phone</a> <a href="about:history">History</a> <a href="about:downloads">Downloads</a>%s</div>' % (
            ' <a href="about:kept">Kept pages</a>' if self.shelf.all() else ""))
        return "".join(out)

    def kept_html(self):
        rows = ['<li><a class="card" href="about:kept?%d">%s<div class="words"><b>%s</b><br><small>%s, %s, %s</small></div></a></li>' % (
            number, self.icon(url), self.short(title or url, 64), self.short(history.host(url), 40), time.strftime("%d.%m.%Y", time.localtime(when)), net.human(size))
            for number, url, title, when, size in self.shelf.all()]
        return "<title>Kept pages</title>" + self.OWN_CSS + "<h1>Kept pages</h1><ul>%s</ul>%s" % ("".join(rows) or
            '<li class="card"><div class="words">Nothing yet. Open a website, press Start and choose "Keep this page offline".</div></li>',
            '<div class="more"><small>These open without Wi-Fi. X on one of them: delete it.</small></div>' if rows else "")

    # ------------------------------------------------------------ free games
    covers = None               # their pictures, once the page was opened

    def homebrew_html(self):
        if self.covers is None:
            self.covers = {name: "data:image/png;base64," + base64.b64encode(raw).decode("ascii") for name, raw in homebrew.covers().items()}
        out = ["<title>Free games</title>", self.OWN_CSS, "<h1>Free games</h1><p style=\"margin:0 0 12px\"><small>Made by hobbyists, who allow everybody to pass them on. "
               'A installs one, X tells more. The files come from <a href="https://hh.gbdev.io/"><u>Homebrew Hub</u></a>.</small></p><div class="more" style="margin:0">',
               " ".join('<a href="about:homebrew#%s">%s</a>' % (c, name.partition(" and ")[0]) for c, name in homebrew.CONSOLES), "</div>"]
        there = self.homebrew_there()
        for console, name in homebrew.CONSOLES:
            out.append('<h4 id="%s">%s</h4>' % (console, name))
            for g in homebrew.GAMES:
                if g.source == console:
                    picture = self.covers.get(g.name)
                    state = '<b class="there">On this card</b>' if g.name in there else "On its way" if self.homebrew_job(g) else net.human(g.size)
                    out.append('<a class="card game" href="about:homebrew?%s">%s<div class="words"><b>%s</b><br><small>%s, by %s</small><p>%s</p><small>%s \u00b7 %s</small></div></a>' % (
                        g.name, '<div class="cover"><img src="%s" width="120" alt=""></div>' % picture if picture else "", html.escape(g.title),
                        html.escape(g.kind), html.escape(g.author), html.escape(g.words), state, html.escape(g.license)))
        return "".join(out)

    def homebrew_folders(self, game):
        return games.folders(games.recognize(game.file), self.roots, games.ext(game.file))

    def homebrew_there(self):
        """name -> path of those that are on the card."""
        folders, out = {}, {}
        for g in homebrew.GAMES:
            kind = games.ext(g.file)
            if kind not in folders:
                folders[kind] = [(f, set(os.listdir(f))) for f in self.homebrew_folders(g)]
            for folder, names in folders[kind]:
                if g.file in names:
                    out.setdefault(g.name, os.path.join(folder, g.file))
        return out

    def install(self, name):
        """Bring one of the free games to its folder. No questions, unless it is there already or has no folder."""
        game = homebrew.find(name)
        if not game:
            return
        job, path = self.homebrew_job(game), self.homebrew_there().get(name)
        if not job and path:
            if self.menu(game.title, ["Keep it", "Move, rename or delete it..."], "It is in %s. Start it from the game list of the console." % os.path.dirname(path)) == 1:
                self.manage_game(path, False)
        else:
            if not job:
                folders = self.homebrew_folders(game)
                folder = folders[0] if folders else self.pick_folder(game.file)
                if not folder:
                    return
                path = self.free_path(folder, game.file)
                if not path:
                    return
                job = self.downloads.add(net.Result("file", game.url, source=game.url, data=None, referer="", name=game.file, size=game.size, sum=game.sum), path)
            if self.watch_download(job):
                self.finish_download(job, quiet=True)
        if self.view.url == "about:homebrew":
            self.list_downloads()

    def about_game(self, name):
        """What X says about one of the free games."""
        game = homebrew.find(name)
        if not game:
            return
        there = name in self.homebrew_there()
        options = [("On this card..." if there else "Download to this card", lambda: self.install(name))]
        if game.website:
            options.append(("Open its website", lambda: self.go(game.website)))
        pick = self.menu(game.title, [o[0] for o in options], "%s, by %s\n%s\nLicense: %s" % (game.kind, game.author, game.words, game.license),
                         signs=("gamepad" if there else "download", "arrow-up-right-from-square"))
        if pick is not None:
            options[pick][1]()

    # ------------------------------------------------------------ apps and ports
    def apps_html(self):
        out = ["<title>Apps and ports</title>", self.OWN_CSS, "<h1>Apps and ports</h1><p style=\"margin:0 0 12px\"><small>Programs that start from the Ports menu of the console. "
               'Press A on one to read more and to install it. They come from <a href="https://portmaster.games/"><u>PortMaster</u></a>.</small></p><div class="more" style="margin:0">',
               " ".join('<a href="about:apps#%s">%s</a>' % k for k in apps.KINDS + (("places", "More places"),)), "</div>"]
        there = self.ports_folder()
        for kind, name in apps.KINDS:
            out.append('<h4 id="%s">%s</h4>' % (kind, name))
            for a in apps.APPS:
                if a.kind == kind:
                    state = '<b class="there">On this card</b>' if self.app_there(a, there) else "On its way" if self.app_job(a) else net.human(a.size)
                    out.append('<a class="card game" href="about:apps?%s"><div class="words"><b>%s</b> <small>\u00b7 %s</small><p>%s</p></div></a>' % (
                        a.name, html.escape(a.title), state, html.escape(a.words)))
        out.append('<h4 id="places">More places</h4><p style="margin:0 0 10px"><small>Websites of others. A port that you download there is installed for you too.</small></p>')
        for title, url, words in apps.PLACES:
            out.append('<a class="card game" href="%s">%s<div class="words"><b>%s</b><br><small>%s</small><p>%s</p></div></a>' % (
                html.escape(url), self.icon(url), html.escape(title), html.escape(history.host(url)), html.escape(words)))
        return "".join(out)

    @staticmethod
    def app_there(app, folder):
        return bool(folder) and os.path.exists(os.path.join(folder, app.script))

    def app_job(self, app):
        """Its download or unpacking, if it is under way."""
        return next((d for d in self.downloads.active() if d.res.source == app.url), None) or next(
            (j for j in self.unpackings if j.active and j.name == app.file), None)

    def about_app(self, name):
        """What one of the apps is, and installing it."""
        app = apps.find(name)
        if not app:
            return
        there, job = self.ports_folder(), self.app_job(app)
        have = self.app_there(app, there)
        note = app.words + "\n" + ("It is on its way." if job else "It is on this card. Start it from the Ports menu of the console." if have else
                                   "%s. A port is a program that can do anything on this console. This one comes from PortMaster." % net.human(app.size))
        if not job and not have and not ports.master(there or os.path.join(self.roots[0], "ports")):
            note += "\nIt needs PortMaster, which is not on this console."
        options = [("Read more about it", lambda: self.go(app.website))]
        if have and not job:
            options = [("Ports on this card...", lambda: self.browse_ports(there))] + options + [("Install it again", lambda: self.install_app(app))]
        elif not job:
            options.insert(0, ("Install", lambda: self.install_app(app)))
        pick = self.menu(app.title, [o[0] for o in options], note)
        if pick is not None:
            options[pick][1]()
            if self.view.url == "about:apps":
                self.list_downloads()

    def install_app(self, app):
        """Download it, and unpack it into the ports folder. If the reader goes on browsing, so does that."""
        folder = self.inbox()
        path = os.path.join(folder, app.file)
        try:
            os.makedirs(folder, exist_ok=True)
            if os.path.exists(path) and apps.ours(path):        # came before, but was not unpacked
                new = self.settle(path)
                if new != path:
                    self.saved(new)
                return
            path = self.free_path(folder, app.file)
            if not path:
                return
            job = self.downloads.add(net.Result("file", app.url, source=app.url, data=None, referer="", name=app.file, size=app.size, sum=app.sum), path)
        except OSError as exc:                  # card full, read-only card...
            print("cannot save:", exc)
            self.message("Download failed", net.explain(exc))
            return
        if self.watch_download(job):
            self.finish_download(job)

    def homebrew_job(self, game):
        """Its download, if it is under way."""
        return next((d for d in self.downloads.active() if d.res.source == game.url), None)

    # ------------------------------------------------------------ pages kept on the card
    def keep_page(self):
        view, state = self.view, [0.0, "Getting what belongs to it"]
        page, painter = view.page, self.painter if not self.plain else None
        if painter:
            parts = painter.parts()
        else:
            def picture(url, top=view.url):
                return cache.get(url, engine.origin(top), "image/webp,image/png,image/jpeg,image/*;q=0.8", net.MAX_IMAGE, top, 15)
            parts = [(url, functools.partial(picture, url)) for url in sorted({i[1] for i in page.items if i[0] == "img" and i[1].startswith("http")})
                     ] if self.data["images"] else []
        try:
            missing = self.busy("Keeping the page", lambda cancelled: self.shelf.keep(
                view.url, page.title, page.html, page.base, page.js, parts, cancelled, lambda share: state.__setitem__(0, share)), lambda: state)
        except net.Cancelled:
            return
        except Exception as exc:                # card full, read-only card...
            print("cannot keep the page:", type(exc).__name__, exc)
            self.message("Could not keep the page", net.explain(exc))
            return
        self.toast = ("Kept, see the start page" if not missing else "Kept, without %d of its pictures or files" % missing, time.time() + 3)

    def open_kept(self, number, replace=False):
        """Show a page from the card."""
        try:
            pack = self.shelf.open(number)
            page = Page(pack.base, "" if pack.js else pack.html, js=pack.js)
            if pack.js:
                page.feed(pack.html)
                page.close()
                page.title = pack.title
        except Exception as exc:                # deleted, or the card is damaged
            print("cannot open the kept page:", type(exc).__name__, exc)
            self.message("Kept pages", "This page cannot be read any more.")
            return
        self.note_place()
        self.report_speed()
        self.stats, self.times = dict(net.STATS), {"began": time.time()}
        visit = Visit(pack.url)
        visit.page, visit.kept, visit.pack = page, number, pack
        if self.view and not replace:
            self.history.append(self.view)
            self.ahead = []
        self.toast = ("Kept on %s" % time.strftime("%d.%m.%Y", time.localtime(pack.time)), time.time() + 3)
        self.open_visit(visit)

    def drop_kept(self, number):
        if self.confirm("Kept pages", "Delete this page from the card?", "Delete", "Keep it"):
            self.shelf.remove(number)
            self.toast = ("Deleted", time.time() + 2)
            if self.view.url in ("about:kept", "about:home"):
                self.go(self.view.url, replace=True)

    def history_html(self):
        out, day = ["<title>History</title>", self.OWN_CSS, "<h1>History</h1>"], None
        today = int((time.time() - time.timezone) // 86400)
        for v in self.past.visits if self.data["history"] else ():
            ago = today - int((v["time"] - time.timezone) // 86400)
            name = "Today" if ago == 0 else "Yesterday" if ago == 1 else "Earlier"
            if name != day:
                out.append("<h4>%s</h4>" % name)
                day = name
            out.append('<div style="margin:0 0 7px">%s</div>' % self.card(v, 64))
        if day is None:
            out.append('<div class="card"><div class="words">%s</div></div>' % (
                "Nothing yet." if self.data["history"] else "The history is turned off, under Start &gt; Settings."))
        return "".join(out)

    def downloads_html(self):
        rows = []
        for job in reversed(self.downloads.all):
            if job.state == "done":             # in the list below
                continue
            bar, words = "", {"failed": ("Interrupted, %s so far. " % net.human(job.got) if job.kept else "Failed. ") + job.error + (" It tries again by itself." if job.due else ""), "cancelled": "Cancelled"}.get(job.state) or job.words()
            if job.active:
                bar = '<div class="bar"><div style="width:%d%%"></div></div>' % ((job.share() or 0) * 100)
            rows.append('<li><a class="card%s" href="about:download?%d"><div class="words"><b>%s</b><br><small>%s</small>%s</div></a></li>' % (
                " big" if job.active else "", job.number, html.escape(job.name), html.escape(words), bar))
        for job in reversed(self.unpackings):
            rows.append('<li><a class="card big" href="about:unpacking?%d"><div class="words"><b>%s</b><br><small>Unpacking in %s: %s</small>'
                        '<div class="bar"><div style="width:%d%%"></div></div></div></a></li>' % (
                            job.number, html.escape(job.name), html.escape(os.path.basename(job.folder)), html.escape(job.words()), (job.share() or 0) * 100))
        saved = self.data["downloads"]
        for n in range(len(saved) - 1, -1, -1):
            path, there = saved[n], os.path.exists(saved[n])
            if self.being_unpacked(path):
                continue
            words = '<div class="words"><b>%s</b><br><small>%s</small></div>' % (
                html.escape(os.path.basename(path)),
                html.escape(os.path.dirname(path) + ("" if there else "  (moved or deleted)")))
            if there and self.unplaced(path):
                rows.append('<li><a class="card new" href="about:unpack?%d">%s<small>Unpack or move</small></a></li>' % (n, words))
            else:
                rows.append('<li class="card">%s</li>' % words)
        ready = len(self.waiting_files())
        first = '<a class="card new" href="about:sort"><div class="words"><b>Put %s</b><br><small>Unpacks them too</small></div></a>' % (
            "%d games in their folders" % ready if ready > 1 else "the game in its folder") if ready else ""
        return "<title>Downloads</title>" + self.OWN_CSS + "<h1>Downloads</h1>%s<ul>%s</ul>%s" % (
            first, "".join(rows) or '<li class="card"><div class="words">Nothing yet.</div></li>',
            '<div class="more"><a href="about:games">Games on this card</a></div>')

    def go(self, url, data=None, referer=None, hint=None, replace=False, frame=False):
        """Load an address; downloads go to the save dialog instead. frame: a page embedded it, maybe just to show a film."""
        old = self.view.url if self.view else ""
        if data is None and "#" in url and not replace and self.view and self.view.page:
            bare, _, name = url.partition("#")
            if bare == old.partition("#")[0]:
                self.jump(name)
                return
        if url == "about:update":
            self.update()
            return
        if url.startswith("about:report-gone?"):
            self.drop_report(url.partition("?")[2])
            return
        if url == "about:phone":
            self.from_phone()
            return
        if url == "about:resume":
            self.resume()
            return
        if url.startswith("about:kept?"):
            if url[11:].isdigit():
                self.open_kept(int(url[11:]), replace)
            return
        if url.startswith("about:homebrew?"):
            self.install(url.partition("?")[2])
            return
        if url.startswith("about:apps?"):
            self.about_app(url.partition("?")[2])
            return
        if url.startswith("about:listen?"):
            url = self.tune(url)
            if not url:
                return
        if url in ("about:sort", "about:games"):
            self.sort_downloads() if url == "about:sort" else self.browse_games()
            return
        if url.startswith(("about:download?", "about:unpack?", "about:unpacking?")):
            what, _, n = url.partition("?")
            if n.isdigit():
                {"about:download": self.manage_download, "about:unpack": self.unpack_later, "about:unpacking": self.manage_unpacking}[what](int(n))
            return
        asked = tube.wants(url) if data is None else None
        if asked and asked[0] in ("film", "follow", "later"):
            if asked[0] == "film":
                self.watch_tube(asked[1])
            elif self.view and self.ours():         # not from a link on some website
                self.keep_tube("channels" if asked[0] == "follow" else "later", asked[1])
            return
        self.note_place()                       # before the start page lists it
        visit = Visit(url, data, referer)
        self.report_speed()
        self.stats = dict(net.STATS)
        self.times = {"began": time.time()}
        for _ in range(4):                      # meta refresh, bounded
            if url.startswith("about:"):
                visit.page = self.own_page(url)
                break
            if asked:
                visit.page = self.tube_page(url)
                if not visit.page:
                    return
                break
            try:
                def work(cancelled, url=url, data=data):
                    res = net.fetch(url, data, referer, hint, cancelled)
                    if res.kind == "html":
                        runs = self.scripts_on(res.url) and engine.available()
                        res.page = Page(res.url, res.text, scripts=runs and res.script and engine.wanted(res.text))
                    return res
                res = self.busy("Loading " + urllib.parse.urlsplit(url).netloc, work)
            except net.Cancelled:
                return
            except Exception as exc:            # any site can fail in any way
                print("load failed:", type(exc).__name__, exc)
                number = self.shelf.find(url) if data is None else None
                if number is not None:
                    if self.menu("Could not open the page", ["Open the one kept on the card", "Back"], net.explain(exc)) == 0:
                        self.open_kept(number, replace)
                    return
                self.message("Could not open the page", net.explain(exc))
                return
            if res.kind == "file":
                self.save(res)
                return
            if tube.wants(res.url):             # a short address, or a click that is counted
                self.go(res.url, referer=referer, replace=replace)
                return
            visit.url = res.url
            if "#" in url and "#" not in res.url:
                visit.url += "#" + url.partition("#")[2]
            if res.kind == "image":
                visit.page = Page(res.url)
                visit.page.title = os.path.basename(urllib.parse.urlsplit(res.url).path)
                visit.page.items = [("img", res.url, visit.page.title, 0, 0, None)]
                visit.raw = res.raw
                break
            film = film_in(res.page, res.text) if frame else None
            if film:
                self.watch(film, res.url)
                return
            self.keep_answer(res.url)
            if self.turned_away(res.url) or self.kept_out(res):
                return
            visit.page = res.page
            visit.source = res.text if res.script and engine.wanted(res.text) else None
            if res.page.refresh and res.page.refresh != url:
                url, data, referer = res.page.refresh, None, res.url
                continue
            break
        if self.view and not replace:
            self.history.append(self.view)
            self.ahead = []
            for stale in self.history[:-8]:     # reloaded if you go back that far
                if stale.data is None:
                    stale.page = stale.source = None
        if "#" in visit.url:
            visit.goal = visit.url.partition("#")[2]
        elif data is None and (referer or "").startswith("about:"):
            known = self.past.find(visit.url)
            if known and known["place"] > 0.01:
                visit.goal = known["place"]         # a share of the page, see reach()
                self.toast = ("Back where you left off", time.time() + 1.8)
        self.open_visit(visit)
        if visit.data is None and visit.url.startswith("http") and not getattr(visit, "raw", None):
            self.past.visit(visit.url, visit.page.title)
            self.icons.learn(visit.url, visit.page.html)
            visit.known = visit.url
            self.noted = min(self.noted, time.time() - 13)      # write down soon that it is open

    def note_place(self):
        """Remember how far the page on the screen was read."""
        view, self.noted = self.view, time.time()
        if not view or not view.page or not getattr(view, "known", None):
            return
        if view.goal is None and (self.plain or self.layout.ready and self.layout.whole):
            if view.url != view.known and not view.url.startswith(view.known + "#") and view.url.startswith("http"):
                self.past.visit(view.url.partition("#")[0], view.page.title)    # scripts moved on to another address
                view.known = view.url.partition("#")[0]
            room = self.layout.height - self.body
            self.past.note(view.known, view.page.title, view.scroll / float(room) if room > 0 else 0)

    def note_open(self):
        """Remember which pages are open, for after a restart or an empty battery."""
        def steps(visits):
            out = []
            for v in visits:
                if v.url.startswith(("http://", "https://")) and len(v.url) <= 2000 and v.data is None \
                        and not v.private and not getattr(v, "reading", False):
                    place = v.goal if type(v.goal) is int else v.scroll
                    title = (v.page.title if v.page else getattr(v, "title", "")) or v.url
                    out.append({"url": v.url, "title": title.strip()[:200], "place": max(0, int(place))})
            return out
        if self.view:
            self.session.save([steps(visits + [view]) for visits, view in self.others + [[self.history, self.view]]])

    def resume(self):
        """Open the pages of last time again. Only the one that was on the screen loads now."""
        def visit(step):
            v = Visit(step["url"])
            v.title, v.scroll = step["title"], step["place"]
            return v
        pages = [[visit(step) for step in steps] for steps in self.session.left]
        if not pages:
            self.go("about:home", replace=True)
            return
        shown, before = self.view, self.history
        self.history = pages[-1][:-1]
        self.reopen(pages[-1][-1])
        if self.view is shown:                  # it did not load; they are still there for another try
            self.history = before
            return
        self.session.left = []
        self.others = ([[p[:-1], p[-1]] for p in pages[:-1]] + self.others)[-(MAX_OPEN - 1):]
        self.note_open()
        if self.others:
            self.toast = ("%d pages are open, see the menu" % (len(self.others) + 1), time.time() + 2.5)

    def reach(self, goal):
        """Go to a #name, a number of pixels, or a share of the page."""
        if isinstance(goal, str):
            self.jump(goal)
        elif isinstance(goal, float):
            self.scroll_to(goal * (self.layout.height - self.body))
        elif goal:
            self.scroll_to(goal)

    def keep_answer(self, url):
        """Google asks about cookies before the first search. Once answered, it need not ask every time."""
        if urllib.parse.urlsplit(url).hostname != "www.google.com" or not self.data["history"]:
            return
        found = re.search(r"(?:^|; )SOCS=([\w.-]{1,300})(?:;|$)", net.page_cookies(GOOGLE))
        # CAA...: not answered yet; CAES...: answered
        if found and found.group(1).startswith("CAES") and found.group(1) != self.data["google"]:
            self.data["google"] = found.group(1)
            self.save_data()

    def turned_away(self, url):
        """Google asks for its robot check. Offer the same search elsewhere. True if taken."""
        parts = urllib.parse.urlsplit(url)
        if not re.search(r"(^|\.)google\.[a-z.]{2,6}$", parts.hostname or "") or not parts.path.startswith("/sorry"):
            return False
        asked = urllib.parse.parse_qs(parts.query).get("continue", [""])[0]
        words = urllib.parse.parse_qs(urllib.parse.urlsplit(asked).query).get("q", [""])[0].strip()
        name = self.data["engine"] if self.data["engine"] != "Google" else ENGINES[0][0]
        always = bool(words) and self.data["elsewhere"]
        if not always:
            options = [("Search with " + name) if words else "Open " + name] + ["Always do that"] * bool(words) + ["Show Google's check"]
            pick = self.menu("Google asks for a check", options,
                             "Google wants to know that you are not a robot. You can complete its check, or search elsewhere. "
                             "It may also turn this browser away." + ("\nYour search: " + words if words else ""))
            if pick is None or pick == len(options) - 1:
                return False
            if pick == 1:
                self.data["elsewhere"] = True
                self.save_data()
        self.go(dict(ENGINES).get(name, ENGINES[0][1]) + urllib.parse.quote_plus(words))
        if always:
            self.toast = ("Google turned this away. These results are from %s." % name, time.time() + 4)
        return True

    kept_outs = {}              # host -> how often in a row it answered with a check instead of the page

    def kept_out(self, res):
        """Cloudflare puts a check before some sites. It shows, and the reader completes it, but it may still come again. True if they leave."""
        host = urllib.parse.urlsplit(res.url).hostname
        if not getattr(res, "check", False):
            self.kept_outs.pop(host, None)
            return False
        if not (self.scripts_on(res.url) and engine.available() and self.data["styled"]):
            self.message("This site asks for a check", "%s wants to know that you are human first. That needs JavaScript and Page style, under Start > Settings." % host)
            return False
        times = self.kept_outs[host] = self.kept_outs.get(host, 0) + 1
        if times < 4:
            return False
        del self.kept_outs[host]
        return self.menu("%s does not let this browser in" % host, ["Back", "Try the check once more"],
                         "Its check came again after it was done, so Cloudflare does not accept this browser here. Open the site on a phone or computer instead.") != 1

    def open_visit(self, visit):
        self.note_place()
        self.past.save()
        self.generation += 1
        self.finding = None
        self.turning = (0, 0)
        self.times.setdefault("page", time.time())
        self.leave_engine(visit)
        self.stop_painter()
        self.told = [0, 0, 0.0]
        for item in self.images.values():
            if item:
                sdl.DestroyTexture(item[0])
        self.images.clear()
        self.asked.clear()
        self.view, self.drift, self.appeared = visit, 0.0, 0
        if getattr(visit, "raw", None):
            self.images[visit.page.items[0][1]] = self.scr.image(visit.raw) or False
        if self.data["styled"] and styled.command() and not getattr(visit, "raw", None):
            try:
                self.painter = styled.Painter(visit.url, self.scr, self.body, self.data["images"],
                                              self.data["motion"], self.data["fonts"], self.data["dark"], visit.pack if visit.kept is not None else None)
                if visit.goal is None and visit.scroll:
                    visit.goal = visit.scroll
                self.plain = False
                self.layout = styled.StyledLayout(visit.page, 0, [], {}, ready=False)    # until it is ready
                self.laid_out = None
                visit.focus = None
                self.painter.load(visit.page, self.size(), visit.page.scripts or visit.page.js, whole=visit.goal is not None)
            except OSError as exc:
                print("cannot start the page renderer:", exc)
                self.painter = None
        if not self.painter:
            self.show_plain()
        if visit.url.startswith("about:listen") or self.is_tube(visit.url) or any(isinstance(t, Link) and t.video for t in visit.page.targets):
            video.warm()                        # a film or a station will follow
        if self.comes_back(visit):
            self.engine, self.music = self.music.eng, None
            self.engine.embedded = visit.embedded
            visit.url = self.engine.url
        elif visit.source and self.scripts_on(visit.url) and engine.available():
            try:
                k = 16.0 / self.size()
                self.engine = engine.Engine(visit.url, visit.source, (int(self.scr.w * k), int(self.body * k)),
                                            self.data["ads"], self.data["dark"], live.Family)
                self.engine.embedded = visit.embedded
            except OSError as exc:
                print("cannot start JavaScript:", exc)

    # ------------------------------------------------------------ styling
    def stop_painter(self):
        if self.painter:
            self.painter.stop()
        self.painter = self.queued = None

    def show_plain(self):
        self.plain, self.laid_out = True, None
        self.relayout()
        goal, self.view.goal = self.view.goal, None
        self.reach(goal)

    def collect_painter(self):
        """Take over what the renderer finished. True if the screen changed."""
        p, view = self.painter, self.view
        if not p:
            return False
        if not p.alive:                         # crashed: carry on without it
            self.stop_painter()
            if not self.plain:
                self.show_plain()
            return True
        if self.queued and not p.sent and time.time() - self.styled_at > self.pause(p.took):
            page, self.queued = self.queued, None
            size, before = len(page.html), self.turning[0]
            self.turning = (size, self.turning[1] + 1 if self.calm() and abs(size - before) < 600 else 0)
            p.load(page, self.size(), page.scripts or page.js)
        if p.sent and not self.plain and not self.layout.ready and time.time() - p.sent > PATIENCE:
            goal = view.goal
            self.show_plain()
            view.goal = goal
            return True
        changed = p.collect() | self.collect_found()
        new = p.newest()
        if not new:
            return changed
        self.times.setdefault("styled", time.time())
        old, was_plain = self.layout, self.plain
        if new.serial != getattr(old, "serial", None):     # pictures that came do not put off the next version
            self.styled_at = time.time()
        focus = old.targets[view.focus][0] if view.focus is not None else None
        # Keep something the reader can see where it is, while things above it grow.
        mark = None
        if not was_plain:
            panel = self.tall_foot()
            shown = [n for n in range(len(old.targets)) if self.on_screen(n) and not (panel and self.inside(n, panel))]
            pick = view.focus if view.focus in shown else shown[0] if shown else None
            if pick is not None and view.scroll:
                mark = (old.targets[pick][0], old.targets[pick][1][0].y - view.scroll)
        share = view.scroll / float(max(1, old.height))
        if not was_plain and old.ready and old.zoom != new.zoom:
            p.zoomed(view.scroll, new.zoom / float(old.zoom))
        if not was_plain and not old.ready:
            self.appeared, self.awaited = -1, time.time()
        view.page, view.focus = new.page, None
        self.layout, self.plain = new, False
        if focus is not None:
            view.focus = self.find_target(focus)
        elif self.refocus:
            view.focus = next((n for n, (t, _) in enumerate(new.targets) if isinstance(t, Link) and t.url == self.refocus), None)
        self.refocus = None
        if view.goal is not None:
            goal, view.goal = view.goal, None
            self.reach(goal)
        elif was_plain:
            self.scroll_to(share * new.height)
        else:
            n = self.find_target(mark[0]) if mark else None
            self.scroll_to(new.targets[n][1][0].y - mark[1] if n is not None else
                           view.scroll if old.zoom == new.zoom else share * new.height)
        if self.slid and not p.sliding:
            self.after_slide()
        if self.finding:
            p.find(self.finding[0])
        if not was_plain and not old.whole:             # it was laid out from its source once more
            for f in new.page.targets:
                f.sent = False
        if new.page is not old.page:
            for f in new.page.targets:
                if f.inner:                             # these stay the same from page to page
                    f.sent = False
        for f in new.page.targets:          # what the reader typed or ticked, but not what the page itself says
            if isinstance(f, Field) and (f.checked != f.was_checked if f.kind in ("checkbox", "radio") else
                                         f.value != f.default and f.kind not in ("submit", "button", "image")) and not getattr(f, "sent", False):
                f.sent = True
                p.set_field(f, new.page)
        self.tell_place(new)
        if self.steering():
            self.aim()                          # something else may be there now
        return True

    # ------------------------------------------------------------ embedded pages, see frames.py
    def collect_frames(self):
        """Ask for the small pages that this one embeds, once it is there, and put them in their places."""
        view, p = self.view, self.painter
        if not p or self.plain or not self.layout.ready or not self.layout.whole or p.sent or self.queued or not view.url.startswith("http") \
                or getattr(view, "reading", False) or view.kept is not None or view.page is not self.layout.page:
            return False
        if view.embedded is None:
            view.embedded, view.frames, view.arrived = {}, {}, queue.Queue()
        elif self.framed is self.layout and view.arrived.empty():
            return False
        self.framed = self.layout                   # looked through
        while not view.arrived.empty():
            url, inside = view.arrived.get()
            view.frames[url] = inside
        for target in view.page.targets if len(view.frames) < frames.MOST else ():
            if isinstance(target, Link) and target.frame and not target.inner and target.url not in view.frames and len(view.frames) < frames.MOST and frames.fits(target, view.url):
                def work(url=target.url, top=view.url, answer=view.arrived):
                    inside = None
                    try:
                        inside = frames.load(url, top)
                    except Exception as exc:        # it stays a box to open
                        print("embedded page:", type(exc).__name__, exc)
                    answer.put((url, inside))
                view.frames[target.url] = work
                threading.Thread(target=work, daemon=True).start()
        if any(callable(v) for v in view.frames.values()):
            return False
        new = {}
        for target, rects in self.layout.targets:       # nothing above the reader grows
            if isinstance(target, Link) and target.frame and view.frames.get(target.url) and target.url not in view.embedded \
                    and rects[0].y + rects[0].h > view.scroll:
                new[target.url] = view.frames[target.url]
        if not new:
            return False
        view.embedded = dict(view.embedded, **new)
        if self.engine:
            self.engine.embedded = view.embedded
        self.replace_page(view.page.again(self.engine.inside() if self.engine else view.embedded))
        return True

    framed = None
    styled_at = asked_at = 0
    stats, times = {}, {}       # of the page on the screen

    def find_target(self, wanted):
        """The same link or field in the current layout, or None."""
        def key(t):
            return (t.jsid, t.owner) if t.jsid else (0, t.url if isinstance(t, Link) else t.name)
        loose = None
        for n, (target, _) in enumerate(self.layout.targets):
            if target is wanted:
                return n
            if loose is None and (key(target) == key(wanted) or not wanted.jsid and key(wanted)[1] and
                                  getattr(target, "url", None) == getattr(wanted, "url", 0)):
                loose = n
        return loose

    def show_field(self, f):
        """A field's value changed."""
        if self.plain:
            self.relayout()
        else:
            f.sent = True
            self.painter.set_field(f, self.view.page)

    # ------------------------------------------------------------ JavaScript
    def stop_engine(self):
        if self.engine:
            self.engine.stop()
            self.engine = None

    # ------------------------------------------------------------ music, radio and podcasts
    def leave_engine(self, visit):
        """Another page comes, or the same one anew. Scripts end with their page, unless they play music."""
        eng, left = self.engine, self.view
        if eng and eng.alive and self.data["onward"] and eng.sounds.music() and (visit is left or visit.url.partition("#")[0] != eng.url.partition("#")[0]):
            self.engine = None
            self.change_music(listen.Away(eng, left))
            self.music.leave()
            if visit is not left:
                self.toast = ("The music goes on. The note at the top pauses it.", time.time() + 3)
            return
        self.stop_engine()

    def comes_back(self, visit):
        """Is this the page whose music plays? Then it goes on with the scripts it has."""
        music = self.music
        if not isinstance(music, listen.Away) or not music.eng.alive or visit.data is not None or visit.kept is not None or getattr(visit, "reading", False) \
                or not self.scripts_on(visit.url) or visit is not music.visit and visit.url.partition("#")[0] != music.eng.url.partition("#")[0]:
            return False
        music.come_back()
        return True

    def change_music(self, music):
        """One thing plays at a time."""
        old, self.music = self.music, music
        if old:
            old.stop()

    def heard(self):
        """What the bar shows: the music of the page on the screen, or what plays besides; or None."""
        if self.engine and self.engine.sounds.music():
            return listen.Away(self.engine, self.view)
        return self.music

    def collect_music(self):
        music, eng = self.music, self.engine
        if music and music.playing and eng and eng.sounds.music(sure=True):     # the page on the screen begins to play
            if isinstance(music, listen.Own):
                music.pause()
            else:
                self.change_music(None)
        if self.music and not self.music.tick():
            self.change_music(None)
        now = self.heard()
        shown, self.sounding = self.sounding, now and (now.title, now.playing)
        return shown != self.sounding

    sounding = None             # what the bar says about it

    def hush(self):
        """A video needs the speaker."""
        if self.engine:
            self.engine.sounds.hush()
        if self.music and self.music.playing:
            self.music.pause()

    def tune(self, url):
        """An address below about:listen. Returns the one of the page to show, or None if there is none."""
        what = listen.asked(url)
        if "play" in what:
            self.listen_to(self.sound_of(what["play"]))
            return None
        if "follow" in what:
            self.follow(next((found for _, found in self.tuned.values() if isinstance(found, dict) and found["feed"] == what["follow"]), None))
            return None
        words = what.get("shows", "")
        if re.match(r"(https?://)?[\w-]+(\.[\w-]+)+(:\d+)?/\S*$", words) or words.startswith(("http://", "https://")):      # the address of a feed
            url = listen.link(feed=words if "://" in words else "https://" + words)
        if time.time() - self.tuned.get(url, (0, None))[0] < listen.FRESH:
            return url
        try:
            found = self.busy("Asking for podcasts" if "feed" in listen.asked(url) or words else "Looking for stations", lambda cancelled: listen.fetch(url, cancelled))
        except net.Cancelled:
            return None
        except Exception as exc:                # the network, or what came back
            print("radio and podcasts:", type(exc).__name__, exc)
            self.message("Radio and podcasts", net.explain(exc) + ("\nYou can also type the address of a podcast's feed there." if "shows" in listen.asked(url) else ""))
            return None
        if found is None:
            return "about:listen"
        self.tuned.pop(url, None)
        self.tuned[url] = (time.time(), found)
        for old in list(self.tuned)[:-12]:
            del self.tuned[old]
        return url

    def sound_of(self, number):
        """The station or episode with this id, from what was shown."""
        lists = [found["episodes"] if isinstance(found, dict) else found for _, found in reversed(list(self.tuned.values()))]
        return next((s for sounds in lists + [self.tuner.stations, [self.tuner.last] if self.tuner.last else []] for s in sounds if s.get("id") == number), None)

    def listen_to(self, item, anew=False):
        """Play a station or an episode."""
        now = self.music
        if not item:
            return
        if isinstance(now, listen.Own) and now.item["id"] == item["id"] and not now.over and not anew:
            self.music_menu()
            return
        try:
            self.get_ffmpeg("Needed once, to play music")
        except net.Cancelled:
            return
        except Exception as exc:
            print("no player:", type(exc).__name__, exc)
            self.message("Music needs ffmpeg", str(exc) if isinstance(exc, video.CannotInstall) else net.explain(exc))
            return
        if self.engine:
            self.engine.sounds.hush()
        self.change_music(None)                 # first: it gives the speaker back, and notes how far it was
        if anew:
            self.tuner.heard.pop(item["id"], None)
        self.music = listen.Own(item, self.tuner)
        self.music.remember()
        self.toast = (self.fit(item["title"], 15, self.scr.w - 120), time.time() + 2.5)

    def follow(self, found, what="podcasts"):
        """Keep a podcast or a station, or not any more."""
        if found:
            kept = self.tuner.toggle(what, found)
            self.toast = (("Added to my " if kept else "Removed from my ") + what, time.time() + 2)
            self.list_sounds()

    def list_sounds(self):
        """Show the list again that is on the screen; something in it changed."""
        if self.view.url.partition("?")[0] == "about:listen":
            place = self.view.scroll
            self.view.page = None
            self.view.goal, self.view.page = place, self.own_page(self.view.url)
            self.open_visit(self.view)

    def music_menu(self):
        """The buttons of what plays. Stays open, so that they can be used several times."""
        now, at = self.heard(), 0
        while now:
            mine = isinstance(now, listen.Own)
            options = ["Pause" if now.playing else "Play"] + now.buttons()
            if mine and now.live:
                options.append("Remove from my stations" if self.tuner.has("stations", now.item["id"]) else "Add to my stations")
            if not mine and now.eng is not self.engine:
                options.append("Open its page")
            if now is self.music:
                options.append("Stop")
            pick = self.menu(self.fit(now.title, 18, min(self.scr.w - 24, 600) - 60), options, "\n".join(t for t in (now.by, now.state()) if t), start=min(at, len(options) - 1),
                             signs=[self.sign(o) for o in options])
            if pick is None or now is self.music and isinstance(now, listen.Own) and now.over:
                return
            at, name = pick, options[pick]
            if name == "Pause":
                now.pause()
            elif name == "Play":
                if self.engine and now is self.music:
                    self.engine.sounds.hush()
                now.play()
            elif name == "Stop":
                if now is self.music:
                    self.change_music(None)
                return
            elif name == "Open its page":
                self.go(now.eng.url)
                return
            elif name.endswith("my stations"):
                self.follow(now.item, "stations")
            else:
                now.press(name)

    def sound_menu(self, url):
        """What X offers for a station, an episode or a podcast. False if it is none of these."""
        what = listen.asked(url) if url.startswith("about:listen?") else {}
        item, feed = self.sound_of(what.get("play")), what.get("feed")
        if item:
            live, share = item["kind"] == "station", self.tuner.place(item)[1]
            options = [("Play" if live or not share else "Play on", lambda: self.listen_to(item))]
            if share:
                options.append(("From the beginning", lambda: self.listen_to(item, anew=True)))
            if live:
                options.append(("Remove from my stations" if self.tuner.has("stations", item["id"]) else "Add to my stations", lambda: self.follow(item, "stations")))
                if item["site"]:
                    options.append(("Open its website", lambda: self.go(item["site"])))
            else:
                options.append(("Download it", lambda: self.go(item["url"], hint=net.safe_name(item["title"].replace("/", "-") + (os.path.splitext(urllib.parse.urlsplit(item["url"]).path)[1] or ".mp3")))))
                if item["feed"] and listen.asked(self.view.url).get("feed") != item["feed"]:
                    options.append(("More of this podcast", lambda: self.go(listen.link(feed=item["feed"]))))
            title, note = item["title"], item["by"] if live else item["about"]
        elif feed:
            known = [p for p in self.tuner.podcasts if p["feed"] == feed] + [p for _, found in self.tuned.values() if isinstance(found, list) for p in found if p.get("feed") == feed and "url" not in p]
            if not known:
                return False
            options = [("Open", lambda: self.go(url)), ("Remove from my podcasts" if self.tuner.has("podcasts", feed) else "Add to my podcasts", lambda: self.follow(known[0]))]
            title, note = known[0]["title"], known[0]["by"]
        else:
            return False
        pick = self.menu(self.fit(title, 18, min(self.scr.w - 24, 600) - 60), [o[0] for o in options], note, signs=[self.sign(o[0]) for o in options])
        if pick is not None:
            options[pick][1]()
        return True

    def collect_engine(self):
        """Apply what the page's scripts did. True if the screen changed."""
        eng, newest, changed = self.engine, None, False
        while eng and eng is self.engine:
            try:
                kind, m = eng.events.get_nowait()
            except queue.Empty:
                break
            changed = True
            if kind == "dom":
                newest = m
                continue
            if newest:
                self.replace_page(newest)
                newest = None
            if kind == "url":
                self.view.url = m["url"]
                if m.get("push"):
                    eng.depth += 1
                if m.get("jump"):
                    self.jump(m["url"].partition("#")[2])
            elif kind == "nav":
                self.script_navigates(eng, m)
            elif kind == "scroll":
                if time.time() - self.acted < 5 and self.layout.measured:
                    self.view.focus = None
                    self.scroll_to(m * self.layout.measured[0])
            elif kind == "back":
                if time.time() - self.acted < 5:
                    self.back(skip_engine=True)
            elif kind == "choose":
                if time.time() - self.acted < 8:
                    self.choosing = (eng, m)    # see wanted_files
            elif kind == "player":
                self.unheard = eng              # see get_player
            elif kind == "dialog":
                self.script_dialog(eng, m)
            elif kind == "loaded":
                self.times.setdefault("scripts", time.time())
            elif kind == "dead":
                self.engine = None
                if m.get("killed"):
                    self.toast = ("The scripts of this page were stopped: too little memory", time.time() + 5)
        if newest and eng is self.engine or newest and self.engine is None:
            self.replace_page(newest)
        if eng and eng is self.engine and eng.family.collect():        # a frame looks different
            page = self.queued or self.view.page
            if page.js and "data-live=" in page.html:
                self.replace_page(page.again(eng.inside()))
                changed = True
        return changed

    def tell_place(self, layout=None):
        """Tell the page's scripts where things are: after a layout, and when scrolling pauses."""
        eng, view, now = self.engine, self.view, time.time()
        if not eng or self.plain or not self.layout.measured:
            return
        zoom, width, height, total, boxes = self.layout.measured
        if layout:
            if layout.page.js:
                if layout.page.live:
                    boxes = eng.family.measured(layout, boxes)
                eng.post({"t": "boxes", "n": layout.page.serial, "y": view.scroll / zoom, "w": width, "h": height, "page": total,
                          "b": [[n] + [round(v, 1) if isinstance(v, float) else v for v in box] for n, *box in boxes]})
                self.told = [view.scroll, view.scroll, now]
        elif view.scroll != self.told[1]:
            self.told[1:] = view.scroll, now
        elif self.told[0] != view.scroll and now - self.told[2] > 0.15:
            self.told[0] = view.scroll
            eng.post({"t": "scroll", "y": view.scroll / zoom})

    told = [0, 0, 0.0]          # the place scripts know, the last one seen, and since when

    def replace_page(self, page):
        """New content from the scripts; stay where the reader is."""
        view = self.view
        if not page.items and view.page.items:
            return                              # still building: keep the plain version
        if self.painter:
            self.queued = page
            if not self.plain:
                return                          # swapped in when it is ready
        focus = self.layout.targets[view.focus][0] if view.focus is not None else None
        view.page = page
        view.focus = None
        self.laid_out = None
        self.relayout()
        if focus is not None:
            view.focus = self.find_target(focus)
        if self.steering():
            self.aim()                          # something else may be under the pointer now

    def script_navigates(self, eng, m):
        """location = ..., form.submit(), or a clicked link the page let through."""
        url = clean_url(str(m.get("url")))
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            return
        user = time.time() - self.acted < 8 and self.auto == 0
        self.auto += 1
        post = m.get("post")
        # A check that is through sends the page's form by itself.
        checked = eng.family and eng.family.frames and engine.same_site(url, self.view.url)
        if not user and (post is not None and not checked or self.auto > 4 or
                         engine.private(url) and not engine.private(self.view.url)):
            print("js: ignored navigation to", url)
            return
        hint = m.get("download")
        self.waiting = False
        try:
            data = None if post is None else eng.body(post)
        except (OSError, ValueError, KeyError, TypeError, net.FetchError) as exc:
            self.message("Not sent", net.explain(exc))
            return
        if data is not None and re.match(r"multipart/form-data; boundary=[\w-]{1,70}\Z", str(m.get("type"))):
            data = net.Upload(data)
            data.type = str(m["type"])
        self.go(url, data, referer=self.view.url,
                hint=None if hint is None else (str(hint) or net.safe_name(urllib.parse.urlsplit(url).path)),
                replace=bool(m.get("replace")) or not user)

    def script_dialog(self, eng, m):
        self.auto += 1
        self.waiting = False
        value, asked = None, time.time()
        if self.auto <= 3:
            host = urllib.parse.urlsplit(self.view.url).hostname
            text, off = str(m.get("text"))[:600], "Turn off this site's scripts"
            if m.get("kind") == "prompt":
                value = self.keyboard(text or "%s asks" % host, str(m.get("value") or ""))
            else:
                asks = m.get("kind") == "confirm"
                options = ["OK", "Cancel", off] if asks else ["OK", off]
                pick = self.menu("%s %s" % (host, "asks" if asks else "says"), options, text)
                if pick == len(options) - 1:
                    self.toggle_scripts()
                    return
                value = pick == 0 if asks else None
        if "began" in self.times and "scripts" not in self.times:
            self.times["asked"] = self.times.get("asked", 0) + time.time() - asked      # nobody worked meanwhile
        eng.post({"id": m["id"], "value": value})

    def tell_page(self, message, fallback=None, owner=None):
        """Pass a user action to the scripts and wait briefly for the result. owner: of the frame it is in, see live.py"""
        self.waiting = True
        try:
            self._tell_page(owner or self.engine, message, fallback)
        finally:
            self.waiting = False

    def _tell_page(self, eng, message, fallback):
        seq, top = eng.user(message), self.engine
        began = time.time()
        while top is self.engine and eng.alive and eng.finished < seq:
            if time.time() - began > 5:         # a script is hogging the page
                if fallback:
                    fallback()
                return
            keys = self.events(20)
            if "b" in keys:
                return
            if self.collect_engine() | self.collect_painter() or time.time() - began > 0.3:
                self.draw_page("Working")
                self.scr.show()
        self.collect_engine()

    def back(self, skip_engine=False):
        if self.engine and self.engine.depth > 0 and not skip_engine:
            self.engine.depth -= 1
            self.tell_page({"t": "goback"})
            return True
        if not self.history:
            return False
        self.note_place()
        left = self.view
        self.reopen(self.history.pop())
        if self.view is not left:
            self.ahead = self.ahead[-7:] + [left]
            for stale in self.ahead[:-1]:       # these load again when they are needed
                if stale.data is None and not getattr(stale, "raw", None) and not getattr(stale, "reading", False):
                    stale.page = stale.source = None
        return True

    def forward(self):
        """To where Back came from."""
        if not self.ahead:
            return
        self.note_place()
        left, visit = self.view, self.ahead.pop()
        self.reopen(visit)
        if self.view is left:                   # it did not load
            self.ahead.append(visit)
        else:
            self.history.append(left)

    def reopen(self, visit):
        """Show a page again that was left."""
        if visit.url.startswith("about:listen?") and visit.url not in self.tuned:
            visit.page = None                       # asked for again
        elif visit.url.startswith("about:"):
            visit.page = self.own_page(visit.url)   # what it lists may have changed
        elif visit.page and self.is_tube(visit.url) and self.tube_known(visit.url):
            visit.page = self.make_tube(visit.url)  # how far its films were watched
        if visit.page is None:
            scroll = visit.scroll
            if any(p[0] == visit.kept and p[1] == visit.url for p in self.shelf.all()):
                self.open_kept(visit.kept, replace=True)
            else:
                self.go(visit.url, referer=visit.referer, replace=True)
            if self.view.url.split("#")[0] == visit.url.split("#")[0]:
                if self.plain:
                    self.scroll_to(scroll)
                else:
                    self.view.goal = scroll
        else:
            self.open_visit(visit)

    # ------------------------------------------------------------ several open pages
    def open_beside(self, act):
        """Do something that opens a page, but in a new place. The page of before stays open."""
        if len(self.others) >= MAX_OPEN - 1:
            self.message("Open pages", "%d pages are open. Close one first." % MAX_OPEN)
            return
        left = [self.history, self.view]
        self.history = []
        act()
        if self.view is left[1]:                # a download, or it did not open
            self.history = left[0]
            return
        self.others.append(left)
        self.ahead = []
        self.spare()
        self.toast = ("%d pages are open, see the menu" % (len(self.others) + 1), time.time() + 2.5)

    def switch_to(self, n, close=False):
        """Go to another open page, and close this one or keep it."""
        left = [self.history, self.view]
        self.history, visit = self.others.pop(n)
        self.reopen(visit)
        if self.view is left[1]:                # could not be loaded again
            self.others.insert(n, [self.history, visit])
            self.history = left[0]
        else:
            self.ahead = []
            if not close:
                self.others.append(left)
                self.spare()

    def spare(self, all_=False):
        """Pages in the background load again when they are needed; only the last one is kept ready. all_: not even that, nor those to go back to."""
        for n, (visits, view) in enumerate(self.others + [[self.history + self.ahead, None]] * all_):
            for visit in visits + ([view] if view and (all_ or n < len(self.others) - 1) else []):
                if visit.data is None and not getattr(visit, "raw", None) and not getattr(visit, "reading", False):
                    visit.title = visit.page.title if visit.page else getattr(visit, "title", "")
                    visit.page = visit.source = None

    def open_pages(self):
        """The list of them."""
        name = lambda view: (view.page.title if view.page else getattr(view, "title", "")) or view.url
        options = ["New page"] + [name(view) for _, view in reversed(self.others)]
        if self.others:
            options.append("Close this page")
        pick = self.menu("Open pages", options, "Here: " + name(self.view))
        if pick == 0:
            self.open_beside(lambda: self.go("about:home", replace=True))
        elif pick is not None and pick <= len(self.others):
            self.switch_to(len(self.others) - pick)
        elif pick is not None:
            self.switch_to(len(self.others) - 1, close=True)

    # ------------------------------------------------------------ find in page
    def find_words(self):
        words = " ".join((self.keyboard("Find on this page", self.finding[0] if self.finding else self.last_words) or "").split())
        if not words:
            return
        self.last_words = words
        self.finding = [words, None, 0]
        if self.plain:
            self.finding[1] = self.layout.find(words)
            self.show_found()
        else:
            self.painter.find(words)

    last_words = ""

    def collect_found(self):
        got = None
        while not self.painter.found.empty():
            got = self.painter.found.get_nowait()
        if got is None or not self.finding or self.plain:
            return False
        fresh, self.finding[1] = self.finding[1] is None, got
        self.finding[2] = min(self.finding[2], max(0, len(got) - 1))
        if fresh:
            self.show_found()
        return True

    def show_found(self):
        """Go to the first one from here on."""
        places = self.finding[1]
        if not places:
            self.toast = ('"%s" is not on this page' % self.finding[0][:40], time.time() + 2.5)
            self.finding = None
            return
        self.finding[2] = next((n for n, boxes in enumerate(places) if boxes[0].y >= self.view.scroll), 0)
        self.next_found(0)

    def next_found(self, step):
        places = self.finding[1]
        self.finding[2] = (self.finding[2] + step) % len(places)
        box = places[self.finding[2]][0]
        self.view.focus, self.pointed = None, 0
        if not self.view.scroll + self.covered() + 8 <= box.y <= self.view.scroll + self.body - self.footed() - box.h - 30:
            self.scroll_to(box.y - self.body // 3)

    def draw_found(self, off):
        for n, boxes in enumerate(self.finding[1]):
            for b in boxes:
                y = b.y + off + self.shift(b)
                if y < self.scr.h - BOTTOM and y + b.h > TOP:
                    self.scr.round(b.x - 2, y - 1, b.w + 4, b.h + 2, 4, FOCUS if n == self.finding[2] else (255, 214, 60), 120 if n == self.finding[2] else 80)

    # ------------------------------------------------------------ reading view
    def read(self):
        """Just the article, in large letters. B goes back to the full page."""
        view = self.view
        try:
            text = self.busy("Looking for the article", lambda cancelled: reader.article(
                view.page.html, view.page.title, history.host(view.url), view.page.base, self.data["dark"]))
        except net.Cancelled:
            return
        except (RecursionError, ValueError) as exc:
            print("no reading view:", type(exc).__name__, exc)
            text = None
        if not text:
            self.message("Reading view", "There is no article on this page that could be shown by itself.")
            return
        visit = Visit(view.url, None, view.referer)
        visit.page, visit.reading = Page(view.url, text), True
        self.history.append(view)
        self.ahead = []
        self.report_speed()
        self.stats, self.times = dict(net.STATS), {"began": time.time()}
        self.open_visit(visit)

    def jump(self, name):
        if not self.plain and not self.layout.ready:
            self.view.goal = name
            return
        y = self.layout.anchors.get(urllib.parse.unquote(name)) if name else 0
        if y is not None:
            self.view.focus = None
            self.scroll_to(y - 6 - self.covered(y))
        elif not self.plain and not self.layout.whole:
            self.view.goal = name               # further down than what is there yet

    def skip_menus(self):
        """Straight to the content, past the navigation every site starts with."""
        marks = self.layout.anchors
        for name in ("\0main", "\0h1"):
            if marks.get(name, 0) > self.view.scroll + 40:
                self.view.focus = None
                self.scroll_to(marks[name] - 6 - self.covered(marks[name]))
                return
        self.scroll_to(self.view.scroll + self.body - 40 - self.covered() - self.footed())

    def image_size(self, url):
        if not self.data["images"] and not getattr(self.view, "raw", None):
            return False
        item = self.images.get(url)
        if not item:
            return item
        w, h = item[1:]
        if urllib.parse.urlsplit(url).path.endswith(".svg") and h > 90:
            w, h = max(1, w * 90 // h), 90      # drawings have no real size; most are logos
        return w, h

    def relayout(self):
        """Re-place everything, keeping the same content at the top."""
        if not self.plain:
            return
        anchor = None
        if self.layout and self.laid_out is self.view:
            for top, height, boxes in self.layout.lines:
                if top + height > self.view.scroll:
                    anchor = (boxes[0].item, top - self.view.scroll)
                    break
        self.layout = Layout(self.view.page, self.scr.w, self.measure, self.image_size)
        self.laid_out = self.view
        if self.finding and self.finding[1] is not None:
            self.finding[1] = self.layout.find(self.finding[0])
            self.finding[2] = min(self.finding[2], max(0, len(self.finding[1]) - 1))
        if anchor and self.view.scroll:
            for top, height, boxes in self.layout.lines:
                if boxes[-1].item >= anchor[0]:
                    self.view.scroll = top - anchor[1]
                    break
        self.scroll_to(self.view.scroll)

    laid_out = None

    @property
    def body(self):
        return self.scr.h - TOP - BOTTOM

    def smoothly(self, act):
        """Do something that scrolls. The page is there at once, for everything but the eye."""
        view, before = self.view, self.view.scroll + self.drifting()
        act()
        if self.view is view and self.data["lively"] and not self.plain and abs(before - view.scroll) > 3:
            self.drift, self.drifted = max(-self.body, min(self.body, before - view.scroll)), time.time()
        else:
            self.drift = 0.0

    def drifting(self):
        return self.drift * (1 - ease((time.time() - self.drifted) / 0.24)) if self.drift else 0.0

    def scroll_to(self, y):
        self.view.scroll = int(max(0, min(y, self.layout.height - self.body)))

    # ------------------------------------------------------------ pictures
    def image_worker(self):
        while True:
            generation, url, referer = self.wanted.get()
            if generation != self.generation:
                continue
            raw = None
            try:
                view = self.view
                raw = view.pack.get(url)[0] if view.kept is not None and view.url == referer else cache.get(url, engine.origin(referer), "image/webp,image/png,image/jpeg,image/*;q=0.8",
                                net.MAX_IMAGE, referer, 15, cancelled=lambda: generation != self.generation)[0]
            except Exception as exc:            # a missing picture is not worth a dialog
                print("image failed:", exc)
            self.arrived.put((generation, url, raw))

    def collect_images(self):
        changed = False
        while True:
            try:
                generation, url, raw = self.arrived.get_nowait()
            except queue.Empty:
                break
            if generation == self.generation:
                self.images[url] = (self.scr.image(raw) if raw else None) or False
                changed = True
        if changed:
            self.relayout()
        return changed

    # ------------------------------------------------------------ drawing
    def visible(self, margin=0):
        lines = self.layout.lines
        low, high = self.view.scroll - margin, self.view.scroll + self.body + margin
        i = max(0, bisect.bisect_left(lines, (low,)) - 1)
        while i < len(lines) and lines[i][0] < high:
            if lines[i][0] + lines[i][1] > low:
                yield lines[i]
            i += 1

    def draw_page(self, note=""):
        """Paint all of it. unsettled says afterwards whether something is still moving."""
        self.unsettled = False
        view, away = self.view, int(self.drifting())
        if not away:
            self.drift = 0.0
            self.paint_page(note)
            veil = 1 - (time.time() - self.paneled) / 0.13 if self.data["lively"] and self.view else 0
            if veil > 0:                        # a dialog was here just now: the light comes back
                self.unsettled = True
                self.scr.fill(0, 0, self.scr.w, self.scr.h, (8, 10, 16), int(165 * min(1.0, veil)))
            return
        self.unsettled, real = True, view.scroll
        view.scroll = max(0, min(real + away, self.layout.height - self.body))
        try:
            self.paint_page(note)
        finally:
            view.scroll = real

    def fading(self):
        """How much a page that just came is still covered, 0 to 1."""
        if self.appeared < 0:
            if not self.painter or self.plain or self.painter.complete(self.view.scroll) or time.time() - self.awaited > 0.15:
                self.appeared = time.time()
            else:
                return 1.0
        return 1 - ease((time.time() - self.appeared) / 0.22) if self.appeared else 0.0

    def steering(self):
        """Is the pointer to be seen? It goes when it rests, but not from a link: nothing else shows what A opens."""
        return bool(self.view and self.pointed and self.inp.pointing and
                    (self.view.focus is not None or self.over or time.time() - self.pointed < 5))

    def pointer_kind(self):
        """Its shape, as on a computer: a hand on what can be pressed, a beam on what can be typed in."""
        if self.over or self.view.focus is None:
            return "beam" if self.over == "address" else "arrow"
        f = self.layout.targets[self.view.focus][0]
        press = isinstance(f, Link) or f.kind in ("submit", "button", "image", "select", "checkbox", "radio", "file")
        return "hand" if press else "beam"

    def paint_page(self, note=""):
        s, view = self.scr, self.view
        dark = self.data["dark"]
        s.clear((13, 17, 25) if view and self.ours() and not self.plain else DARK_BG if dark else BG)
        if view:
            s.clip(0, TOP, s.w, self.body)
            off = TOP - view.scroll
            if not self.plain:
                self.draw_styled(off)
            focus = self.layout.targets[view.focus][0] if view.focus is not None else None
            steering = self.steering()
            for _, _, boxes in self.visible(self.body) if self.plain else ():
                for b in boxes:
                    if b.kind == "img" and b.data[0] and b.data[0] not in self.images \
                            and b.data[0] not in self.asked and len(self.asked) < 120:
                        self.asked.add(b.data[0])
                        self.wanted.put((self.generation, b.data[0], view.url))
                    y = b.y + off
                    if y + b.h < TOP or y > s.h - BOTTOM:
                        continue
                    hot = b.focus is not None and b.focus is focus and not steering
                    if b.kind == "text":
                        if hot:
                            s.fill(b.x - 2, y - 1, b.w + 4, b.h + 2, DARK_FOCUS_BG if dark else FOCUS_BG)
                        color = (DARK_LINK if dark else LINK) if b.style.link else (DARK_COLORS if dark else COLORS)[b.style.kind]
                        s.text(b.x, y, b.data, self.px(b.style.size), color, b.style.bold)
                        if b.style.link:
                            s.fill(b.x, y + b.h - 2, b.w, 1, FOCUS if hot else (170, 190, 230))
                    elif b.kind == "hr":
                        s.fill(b.x, y, b.w, 1, (200, 200, 200))
                    elif b.kind == "img":
                        picture = self.images.get(b.data[0])
                        if picture:
                            s.picture(picture[0], b.x, y, b.w, b.h)
                        else:
                            s.fill(b.x, y, b.w, b.h, (232, 232, 228))
                        if hot:
                            s.frame(b.x, y, b.w, b.h, FOCUS, 3)
                    elif b.kind == "field":
                        self.draw_field(b, y, hot)
            if self.finding and self.finding[1]:
                self.draw_found(off)
            veil = self.fading() if self.data["lively"] else 0.0
            if veil > 0.01:
                self.unsettled = True
                s.fill(0, TOP, s.w, self.body, (13, 17, 25) if self.ours() else DARK_BG if dark else BG, int(255 * veil))
            else:
                self.appeared = 0
            s.clip()
            if self.layout.height > self.body:
                bar = max(16, self.body * self.body // self.layout.height)
                pos = (self.body - bar) * view.scroll // max(1, self.layout.height - self.body)
                if view.scroll != self.placed_at:
                    self.placed_at, self.rolled = view.scroll, time.time()
                rest = ease((time.time() - self.rolled - 0.8) / 0.35) if self.data["lively"] else 0.0
                s.round(s.w - 6, TOP + pos + 2, 4, bar - 4, 2, (130, 138, 152), int(200 - 120 * rest))
            for n, alpha in enumerate((52, 30, 16, 7)):     # the bar lies above the page
                s.fill(0, TOP + n, s.w, 1, (0, 0, 0), alpha)
        if view:
            over = self.over
            self.draw_bar(note, over)
            going = self.meanwhile()
            key = (note, over and self.explain(over), (focus.url or "Press A") if isinstance(focus, Link) else None, going,
                   self.finding and self.finding[1] and (self.finding[2], len(self.finding[1])))
            s.kept("foot", key, (0, s.h - BOTTOM, s.w, BOTTOM), lambda: self.draw_foot(note, over, focus))
        else:
            s.fill(0, 0, s.w, TOP, BAR)
            s.fill(0, s.h - BOTTOM, s.w, BOTTOM, BAR)
        if view and (note or self.loading()):       # how far it is, as far as anyone can tell
            began = self.times.get("began", 0) if not note else self.asked_at
            share = 1 - 1 / (1 + max(0.0, time.time() - began) / 2.5)
            s.fill(0, TOP - 3, int(s.w * (share * 0.4 if note else 0.4 + share * 0.55)), 3, PANEL_HI)
            self.went = time.time()
        elif view and self.data["lively"] and time.time() - self.went < 0.35:       # there: it fills up and fades
            self.unsettled = True
            s.fill(0, TOP - 3, s.w, 3, PANEL_HI, int(255 * (1 - (time.time() - self.went) / 0.35)))
        now = time.time()
        if now < self.toast[1]:
            if self.noticed[0] is not self.toast:       # one that takes the place of another does not come in again
                self.noticed = (self.toast, 0 if now < self.noticed[0][1] else now)
            here = min(ease((now - self.noticed[1]) / 0.16), max(0.0, min(1.0, (self.toast[1] - now) / 0.18))) if self.data["lively"] else 1.0
            self.unsettled = self.unsettled or here < 1
            text = self.fit(self.toast[0], 18, s.w - 80, True)
            tw, y = s.measure(text, 18, True)[0], s.h - BOTTOM - 58 + int((1 - here) * 12)
            s.round((s.w - tw) // 2 - 20, y, tw + 40, 40, 20, BAR, int(235 * here))
            s.text((s.w - tw) // 2, y + 9, text, 18, BAR_FG, True, int(255 * here))
        if self.steering():
            s.pointer(self.pointer[0], self.pointer[1], self.pointer_kind())

    def draw_foot(self, note, over, focus):
        """The line at the bottom: what is going on, where a link leads, or the buttons."""
        s = self.scr
        s.fill(0, s.h - BOTTOM, s.w, BOTTOM, BAR)
        s.fill(0, s.h - BOTTOM, s.w, 1, EDGE)
        room = s.w - self.draw_downloads()
        if note:
            self.hints("B cancel", 8, s.h - BOTTOM + 4, room)
            s.text(96, s.h - BOTTOM + 5, self.fit(note + "...", 13, room - 110), 13, BAR_DIM)
        elif self.finding and self.finding[1]:
            self.hints("A next   X previous   B done   %d of %d" % (self.finding[2] + 1, len(self.finding[1])), 8, s.h - BOTTOM + 4, room)
        elif over:
            s.text(10, s.h - BOTTOM + 5, self.fit(self.explain(over), 13, room - 20), 13, BAR_DIM)
        elif focus is not None and isinstance(focus, Link):
            s.text(10, s.h - BOTTOM + 5, self.fit(focus.url or "Press A", 13, room - 20), 13, BAR_DIM)
        else:
            self.hints("A open   B back   X link   Y address   L2/R2 zoom   Start menu", 8, s.h - BOTTOM + 4, s.w)

    # ------------------------------------------------------------ the bar at the top
    def tools(self):
        """What is in the bar: [(x, y, w, h, name)]."""
        w, h, out = 32, TOP - 6, []
        for n, name in enumerate(("back", "forward", "reload", "home")):
            out.append((4 + n * (w + 1), 3, w, h, name))
        left, right = 4 + 4 * (w + 1) + 3, self.scr.w - (3 if self.sounding else 2) * (w + 1) - 6
        if self.view.url.startswith("http"):
            out.append((right - w, 3, w, h, "mark"))        # inside the field, at its end
        out.append((left, 3, right - left, h, "address"))
        if self.sounding:
            out.append((right + 3, 3, w, h, "music"))
        out.append((self.scr.w - 2 * (w + 1) - 3, 3, w, h, "pages"))
        out.append((self.scr.w - w - 4, 3, w, h, "menu"))
        return out

    @property
    def over(self):
        """The part of the bar the pointer is on, or the directions; or None."""
        if self.at_bar and not self.pointed:
            return self.at_bar if self.view else None
        if not self.pointed or not self.data["pointer"] or self.pointer[1] >= TOP or not self.view:
            return None
        return self.pointed_at([(x, 0, w + 1, TOP, name) for x, _, w, _, name in self.tools()])

    def can(self, tool):
        return bool(self.history or self.engine and self.engine.depth > 0) if tool == "back" else bool(self.ahead) if tool == "forward" else True

    def stoppable(self):
        """Are its scripts still loading?"""
        return bool(self.engine and self.engine.loading and self.loading())

    def explain(self, tool):
        view = self.view
        title = view.page.title if view.page else ""
        marked = any(b[1] == view.url for b in self.data["bookmarks"])
        return {"back": "Back" if self.can("back") else "Back: nothing before this page", "forward": "Forward" if self.can("forward") else "Forward: nothing after this page",
                "reload": "Stop: keep the page as it is now" if self.stoppable() else "Load this page again", "home": "Start page", "mark": "Remove bookmark" if marked else "Bookmark this page",
                "music": ("Playing: %s" if self.sounding and self.sounding[1] else "Paused: %s") % (self.sounding or [""])[0],
                "address": title or "Search or type an address", "pages": "Open pages: %d" % (len(self.others) + 1), "menu": "Menu"}[tool]

    def draw_bar(self, note, over):
        """Drawn anew only when something in it changed."""
        s, view, web = self.scr, self.view, self.view.url.startswith("http")
        turning = bool(note or self.loading()) and not (over == "reload" and self.stoppable())
        still = all(self.glows.get(t[4], 0.0) == (1.0 if t[4] == over and self.can(t[4]) else 0.0) for t in self.tools())
        key = (over, view.url, view.page.title if view.page and not web else "", len(self.others), self.can("back"), self.can("forward"), turning,
               over == "reload" and self.stoppable(), self.sounding, bool(self.at_bar and not self.pointed), any(b[1] == view.url for b in self.data["bookmarks"])) if still else None
        s.kept("bar", key, (0, 0, s.w, TOP), lambda: self.paint_bar(turning, over))
        if turning:
            x, y = next(t[:2] for t in self.tools() if t[4] == "reload")
            s.spinner(x + 7, y + 6, 18, PANEL_HI, time.time())

    def paint_bar(self, turning, over):
        s, view = self.scr, self.view
        s.fill(0, 0, s.w, TOP, BAR)
        web = view.url.startswith("http")
        now = time.time()
        passed, self.glowed = min(0.1, now - self.glowed), now
        for x, y, w, h, name in reversed(self.tools()):         # the star lies on the field
            hot = name == over and self.can(name)
            lit, goal = self.glows.get(name, 0.0), 1.0 if hot else 0.0
            if self.data["lively"] and lit != goal:
                lit = min(goal, lit + passed / 0.09) if lit < goal else max(goal, lit - passed / 0.16)
                self.unsettled = self.unsettled or lit != goal
            else:
                lit = goal
            self.glows[name] = lit
            if name == self.at_bar and not self.pointed:
                r = h // 2 if name == "address" else 8
                s.round(x - 2, y - 2, w + 4, h + 4, r + 2, FOCUS)
                s.round(x, y, w, h, r, BAR)
            if name == "address":
                s.round(x, y, w, h, h // 2, (42, 49, 65))
                if lit:
                    s.round(x, y, w, h, h // 2, (62, 72, 94), int(255 * lit))
                room, at = w - 24 - (32 if web else 0), x + 13
                if not web:
                    text = "" if view.url == "about:home" else view.page.title if view.page else ""
                    s.text(at, y + 6, self.fit(text or "Search or type an address", 15, room), 15, BAR_FG if text else BAR_DIM)
                    continue
                scheme, _, rest = view.url.partition("://")
                host, slash, path = rest.partition("/")
                if scheme != "https":
                    s.text(at, y + 7, "Not secure", 13, (240, 170, 90))
                    size = s.measure("Not secure", 13)[0] + 9
                    at, room = at + size, room - size
                host = self.fit(host[4:] if host.startswith("www.") else host, 15, room)
                s.text(at, y + 6, host, 15, BAR_FG)
                size = s.measure(host, 15)[0]
                if path and room - size > 30:
                    s.text(at + size, y + 6, self.fit(slash + path, 15, room - size), 15, BAR_DIM)
                continue
            if lit:
                s.round(x, y, w, h, 8, (90, 102, 130) if name == "mark" else (62, 72, 94), int(255 * lit))
            color = BAR_FG if self.can(name) else (84, 92, 110)
            if name == "reload" and hot and self.stoppable():
                s.icon(x + w / 2, y + h / 2, "xmark", 18, color)
            elif name == "reload" and turning:
                pass                            # draw_bar() has something that turns there
            elif name == "pages":
                s.outline(x + 6, y + 5, 20, 20, color)
                text = str(len(self.others) + 1)
                s.text(x + 16 - s.measure(text, 12, True)[0] / 2.0, y + 8, text, 12, color, True)
            elif name == "menu":
                s.icon(x + w / 2, y + h / 2, "bars", 17, color)
            elif name == "music":
                s.icon(x + w / 2, y + h / 2, "music", 16, PANEL_HI if self.sounding[1] else BAR_DIM)
            else:
                marked = name == "mark" and any(b[1] == view.url for b in self.data["bookmarks"])
                sign = {"back": "arrow-left", "forward": "arrow-right", "reload": "rotate-right", "home": "house", "mark": "star" if marked else "o:star"}[name]
                s.icon(x + w / 2, y + h / 2, sign, 16, PANEL_HI if marked else color)

    def use(self, tool):
        """A press on the bar."""
        view = self.view
        if tool == "back":
            self.back()
        elif tool == "forward":
            self.forward()
        elif tool == "reload" and self.stoppable():
            self.stop_engine()
            self.queued = None
            self.toast = ("Stopped", time.time() + 1.5)
        elif tool == "reload":
            self.go(view.url, view.data, view.referer, replace=True)
        elif tool == "home":
            if view.url != "about:home":
                self.go("about:home")
        elif tool == "address":
            self.address()
        elif tool == "mark":
            self.toggle_bookmark()
            self.toast = ("Bookmarked" if any(b[1] == view.url for b in self.data["bookmarks"]) else "Bookmark removed", time.time() + 2)
        elif tool == "pages":
            self.open_pages()
        elif tool == "music":
            self.music_menu()
        elif tool == "menu":
            self.main_menu()

    def draw_downloads(self):
        """What goes on meanwhile: name and progress in the bottom right corner. Returns the width it takes."""
        s, name, far, share = (self.scr,) + self.meanwhile()
        if not name:
            return 0
        w, h = 194, BOTTOM - 4
        x, y = s.w - w - 2, s.h - BOTTOM + 2
        s.round(x, y, w, h, 5, PANEL_HI)
        fw = s.measure(far, 13, True)[0] if far else 0
        s.text(x + w - fw - 7, y + 1, far, 13, BAR, True)
        s.text(x + 7, y + 1, self.fit(name, 13, w - fw - 24, True), 13, BAR, True)
        if share is not None:
            s.fill(x + 6, y + h - 4, w - 12, 2, (22, 104, 158))
            s.fill(x + 6, y + h - 4, max(2, (w - 12) * min(1.0, share)), 2, BAR)
        return w + 4

    def meanwhile(self):
        """(what, how far in words, share or None) of downloads and unpacking in the background."""
        loads, packs = self.downloads.active(), [job for job in self.unpackings if job.active]
        at = next((job for job in packs if job.state == "running"), packs[0] if packs else None)
        done = "%d%%" % (100 * (at.share() or 0)) if at else ""
        if loads and packs:
            return "\u2193 %s   Unpacking %s" % (self.downloads.summary().rpartition(": ")[2], done), "", None
        if packs:
            return "Unpacking " + (at.name if len(packs) == 1 else "%d files" % len(packs)), done, at.share() or 0.0
        if not loads:
            return "", "", None
        total = sum(d.total for d in loads)
        return "\u2193 " + (loads[0].name if len(loads) == 1 else "%d downloads" % len(loads)), self.downloads.summary().rpartition(": ")[2], \
            sum(d.got for d in loads) / float(total) if total and all(d.total for d in loads) else None

    turning = (0, 0)            # length of the last page from the scripts, and how many before were about the same

    def pause(self, took):
        """Seconds between two versions of a page, when one takes that long to lay out."""
        if not self.calm():
            return 2 * took
        # Pictures that take turns, a clock: on a slow page that is not worth keeping the console busy all the time.
        return min(12 * took, 60) if self.turning[1] >= 3 else 2 * took + min(4 * took, 4)

    def calm(self):
        """The page is there, and nobody presses anything: what still changes may take its time."""
        return bool(self.layout.ready and not self.plain and not (self.engine and self.engine.loading) and
                    time.time() - max(self.acted, self.times.get("began", 0)) > 4)

    def loading(self):
        """Is more of this page on its way?"""
        eng, p = self.engine, self.painter
        return bool(eng and eng.loading and time.time() - eng.started < 60 or p and (p.sent or self.queued) and not self.calm())

    def moving(self):
        """Does the screen change by itself?"""
        return bool(self.loading() or self.zoom_at or time.time() < self.toast[1] + 0.1 or
                    self.pointed and 5 <= time.time() - self.pointed < 5.2 or 0.8 <= time.time() - self.rolled < 1.2)

    def draw_styled(self, off):
        s, view = self.scr, self.view
        words = view.page.drawn or any(i[0] in ("word", "img", "field") for i in view.page.items)
        if not self.layout.ready or not words and not self.layout.targets:
            idle = self.layout.ready and not (self.engine and self.engine.loading) and not self.painter.sent
            if not idle:
                s.spinner(s.w // 2 - 24, TOP + self.body // 2 - 24, 48, PANEL_HI, time.time())
                return
            text = "This page came up empty. It may need a bigger browser."
            s.text((s.w - s.measure(text, 17)[0]) // 2, TOP + self.body // 2 - 12, text, 17,
                   (DARK_COLORS if self.data["dark"] else COLORS)["dim"])
            return
        factor = self.size() / float(self.layout.zoom)
        if factor != 1:
            self.painter.draw_scaled(self.painter.strips, TOP, view.scroll, factor)
            return
        self.painter.draw(TOP, view.scroll, self.layout.height, self.layout.bars)
        if self.painter.ghost:
            return
        self.draw_sides()
        self.draw_wells()
        if view.focus is not None and not self.steering():      # the pointer shows it by itself
            for b in self.layout.targets[view.focus][1]:
                x, y = max(2, b.x - 2), b.y + off - 2 + self.shift(b)
                w, h = min(b.w + 4, s.w - x - 2), b.h + 4
                if y < s.h - BOTTOM and y + h > TOP:
                    s.round(x, y, w, h, 7, FOCUS_BG, 70)
                    s.outline(x, y, w, h, FOCUS)

    def draw_field(self, b, y, hot):
        s, f = self.scr, b.data
        px = self.px(0)
        button = f.kind in ("submit", "image", "select", "file")
        plain = f.kind in ("checkbox", "radio")
        s.fill(b.x, y, b.w, b.h, FOCUS_BG if hot else (222, 226, 234) if button else BG if plain else (255, 255, 255))
        if not plain:
            s.frame(b.x, y, b.w, b.h, FOCUS if hot else (140, 145, 155), 2 if hot else 1)
        text, color = f.label(), FG
        if not button and not plain and not f.value:
            text, color = f.hint, COLORS["dim"]
        s.text(b.x + (10 if button else 4), y + 4,
               self.fit(text.replace("\n", " "), px, b.w - (18 if button else 6)), px, color)

    # ------------------------------------------------------------ moving around
    def stuck(self, scroll=None):
        """The site's parts that stay in sight: [(their place on the page, y on the screen, how far they moved)]"""
        return [s[:3] for s in self.stuck_bars(scroll)]

    def stuck_bars(self, scroll=None):
        """The same, headers last, with: is it at the bottom, is it a menu at the side"""
        bars = getattr(self.layout, "bars", ())
        return sorted([(bars[n][0], y, moved, bars[n][3] >= 0, bars[n][5] > 0) for n, y, moved in
                       styled.Painter.stuck(bars, self.view.scroll if scroll is None else scroll, self.body)], key=lambda s: -s[4])

    def covered(self, scroll=None):
        """How much of the top the headers take."""
        return max([0] + [int(y + bar.h) for bar, y, _, foot, side in self.stuck_bars(scroll) if not foot and not side])

    def footed(self, scroll=None):
        """And bars at the bottom."""
        return max([0] + [int(self.body - y) for _, y, _, foot, side in self.stuck_bars(scroll) if foot and not side])

    def shift(self, b):
        """How far a box moved along with such a header."""
        return next((moved for bar, _, moved in self.stuck() if
                     bar.y <= b.y + b.h / 2 <= bar.y + bar.h and bar.x <= b.x + b.w / 2 <= bar.x + bar.w), 0)

    def on_screen(self, n):
        top, bottom = self.view.scroll + self.covered(), self.view.scroll + self.body - self.footed()
        panel = self.tall_foot()
        if panel and self.inside(n, panel):
            return True
        return any(b.y >= top - 2 and b.y + min(b.h, 60) <= bottom + 2
                   for b in self.layout.targets[n][1])

    def move(self, direction):
        targets, view = self.layout.targets, self.view
        if self.painter:
            self.painter.leave()
        step = 1 if direction in ("down", "right") else -1
        if self.at_bar:
            if direction in ("left", "right"):
                names = [t[4] for t in sorted(self.tools()) if self.can(t[4]) or t[4] == self.at_bar]
                at = names.index(self.at_bar) if self.at_bar in names else names.index("address")
                self.at_bar = names[max(0, min(len(names) - 1, at + step))]
                return
            if direction == "up":
                return
            self.at_bar = view.focus = None         # down, into the page
        elif direction == "up" and view.focus is None and not view.scroll:
            self.at_bar = "address"
            return
        current = view.focus
        if current is not None and not self.on_screen(current):
            current = view.focus = None
        panel = self.tall_foot()
        if panel and current is not None and not self.inside(current, panel):
            current = None
        shown = self.uncovered([n for n in range(len(targets)) if self.on_screen(n) and (not panel or self.inside(n, panel))])
        pick = None
        if current is None:
            if shown:
                pick = shown[0] if step > 0 else shown[-1]
        elif direction in ("left", "right"):
            pick = current + step if current + step in shown else None
        else:
            here = targets[current][1][-1 if step > 0 else 0]
            best = None
            for n in shown:
                b = targets[n][1][0]
                gap = (b.y + b.h - here.y - here.h) * step
                if n == current or gap <= 4:
                    continue
                score = (gap // 8, abs(b.x + b.w / 2 - here.x - here.w / 2))
                if best is None or score < best[0]:
                    best = (score, n)
            pick = best[1] if best else None
        if direction in ("left", "right") and self.slide_on(step, current, pick):
            return
        if direction in ("up", "down") and self.sink_on(step, current, pick):
            return
        if pick is not None:
            view.focus = pick
            return
        if panel:
            if direction == "up":
                self.at_bar, view.focus = "address", None
            return
        before = view.scroll
        self.scroll_to(view.scroll + step * self.body // 3)
        if view.scroll != before:
            fresh = self.uncovered([n for n in range(len(targets)) if self.on_screen(n) and n not in shown])
            if fresh:
                view.focus = fresh[0] if step > 0 else fresh[-1]
            elif view.focus is not None and not self.on_screen(view.focus):
                view.focus = None
        elif direction == "up":                     # nothing above it any more: the bar is next
            self.at_bar, view.focus = "address", None

    # ------------------------------------------------------------ parts that scroll sideways
    def side_here(self):
        """Number of the one the reader means, or None: around the pointer or the chosen link, else the largest in sight."""
        if self.plain or not self.painter:
            return None
        scroll, focus, best = self.view.scroll, self.view.focus, None
        if self.pointed:
            x, y = self.pointer[0], self.pointer[1] - TOP + scroll
        elif focus is not None and self.on_screen(focus):
            b = self.layout.targets[focus][1][0]
            x, y = b.x + b.w / 2, b.y + b.h / 2
        else:
            x = y = None
        for n, (b, _, _) in enumerate(self.layout.sides):
            seen = min(b.y + b.h, scroll + self.body) - max(b.y, scroll + self.covered())
            if seen < min(b.h, 30):
                continue
            inside = x is not None and b.x <= x <= b.x + b.w and b.y <= y <= b.y + b.h
            score = (inside, -b.h if inside else seen * b.w)        # the innermost
            if best is None or score > best[0]:
                best = (score, n)
        return best and best[1]

    def slide_on(self, step, current, pick):
        """Left or right within such a part, when no more links are in sight there. True if it moves."""
        n = self.side_here()
        if n is None:
            return False
        box, moved, most = self.layout.sides[n]
        within = lambda b: box.x - 2 <= b.x + min(b.w, box.w) / 2 <= box.x + box.w + 2 and box.y - 2 <= b.y + b.h / 2 <= box.y + box.h + 2
        targets = self.layout.targets
        if current is None:
            if any(self.on_screen(k) for k in range(len(targets))):
                return False                    # first choose something
        else:
            here = targets[current][1][0]
            if not within(here):
                return False
            row = [k for k, t in enumerate(targets) if k != current and within(t[1][0]) and abs(t[1][0].y + t[1][0].h / 2 - here.y - here.h / 2) < max(here.h, t[1][0].h) / 2
                   and (t[1][0].x - here.x) * step > 2]
            if row:
                self.view.focus = k = min(row, key=lambda k: abs(targets[k][1][0].x - here.x))
                b = targets[k][1][0]
                cut = b.x < box.x + 2 and moved >= 1 if step < 0 else b.x + b.w > box.x + box.w - 2 and moved <= most - 1
                if cut and not self.painter.sliding:            # show the rest of it
                    room = b.x - box.x if step > 0 else box.x + box.w - b.x - b.w
                    self.painter.slide(n, step * max(20, min(box.w * 0.7, room)))
                    self.slid = targets[k][0], 0
                return True
        if moved < 1 if step < 0 else moved > most - 1:
            return False
        if not self.painter.sliding:
            self.slid_y = targets[current][1][0].y if current is not None else 0.0
            self.painter.slide(n, step * box.w * 0.7)
            self.slid = (targets[current][0], step) if current is not None else None
        return True

    slid = None                 # the link that was chosen before a part moved, and which way it went
    side_x = 0.0

    def after_slide(self):
        """Choose the next link in what came into sight."""
        (target, step, *well), self.slid = self.slid, None
        n = self.find_target(target)
        if well:
            self.after_sinking(n, step, *well)
            return
        targets, side = self.layout.targets, self.side_here()
        if n is not None:
            self.view.focus = n
            side = self.side_here()
        if side is None or not step:
            return
        box = self.layout.sides[side][0]
        level = targets[n][1][0].y if n is not None else self.slid_y
        near = [k for k, t in enumerate(targets) if box.x - 2 <= t[1][0].x + t[1][0].w / 2 <= box.x + box.w + 2 and abs(t[1][0].y - level) < 12
                and (n is None or (t[1][0].x - targets[n][1][0].x) * step > 2)]
        if near:
            self.view.focus = min(near, key=lambda k: targets[k][1][0].x * step)

    slid_y = 0.0

    # ------------------------------------------------------------ lists in a bar, which scroll up and down by themselves
    def well_at(self, x, y):
        """Number of the one at a place of the page, or None. The innermost counts."""
        if self.plain or not self.painter:
            return None
        inside = [(b.w * b.h, n) for n, (b, _, _) in enumerate(self.layout.wells) if b.x <= x <= b.x + b.w and b.y <= y <= b.y + b.h]
        return min(inside)[1] if inside else None

    def well_of(self, n):
        """Of the one that this link is in."""
        b = self.layout.targets[n][1][0]
        return self.well_at(b.x + b.w / 2, b.y + b.h / 2)

    def sink_on(self, step, current, pick):
        """Up or down within such a list, when no more links are in sight there. True if it moves."""
        n = self.well_of(current) if current is not None else None
        if n is None or pick is not None and self.well_of(pick) == n:
            return False
        box, moved, most = self.layout.wells[n]
        if moved < 1 if step < 0 else moved > most - 1:
            return False
        if not self.painter.sliding:
            target, boxes = self.layout.targets[current]
            # Not all of it at once: the chosen one stays in sight, if there is room.
            self.painter.slide(n, step * max(24, min(box.h * 0.6, box.h - boxes[0].h)), True)
            self.slid = target, step, n, boxes[0].y
        return True

    def after_sinking(self, n, step, well, level):
        """Choose the next link in what came into sight."""
        targets = self.layout.targets
        if well >= len(self.layout.wells):
            return
        here = [k for k in range(len(targets)) if self.well_of(k) == well and targets[k][1][0].h > 8]
        if n is not None and n in here:
            level = targets[n][1][0].y
            here = [k for k in here if (targets[k][1][0].y - level) * step > 4]
        if here:
            self.view.focus = min(here, key=lambda k: (targets[k][1][0].y * step, targets[k][1][0].x))
        elif n is not None:
            self.view.focus = n

    def sink_by(self, by):
        """The stick is pushed up or down. True if what the pointer or the chosen link is in takes that."""
        if self.plain or not self.painter or not self.layout.wells:
            return False
        if self.pointed:
            x, y, _ = self.near(*self.pointer)
            n = self.well_at(x, y)
        else:
            n = self.well_of(self.view.focus) if self.view.focus is not None else None
        if n is None:
            return False
        _, moved, most = self.layout.wells[n]
        if moved < 1 if by < 0 else moved > most - 1:
            return self.painter.sliding > 0
        self.sunk_y += by
        if not self.painter.sliding and abs(self.sunk_y) >= 4:
            self.painter.slide(n, self.sunk_y, True)
            self.sunk_y = 0.0
        return True

    sunk_y = 0.0

    def draw_wells(self):
        """How far those are moved."""
        for box, moved, most in self.layout.wells:
            y = box.y - self.view.scroll + self.shift(box)
            if -box.h < y < self.body and box.h > 40:
                size = max(20, box.h * box.h / (box.h + most))
                top = max(0, int(y + (box.h - size) * min(1.0, moved / most)))
                self.scr.round(int(box.x + box.w - 5), TOP + top, 3, int(min(size, self.body - top)), 1, (120, 130, 148))

    def draw_sides(self):
        """How far the parts that scroll sideways are moved."""
        for box, moved, most in self.layout.sides:
            y = int(box.y + box.h - self.view.scroll) + 1      # below the words
            if self.covered() < y < self.body - max(4, self.footed()) and box.w > 60:
                wide = box.w - 12
                size = max(24, wide * box.w / (box.w + most))
                self.scr.round(int(box.x + 6 + (wide - size) * min(1.0, moved / most)), TOP + y, int(size), 3, 1, (120, 130, 148))

    def near(self, x, y):
        """(x and y on the page, [(how far away, size, number, Rect)] of the links and fields within reach, the nearest first)"""
        if self.placed is not self.layout:      # targets by height, so that this stays quick
            self.placed, self.rows = self.layout, {}
            for n, (_, boxes) in enumerate(self.layout.targets):
                for b in boxes:
                    for row in range(int(b.y - SNAP) // 128, int(b.y + min(b.h, 20000) + SNAP) // 128 + 1):
                        self.rows.setdefault(row, []).append((n, b))
        over = next(((bar, moved) for bar, top, moved in reversed(self.stuck())
                     if bar.x <= x <= bar.x + bar.w and top <= y - TOP <= top + bar.h), None)
        y += self.view.scroll - TOP - (over[1] if over else 0)
        found = []
        for n, b in self.rows.get(int(y) // 128, ()):
            away = max(b.x - x, x - b.x - b.w, 0) + max(b.y - y, y - b.y - b.h, 0)
            if over and not over[0].y <= b.y + b.h / 2 <= over[0].y + over[0].h:
                continue                        # what the header lies on
            if away <= SNAP:
                found.append((away, b.w * b.h, n, b))
        return x, y, sorted(found, key=lambda f: f[:3])

    def target_at(self, x, y):
        """The link or field at a place on the screen, or the nearest one within reach. Knows nothing of what lies on top."""
        found = self.near(x, y)[2]
        return found[0][2] if found else None

    def number(self, n):
        """How pagehost calls layout.targets[n]. None: it does not know it."""
        if self.numbered is not self.layout:
            self.numbered = self.layout
            places = {id(t): i for i, (t, _) in enumerate(self.layout.targets)}
            self.numbers = {places[id(t)]: i for i, t in enumerate(self.layout.page.targets) if id(t) in places}
        return self.numbers.get(n)

    def tall_foot(self):
        """A bar at the bottom so tall that the D-pad belongs to it, such as the open list of a player. Or None."""
        return next((bar for bar, _, _, foot, side in self.stuck_bars() if foot and not side and bar.h > self.body * 0.4), None)

    def inside(self, n, bar):
        b = self.layout.targets[n][1][0]
        return bar.y <= b.y + b.h / 2 <= bar.y + bar.h and bar.x <= b.x + b.w / 2 <= bar.x + bar.w

    def uncovered(self, shown):
        """Those of these targets that no menu or popup lies on."""
        if not self.painter or self.plain or not self.layout.ready:
            return shown
        if self.numbered is not self.layout:
            self.numbered, self.under_others = self.layout, {}
        new = {self.number(n): n for n in shown if n not in self.under_others}
        new.pop(None, None)
        if new:
            hidden = self.painter.covered([(k, self.layout.targets[n][1][0]) for k, n in new.items()])
            if hidden and hidden[0] == self.layout.serial:
                self.under_others.update({n: k in hidden[2:] for k, n in new.items()})
        return [n for n in shown if not self.under_others.get(n)]

    numbered, under_others = None, {}

    def aim(self):
        """Choose what the pointer is on. pagehost knows what lies on top there, and answers in a moment."""
        p = self.painter
        if self.over:
            self.view.focus = None
            if p:
                p.leave()
        elif not p or self.plain or not self.layout.ready:
            self.view.focus = self.target_at(*self.pointer)
        elif p.asking:
            self.aim_again = True
        else:
            x, y, found = self.near(*self.pointer)
            inside = lambda v, start, size: max(start + min(1, size / 2), min(start + size - min(1, size / 2), v))
            p.point(x, y, [(self.numbers[n], inside(x, b.x, b.w), inside(y, b.y, b.h)) for _, _, n, b in found if self.number(n) is not None])
            self.aim_again = False

    aim_again = False
    numbered, numbers = None, {}

    def collect_aim(self):
        """Take over the answer. True if something else is chosen now."""
        p, view = self.painter, self.view
        if not p or not p.asking:
            return False
        before, (question, since) = view.focus, p.asking
        answer = p.under
        if answer and answer[1] == question:
            p.asking = None
            if self.over:                       # it went on to the bar meanwhile
                return False
            if self.pointed and not self.plain and answer[0] == self.layout.serial:
                wanted = self.layout.page.targets[answer[2]] if 0 <= answer[2] < len(self.layout.page.targets) else None
                view.focus = next((n for n, (t, _) in enumerate(self.layout.targets) if t is wanted), None)
            if self.pointed and self.aim_again:
                self.aim()
        elif self.pointed and not self.over and time.time() - since > 0.3:    # it is busy: a guess is better than nothing
            view.focus = self.target_at(*self.pointer)
        return view.focus != before

    def settle_aim(self):
        """A was pressed: what is chosen must be what the pointer is on now."""
        end = time.time() + 0.5
        while self.painter and self.painter.alive and self.painter.asking and time.time() < end:
            if not self.collect_aim():
                time.sleep(0.004)

    reached = {}
    resting = (None, 0.0)       # the chosen link, and since when

    def connect_ahead(self):
        """Whoever rests on a link may open it: a secure connection takes this console a while, so begin."""
        link = self.chosen_link() if self.layout else None
        if link is not self.resting[0]:
            self.resting = (link, time.time())
        elif link and self.resting[1] and time.time() - self.resting[1] > 0.15:
            self.resting = (link, 0.0)          # once
            place = urllib.parse.urlsplit(link.url).netloc
            if self.reached.get(place, 0) > time.time() - 5:        # pages that change often make new links all the time
                return
            self.reached = {place: time.time()}
            if not (engine.private(link.url) and not engine.private(self.view.url)) and not tube.wants(link.url):
                threading.Thread(target=net.prepare, args=(link.url,), daemon=True).start()

    placed = rows = None
    working = False             # busy() is waiting for something

    def glide(self, seconds):
        """Move the pointer and the page as far as the sticks say. True if anything moved."""
        x, y = self.inp.left if self.data["pointer"] else (0, 0)
        turn, before = self.inp.stick, self.view.scroll
        goal = (300 * abs(turn) + 1300 * turn * turn) * (1 if turn > 0 else -1) if turn else 0.0
        if self.data["lively"]:                 # it gets going softly, and rolls to a stop
            self.flow += (goal - self.flow) * (1 - 0.5 ** (seconds / 0.045))
            if not turn and abs(self.flow) < 25:
                self.flow = 0.0
        else:
            self.flow = goal
        if not (turn and self.sink_by(self.flow * seconds)):
            self.view_y += self.flow * seconds
        if self.inp.side and abs(self.inp.side) > abs(turn) and self.painter and not self.plain:
            self.side_x += (200 * abs(self.inp.side) + 900 * self.inp.side ** 2) * seconds * (1 if self.inp.side > 0 else -1)
            n = self.side_here() if not self.painter.sliding and abs(self.side_x) >= 4 else None
            if n is not None:
                self.painter.slide(n, self.side_x)
                self.side_x = 0.0
        else:
            self.side_x = 0.0
        push = min(1.0, (x * x + y * y) ** 0.5)
        if push:
            if not self.pointed:
                self.pointer = self.beside_focus()
            self.pointed = time.time()
            # Small tilts are for aiming, big ones for crossing the screen. Slower over links.
            speed = 70 + 630 * push ** 2.2
            if self.view.focus is not None or self.over:
                speed *= 0.6
            self.pointer[0] = max(2, min(self.scr.w - 4, self.pointer[0] + x / push * speed * seconds))
            down = self.pointer[1] + y / push * speed * seconds
            self.pointer[1] = max(4, min(self.scr.h - BOTTOM - 6, down))
            if down != self.pointer[1]:         # pushing against the edge scrolls
                self.view_y += (down - self.pointer[1]) * 1.6
        if abs(self.view_y) >= 1:
            step = int(self.view_y)
            self.view_y -= step
            self.scroll_to(self.view.scroll + step)
        scrolled = self.view.scroll != before
        if self.pointed and (push or scrolled):
            self.aim()
        return bool(push or scrolled)

    view_y = 0.0                # parts of a pixel still to scroll

    def beside_focus(self):
        """Where the pointer appears: on what the directions had chosen, or where it was."""
        n = self.view.focus
        if n is not None and self.on_screen(n):
            b = self.layout.targets[n][1][0]
            return [min(self.scr.w - 8.0, b.x + min(b.w / 2.0, 40)), min(self.scr.h - BOTTOM - 8.0, b.y + min(b.h / 2.0, 30) + TOP - self.view.scroll)]
        return self.pointer

    def activate(self):
        if self.view.focus is None:
            return
        target = self.layout.targets[self.view.focus][0]
        if isinstance(target, Link) and target.video:
            self.watch(target.url)
        elif self.engine and target.jsid and (isinstance(target, Link) or target.kind in ("submit", "image", "checkbox", "radio", "file")):
            direct = isinstance(target, Link) and target.url and (lambda: self.go(target.url, referer=self.view.url))
            self.tell_page({"t": "click", "node": target.jsid, "at": self.place_of_press(target)}, direct or None, target.owner)
            self.wanted_files()
        elif isinstance(target, Link):
            if not target.url:
                return
            if target.frame and not target.frame[1]:
                self.message(target.frame[0], "It comes from %s, whose player or map needs a bigger browser than this one." % history.host(target.url))
                return
            self.go(target.url, referer=self.view.url, hint=target.download, frame=bool(target.frame))
        elif isinstance(target, Field):
            self.use_field(target)

    def place_of_press(self, target):
        """Where the pointer is, in CSS pixels of the window the target is in; None if the reader does not use it."""
        if not self.pointed or not self.layout.measured:
            return None
        zoom, *_, boxes = self.layout.measured
        x, y = self.pointer[0] / zoom, (self.pointer[1] - TOP) / zoom
        if target.owner:
            number = next((n for inside, n in self.layout.page.live if inside.kid is target.owner), 0)
            box = next((b for n, *b in boxes if n == number), None)
            if not box:
                return None
            edge = box[4:10] + [0] * 6
            x, y = x - box[0] - edge[0] - edge[4], y + self.view.scroll / zoom - box[1] - edge[1] - edge[5]
        return [round(x, 1), round(y, 1)]

    # ------------------------------------------------------------ YouTube
    @staticmethod
    def is_tube(url):
        return (tube.wants(url) or [""])[0] in ("home", "search", "list", "new")

    def ours(self):
        """Is the page on the screen one that we made?"""
        return self.view.url.startswith("about:") or self.is_tube(self.view.url)

    def tube_ready(self):
        """Is the helper there that knows YouTube? Asks before it gets it."""
        if self.tube.ready():
            return True
        if not self.tube.possible():
            self.message("YouTube", "It needs a newer system: Python %d.%d or later, and this console has %d.%d." % (tube.OLDEST + sys.version_info[:2]))
            return False
        if self.menu("YouTube", ["Download it (3 MB)", "Not now"], "YouTube's website is too big for this console. A free program, yt-dlp, can find and open its films instead. "
                     "It comes from its makers on GitHub, not from YouTube, and is not part of this browser.") != 0:
            return False
        return self.get_tube()

    def get_tube(self):
        state = [None, ""]
        try:
            self.busy("Getting the YouTube helper", lambda cancelled: self.tube.get(lambda *now: state.__setitem__(slice(None), now), cancelled), lambda: state)
            return True
        except net.Cancelled:
            pass
        except Exception as exc:                # the network, the card, their server
            print("yt-dlp:", type(exc).__name__, exc)
            self.message("Could not get the YouTube helper", net.explain(exc))
        return False

    def ask_tube(self, title, work, about=""):
        """work(cancelled) with the helper. If that fails and it is not new, once more with a new one. None if it did not work."""
        if not self.tube_ready():
            return None
        for again in (False, True):
            try:
                return self.busy(title, work, lambda: (None, about or "This takes a moment"))
            except net.Cancelled:
                return None
            except Exception as exc:
                print("YouTube:", type(exc).__name__, exc)
                if again or not getattr(exc, "outdated", False) or self.tube.age() < 1 or not self.get_tube():
                    self.message("YouTube", net.explain(exc))
                    return None

    def tube_known(self, url):
        """What yt-dlp said about this address a short while ago, or None."""
        came, found = self.tubed.get(url, (0, None))
        return found if time.time() - came < tube.FRESH else None

    def tube_page(self, url):
        """Our page for an address of YouTube, or None if it did not work."""
        (kind, what), films = tube.wants(url), tube.how_many(url)
        found = self.tube_known(url)
        if kind == "home":
            self.tube.warm()                    # a question will follow
        elif kind == "new" and not self.films.channels:
            found = {}
        elif not found:
            if kind == "search":
                found = self.ask_tube("Searching YouTube", lambda cancelled: self.tube.search(what, films, cancelled, tube.sort_of(url)))
            elif kind == "new":
                found = self.ask_tube("Asking for new videos", lambda cancelled: self.tube.news([c["id"] for c in self.films.channels], cancelled))
            else:
                found = self.ask_tube("Asking YouTube", lambda cancelled: self.tube.channel_or_list(what, films, cancelled))
            if not found:
                return None
            self.tubed.pop(url, None)
            self.tubed[url] = (time.time(), found)
            for old in list(self.tubed)[:-12]:
                del self.tubed[old]
        if kind == "search":
            self.past.search(what)
        return self.make_tube(url, found)

    def make_tube(self, url, found=None):
        seen = []
        for v in self.past.visits if self.data["history"] else ():
            asked = tube.wants(v["url"])
            if asked and asked[0] == "film" and len(seen) < 10:
                seen.append({"id": asked[1], "title": v["title"]})
        return Page(url, tube.page(self.OWN_CSS, url, found or self.tube_known(url) or {}, self.films, seen))

    def tube_entry(self, number):
        """What is known about a film, a channel or a playlist from the lists that were shown."""
        shelf = self.films
        lists = [[found] + (found.get("entries") or []) for _, found in reversed(list(self.tubed.values()))] + [shelf.later, list(shelf.seen.values()), shelf.channels]
        entry = next((e for some in lists for e in some if e.get("id") == number), None)
        if entry or not tube.CHANNEL.match(number):
            return entry
        # Shown as a channel, its id may be its name. Or only its films were.
        whole = next((some[0] for some in lists[:-3] if some[0].get("channel_id") == number), None)
        by = next((e for some in lists for e in some if e.get("channel_id") == number and e.get("channel")), None)
        found = whole or by
        return found and {"id": number, "title": found.get("channel") or found.get("title"), "channel": found.get("channel"), "image": whole and whole.get("image")}

    def keep_tube(self, what, number):
        """Follow a channel or keep a film for later, or not any more."""
        entry = self.tube_entry(number)
        if not entry:
            return
        kept = self.films.toggle(what, entry)
        if what == "channels":                  # what is new is another list now
            self.tubed = {u: f for u, f in self.tubed.items() if tube.wants(u)[0] != "new"}
        self.toast = (("You follow it now" if kept else "Not followed any more") if what == "channels" else "Kept for later" if kept else "Not kept any more", time.time() + 2)
        self.show_tube()

    def show_tube(self):
        """Show the page again that is on the screen: something in it changed. The chosen link stays chosen."""
        view = self.view
        if not self.is_tube(view.url) or not (tube.wants(view.url)[0] == "home" or self.tube_known(view.url) or view.page):
            return
        found = self.tubed.get(view.url, (0, None))[1]
        if found is None and tube.wants(view.url)[0] != "home":
            return
        link, place = self.chosen_link(), view.scroll
        view.page = self.make_tube(view.url, found)
        self.open_visit(view)
        view.goal, self.refocus = place, link and link.url
        if self.plain and link:
            view.focus = self.find_target(link)

    def tube_menu(self, link):
        """What X offers for a film or a channel on our pages. False if it is neither."""
        asked = tube.wants(link.url)
        if not asked or not self.is_tube(self.view.url):
            return False
        shelf, options, note = self.films, [], ""
        if asked[0] == "film":
            number = asked[1]
            entry = self.tube_entry(number) or {"id": number, "title": self.words_of(link)}
            at, share = shelf.place(number)
            title, by, note = entry["title"], str(entry.get("channel_id") or ""), str(entry.get("channel") or "")
            options.append(("Play on from " + video.clock(at) if at else "Play", lambda: self.watch_tube(number)))
            if at:
                options.append(("From the beginning", lambda: self.watch_tube(number, anew=True)))
            options.append(("Remove from what is for later" if shelf.has("later", number) else "Keep for later", lambda: self.keep_tube("later", number)))
            if tube.CHANNEL.match(by):
                options += [("More of this channel", lambda: self.go(tube.channel(by), referer=self.view.url)),
                            ("Remove from my channels" if shelf.has("channels", by) else "Add to my channels", lambda: self.keep_tube("channels", by))]
            options.append(("Find similar ones", lambda: self.go(tube.results(str(title)[:100]), referer=self.view.url)))
            if number in shelf.seen:
                options.append(("Delete from what I watched", lambda: self.forget_film(number)))
        elif asked[0] == "list" and tube.CHANNEL.match((re.search(r"/channel/([^/]+)/videos$", asked[1]) or ["", ""])[1]):
            number = asked[1].split("/")[-2]
            entry = self.tube_entry(number)
            if not entry:
                return False
            title = entry["title"]
            options = [("Open", lambda: self.go(link.url, referer=self.view.url)),
                       ("Remove from my channels" if shelf.has("channels", number) else "Add to my channels", lambda: self.keep_tube("channels", number))]
        else:
            return False
        pick = self.menu(self.fit(str(title), 18, min(self.scr.w - 24, 600) - 60), [o[0] for o in options], note, signs=[self.sign(o[0]) for o in options])
        if pick is not None:
            options[pick][1]()
        return True

    def forget_film(self, number):
        self.films.drop(number)
        url = tube.address(number)
        self.past.visits = [v for v in self.past.visits if v["url"] != url]
        self.past.changed = True
        self.past.save()
        self.show_tube()

    def watch_tube(self, number, anew=False):
        """Play a film, and then others of the list it is in, if that is wanted."""
        view, shelf = self.view, self.films
        entries = (self.tubed.get(view.url, (0, None))[1] or {}).get("entries") or [] if view and self.is_tube(view.url) else []
        row = [e for e in entries if tube.kind(e) == "film"]
        follows = bool(view) and urllib.parse.urlsplit(view.url).path == "/playlist"
        began = number
        while number:
            entry = self.tube_entry(number) or {}
            film = self.ask_tube("Opening the video", lambda cancelled: self.tube.film(number, cancelled), str(entry.get("title") or ""))
            if not film:
                break
            self.past.visit(tube.address(number), film.title)
            film.start = 0.0 if anew else shelf.place(number)[0]
            entry = {"id": number, "title": film.title, "channel": film.channel or entry.get("channel"), "channel_id": film.channel_id or entry.get("channel_id")}
            film.note = lambda at, length, entry=entry: shelf.note(entry, at, length)
            at = next((n for n, e in enumerate(row) if e["id"] == number), None)
            after = row[at + 1] if at is not None and at + 1 < len(row) else None
            film.before, film.after = at is not None and at > 0, after is not None
            if memory.short(memory.FILM):
                self.tube.rest()
            how, anew = self.watch(film.url, "https://www.youtube.com/", film), False
            if how == "end" and follows and after and self.up_next(after):
                how = "next"
            number = after["id"] if how == "next" and after else row[at - 1]["id"] if how == "previous" and film.before else None
            if number:
                began = number
        if view and view is self.view and self.is_tube(view.url):
            place = tube.address(began)
            chosen = self.chosen_link()
            if chosen and chosen.url != place:          # the list follows to the film that was watched last
                view.focus = next((n for n, (t, _) in enumerate(self.layout.targets) if isinstance(t, Link) and t.url == place), view.focus)
                if view.focus is not None and not self.on_screen(view.focus):
                    self.scroll_to(self.layout.targets[view.focus][1][0].y - self.body // 3)
            if tube.wants(view.url)[0] == "home":
                self.show_tube()

    def up_next(self, entry, wait=6):
        """The next film of a playlist begins by itself. False if the reader does not want it."""
        end = time.time() + wait
        self.opens()
        while time.time() < end:
            x, y, w, _ = self.panel("Next video", 130, "A now   B back to the list")
            self.scr.text(x, y, self.fit(str(entry["title"]), 17, w), 17, BAR_FG)
            self.scr.round(x, y + 36, w, 8, 4, KEY)
            self.scr.round(x, y + 36, max(8, w * min(1.0, 1 - (end - time.time()) / wait)), 8, 4, PANEL_HI)
            for key in self.dialog()[0]:
                if key in ("a", "l3", "r1"):
                    return True
                if key == "b":
                    return False
        return True

    def get_ffmpeg(self, why):
        if not video.ffmpeg():
            state = [None, why]
            self.busy("Getting the video and music player",
                      lambda cancelled: video.install(lambda text: state.__setitem__(1, text), cancelled), lambda: state)

    unheard = None              # the engine whose page wants to play a sound, while there is no ffmpeg

    def get_player(self):
        eng, self.unheard = self.unheard, None
        if eng is not self.engine:
            return
        try:
            self.get_ffmpeg("Needed once, to play music")
        except net.Cancelled:
            pass
        except Exception as exc:                # the network, the card, their server
            print("no player:", type(exc).__name__, exc)
            self.message("Music needs ffmpeg", str(exc) if isinstance(exc, video.CannotInstall) else net.explain(exc))
        if not video.ffmpeg():
            eng.sounds.refused()

    def watch(self, url, referer=None, film=None):
        """Play a video, full screen. Gets ffmpeg first, if the console has none. Returns how it ended, see Player.run, or None."""
        referer = referer or (self.view.url if self.view else "")
        if engine.private(url) and not engine.private(referer):
            self.message("Could not play the video", "A website may not reach into your home network.")
            return
        try:
            self.hush()
            self.get_ffmpeg("Needed once, to play videos")
            return video.Player(self, url, referer, film).run()
        except net.Cancelled:
            pass
        except video.CannotInstall as exc:
            self.message("Videos need ffmpeg", str(exc))
        except Exception as exc:                # any site, any file
            print("video failed:", type(exc).__name__, exc)
            self.message("Could not play the video", net.explain(exc))

    def use_field(self, f):
        if f.kind in ("submit", "image"):
            self.submit(f.form, f)
            return
        if f.kind == "file":
            files = self.choose_files(self.site(self.view.url), f.multiple, f.accept)
            if files is None:
                return
            f.files, f.value = files, ", ".join(map(os.path.basename, files))[:200]
        elif f.kind == "checkbox":
            f.checked = not f.checked
        elif f.kind == "radio":
            for other in f.form.fields:
                if other.kind == "radio" and other.name == f.name:
                    if other.checked != (other is f):
                        other.checked = other is f
                        self.show_field(other)
        elif f.kind == "range":
            value = self.slide(f)
            if value is None:
                return
            f.value = value
            if self.engine and f.jsid:
                self.show_field(f)
                self.tell_page({"t": "input", "node": f.jsid, "value": f.value}, owner=f.owner)
                return
        elif f.kind == "select":
            if f.options:
                values = [v for _, v in f.options]
                pick = self.menu(f.hint or "Choose", [t or "-" for t, _ in f.options],
                                 start=values.index(f.value) if f.value in values else 0)
                if pick is not None:
                    f.value = values[pick]
                    if self.engine and f.jsid:
                        self.show_field(f)
                        self.tell_page({"t": "input", "node": f.jsid, "value": f.value}, owner=f.owner)
                        return
        else:
            searching = f.kind == "search" or f.kind == "text" and f.name.lower() in ("q", "query", "search", "s")
            home, hints = self.view.url == "about:home", None
            own = lambda typed, limit=3: self.past.suggest(typed, pages=False, limit=limit)     # noqa: E731
            if f.name == "search_query" and self.is_tube(self.view.url) and self.tube.ready():
                self.tube.warm()
                hints = tube.Hints(own) if self.data["hints"] else None
            try:
                text = self.keyboard(f.hint or "Type", f.value, f.kind == "password", self.suggest if home else hints or (own if searching else None))
            finally:
                if hints:
                    hints.close()
            if text is None:
                return
            if home:
                self.open_text(text)
                return
            if searching:
                self.past.search(text)
            f.value = text
            entries = [o for o in f.form.fields if o.kind not in ("hidden", "submit", "image", "checkbox", "radio", "select", "file")]
            if self.engine and f.jsid:
                self.show_field(f)
                self.tell_page({"t": "input", "node": f.jsid, "value": text,
                                "enter": f.kind != "textarea" and bool(text) and
                                (len(entries) == 1 or f.kind == "search")}, owner=f.owner)
                return
            if len(entries) == 1 and f.kind != "textarea" and text:
                self.submit(f.form, None)
                return
        self.show_field(f)

    # ------------------------------------------------------------ sending files
    choosing = None             # (engine, what its page asked for)

    def wanted_files(self):
        """A page asked for files after something was pressed."""
        (eng, m), self.choosing = self.choosing or (None, None), None
        if not eng or eng is not self.engine:
            return
        files = self.choose_files(self.site(self.view.url), bool(m.get("multiple")), str(m.get("accept") or ""))
        if files is None or eng is not self.engine:
            return
        try:
            message = eng.choose(m["node"], files, [file_type(p) for p in files])
        except OSError as exc:
            self.message("Not sent", net.explain(exc))
            return
        self.tell_page(message)

    @staticmethod
    def accepts(accept, name):
        """Is that a kind of file the page asks for?"""
        kinds = [k.strip().lower() for k in accept.split(",") if k.strip()]
        kind = file_type(name)
        return not kinds or any(name.lower().endswith(k) if k.startswith(".") else k in ("*", "*/*") or
                                (kind.startswith(k[:-1]) if k.endswith("/*") else kind == k) for k in kinds)

    def choose_files(self, site, several, accept):
        """Paths of files on the card to send, [] for none, or None if nothing changes."""
        files = []
        while True:
            path = self.choose_file("Send a file to " + site, accept)
            if not path:
                return files or None
            if path not in files:
                files.append(path)
            if sum(map(os.path.getsize, files)) > net.MAX_UPLOAD:
                files.remove(path)
                self.message("Too large", "All files together may have %s." % net.human(net.MAX_UPLOAD))
            if not several:
                if files:
                    return files
            elif self.menu("%d file%s chosen" % (len(files), "" if len(files) == 1 else "s"), ["Done", "Add another one"],
                           "\n".join(map(os.path.basename, files[-6:]))) != 1:
                return files or None

    def choose_file(self, title, accept):
        starts = [("Newest pictures", None)] if self.accepts(accept, "a.png") else []
        starts += [("Downloads", self.inbox())] if os.path.isdir(self.inbox()) else []
        starts += [("All folders" + (" on " + r if len(self.roots) > 1 else ""), r) for r in self.roots]
        while True:
            pick = self.menu(title, [s[0] for s in starts], "Only the file you choose is sent.")
            if pick is None:
                return None
            if starts[pick][1]:
                path = self.file_in(starts[pick][1], accept)
            else:
                try:
                    found = [p for p in self.busy("Looking for pictures", lambda cancelled: games.newest_pictures(self.roots), lambda: (None, "")) if self.accepts(accept, p)]
                except net.Cancelled:
                    continue
                if not found:
                    self.message("Newest pictures", "There are none next to your games. Emulators can save screenshots there.")
                    continue
                pick = self.menu("Newest pictures", ["%s   (%s)" % (os.path.basename(p), os.path.basename(os.path.dirname(p))) for p in found])
                path = found[pick] if pick is not None else None
            if path:
                return path

    def file_in(self, top, accept):
        folder, everything = top, False
        while True:
            try:
                # Not our own folder: the logins are there.
                entries = [e for e in os.scandir(folder) if not e.name.startswith(".") and os.path.realpath(e.path) not in (APP_DIR, os.path.dirname(os.path.realpath(DATA_FILE)))]
                inner = sorted((e.name for e in entries if e.is_dir()), key=str.lower)
                names = sorted((e.name for e in entries if e.is_file()), key=str.lower)
            except OSError:
                inner = names = []
            fit = [n for n in names if everything or self.accepts(accept, n)]
            more = ["Show other kinds of files too"] if len(fit) < len(names) else []
            pick = self.menu(folder, [n + "/" for n in inner] + fit + more, "" if inner or names else "This folder is empty.")
            if pick is None:
                if folder == top:
                    return None
                folder = os.path.dirname(folder)
            elif pick < len(inner):
                folder = os.path.join(folder, inner[pick])
            elif pick < len(inner) + len(fit):
                return os.path.join(folder, fit[pick - len(inner)])
            else:
                everything = True

    def submit(self, form, clicked):
        if not form.action:
            self.message("Form", "This form needs a full browser.")
            return
        try:
            url, data = form_request(form, clicked)
        except (OSError, net.FetchError) as exc:        # the file is gone, or grew
            self.message("Not sent", net.explain(exc))
            return
        self.go(url, data, referer=self.view.url)

    def engine_url(self):
        return dict(ENGINES).get(self.data["engine"], ENGINES[0][1])

    def address(self):
        here = self.view.url if self.view.url.startswith("http") else ""
        self.open_text(self.keyboard("Search or type an address", here, suggest=self.suggest, whole=True))

    def from_phone(self):
        """A code to scan with a phone, which then can send files and addresses, and fetch saved games."""
        address = phone.own_address()
        if not address:
            self.message(self.PHONE, "The console is not connected. Turn on wifi first: Options > Wifi in the games menu.")
            return
        def opened(at):
            return phone.Mailbox(at, self.inbox(), self.roots, self.downloads.writing, lambda: sum(job.missing() for job in self.downloads.active()), self.reports())
        box = opened(address)
        code, looked, gone = phone.code(box.url), time.monotonic(), 0
        self.opens()
        try:
            while box.text is None or box.coming():
                self.draw_phone(box, code, gone > 1)
                if time.monotonic() - looked > 2:       # the wifi came back with another address, maybe after a sleep
                    looked, now = time.monotonic(), phone.own_address()
                    gone = 0 if now == address else gone + 1
                    if gone > 1 and now and not box.coming():
                        old, box, address, gone = box, opened(now), now, 0
                        old.close()
                        box.go_on(old)
                        code = phone.code(box.url)
                if "b" in self.events(60 if box.coming() else 100):
                    if not box.coming() or self.menu("Still sending", ["Go on", "Stop it"], "What has not arrived yet is not kept.") == 1:
                        break
                self.sort_arrivals(box)
                self.collect_downloads()
                self.ask_unpack()
        finally:
            box.close()
        if box.text is not None:
            self.open_text(box.text)
        elif self.view.url == "about:downloads":
            self.list_downloads()

    PHONE = "Phone: files and saves"

    def draw_phone(self, box, code, lost=False):
        s, rows = self.scr, list(box.rows) if box.seen or not box.moved else []
        x, y, w, h = self.panel(self.PHONE, 400, "B " + ("done" if rows else "cancel" if not box.seen else "close"))
        if not rows:
            each = (h - 4) // (len(code) + 8)
            side = each * (len(code) + 8)
            s.fill(x, y, side, side, (255, 255, 255))
            for r, line in enumerate(code):
                for c, dark in enumerate(line):
                    if dark:
                        s.fill(x + (c + 4) * each, y + (r + 4) * each, each, each, (0, 0, 0))
            words = ("The wifi is gone. Waiting for it to come back..." if lost else
                     "The wifi has changed, and so has the code. Please scan it again." if box.moved and not box.seen else
                     "Your phone is connected. Choose there what to do.\n\nKeep this open until you are done." if box.seen else
                     "Scan this with the camera of your phone. It has to be in the same wifi.\n\nThere you can send games and other files, "
                     "copy saved games and screenshots to the phone, or paste an address.")
            for n, line in enumerate(self.wrap(words, 16, w - side - 20)):
                s.text(x + side + 20, y + 4 + n * 22, line, 16, BAR_FG)
            s.show()
            return
        fits = h // 46
        # What is under way first, then what came last.
        rows = sorted(reversed(rows), key=lambda row: row.state != "coming")
        for n, row in enumerate(rows[:fits]):
            top = y + n * 46
            if row.state == "coming":
                speed = row.got / max(0.5, time.time() - row.began)
                words, ink = "%s of %s   %s/s" % (net.human(row.got), net.human(row.size), net.human(speed)), BAR_DIM
                s.round(x, top + 40, w, 3, 1, KEY)
                s.round(x, top + 40, max(3, w * row.got // max(1, row.size)), 3, 1, PANEL_HI)
            else:
                words, ink = row.words, {"good": (127, 214, 160), "bad": (255, 157, 143)}.get(row.state, (255, 201, 107))
            s.text(x, top, self.fit(row.name, 16, w), 16, BAR_FG)
            s.text(x, top + 20, self.fit(words, 14, w), 14, ink)
        if len(rows) > fits:
            more = "and %d more" % (len(rows) - fits)
            s.text(x + w - s.measure(more, 13)[0], y + h + 6, more, 13, BAR_DIM)
        s.show()

    def sort_arrivals(self, box):
        """Bring what came from the phone to its place. What is not certain is asked about once everything is here."""
        for row in box.rows:
            if row.job and not row.job.active:
                error, row.job = row.job.error, None
                if isinstance(error, archive.Clash):
                    row.over(True, "It is there already. Look at the console")
                else:
                    row.over(not error, net.explain(error) if error else "Unpacked in " + row.words.split(" in ")[-1])
        here = [row for row in box.rows if row.state == "here"]
        # A playlist or .cue takes its discs along, and a save needs to find its game.
        rank = {".m3u": 1, ".cue": 2, ".ccd": 2, ".gdi": 2, ".mds": 2}
        here.sort(key=lambda row: 5 if saves.SAVE.search(row.name) else rank.get(games.ext(row.name), 3 if games.ext(row.name) in games.DISCS else 0))
        for row in here:
            self.data["downloads"] = ([p for p in self.data["downloads"] if p != row.path] + [row.path])[-50:]
            together = saves.SAVE.search(row.name) or games.ext(row.name) in games.DISCS
            if row.words == "Sent" and not (together and (not box.calm() or any(r.job for r in box.rows))):
                row.words = "Next..."
                self.bring_arrival(row, False)
                return                          # show it before the next one
        here = [row for row in here if row.words != "Sent"]
        if here and box.calm():
            here[0].words = "Answer on the console"
            self.bring_arrival(here[0], True)

    def bring_arrival(self, row, ask):
        """Returns nothing; row says how it went. If it is still "here" afterwards, it has to be asked about."""
        path = row.path
        if not os.path.exists(path):
            row.over(True, "Went along with its game")
            return
        try:
            items = saves.look(path, self.roots, row.name)
            if items is not None:
                self.bring_saves(row, items, ask)
                return
            if not self.unplaced(path):
                self.save_data()
                row.over(True, "In " + os.path.basename(os.path.dirname(path)))
                return
            self.extras, new = "", path
            if ask:
                self.quiet = True
                try:
                    new = self.settle(path)
                finally:
                    self.quiet = False
            elif self.data["placing"]:
                try:
                    new = self.place(path, ask=False)
                    if new != path:
                        self.moved(path, new)
                except Later:
                    pass
        except Quit:
            raise
        except net.Cancelled:
            new = path
        except Exception as exc:                # damaged, card full, read-only card...
            print("from the phone:", type(exc).__name__, exc)
            row.over(False, "It is in downloads. " + net.explain(exc))
            return
        job = next((job for job in self.unpackings if job.path == path), None)
        if job:
            row.state, row.job, row.words = "waiting", job, "Being unpacked in " + os.path.basename(job.folder)
        elif new != path:
            row.over(True, "In " + os.path.basename(os.path.dirname(new)))
        elif ask:
            row.over(True, "Stays in downloads")
        else:
            row.words = "Waits for an answer on the console"

    def bring_saves(self, row, items, ask):
        """Saved games that came back from the phone."""
        several = [item for item in items if len(item.targets) > 1 and not os.path.exists(item.target)]
        old = [item for item in items if item.replaces()]
        if not any(item.target for item in items):
            row.over(False, "There is no game with this name on the card. It is in downloads")
            return
        if (several or old) and not ask:
            row.words = "Waits for an answer on the console"
            return
        for item in several[:20]:
            name = os.path.basename(item.target)
            pick = self.menu("Which game is it for?", ["In " + os.path.dirname(t) for t in item.targets] + ["Leave it out"], name)
            item.targets = [item.targets[pick]] if pick is not None and pick < len(item.targets) else []
        old = [item for item in items if item.replaces()]
        if old:
            names = ", ".join(os.path.basename(item.target) for item in old[:3]) + (" and %d more" % (len(old) - 3) if len(old) > 3 else "")
            fresh = len([item for item in items if item.target and not item.same()]) - len(old)
            options = ["Replace"] + ["Only add the %d new" % fresh] * bool(fresh) + ["Cancel"]
            pick = self.menu("Put saved games back", options, "%s %s on the card already, with other contents.\n"
                             "What is replaced is kept in %s." % (names, "is" if len(old) == 1 else "are", saves.old_folder(self.roots)))
            if pick is None or pick == len(options) - 1:
                self.forget_arrival(row)
                row.over(True, "Nothing was changed")
                return
            if pick == 1:
                items = [item for item in items if item not in old]
        lost = len([item for item in items if not item.target])
        count, _ = self.busy("Putting saved games back", lambda cancelled: saves.put_back(row.path, items, self.roots), lambda: (None, row.name))
        if not lost:
            self.forget_arrival(row)
        words = "These saves are on the card already" if not count else "%d saves put back" % count
        if count == 1:
            done = next(item.target for item in items if item.target)
            words = "Put back as %s in %s" % (os.path.basename(done), os.path.basename(os.path.dirname(done))) if len(items) == 1 else "1 save put back"
        row.over(True, words + (". %d without a game here: the file is in downloads" % lost if lost else ""))

    def forget_arrival(self, row):
        """The phone has it, and it is not needed here any more."""
        games.remove([row.path])
        self.data["downloads"] = [p for p in self.data["downloads"] if p != row.path]
        self.save_data()

    def suggest(self, typed):
        return self.past.suggest(typed, self.data["bookmarks"])

    def open_text(self, text):
        """Open what was typed: an address, or words to search for."""
        text = (text or "").strip()
        if not text:
            return
        if text.startswith("about:"):
            url = text
        elif "://" in text:
            url = text
        elif " " not in text and ("." in text.split("/")[0] or text.startswith("localhost")):
            url = "https://" + text
        else:
            self.past.search(text)
            url = self.engine_url() + urllib.parse.quote_plus(text)
        try:
            self.go(url if url.startswith("about:") else clean_url(url), referer=None)
        except (ValueError, UnicodeError):
            self.message("Address", "That is not a valid address:\n" + text)

    # ------------------------------------------------------------ main menu
    @staticmethod
    def site(url):
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host

    def scripts_on(self, url):
        return self.data["javascript"] and self.site(url) not in self.data["scriptless"]

    def toggle_scripts(self):
        """Scripts of this one site; the page opens again."""
        view, site, off = self.view, self.site(self.view.url), self.data["scriptless"]
        if site in off:
            off.remove(site)
        else:
            off.append(site)
        self.save_data()
        self.go(view.url, view.data, view.referer, replace=True)

    SIGNS = (("Type", "pen"), ("Start", "house"), ("Reload", "rotate-right"), ("Remove", "star"), ("Bookmark", "o:star"), ("Unpin", "thumbtack-slash"),
             ("Pin", "thumbtack"), ("Open the", "arrow-up-right-from-square"), ("Open pages", "o:clone"), ("Keep", "download"), ("Kept", "file-lines"), ("Delete", "xmark"), ("Find", "magnifying-glass"), ("Back 30", "arrow-left"), ("Back", "file-lines"),
             ("Reading", "book-open"), ("Phone", "mobile-screen"), ("History", "clock-rotate-left"), ("Downloads", "download"), ("Games", "gamepad"), ("Free", "gamepad"), ("Apps", "download"),
             ("Zoom", "magnifying-glass-plus"), ("Scripts", "code"), ("Settings", "gear"), ("Buttons", "circle-question"), ("Report", "pen"), ("Update", "circle-arrow-up"),
             ("Exit", "right-from-bracket"), ("Open", "arrow-right"), ("Playing", "music"), ("Paused", "music"), ("Play", "music"), ("Pause", "pause"), ("Stop", "xmark"), ("Add", "o:star"),
             ("Radio", "tower-broadcast"), ("Next", "arrow-right"), ("Previous", "arrow-left"), ("Forward", "arrow-right"), ("From", "clock-rotate-left"), ("More of", "file-lines"), ("Download it", "download"), ("Rename", "pen"), ("Move", "arrow-left"))

    def sign(self, words):
        return next((sign for start, sign in self.SIGNS if words.startswith(start)), "")

    def chosen_link(self):
        """The link that is chosen now, if it leads to a website."""
        chosen = self.layout.targets[self.view.focus][0] if self.view.focus is not None else None
        return chosen if isinstance(chosen, Link) and chosen.url and chosen.url.startswith("http") else None

    def open_link_beside(self, link):
        self.open_beside(lambda: self.go(link.url, referer=self.view.url, hint=link.download, replace=True))

    def words_of(self, link):
        """What a link says, or its address."""
        said = "".join((" " if i[3] else "") + i[1] for i in self.view.page.items if i[0] == "word" and i[2].link is link)
        return " ".join(said.split())[:120] or history.host(link.url)

    def link_menu(self):
        """What can be done with the chosen link, like the right button of a mouse."""
        link = self.chosen_link()
        if not link:
            chosen = self.layout.targets[self.view.focus][0] if self.view.focus is not None else None
            game = (getattr(chosen, "url", "") or "").partition("about:homebrew?")[2]
            if game:
                self.about_game(game)
                return
            app = (getattr(chosen, "url", "") or "").partition("about:apps?")[2]
            if app:
                self.about_app(app)
                return
            if self.sound_menu(getattr(chosen, "url", "") or ""):
                return
            number = (getattr(chosen, "url", "") or "").partition("about:kept?")[2]
            if number.isdigit():
                name = next((p[2] or p[1] for p in self.shelf.all() if p[0] == int(number)), "")
                pick = self.menu(self.fit(name, 18, min(self.scr.w - 24, 600) - 60), ["Open", "Delete from the card"], signs=("arrow-right", "xmark"))
                if pick is not None:
                    (self.open_kept if pick == 0 else self.drop_kept)(int(number))
                return
            self.main_menu()
            return
        if self.tube_menu(link):
            return
        url, marks, name = link.url, self.data["bookmarks"], self.words_of(link)
        at = next((n for n, b in enumerate(marks) if b[1] == url), None)
        pinned = any(p[1] == url for p in self.data["pinned"])
        if at is not None:
            name = marks[at][0]

        def keep(what, new, words):
            self.data[what] = new
            self.save_data()
            self.toast = (words, time.time() + 2.5)
            if self.view.url == "about:home":       # it shows them
                place = self.view.scroll
                self.go("about:home", replace=True)
                self.scroll_to(place)

        def rename():
            new = " ".join((self.keyboard("Name of the bookmark", name, whole=True) or "").split())
            if new:
                keep("bookmarks", marks[:at] + [[new, url]] + marks[at + 1:], "Renamed")

        options = [("Open", self.activate)]
        if not link.video:
            options.append(("Open the link in a new page", lambda: self.open_link_beside(link)))
        if at is None:
            options.append(("Bookmark the link", lambda: keep("bookmarks", marks + [[name, url]], "Bookmarked")))
        else:
            options.append(("Rename the bookmark", rename))
            if at:
                options.append(("Move the bookmark to the front", lambda: keep("bookmarks", [marks[at]] + marks[:at] + marks[at + 1:], "Moved")))
            options.append(("Remove the bookmark", lambda: keep("bookmarks", marks[:at] + marks[at + 1:], "Bookmark removed")))
        if pinned:
            options.append(("Unpin from the start page", lambda: keep("pinned", [p for p in self.data["pinned"] if p[1] != url], "Unpinned")))
        pick = self.menu(self.fit(name, 18, min(self.scr.w - 24, 600) - 60), [o[0] for o in options], self.broken(url, 16, min(self.scr.w - 24, 600) - 28),
                         signs=[self.sign(o[0]) for o in options])
        if pick is not None:
            options[pick][1]()

    def main_menu(self):
        """Everything on one screen: on top what can be done with this page, below it where else to go."""
        view, rows = self.view, []
        web = view.url.startswith("http")
        if self.sounding:
            rows.append(("line", [Cell(self.explain("music"), self.explain("music"), "music", self.music_menu, on=True)]))
        if web:
            marked = any(b[1] == view.url for b in self.data["bookmarks"])
            pinned = any(p[1] == view.url for p in self.data["pinned"])
            strip = [Cell("Reload", "Load this page again", "rotate-right", lambda: self.go(view.url, view.data, view.referer, replace=True)),
                     Cell("Bookmark", "Remove bookmark" if marked else "Bookmark this page", "star" if marked else "o:star", self.toggle_bookmark, on=marked),
                     Cell("Pin", "Unpin from the start page" if pinned else "Pin to the start page", "thumbtack-slash" if pinned else "thumbtack", self.toggle_pin, on=pinned)]
            if not getattr(view, "raw", None):
                reading = getattr(view, "reading", False)
                strip += [Cell("Find", "Find on this page", "magnifying-glass", self.find_words),
                          Cell("Read", "Back to the full page" if reading else "Reading view", "book-open", self.back if reading else self.read, on=reading)]
                if view.kept is not None:
                    strip += [Cell("Today", "Open the page of today", "arrow-up-right-from-square", lambda: self.go(view.url, replace=True)),
                              Cell("Delete", "Delete it from the card", "xmark", lambda: self.drop_kept(view.kept))]
                else:
                    strip.append(Cell("Keep", "Keep this page offline", "download", self.keep_page))
            strip.append(Cell("%d%%" % self.percent(), "Zoom: %d%%" % self.percent(), "magnifying-glass-plus", self.pick_zoom))
            if self.data["javascript"] and engine.available():
                on = self.scripts_on(view.url)
                strip.append(Cell("Scripts", "Scripts on %s: %s" % (self.site(view.url), "on" if on else "off"), "code", self.toggle_scripts, on=on))
            link = self.chosen_link()
            if link and not link.video:
                strip.insert(0, Cell("Open link", "Open the link in a new page", "arrow-up-right-from-square", lambda: self.open_link_beside(link)))
            rows.append(("strip", strip))
        loads, new = self.downloads.active(), update.newer(self.data["latest"])
        blue, green, purple, orange, teal, red, grey = (43, 111, 196), (47, 143, 91), (138, 85, 215), (192, 106, 31), (35, 136, 156), (194, 69, 107), (84, 96, 122)
        rows += [
            ("tiles", [Cell("Address", "Type an address or search", "pen", self.address, blue),
                       Cell("Start page", "Start page and bookmarks", "house", lambda: self.go("about:home"), blue),
                       Cell("Open pages", "Open pages: %d" % (len(self.others) + 1), "o:clone", self.open_pages, blue, str(len(self.others) + 1)),
                       Cell("History", "History", "clock-rotate-left", lambda: self.go("about:history"), blue)]),
            ("tiles", [Cell("Downloads", "Downloads" + (": " + self.downloads.summary() if loads else ""), "download", lambda: self.go("about:downloads"), green,
                            str(len(loads)) if loads else ""),
                       Cell("Games on this card", "Games on this card", "sd-card", self.browse_games, green),
                       Cell("Phone", self.PHONE, "mobile-screen", self.from_phone, teal),
                       Cell("Kept pages", "Kept pages, to read offline", "file-lines", lambda: self.go("about:kept"), teal)]),
            ("tiles", [Cell("Free games", "Free games", "gamepad", lambda: self.go("about:homebrew"), red),
                       Cell("Apps and ports", "Apps and ports", "puzzle-piece", lambda: self.go("about:apps"), orange),
                       Cell("Radio, podcasts", "Radio and podcasts", "tower-broadcast", lambda: self.go("about:listen"), purple),
                       Cell("Settings", "Settings", "gear", self.settings, grey)]),
            ("small", [Cell("Buttons", "Buttons", "circle-question", self.help),
                       Cell("Report", "Report a problem", "pen", self.report_problem),
                       Cell("Update" if new else "Updates", "Update to %s" % self.data["latest"] if new else "Updates", "circle-arrow-up", self.update, on=new),
                       Cell("Exit", "Exit browser", "right-from-bracket", self.leave)])]
        cell = self.board((view.page.title if view.page else "") or "Menu", rows)
        if cell:
            cell.act()

    def settings(self):
        d, view = self.data, self.view
        before = dict(d)

        def switch(name, key, off, on):
            return name, (off, on), int(d[key]), lambda n: d.update({key: bool(n)})

        def zoom(n):
            d["zoom"], self.zoom_at = ZOOMS[n], time.time()

        def rows():
            names = [n for n, _ in ENGINES]
            return [
                ("Look", "palette", [
                    ("Zoom", ["%d%%" % self.percent(z) for z in ZOOMS],
                     min(range(len(ZOOMS)), key=lambda n: abs(ZOOMS[n] - d["zoom"])), zoom),
                    switch("Page style", "styled", "simple text", "full"),
                    switch("Website colors", "dark", "as usual", "dark, if they have it"),
                    switch("Website fonts", "fonts", "off", "on"),
                    switch("Pictures", "images", "off", "on"),
                    switch("Moving pictures", "motion", "off", "on")]),
                ("General", "sliders", [
                    switch("Left stick", "pointer", "jumps between links", "mouse pointer"),
                    switch("Animations", "lively", "off", "on"),
                    switch("Downloaded games", "placing", "ask where", "to their folder by themselves"),
                    switch("Music of a website", "onward", "ends with its page", "goes on afterwards")]),
                ("Search", "magnifying-glass", [
                    ("Search with", names, names.index(d["engine"]) if d["engine"] in names else 0,
                     lambda n: d.update(engine=names[n])),
                    switch("If Google refuses", "elsewhere", "ask", "use %s" % (d["engine"] if d["engine"] != "Google" else names[0])),
                    switch("YouTube suggestions", "hints", "off", "while you type a search")]),
                ("Privacy", "lock", [
                    switch("JavaScript", "javascript", "off", "on"),
                    switch("Ads and trackers", "ads", "skipped", "allowed"),
                    ("Website logins", "kept on the card" if d["stay"] else "until you close the browser", None, self.login_settings),
                    ("History", "on" if d["history"] else "off", None, self.history_settings),
                    ("Saved website files", "on" if d["cache"] else "off", None, self.saved_files)])]
        try:
            self.switches("Settings", rows, grouped=True)
        finally:
            self.save_data()
        self.pointed = 0
        changed = {k for k in before if before[k] != d[k]}
        if view is not self.view:
            return
        if view.url.startswith("http") and changed & {"javascript", "ads"} or "dark" in changed and self.engine:
            self.go(view.url, view.data, view.referer, replace=True)
        elif changed & {"images", "motion", "fonts", "styled", "dark"}:
            view.goal = view.scroll
            self.open_visit(view)
        elif view.url in ("about:home", "about:history", "about:listen") and changed & {"engine", "history"}:
            self.go(view.url, replace=True)

    def leave(self):
        raise Quit()

    def toggle_bookmark(self):
        url = self.view.url
        kept = [b for b in self.data["bookmarks"] if b[1] != url]
        if len(kept) == len(self.data["bookmarks"]):
            kept.append([self.view.page.title or url, url])
        self.data["bookmarks"] = kept
        self.save_data()

    def toggle_pin(self):
        url = self.view.url
        kept = [p for p in self.data["pinned"] if p[1] != url]
        if len(kept) == len(self.data["pinned"]):
            if len(kept) >= MAX_PINNED:
                self.message("Pin to the start page", "%d pages are pinned. Unpin one first: open it, then use this menu." % MAX_PINNED)
                return
            kept.append([self.view.page.title or url, url])
            self.toast = ("Pinned to the start page", time.time() + 3)
        self.data["pinned"] = kept
        self.save_data()

    def size(self):
        """Text size for the page on the screen."""
        return max(OWN_ZOOM, self.data["zoom"]) if self.ours() else self.data["zoom"]

    def percent(self, size=None):
        return int(round((size or self.data["zoom"]) / 18.0 * 20)) * 5

    def pick_zoom(self):
        now = min(range(len(ZOOMS)), key=lambda n: abs(ZOOMS[n] - self.data["zoom"]))
        pick = self.menu("Zoom", ["%d%%" % self.percent(z) for z in ZOOMS], start=now)
        if pick is not None:
            self.set_zoom(ZOOMS[pick])

    def zoom(self, by):
        """One step bigger (1) or smaller (-1)."""
        now = self.data["zoom"]
        steps = [z for z in ZOOMS if (z - now) * by > 0]
        self.set_zoom((steps[0] if by > 0 else steps[-1]) if steps else now)

    def set_zoom(self, size):
        self.toast = ("%d%%" % self.percent(size), time.time() + 1.2)
        if size != self.data["zoom"]:
            self.data["zoom"], self.zoom_at = size, time.time()

    def collect_zoom(self):
        """Lay the page out again once the reader has stopped changing the zoom."""
        if not self.zoom_at or time.time() - self.zoom_at < 0.3:
            return False
        self.zoom_at = 0
        self.save_data()
        if self.painter:
            self.painter.load(self.view.page, self.size(), self.view.page.scripts or self.view.page.js)
        self.relayout()
        return True

    def history_settings(self):
        pick = self.menu("History", ["Delete the history now",
                                     "Keep a history: %s" % ("on" if self.data["history"] else "off")],
                         "Visited pages, how far you read them, and what you searched for. It stays on this card. Turning it off deletes it.")
        if pick is None:
            return
        self.past.clear()
        self.tuner.forget()
        self.films.forget()
        self.session.clear()
        for visits, view in self.others + [[self.history, self.view]]:
            for visit in visits + [view]:
                visit.private = True
        self.icons.clear()
        self.shots.clear()
        try:
            os.remove(DATA_FILE + ".bak")
        except OSError:
            pass
        self.data["google"] = ""
        net.set_page_cookie(GOOGLE, "SOCS=; Domain=.google.com; Path=/; Max-Age=0")
        self.save_data()
        if pick == 1:
            self.data["history"] = self.films.on = self.tuner.on = self.past.on = self.session.on = self.icons.on = self.shots.on = not self.data["history"]
            self.save_data()
        self.message("History", "A history is kept from now on." if pick == 1 and self.past.on else "It is deleted.")

    def login_settings(self):
        on = self.data["stay"]
        pick = self.menu("Website logins", ["Forget them when the browser closes" if on else "Stay signed in", "Sign out everywhere now"],
                         "Staying signed in keeps the cookies of websites on this card, and what else they store. "
                         "Anyone who has the card or uses the console can then use your accounts.")
        if pick == 0:
            self.data["stay"] = self.logins.on = not on
            if on:
                self.logins.forget()
            else:
                self.logins.save()
            self.save_data()
        elif pick == 1:
            self.logins.sign_out()
            self.borrowed.clear()
            self.data["google"] = ""
            self.save_data()
            self.message("Website logins", "You are signed out everywhere. Open pages may need a reload to show it.")

    def help(self):
        self.message("Buttons",
                     "Left stick: mouse pointer, also for the bar at the top and in menus\nPush it against the edge, or use the right stick: scroll\n"
                     "D-pad: jump between links, and up to the bar\n\x01A or left stick click: open     \x01B back\n"
                     "\x01L1 \x01R1 page up / down     \x01L2 \x01R2 zoom out / in\n"
                     "Right stick click: top or end of the page\n\x01X menu of a link     \x01Y address or search\n"
                     "\x01Select skip past the site's menus     \x01Start menu\n\x01Start + \x01Select exit")

    # ------------------------------------------------------------ problem reports
    ABOUT = ("something else", "a website looks or works wrong", "the browser closed by itself", "it is slow or stands still", "sound or video",
             "a download", "files and saves with the phone", "an \"are you human\" check", "buttons or the pointer")

    def reports(self):
        return os.path.join(os.path.dirname(os.path.abspath(DATA_FILE)), "reports")

    def report_problem(self):
        """Ask what it is about, and write it down. Nothing is sent."""
        view = self.view
        here = net.clean_url(view.url).split("#")[0].split("?")[0] if view.url.startswith("http") else ""
        here = re.sub(r"//[^/]*@", "//", here)
        say = {"about": 2 if self.running.fell else 1 if here else 0, "words": "", "address": False, "make": False}

        def write():
            said = self.keyboard("What went wrong?", say["words"])
            say["words"] = say["words"] if said is None else " ".join(said.split())[:1000]

        def make():
            say["make"] = True
            raise StopIteration

        def rows():
            return [("About", self.ABOUT, say["about"], lambda n: say.update(about=n)),
                    ("In your words", self.fit(say["words"] or "nothing yet", 16, 360), None, write)] + [
                        ("Name this page", ("no", history.host(here)[:40]), int(say["address"]), lambda n: say.update(address=bool(n)))] * bool(here) + [
                            ("Write the report", "nothing is sent", None, make)]
        try:
            self.switches("Report a problem", rows)
        except StopIteration:
            pass
        if not say["make"]:
            return
        names = {os.path.basename(p) for p in self.data["downloads"]} | {job.name for job in self.downloads.all + self.unpackings}
        names |= {os.path.splitext(name)[0] for name in names} | {history.host(v["url"]) for v in self.past.visits}
        state = self.report_state()
        try:
            name = self.busy("Writing the report", lambda cancelled: report.save(self.reports(), report.make(
                self.ABOUT[say["about"]], say["words"], here if say["address"] else "", self.roots, state, os.path.dirname(os.path.abspath(DATA_FILE)), names)),
                lambda: (None, "Looking at the console..."))
        except net.Cancelled:
            return
        except OSError as exc:
            self.message("Report a problem", "The card does not take it. " + net.explain(exc))
            return
        self.go("about:report?" + name)

    def report_state(self):
        """How the browser is, without where it is."""
        d, eng, p = self.data, self.engine, self.painter
        loads = ["%s%s of %s%s" % (job.state, " " + net.human(job.got), net.human(job.total) if job.total else "?", ", " + job.error if job.error else "") for job in self.downloads.all[-6:]]
        lay = self.layout
        return [("Settings", ", ".join("%s %s" % (k, d[k] if type(d[k]) is not bool else "on" if d[k] else "off") for k in (
                    "zoom", "pointer", "images", "motion", "lively", "fonts", "javascript", "styled", "dark", "ads", "cache", "history", "stay", "placing", "engine"))),
                ("Pages open", str(len(self.others) + 1)),
                ("This page", "%s, %s, %d KB, scripts %s, %d frames with scripts" % (
                    "a website" if self.view.url.startswith("http") else "one of our own", "simple text" if self.plain else "full style, %d high, laid out in %.1f s" % (lay.height, p.took if p else 0),
                    len(self.view.page.html or "") >> 10, "off" if not eng else "still loading" if eng.loading else "ready", len(eng.family.frames) if eng and eng.family else 0)),
                ("Downloads", "; ".join(report.clean(one, names={job.name for job in self.downloads.all}) for one in loads) or "none"),
                ("Unpacking", str(len([job for job in self.unpackings if job.active])))]

    def report_html(self, name):
        text = report.read(self.reports(), name)
        others = [n for n in report.shelf(self.reports()) if n != name]
        out = ["<title>Problem report</title>", self.OWN_CSS, "<style>pre{margin:16px 0 0;padding:12px;background:#151b28;border-radius:12px;font-size:12px;line-height:1.4;white-space:pre-wrap;overflow-wrap:anywhere}"
               "p{margin:0 0 10px;font-size:15px;line-height:1.4}.two .new{margin:0}</style><h1>Problem report</h1>"]
        if text is None:
            out.append("<p>It is not on the card any more.</p>")
        else:
            out.append('<p>It is on the card now, and <b>nothing was sent</b>. Read it below. If you want it to be fixed, copy it to your phone: '
                       'the page that opens there says where it goes.</p><p><small>ports/webbrowser/reports/%s</small></p>'
                       '<div class="two"><a class="card new" href="about:phone"><div class="words"><b>Copy to the phone</b></div></a>'
                       '<a class="card" href="about:report-gone?%s"><div class="words"><b>Delete it</b></div></a></div><pre>%s</pre>' % (name, name, html.escape(text)))
        if others:
            out.append("<h4>Earlier ones</h4>" + "".join('<div style="margin:0 0 7px"><a class="card" href="about:report?%s"><div class="words"><b>%s</b></div></a></div>' % (n, n) for n in others))
        return "".join(out)

    def drop_report(self, name):
        report.drop(self.reports(), name)
        self.toast = ("The report is deleted", time.time() + 3)
        if self.view.url.startswith("about:report?"):
            if self.history:
                self.back()
            else:
                self.go("about:home", replace=True)

    # ------------------------------------------------------------ speed
    def report_speed(self):
        """One line in log.txt for every page: seconds since it was asked for, and what it took."""
        times, self.times = self.times, {}
        if "page" not in times or not self.view or not self.view.url.startswith("http"):
            return
        steps = ["%s %.1f" % (k, times[k] - times["began"] - (times.get("asked", 0) if k == "scripts" else 0)) for k in ("page", "styled", "scripts") if k in times]
        used = {k: v - self.stats.get(k, 0) for k, v in net.STATS.items()}
        print("speed: %s: %s s, %d requests on %d connections, %d from the card, %d KB" % (
            urllib.parse.urlsplit(self.view.url).hostname, ", ".join(steps), used["requests"], used["opened"],
            used["kept"], used["bytes"] // 1024))

    def use_cache(self):
        cache.FOLDER = os.path.join(os.path.dirname(DATA_FILE), "cache") if self.data["cache"] else None
        if cache.FOLDER:
            threading.Thread(target=cache.tidy, daemon=True).start()

    def saved_files(self):
        folder = cache.FOLDER
        note = ("Style sheets, scripts and pictures of websites stay on the card, so that sites open faster "
                "the next time. They show which sites you visited.")
        pick = self.menu("Saved website files", ["Delete them now (%s)" % net.human(cache.size() if folder else 0),
                                                 "Keep files: %s" % ("on" if folder else "off")], note)
        if pick is None:
            return
        if folder:
            cache.clear()
        if pick == 1:
            self.data["cache"] = not self.data["cache"]
            self.save_data()
            self.use_cache()
        self.message("Saved website files", "Files are kept from now on." if pick == 1 and self.data["cache"]
                     else "They are deleted.")

    # ------------------------------------------------------------ updates
    def look_for_update(self):
        """In the background, about once a day. Any trouble can wait until the next start."""
        def look():
            try:
                self.found.put(update.latest().version)
            except Exception as exc:
                print("no update check:", type(exc).__name__, exc)
        if self.data["updates"] and update.current() and abs(time.time() - self.data["checked"]) > 20 * 3600:
            threading.Thread(target=look, daemon=True).start()

    def collect_update(self):
        try:
            version = self.found.get_nowait()
        except queue.Empty:
            return False
        self.data["checked"], self.data["latest"] = int(time.time()), version
        self.save_data()
        if update.newer(version) and self.view.url == "about:home" and self.view.focus is None:
            self.go("about:home", replace=True)
        return True

    def update(self):
        if not update.current():
            self.message("Updates", "This copy runs from the source code. Update it with git.")
            return
        auto = "Look for updates by itself: %s" % ("on" if self.data["updates"] else "off")
        pick = self.menu("Updates", ["Look for a new version", auto], "Installed: version " + update.current())
        if pick == 1:
            self.data["updates"] = not self.data["updates"]
            self.save_data()
        if pick != 0:
            return
        try:
            release = self.busy("Looking for updates", update.latest)
            self.found.put(release.version)
            self.collect_update()
            if not update.newer(release.version):
                self.message("Updates", "Version %s is the newest." % update.current())
                return
            note = "You have %s. Bookmarks and settings are kept.\n%s" % (update.current(), release.notes)
            if self.menu("Update to version %s?" % release.version, ["Update now", "Later"], note) != 0:
                return
            state = {"got": 0, "total": release.size}

            def progress(got, total):
                state["got"], state["total"] = got, total or state["total"]

            def report():
                share = min(1.0, state["got"] / float(state["total"])) if state["total"] else None
                return share, "Checking..." if share == 1 else net.human(state["got"])
            self.busy("Downloading version " + release.version,
                      lambda cancelled: update.stage(release, progress, cancelled), report)
        except net.Cancelled:
            return
        except Exception as exc:
            print("update failed:", type(exc).__name__, exc)
            self.message("Update failed", net.explain(exc))
            return
        self.message("Ready", "The browser restarts now to finish the update.")
        self.restart = True
        raise Quit()

    # ------------------------------------------------------------ downloads
    def pick_folder(self, name):
        """Any folder on the games partition(s)."""
        choices, there = [], self.ports_folder()
        for root in self.roots:
            good, every = net.folders_for(name, root)
            choices += [os.path.join(root, d) for d in good + [d for d in every if d not in good and d.lower() not in games.CLOSED]]
        if not choices:
            self.message("Save", "No game folders found in %s." % " or ".join(self.roots))
            return None
        pick = self.menu("Save in which folder?", ["Ports..."] * bool(there) + choices)
        if there and pick == 0:
            return self.pick_in_ports(there)
        return None if pick is None else choices[pick - bool(there)]

    def ports_folder(self):
        """Where ports are, or None. The one this browser is in, if there are two."""
        mine = os.path.dirname(APP_DIR)
        found = games.folders(["ports"], self.roots, ".sh")
        return mine if mine in found else found[0] if found else None

    def in_ports(self, folder):
        there = self.ports_folder()
        return bool(there) and (folder + os.sep).startswith(there + os.sep)

    def pick_in_ports(self, top):
        """The ports folder, or one of a port, however deep: some want files of the original game."""
        folder = top
        while True:
            try:
                inner = sorted((e.name for e in os.scandir(folder) if e.is_dir() and not e.name.startswith(".")
                                and not (folder == top and e.name.lower() in ports.ASIDE | ports.OURS | ports.MASTER)), key=str.lower)
            except OSError:
                inner = []
            pick = self.menu("Save in which folder?", ["Here, in " + os.path.basename(folder)] + [n + "/" for n in inner], folder)
            if pick is None:
                if folder == top:
                    return None
                folder = os.path.dirname(folder)
            elif pick == 0:
                return folder
            else:
                folder = os.path.join(folder, inner[pick - 1])

    def choose_dest(self, title, name, note, inner=None):
        """Ask where a file goes. Returns a folder or None."""
        folders = games.folders(games.recognize(inner or name), self.roots, games.ext(inner or name))
        if name.lower().endswith(".sh") and self.ports_folder():
            folders = [self.ports_folder()]
        options = ["Save in " + f for f in folders]
        inbox = self.inbox()
        options += ["Save in " + inbox, "Choose another folder...", "Cancel"]
        pick = self.menu(title, options, note)
        if pick is None or pick == len(options) - 1:
            return None
        if pick == len(options) - 2:
            return self.pick_folder(inner or name)
        return (folders + [inbox])[pick]

    def free_path(self, folder, name):
        """Path to write, after asking about an existing file. None = cancel."""
        path = os.path.join(folder, name)
        taken = lambda p: os.path.exists(p) or self.downloads.writing(p)
        if not taken(path):
            return path
        if self.downloads.writing(path):
            pick = self.menu("Already downloading", ["Download it twice", "Cancel"],
                             "%s is on its way to %s." % (name, folder))
            pick = 0 if pick == 0 else None
        else:
            pick = self.menu("Already there", ["Keep both", "Replace the old file", "Cancel"],
                             "%s already exists in %s." % (name, folder))
        if pick == 1 and os.path.isfile(path):
            return path
        if pick == 0:
            stem, ext = os.path.splitext(name)
            n = 2
            while taken(path):
                path = os.path.join(folder, "%s (%d)%s" % (stem, n, ext))
                n += 1
            return path
        return None

    def save(self, res):
        try:
            job = self.ask_to_save(res)
        except OSError as exc:                  # card full, read-only card...
            print("cannot save:", exc)
            self.message("Download failed", net.explain(exc))
            return
        finally:
            if not self.downloads.has(res):
                res.close()
        if job and self.watch_download(job):
            self.finish_download(job)

    def ask_to_save(self, res):
        """Returns the download that was started, or None."""
        size = net.human(res.size) if res.size else "size unknown"
        host = urllib.parse.urlsplit(res.url).hostname or ""
        note = "%s\n%s, from %s" % (res.name, size, host)
        if res.data is None and res.name.lower().endswith((".mp4", ".m4v", ".webm", ".mov", ".m3u8")):
            pick = self.menu("Video", ["Play", "Download", "Cancel"], note)
            if pick == 0:
                res.close()
                self.watch(res.url)
            if pick != 1:
                return None
        if archive.is_one(res.name) or games.ext(res.name) in games.DISCS:
            # Look inside first, then ask: the name rarely says which console.
            if self.menu("Download file?", ["Download", "Cancel"], note) != 0:
                return None
            folder = self.inbox()
        else:
            folder = self.choose_dest("Download file?", res.name, note)
            if not folder:
                return None
        os.makedirs(folder, exist_ok=True)
        path = self.free_path(folder, res.name)
        return self.downloads.add(res, path) if path else None

    def inbox(self):
        return os.path.join(self.roots[0], "downloads")

    def unplaced(self, path):
        """A game or packed file that nobody has said yet where to put."""
        return (archive.is_one(path) or games.known(path)) and os.path.dirname(path) == self.inbox() and not self.being_unpacked(path)

    def being_unpacked(self, path):
        return any(job.path == path for job in self.unpackings)

    def watch_download(self, job):
        return self.watch_job(job, "Downloading " + job.name, lambda: self.downloads.cancel(job))

    def watch_job(self, job, title, cancel):
        """Show how far it is. True when it ended, False when the reader went on browsing."""
        began, self.working = time.time(), True
        try:
            while not job.over.is_set():
                if time.time() - began > 0.25:
                    x, y, w, h = self.panel(title, 140, "A keep browsing   B " + (
                        "stopping..." if job.stopped.is_set() else "cancel"))
                    share = job.share()
                    self.scr.text(x, y, self.fit(job.words(), 16, w - 40), 16, BAR_FG)
                    self.scr.spinner(x + w - 26, y - 2, 26, PANEL_HI, time.time())
                    if share is not None:
                        self.scr.round(x, y + 34, w, 8, 4, KEY)
                        self.scr.round(x, y + 34, max(8, w * share), 8, 4, PANEL_HI)
                    self.scr.show()
                keys = self.events(40)
                if "b" in keys:
                    cancel()
                elif "a" in keys and not job.stopped.is_set() and time.time() - began > 0.25:
                    self.toast = ("Goes on in the corner below", time.time() + 2.5)
                    return False
        finally:
            self.working = False
        return True

    def finish_download(self, job, quiet=False):
        """It ended while the reader was watching: say so, and ask what is left to ask. quiet: a short note will do."""
        self.downloads.told.add(job.number)
        self.downloads.plan(job)
        self.downloads.start()
        if job.state == "failed":
            self.message("Download failed", job.error + (
                "\n\nIt tries again by itself." if job.due else "\n\nWhat has come so far is kept. Go on with it under Start > Downloads." if job.kept else ""))
        if job.state != "done":
            if not job.kept and not job.due:
                self.downloads.forget(job)
            return
        self.keep_download(job)
        path = job.path
        if job.unsorted:
            path = self.settle(path)
        if quiet:
            self.toast = ("%s is in %s now" % (os.path.basename(path), os.path.basename(os.path.dirname(path))), time.time() + 4)
        elif not self.being_unpacked(path):     # else it says so itself, once it is done
            self.saved(path)

    def keep_download(self, job):
        """Note a finished file in the list, and forget how it got there."""
        self.downloads.forget(job)
        saved = [p for p in self.data["downloads"] if p != job.path]
        self.data["downloads"] = (saved + [job.path])[-50:]
        self.save_data()
        self.note_game(job.path)

    def note_game(self, path):
        if os.path.basename(os.path.dirname(path)) != "downloads":
            self.new_games = True

    def saved(self, path):
        """Say where a game is now, unless it went there by itself: then a short note will do."""
        if self.data["placing"] and not self.unplaced(path) and not (self.extras and self.in_ports(path)):
            self.toast = ("%s is in %s" % (os.path.basename(path), os.path.basename(os.path.dirname(path))), time.time() + 4)
        else:
            self.message("Saved", "%s\n\nin %s%s" % (os.path.basename(path), os.path.dirname(path), self.extras))

    quiet = False               # unpack without showing how far it is
    extras = ""                 # what was made for the last game, to tell with it

    def settle(self, path):
        """Ask where a file goes, and bring it there. Returns where it is, or the game that was in it."""
        self.extras = ""
        try:
            new = self.place(path)
        except net.Cancelled:
            return path
        except Exception as exc:                # damaged, card full, read-only card...
            print("placing failed:", type(exc).__name__, exc)
            self.message("The file was kept", "%s\n%s" % (os.path.basename(path), net.explain(exc)))
            return path
        self.moved(path, new)
        return new

    def moved(self, path, new):
        """Keep the list of downloads right."""
        self.data["downloads"] = [new if p == path else p for p in self.data["downloads"]]
        self.save_data()
        self.note_game(new)

    def collect_downloads(self):
        """What the downloads in the background are up to. True if the screen changed."""
        ended = self.downloads.collect()
        for job in ended:
            if job.state == "done":
                self.keep_download(job)
                text = job.name + (" is here" if job.unsorted else " is saved")
                if job.unsorted and self.unplaced(job.path):
                    self.unasked.append(job.path)
            elif job.state == "failed":
                text = (("Interrupted, goes on soon: " if job.kept else "Failed, tries again soon: ") if job.due else
                        "Interrupted: " if job.kept else "Failed: ") + job.name
            else:
                continue
            self.toast = (text, time.time() + 4)
        ended += self.collect_unpackings()
        now, corner = self.downloads.summary(), self.meanwhile()[:2]
        changed = bool(ended) or now != self.shown_downloads or corner != self.corner
        self.shown_downloads, self.corner = now, corner
        if ended and self.view.url in ("about:home", "about:homebrew", "about:apps"):
            self.list_downloads()
        if changed and self.view.url == "about:downloads" and (ended or time.time() - self.listed > 2):
            self.list_downloads()
        return changed

    def collect_unpackings(self):
        """Those that ended while nobody was watching."""
        ended = [job for job in self.unpackings if not job.active and not job.watched]
        for job in ended:
            self.unpacked(job)
        return ended

    def unpacked(self, job):
        """One ended: note where the game is now, or say what went wrong."""
        if job in self.unpackings:
            self.unpackings.remove(job)
        if job.error is None:
            new = self.complete(job.written, job.written[0], job.how)
            if job.how == "port" and self.extras:
                self.news.append(("Installed", "%s is in the Ports menu now.%s" % (os.path.basename(new)[:-3], self.extras)))
            self.moved(job.path, new)
            self.new_games = True
            self.toast = ("%s is in %s" % (os.path.basename(new), os.path.basename(job.folder)), time.time() + 4)
        elif isinstance(job.error, archive.Clash):
            self.clashes.append(job)            # to be asked about, see ask_unpack
        elif not isinstance(job.error, net.Cancelled):
            print("unpacking failed:", type(job.error).__name__, job.error)
            self.toast = ("Not unpacked: %s %s" % (job.name, net.explain(job.error)), time.time() + 6)

    def start_unpacking(self, path, folder, replace, quiet, how="games"):
        """Returns the files when the reader waited for them. Otherwise raises Later, and it goes on by itself."""
        job = downloads.Unpacking(path, folder, replace, how)
        self.unpackings.append(job)
        if quiet:
            self.toast = ("Unpacking in the corner below", time.time() + 2.5)
            raise Later()
        return self.watch_unpacking(job)

    def watch_unpacking(self, job):
        job.watched = True
        try:
            if not self.watch_job(job, "Unpacking " + job.name, job.cancel):
                raise Later()
        finally:
            job.watched = False
        self.unpackings.remove(job)
        if job.error is not None:
            raise job.error
        return job.written

    def manage_unpacking(self, number):
        """One from the list: how far it is, and to cancel it."""
        job = next((job for job in self.unpackings if job.number == number), None)
        if job:
            job.watched = True
            try:
                ended = self.watch_job(job, "Unpacking " + job.name, job.cancel)
            finally:
                job.watched = False
            if ended:
                self.unpacked(job)
        if self.view.url == "about:downloads":
            self.list_downloads()

    listed = 0                  # when the list of downloads was last drawn up

    def list_downloads(self):
        """Draw up the list again, without losing the place in it."""
        self.listed = time.time()
        view = self.view
        page = self.own_page(view.url)
        if self.painter:
            self.queued = page
            return
        focus = self.layout.targets[view.focus][0] if view.focus is not None else None
        view.page, view.focus, self.laid_out = page, None, None
        self.relayout()
        if focus is not None:
            view.focus = self.find_target(focus)
        if self.steering():
            self.aim()                          # something else may be under the pointer now

    def manage_download(self, number):
        """One that is under way, or that did not work out."""
        job = self.downloads.find(number)
        if job and job.active:
            if not self.watch_download(job):
                return
            self.finish_download(job)
        elif job:
            pick = self.menu(job.name, ["Go on" if job.kept else "Try again", "Remove from the list", "Back"], job.error or "It was cancelled.")
            if pick == 0:
                self.downloads.retry(job)
            elif pick == 1:
                self.downloads.forget(job)
        if self.view.url == "about:downloads":
            self.list_downloads()

    def ask_unpack(self):
        """A packed file came in the background: ask where its games go, but never under a button being pressed."""
        if not (self.unasked or self.clashes or self.news) or time.time() - self.acted < 1.5:
            return False
        if self.news:
            self.message(*self.news.pop(0))
            return True
        if self.clashes:
            job = self.clashes.pop(0)
            if os.path.exists(job.path) and self.may_replace(job.error, job.folder):
                try:
                    self.start_unpacking(job.path, job.folder, True, True, job.how)
                except Later:
                    pass
            return True
        path = self.unasked.pop(0)
        saved = self.data["downloads"]
        if path in saved and self.unplaced(path) and os.path.exists(path):
            self.unpack_later(saved.index(path), quiet=True)
        return True

    def may_replace(self, clash, folder):
        return self.menu("Already there", ["Replace the old files", "Cancel"], "%s%s in %s." % (
            clash.names[0], " and %d more are" % (len(clash.names) - 1) if len(clash.names) > 1 else " is", folder)) == 0

    def unpack_later(self, n, quiet=False):
        """A packed file or disc that came while the reader was elsewhere. quiet: do not hold them up."""
        saved = self.data["downloads"]
        if n < len(saved) and self.unplaced(saved[n]) and os.path.exists(saved[n]):
            old = saved[n]
            self.quiet = quiet
            try:
                new = self.settle(old)
            finally:
                self.quiet = False
            if new != old:
                self.saved(new)
            if self.view.url == "about:downloads":
                self.list_downloads()

    def may_leave(self):
        """Asks what happens to the downloads when the browser closes. False if it should stay."""
        jobs, packs = self.downloads.active(), [job for job in self.unpackings if job.active]
        self.aside = False
        if not jobs and not packs or self.told_to_end:
            return True
        names = [job.name for job in jobs + packs]
        one = len(names) == 1
        options = ["Close, and go on in the background", "Stay here", "Close, and go on next time"]
        if jobs:
            options.append("Close, and delete " + ("it" if len(jobs) == 1 else "them"))
        text = "%s %s not complete yet. In the background %s while you play: slowly during a game, and nothing is unpacked until it ends." % (
            names[0] if one else "%d files" % len(names), "is" if one else "are", "it goes on" if one else "they go on")
        pick = self.menu("Still downloading" if jobs else "Still unpacking", options, text)
        self.aside = pick == 0
        if pick == 3:
            self.downloads.stop(keep=False)
        return pick in (0, 2, 3)

    def hand_over(self):
        """The browser closes: end what it does itself, and let another program go on with it if that is wanted."""
        packs = [job for job in self.unpackings if job.active]
        for job in packs:
            job.cancel()
        self.downloads.stop()
        for job in packs:
            job.over.wait(3)                    # it takes away what is half done
        try:
            self.collect_downloads()            # some may have ended just now
            if self.aside:
                self.draw_page("Closing")
                self.scr.show()
        except Exception:                       # nothing here may keep the rest from being saved
            traceback.print_exc()
        if not self.aside or self.told_to_end:
            return
        self.downloads.notes += [{"note": "unpack", "file": job.path, "folder": job.folder, "replace": bool(job.replace), "how": job.how}
                                 for job in packs if isinstance(job.error, net.Cancelled)]
        self.downloads.save()
        if self.downloads.written and not self.restart and not background.start(self.downloads.file, background.packed(self.borrowed, net.COOKIES)):
            print("the downloads wait for the next start")

    def take_back(self):
        """The browser is open again: go on with the downloads, and see to what happened without it."""
        cookies = background.take(self.downloads.file)
        if cookies:
            background.unpacked(cookies, self.borrowed)
            self.downloads.opener = net.opener_with(self.borrowed)
        more, came = self.downloads.restore(), []
        for note in self.downloads.notes:
            path, name = note["file"], os.path.basename(note["file"])
            try:
                if note["note"] == "arrived" and os.path.exists(path):
                    self.data["downloads"] = ([p for p in self.data["downloads"] if p != path] + [path])[-50:]
                    self.note_game(path)
                    came.append(name + " is here")
                    if note["unsorted"] and self.unplaced(path):
                        self.unasked.append(path)
                elif note["note"] == "unpack" and os.path.exists(path) and os.path.isdir(note["folder"]):
                    self.unpackings.append(downloads.Unpacking(path, note["folder"], note["replace"], note["how"]))
                elif note["note"] == "unpacked":
                    written = [p for p in note["written"] if os.path.exists(p)]
                    error = archive.Clash(note["clash"]) if note["clash"] else net.FetchError(note["error"]) if note["error"] else None
                    if written or error:
                        self.unpacked(types.SimpleNamespace(path=path, name=name, folder=note["folder"], how=note["how"], written=written, error=error))
                        came.append(self.toast[0] if not note["clash"] else name + " waits for an answer")
            except Exception as exc:                # one of them must not keep the browser from starting
                print("what came in the background:", type(exc).__name__, exc)
        if self.downloads.notes:
            self.save_data()
            self.downloads.notes = []
            self.downloads.save()
        if came:
            self.toast = (came[0] if len(came) == 1 else "%d files came in the background" % len(came), time.time() + 6)
        elif more:
            self.toast = ("A download goes on" if more == 1 else "%d downloads go on" % more, time.time() + 4)
        if self.view.url == "about:home" and (came or more):
            self.list_downloads()

    def look_at(self, path):
        """(names inside or None, the main game's name, folders for it, whether that is certain)."""
        name, size = os.path.basename(path), os.path.getsize(path)
        if not archive.is_one(name):
            begin = games.head(path)
            guess = games.recognize(name, begin, size)
            return None, name, games.folders(guess, self.roots, games.ext(name)), games.sure(name, guess, begin)

        def look(cancelled):
            inside = archive.contents(path, cancelled)
            there = [(s, -n, i) for n, (i, s) in enumerate(inside) if games.known(i) and not archive.junk(i)]
            if not there:
                return inside, "", b"", 0
            size, n, main = max(there)
            asks = games.ext(main) in games.DISCS or games.ext(main) in (".md", ".gen")
            return inside, main, archive.head(path, -n) if asks else b"", size
        inside, main, begin, size = self.busy("Looking inside", look, lambda: (None, name))
        if not main:
            return inside, "", [], False
        guess = games.recognize(main, begin, size)
        kinds = {games.SAME.get(f, f) for i, _ in inside if games.known(i) and games.ext(i) not in games.DISCS
                 for f in games.recognize(i)[:1]}
        return inside, main, games.folders(guess, self.roots, games.ext(main)), games.sure(main, guess, begin) and len(kinds) < 2

    def port_in(self, path, inside):
        """(what ports.find says, whether that is certain)."""
        names = [n for n, _ in inside]
        found = ports.find(names)
        if not found:
            return None, False
        if ports.certain(found, names, b""):
            return found, True
        number = next(i for i, n in enumerate(names) if ports.split(n) == found[0] + (found[1][0],))
        return found, ports.certain(found, names, self.busy("Looking inside", lambda cancelled: archive.head(path, number), lambda: (None, "")))

    def place(self, path, ask=True):
        """Unpack or move a file that came, to where its games belong.

        Returns where the game is now. Without ask, whatever is not certain stays.
        """
        inside, main, folders, certain = self.look_at(path)
        name = os.path.basename(path)
        found, sure = self.port_in(path, inside) if inside else (None, False)
        if found and (sure or not certain):
            if not ask:
                return path
            # One from the page "Apps and ports" was agreed to there.
            pick = 0 if apps.ours(path) else self.menu(name, ["Install as a port", "Something else...", "Decide later"], "%s\n%s in %d files. %s" % (
                "This is a port: " + ", ".join(s[:-3] for s in found[1][:3]) if sure else "This may be a port, or a program for another computer.",
                net.human(sum(s for _, s in inside)), len(inside), "A port is a program that can do anything on this console, so install only what you trust."))
            if pick == 0:
                there = self.ports_folder() or os.path.join(self.roots[0], "ports")
                return self.bring(path, there, True, how="port")
            if pick != 1:
                return path
        if certain and folders and (not ask or self.data["placing"]):
            return self.bring(path, folders[0], inside is not None, ask)
        if not ask:
            return path
        if inside is None:
            options = ["Move to " + f for f in folders] + ["Move to another folder...", "Decide later"]
            pick = self.menu(name, options, net.human(os.path.getsize(path)))
            if pick is None or pick == len(options) - 1:
                return path
            folder = folders[pick] if pick < len(folders) else self.pick_folder(name)
            return self.bring(path, folder, False) if folder else path
        listing = ", ".join(os.path.basename(n.replace("\\", "/")) for n, _ in inside[:3]) + (" ..." if len(inside) > 3 else "")
        note = "%d file%s inside: %s" % (len(inside), "" if len(inside) == 1 else "s", listing)
        # Without a game that anybody knows, a zip is most likely one for an arcade emulator, which reads it as it is.
        arcade = games.folders(games.ARCADE, self.roots) if not main and name.lower().endswith(".zip") else []
        if arcade:
            note += "\nArcade games stay zipped."
        options = ["Keep zipped in " + f for f in arcade] + ["Unpack in " + f for f in folders] + [
            "Unpack in another folder...", "Keep it packed...", "Decide later"]
        pick = self.menu(name, options, note + "\nThe packed file is deleted once it is unpacked.")
        if pick is None or pick == len(options) - 1:
            return path
        if pick < len(arcade):
            return self.bring(path, arcade[pick], False)
        pick -= len(arcade)
        if pick <= len(folders):
            folder = folders[pick] if pick < len(folders) else self.pick_folder(main or name)
            return self.bring(path, folder, True) if folder else path
        folder = self.choose_dest("Where should it go?", name, note, main or None)
        return self.bring(path, folder, False) if folder and folder != os.path.dirname(path) else path

    def bring(self, path, folder, unpack, ask=True, how=None):
        """Unpack or move into this folder. Returns where the game is, or path if it stays."""
        how = how or ("files" if self.in_ports(folder) else "games")
        os.makedirs(folder, exist_ok=True)
        if not unpack:
            if os.path.exists(os.path.join(folder, os.path.basename(path))):
                target = self.free_path(folder, os.path.basename(path)) if ask else None
                if not target:
                    return path
                shutil.move(path, target)
                return target
            new = self.carry(path, folder)
            return self.complete([new], new, how)
        if self.being_unpacked(path):
            raise Later()
        quiet = self.quiet or not ask
        try:
            written = self.start_unpacking(path, folder, False, quiet, how)
        except archive.Clash as exc:
            if not self.may_replace(exc, folder):
                return path
            written = self.start_unpacking(path, folder, True, quiet, how)
        return self.complete(written, written[0], how)

    def complete(self, written, main, how="games"):
        """Add what discs need to start, or say what a port needs. Returns what to start."""
        if how != "games":
            text = ports.needs(main, ports.folder_of(main)) if how == "port" else ""
            self.extras = "\n\n" + text if text else ""
            return main
        made = games.finish(written)
        sheets = [m for m in made if games.ext(m) == ".m3u"]
        self.extras = "".join("\n\nAlso made %s, %s." % (os.path.basename(m), "which starts the game with all its discs"
                              if m in sheets else "which the emulator needs") for m in made[:2])
        return (sheets or made or [main])[0]

    def carry(self, path, folder):
        """Move a game and what belongs to it, with progress if it goes to another card."""
        state = [0, 0]

        def progress(got, total):
            state[0], state[1] = got, total
        return self.busy("Moving " + os.path.basename(path), lambda cancelled: games.move(path, folder, progress, cancelled),
                         lambda: (state[0] / float(state[1]) if state[1] else None, net.human(state[0]) if state[1] else ""))

    def waiting_files(self):
        """What lies in the downloads folder and could be sorted, oldest first."""
        inbox = self.inbox()
        try:
            names = [n for n, folder in games.listing(inbox) if not folder]
        except OSError:
            return []
        return [os.path.join(inbox, n) for n in names if self.unplaced(os.path.join(inbox, n))
                and not self.downloads.writing(os.path.join(inbox, n))]

    def sort_downloads(self):
        """Everything that is certain goes to its folder; the rest is asked about."""
        files = self.waiting_files()
        if not files:
            self.message("Sort downloads", "There are no games waiting in %s." % self.inbox())
            return
        done, left, going = [], [], 0
        for path in files:
            if not os.path.exists(path):        # went along with another one
                continue
            try:
                new = self.place(path, ask=False)
            except Later:
                going += 1
                continue
            except net.Cancelled:
                break
            except Exception as exc:
                print("placing failed:", type(exc).__name__, exc)
                new = path
            if new == path:
                left.append(path)
            else:
                self.moved(path, new)
                done.append(new)
        where = {}
        for path in done:
            folder = os.path.basename(os.path.dirname(path))
            where[folder] = where.get(folder, 0) + 1
        note = "Placed: " + (", ".join("%d in %s" % (n, f) for f, n in sorted(where.items())) or "none") + "."
        if going:
            note = (note + "\n" if done else "") + "%s being unpacked. You can go on browsing meanwhile." % ("One is" if going == 1 else "%d are" % going)
        if left:
            if self.menu("Sort downloads", ["Ask me about the rest", "Leave them"], note + "\nNot certain about %d: %s" % (
                    len(left), ", ".join(os.path.basename(p) for p in left[:3]) + (" ..." if len(left) > 3 else ""))) == 0:
                for path in left:
                    if os.path.exists(path):
                        self.settle(path)
        else:
            self.message("Sort downloads", note)
        if self.view.url == "about:downloads":
            self.list_downloads()

    # ------------------------------------------------------------ games on the card
    def browse_games(self):
        """The game folders: how many are in each, and what can be done with them."""
        everything, pos = False, 0
        while True:
            rows = []
            for root in self.roots:
                for name in net.folders_for("", root)[1]:
                    path = os.path.join(root, name)
                    if name.lower() in games.CLOSED:
                        continue
                    count = len(games.listing(path))
                    if count or everything or path == self.inbox():
                        rows.append((path != self.inbox(), path, "%s   (%d)" % (path if len(self.roots) > 1 else name, count)))
            rows.sort()
            free = ", ".join("%s free%s" % (net.human(shutil.disk_usage(r).free), " on " + r if len(self.roots) > 1 else "")
                             for r in self.roots)
            there = self.ports_folder()
            some = ports.installed(there) if there else []
            if some:
                rows.append((True, None, "Ports   (%d)" % len(some)))
            options = [r[2] for r in rows] + ["Sort the downloads into their folders"] + ([] if everything else ["Show empty folders too"])
            pick = self.menu("Games on this card", options, free, pos)
            if pick is None:
                return
            pos = pick
            if pick < len(rows) and not rows[pick][1]:
                self.browse_ports(there)
            elif pick < len(rows):
                self.browse_folder(rows[pick][1])
            elif pick == len(rows):
                self.sort_downloads()
            else:
                everything = True

    def browse_ports(self, there):
        """The ports: what each needs, and deleting it."""
        pos = 0
        while True:
            some = ports.installed(there)
            pick = self.menu("Ports", [p[0] for p in some], there, min(pos, max(0, len(some) - 1))) if some else None
            if pick is None:
                return
            pos = pick
            title, script, folder = some[pick]
            parts = ports.belongings(script, there)
            try:
                size = net.human(self.busy("Looking", lambda cancelled: games.size(parts), lambda: (None, title)))
                note = ports.needs(script, folder)
                if self.menu(title, ["Back", "Delete..."], size + ("\n" + note if note else "")) != 1 or self.menu("Delete %s?" % title, [
                        "Keep it", "Delete"], "%s: %s\nThis cannot be undone. Its saved games go with it." % (size, ", ".join(map(os.path.basename, parts)))) != 1:
                    continue
                self.busy("Deleting", lambda cancelled: games.remove(parts), lambda: (None, title))
            except net.Cancelled:
                continue
            except Exception as exc:            # read-only card...
                print("cannot delete the port:", type(exc).__name__, exc)
                self.message("That did not work", net.explain(exc))
                continue
            self.new_games = True
            self.data["downloads"] = [p for p in self.data["downloads"] if p not in parts]
            self.save_data()
            self.toast = ("Deleted", time.time() + 3)

    def browse_folder(self, folder, top=True):
        pos, words = 0, ""
        while True:
            rows = [r for r in games.listing(folder) if words.lower() in r[0].lower()]
            options = [n + ("/" if d else "") for n, d in rows]
            find = ["Find: " + words if words else "Find by name..."] if words or len(rows) > 20 else []
            if not options and not find:
                self.message(os.path.basename(folder), "This folder is empty.")
                return
            pick = self.menu(folder, find + options, "%d found" % len(rows) if words else "", min(pos, len(find + options) - 1))
            if pick is None:
                return
            pos = pick
            if pick < len(find):
                words, pos = self.keyboard("Part of the name", words) or "", 0
                continue
            name, inner = rows[pick - len(find)]
            if self.manage_game(os.path.join(folder, name), inner):
                words = "" if len(rows) == 1 else words

    def manage_game(self, path, is_folder):
        """Move, rename, unpack or delete one. True if it is not there any more."""
        name = os.path.basename(path)
        parts = games.belongs(path)
        note = "%s%s" % (net.human(games.size(parts)), ", %d files that belong together" % len(parts) if len(parts) > 1 else "")
        if self.downloads.writing(path):
            self.message(name, "It is still being downloaded.")
            return False
        if self.being_unpacked(path):
            self.message(name, "It is being unpacked.")
            return False
        actions = [("Move to its folder" if self.unplaced(path) else "Move to another folder...", "move"), ("Rename...", "rename"),
                   ("Delete...", "delete")]
        if is_folder:
            actions.insert(0, ("Open", "open"))
        elif archive.is_one(name) and not self.unplaced(path):
            actions.insert(0, ("Unpack here", "unpack"))
        pick = self.menu(name, [a[0] for a in actions], note)
        if pick is None:
            return False
        what = actions[pick][1]
        new = path
        self.extras = ""
        try:
            if what == "open":
                self.browse_folder(path)
                return False
            if what == "unpack":
                new = self.bring(path, os.path.dirname(path), True)
            elif what == "move" and self.unplaced(path):
                new = self.place(path)
            elif what == "move":
                folder = self.pick_folder(name)
                if not folder or folder == os.path.dirname(path):
                    return False
                new = self.carry(path, folder)
            elif what == "rename":
                stem = name if is_folder else os.path.splitext(name)[0]
                words = (self.keyboard("New name", stem) or "").strip()
                if not words or words == stem:
                    return False
                new = games.rename(path, words)
            elif self.menu("Delete %s?" % name, ["Keep it", "Delete"], note + "\nThis cannot be undone." + (
                    "\nSaved games go with it." if any(games.KEPT.search(p) for p in parts) else "")) == 1:
                self.busy("Deleting", lambda cancelled: games.remove(parts), lambda: (None, name))
                self.new_games = True
                self.data["downloads"] = [p for p in self.data["downloads"] if p not in parts]
                self.save_data()
                self.toast = ("Deleted", time.time() + 3)
                return True
        except net.Cancelled:
            return False
        except Exception as exc:                # card full, read-only card...
            print("cannot %s:" % what, type(exc).__name__, exc)
            self.message("That did not work", net.explain(exc))
            return False
        if new == path:
            return False
        self.moved(path, new)
        self.new_games = True
        self.message("Done", "%s\n\nin %s%s" % (os.path.basename(new), os.path.dirname(new), self.extras))
        return True

    # ------------------------------------------------------------ main loop
    def handle(self, key):
        if key in ("up", "down", "left", "right", "select", "l1", "r1", "r3") or self.finding:
            self.flow = 0.0
            self.smoothly(lambda: self.act(key))
        else:
            self.act(key)

    def act(self, key):
        view = self.view
        if key in ("a", "l3") and self.over:
            tool = self.over
            if self.pointed:
                self.pointed = time.time()
            elif tool in ("home", "address", "music", "pages", "menu"):
                self.at_bar = None                  # these lead elsewhere; the others may be wanted again
            self.use(tool)
            return
        if self.pointed or key not in ("up", "down", "left", "right"):
            self.at_bar = None
        if self.finding and self.finding[1] and key in ("a", "x", "b"):
            if key == "b":
                self.finding = None
            else:
                self.next_found(1 if key == "a" else -1)
            return
        if key in ("up", "down", "left", "right"):
            self.finding = None
            self.pointed = 0
            self.move(key)
        elif key in ("a", "l3"):
            if self.pointed:
                self.pointed = time.time()
                self.settle_aim()
            self.activate()
        elif key == "b":
            home = view.url == "about:home"         # where everything starts, and the only place to close the browser from
            if not home and self.back():
                return
            if self.others:
                self.switch_to(len(self.others) - 1, close=True)
            elif not home:
                self.go("about:home", replace=True)
                if self.view is not view:
                    self.ahead = [view]
            elif self.confirm("Exit", "Close the browser?"):
                raise Quit()
        elif key == "y":
            self.address()
        elif key == "x":
            if self.pointed:
                self.pointed = time.time()
                self.settle_aim()
            self.link_menu()
        elif key == "start":
            self.main_menu()
        elif key == "select":
            self.skip_menus()
        elif key in ("l1", "r1"):
            self.scroll_to(view.scroll + (self.body - 40 - self.covered() - self.footed()) * (1 if key == "r1" else -1))
        elif key in ("l2", "r2"):
            self.zoom(1 if key == "r2" else -1)
        elif key == "r3":
            self.scroll_to(0 if view.scroll else self.layout.height)

    def run(self, url):
        logo = self.first_picture()
        self.go("about:home")
        self.draw_page()
        if not logo:
            self.scr.show()
        fell = self.running.begin()
        update.proven()             # if this is a new version, it got this far
        renamed = update.settle_name()
        if logo:
            self.show_logo(logo)
        updated = os.environ.pop("BROWSER_UPDATE", None)
        try:
            if updated == "updated":
                self.message("Updated", "This is version %s now." % update.current() + (
                    " And it has a new name: EddieKBrowser. The games menu shows it once the console was restarted." if renamed else ""))
            elif updated:
                self.message("Update undone", "The new version did not start, so version %s is back."
                             % update.current())
            self.take_back()
            if fell:
                print("the last run ended by itself")
                self.toast = ("The browser closed by itself last time. Start > Report a problem", time.time() + 9)
            self.look_for_update()
            if url:
                self.go(url)
            self.browse()
        except Quit:
            pass
        while not self.sure():
            try:
                self.browse()
            except Quit:
                pass
        self.hand_over()
        self.report_speed()
        self.note_place()
        self.past.save()
        self.note_open()
        self.logins.save()
        self.stop_engine()
        self.tube.rest()
        self.change_music(None)
        self.goodbye()
        self.stop_painter()
        self.running.end()

    def first_picture(self):
        """Something to look at, before anything takes time. None if it is not wanted, or does not work."""
        if not self.data["lively"]:
            return None
        try:
            logo = splash.Splash(self.scr, os.path.join(APP_DIR, "fonts"))
            self.scr.clear(splash.BACK)
            self.scr.show()
            return logo
        except Exception:               # it is only for show
            traceback.print_exc()
            return None

    def show_logo(self, logo):
        """The logo builds up while the start page loads, and then flies to its place there. Any button skips it."""
        s, began, leaves = self.scr, time.time(), None
        big = self.size() / float(OWN_ZOOM)             # of the heading there
        try:
            while True:
                keys = self.events(1)
                self.collect()
                now = time.time() - began
                ready = self.plain or self.layout.ready and self.painter and self.painter.complete(0)
                if leaves is None and (keys or now > splash.LONG and ready or now > splash.LATEST):
                    leaves = now
                gone = 0.0 if leaves is None else (now - leaves) / splash.LEAVE
                if gone >= 1 or keys and leaves != now:
                    break
                if leaves is None:
                    if self.layout.ready and not ready:
                        self.draw_page()        # behind it: that asks for what is to be seen first
                    s.clear(splash.BACK)
                else:
                    self.appeared = 0
                    self.draw_page()
                    s.fill(0, 0, s.w, s.h, splash.BACK, int(255 * (1 - ease((gone - 0.35) / 0.65))))
                logo.draw(now, gone, (18 * big, TOP + 29 * big, 163 * big))
                s.show()
        except Quit:
            raise
        except Exception:
            traceback.print_exc()
        finally:
            logo.close()
            self.appeared = 0
        self.draw_page()
        s.show()

    def sure(self):
        """Asked to close the browser. False if downloads should end first."""
        try:
            if self.may_leave():
                return True
        except Quit:                            # asked twice
            self.aside = True
            return True
        self.restart = False                    # an update that is ready waits for the next start
        return False

    def browse(self):
        """Until Quit. A mistake in here must not close the browser: there may be downloads and other pages."""
        while True:
            try:
                self.main_loop()
            except Quit:
                raise
            except Exception as exc:
                traceback.print_exc()
                if self.view is None or time.time() - self.stumbled < 10:      # it does not get better
                    raise
                self.stumbled = time.time()
                self.stop_engine()
                self.stop_painter()
                self.framed = None
                self.show_plain()
                self.toast = ("Something went wrong. This is the simple view.", time.time() + 6)
                print("carrying on after", type(exc).__name__)

    def main_loop(self):
        """Ends with Quit."""
        dirty, last = True, time.time()
        while True:
            self.inp.pointing = self.data["pointer"]
            steered = self.inp.stick or self.inp.side or any(self.inp.left)
            keys = self.events(self.scr.pace() if steered or self.flow or self.unsettled else
                               20 if self.painter and self.painter.playing() else 45 if self.moving() else 60)
            for key in keys:
                self.handle(key)
            now = time.time()
            dirty = self.glide(max(0.0, min(0.05, now - last))) or self.moving() or self.unsettled or dirty
            last = now
            if now - self.noted > 15:           # these consoles are often just switched off
                self.note_place()
                self.past.save()
                self.note_open()
                self.logins.save()
            self.mind_memory()
            if self.unheard:
                self.get_player()
                dirty = True
            if self.choosing:
                self.wanted_files()
                dirty = True
            if self.collect() or self.ask_unpack() or keys or dirty:
                self.draw_page()
                self.scr.show()
                dirty = False
            else:
                self.scr.warm()

    def mind_memory(self):
        """Give some back before the system has to end a program for it, or stands still."""
        now = time.monotonic()
        if now - self.looked < 3:
            return
        self.looked = now
        left = memory.available()
        if left is None or left >= memory.TIGHT:
            self.tight = 0
            return
        if now - self.lightened > 60:
            self.lightened = now
            self.spare(True)
            self.tube.rest()
            memory.give_back(LIBC)
            print("memory is short: %d MB, %d MB after letting go of other pages" % (left >> 20, (memory.available() or 0) >> 20))
            return
        self.tight = self.tight + 1 if left < memory.LAST else 0
        if self.tight >= 2 and isinstance(self.music, listen.Away):
            self.tight = 0
            print("memory is short: %d MB, the music of another page ends" % (left >> 20))
            self.change_music(None)
            self.toast = ("The music was stopped: too little memory", time.time() + 5)
        elif self.tight >= 2 and self.engine:           # the scripts take most, and the page can still be read
            self.tight = 0
            print("memory is short: %d MB, scripts end" % (left >> 20))
            if not self.engine.family.lighten():
                self.engine.proc.kill()
            else:
                self.toast = ("Parts of this page were stopped: too little memory", time.time() + 5)

    def collect(self):
        """Whatever the helpers finished in the meantime. True if the screen changed."""
        self.tell_place()
        self.take_shot()
        self.connect_ahead()
        return self.collect_engine() | self.collect_music() | self.collect_images() | self.collect_painter() | self.collect_aim() | self.collect_frames() | self.collect_update() | self.collect_zoom() | self.collect_downloads()

    def goodbye(self):
        """New games only show up once EmulationStation has re-read the folders."""
        if not self.new_games or not os.path.exists("/usr/bin/emulationstation"):
            return
        self.inp.down.clear()
        try:
            if self.confirm("New games", "Restart the game list now so the new files show up?",
                            "Restart game list", "Later"):
                subprocess.call(["sudo", "systemctl", "restart", "emulationstation"])
        except Quit:
            pass


def main():
    args = [a for a in sys.argv[1:] if a != "--window"]
    app = Browser("--window" in sys.argv)
    try:
        app.run(args[0] if args else None)
    finally:
        report.faulthandler.cancel_dump_traceback_later()
        sdl.Quit()
    if app.restart:
        update.restart()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
