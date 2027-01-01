#!/usr/bin/env python3
"""Drives the real app with real SDL gamepad events on an invisible screen.

Needs SDL2, SDL2_ttf and SDL2_image. Run: python3 tests/test_ui.py [--simple]
"""

import base64
import http.server
import io
import os
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

TMP = tempfile.mkdtemp(prefix="browser-ui-")
ROMS = os.path.join(TMP, "roms")
for d in ("gb", "nes", "psx", "ports"):
    os.makedirs(os.path.join(ROMS, d))
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS,
                  BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import browser  # noqa: E402
import phone  # noqa: E402
import sdl  # noqa: E402
import test_games  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))      # e.g. 5 under emulation
BUTTONS = {"a": 0, "b": 1, "x": 2, "y": 3, "select": 4, "start": 6, "l1": 9, "r1": 10,
           "up": 11, "down": 12, "left": 13, "right": 14}
blob = io.BytesIO()
with zipfile.ZipFile(blob, "w") as z:
    z.writestr("homebrew.nes", b"NES\x1a")


GATE = threading.Event()        # the rest of /slow... is sent once this is set


class Server(http.server.BaseHTTPRequestHandler):
    asked = []
    def log_message(self, *args):
        pass

    def do_GET(self):
        ctype, body = "application/octet-stream", b"GB" * 500
        if self.path == "/":
            ctype, body = "text/html", (
                b"<title>Shop</title><a href=/free.gb>one</a><p><a href=/pack.zip>two</a>"
                b"<p><form action=/find><input name=q></form>" + b"<p>text" * 200 + b"<p><a href=/end>end</a>")
        elif self.path.startswith("/find"):
            ctype, body = "text/html", b"<title>Found</title>" + self.path.encode()
        elif self.path == "/app":
            ctype, body = "text/html", (
                b"<title>App</title><button id=b type=button>0</button><p><a href=/find?x id=a>link</a><p id=p></p>"
                b"<script>let n = 0; b.onclick = () => { b.textContent = ++n; if (n === 2) p.textContent = confirm('sure?') };"
                b"a.addEventListener('click', e => { if (n < 3) { e.preventDefault(); n = 3 } })</script>")
        elif self.path == "/library":           # asks its visitors for something, then offers a file through a form
            ctype, body = "text/html", (
                b"<title>Library</title><form action=/get method=POST id=f onsubmit='return early(this)'><input type=hidden name=id value=7>"
                b"<input type=hidden name=token value='a+/=='><input type=hidden name=alt value=0 disabled><button>Download</button></form>"
                b"<dialog id=d>Please consider our ads.<form method=dialog onsubmit='f.method=\"GET\"; f.submit()'><input type=submit value=Continue></form></dialog>"
                b"<script>function early() { d.showModal(); return false }</script>")
        elif self.path == "/wall":
            ctype, body = "text/html", b"<title>Wall</title><p>words</p><script>document.body.innerHTML = ''; confirm('Allow it?') || location.reload()</script>"
        elif self.path.startswith("/get?"):
            self.send_response(302)
            self.send_header("Location", "/file/9?" + self.path[5:])
            self.send_header("Content-Length", "0")
            self.end_headers()
            Server.asked.append((self.command, self.path))
            return
        elif self.path == "/pack.zip":
            body = blob.getvalue()
        elif self.path == "/demo.7z":
            body = base64.b64decode(test_games.SEVEN)
        elif self.path == "/slow.zip":
            body = blob.getvalue()
        elif self.path.startswith("/slow"):
            body = b"S" * 400000
        Server.asked.append((self.command, self.path))
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.path.startswith("/slow"):
            self.wfile.write(body[:100])
            self.wfile.flush()
            GATE.wait(60)
            body = body[100:]
        try:
            self.wfile.write(body)
        except OSError:                         # cancelled
            pass

    def do_POST(self):                          # a form that gives the file only once
        sent = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Server.sent = sent, self.headers.get("Referer")
        Server.asked.append((self.command, self.path))
        first = Server.asked.count(("POST", self.path)) == 1
        body = b"P" * 3000 if first else b"used up"
        self.send_response(200 if first else 410)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="once.gb"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def push(kind, tail):
    raw = struct.pack("<IIi", kind, 0, 0) + tail
    sdl.PushEvent(raw.ljust(128, b"\0"))


def pointer(app, base, play, check, stick, styled):
    """The left stick as a mouse, and zooming."""
    def move(x, y, frames):
        stick(0, x), stick(1, y)
        for _ in range(frames):
            app.glide(0.016)
        stick(0, 0), stick(1, 0)

    def aim(n):
        """Steer to a target the way a hand does: big tilt, then smaller ones."""
        b = app.layout.targets[n][1][0]
        for _ in range(400):
            dx = b.x + min(b.w / 2, 30) - app.pointer[0]
            dy = b.y + b.h / 2 + browser.TOP - app.view.scroll - app.pointer[1]
            far = max(abs(dx), abs(dy))
            if far < 5:
                break
            tilt = 32000 if far > 120 else 17000 if far > 30 else 10000
            stick(0, int(dx / far * tilt)), stick(1, int(dy / far * tilt))
            app.glide(0.016)
        stick(0, 0), stick(1, 0)
        app.glide(0.016)

    app.go(base)
    play()
    app.inp.pointing = True
    play()
    check("no pointer until the stick is used", not app.pointed and app.view.focus is None)
    calm = list(app.pointer)
    stick(0, 5000)
    app.glide(0.016)
    check("a worn stick does not drift", app.pointer == calm and not app.pointed)
    app.pointer = [320.0, 300.0]
    move(10000, 0, 30)
    slow = app.pointer[0] - 320
    app.pointer = [20.0, 300.0]
    move(32767, 0, 30)
    fast = app.pointer[0] - 20
    check("small tilts aim, big ones travel", 20 < slow < 80 and fast > 5 * slow, (slow, fast))
    link = next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "url", "").endswith("/free.gb"))
    aim(link)
    app.settle_aim()
    check("pointing at a link selects it", app.view.focus == link, (app.view.focus, app.pointer))
    box = app.layout.targets[link][1][0]
    middle = box.y + box.h / 2 + browser.TOP - app.view.scroll
    check("a near miss counts, a far one does not", app.target_at(box.x - 9, middle) == link
          and app.target_at(box.x + box.w + 60, middle) is None)
    drawn, boxes, pointer, outline = [], [], app.scr.pointer, app.scr.outline
    app.scr.pointer = lambda x, y, kind="arrow": (drawn.append(kind), pointer(x, y, kind))
    app.scr.outline = lambda *a: (a[4] == browser.FOCUS and boxes.append(a), outline(*a))

    def look():
        del drawn[:], boxes[:]
        app.draw_page()
        return drawn[:], bool(boxes)

    check("a hand on a link, and no box", look() == (["hand"], False), (drawn, boxes))
    shown = app.scr.pixels()
    app.pointed = time.time() - 60
    check("which stays there at rest", look() == (["hand"], False), (drawn, boxes))
    app.pointed = 0
    check("the directions have the box instead", look() == ([], styled), (drawn, boxes))
    check("the pointer is drawn", app.scr.pixels() != shown)
    chosen, app.view.focus, app.pointed = app.view.focus, None, time.time()
    check("an arrow beside links", look()[0] == ["arrow"], drawn)
    app.pointed = time.time() - 60
    check("which goes when it rests", look()[0] == [], drawn)
    app.view.focus = next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "name", "") == "q")
    app.pointed = time.time()
    check("a beam where one can type", look()[0] == ["beam"], drawn)
    app.view.focus = chosen
    del app.scr.pointer, app.scr.outline
    app.pointed = time.time()
    move(0, 32767, 90)
    check("pushing against the edge scrolls", app.view.scroll > 200 and app.pointer[1] < app.scr.h - browser.BOTTOM,
          app.view.scroll)
    before = app.view.scroll
    stick(3, -20000)
    app.glide(0.016)
    app.glide(0.016)
    stick(3, 0)
    check("the right stick scrolls", app.view.scroll < before)
    app.view.scroll = 0
    app.pointer = [500.0, 400.0]
    field = next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "name", "") == "q")
    aim(field)
    play("a", "a", "start")                 # keyboard: q, Done
    check("a click works like A", app.view.url.endswith("/find?q=q"), app.view.url)
    play("b")
    app.pointed = time.time()
    app.view.scroll, app.view.focus = 0, None       # what the pointer is on after going back depends on how far the page is
    play("up")
    away = not app.pointed and app.over == "address"        # nothing above: the bar
    play("down")
    check("directions put the pointer away", away and app.over is None and app.view.focus is not None, (away, app.over, app.view.focus))

    # Zoom, from the middle of the page.
    app.scroll_to(1200)
    was, height, share = app.data["zoom"], app.layout.height, 1200.0 / app.layout.height
    app.view.focus = None
    app.zoom(1)
    app.zoom(1)
    check("the new zoom is shown at once", app.toast[0] == "80%" and app.data["zoom"] == 14 and app.moving(), app.toast)
    app.draw_page()                         # the preview
    app.scr.show()
    play()
    check("the page follows", app.layout.height > height * (1.1 if styled else 1.03), (height, app.layout.height))
    check("and stays about where it was", abs(app.view.scroll / float(app.layout.height) - share) < 0.06,
          (share, app.view.scroll / float(app.layout.height)))
    if styled:
        for _ in range(100):
            app.collect(), app.draw_page()
            if not app.painter.ghost:
                break
            time.sleep(0.02)
        check("the preview gives way to the new page", app.painter.ghost is None and app.layout.zoom == 14)
    for _ in range(20):
        app.zoom(1)
    check("zoom ends at 200%", app.data["zoom"] == 36 and app.percent() == 200)
    for _ in range(20):
        app.zoom(-1)
    check("and at 50%", app.percent() == 50, app.percent())
    while app.data["zoom"] < was:
        app.zoom(1)
    play()
    check("60% is the usual size", app.percent() == 60 and app.data["zoom"] == was)
    app.go("about:home")
    play()
    check("but not for the browser's own pages", app.size() == 13 and (not styled or app.layout.zoom == 13))
    app.go(base)
    play()
    held = app.data
    for saved, want in (('{"zoom": 18}', 11), ('{"zoom": 27}', 27), ('{"zoom": 9, "zoom_since": 5}', 11),
                        ('{"zoom": 18, "zoom_since": 5}', 18), ('{"zoom": 9, "zoom_since": 6}', 9),
                        ('{"zoom": 500, "zoom_since": 5}', 36), ("[]", 11), ("", 11)):
        with open(browser.DATA_FILE, "w") as fh:
            fh.write(saved)
        if os.path.exists(browser.DATA_FILE + ".bak"):      # else it goes back to that, see test_report.py
            os.remove(browser.DATA_FILE + ".bak")
        check("zoom from %s" % (saved or "nothing"), app.load_data()["zoom"] == want, app.load_data()["zoom"])
    app.data = held
    app.save_data()


def settings(app, base, play, check):
    """Values change in place, and the page is opened again only once."""
    def press(*keys):
        """Straight into the menu, whatever is still loading behind it."""
        left, real = list(keys), app.events
        app.events = lambda wait=0: [left.pop(0)]
        app.settings()
        app.events = real
        return not left

    app.go(base)
    play()
    shown, opened = [], []
    real, visit = app.scr.show, app.open_visit
    app.scr.show = lambda: shown.append(dict(app.data)) or real()
    app.open_visit = lambda view: opened.append(view) or visit(view)
    was = dict(app.data)
    done = press("down", "left", "down", "down", "down", "a", "r1", "right", "l1", "b")
    app.scr.show, app.open_visit = real, visit
    check("settings stay open until B", done and len(shown) == 10, len(shown))
    check("left, right and A change a setting", app.data["pointer"] != was["pointer"] and app.data["images"] != was["images"]
          and app.data["styled"] != was["styled"], app.data)
    check("which is saved", app.load_data() == app.data)
    check("the page opens again once, at the end", len(opened) == 1, len(opened))
    press("down", "a", "down", "down", "down", "a", "r1", "a", "l1", "start")
    check("and back", app.data == was, app.data)
    play()
    press("right", "right", "left", "b")
    check("zoom is one of them", app.data["zoom"] == 13 and app.zoom_at, app.data["zoom"])
    app.set_zoom(was["zoom"])
    play()


def menu_board(app, check):
    """The main menu: moving over its rows, and that all of it is on the screen, whatever its size."""
    def press(*keys, of=None):
        left, real = list(keys), app.events
        app.events = lambda wait=0: [left.pop(0)]
        try:
            return app.board("Title", of or rows)
        finally:
            app.events = real

    def row(kind, *names):
        return kind, [browser.Cell(n, n + " in full", "house", None, (43, 111, 196) if kind == "tiles" else None, "3" if n == "a1" else "") for n in names]
    name = lambda cell: cell and cell.name
    rows = [row("line", "song"), row("strip", *["p%d" % n for n in range(9)])] + [row("tiles", *[r + str(n) for n in range(4)]) for r in "abc"] + [row("small", *["s%d" % n for n in range(4)])]
    check("menu: starts at the first tile", name(press("a")) == "a0")
    check("menu: goes around in a row", name(press("left", "a")) == "a3" and name(press("left", "right", "a")) == "a0")
    check("menu: down stays in its column", name(press("right", "right", "down", "down", "down", "a")) == "s2")
    check("menu: up to what is above it, and around", name(press("right", "right", "right", "up", "a")) == "p7" and name(press("up", "up", "up", "a")) == "s0")
    check("menu: B and Start close it", press("b") is None and press("down", "start") is None)
    drawn, real, was = [], app.draw_cell, (app.scr.w, app.scr.h)
    app.draw_cell = lambda cell, kind, x, y, w, h, chosen: drawn.append((x, y, w, h)) or real(cell, kind, x, y, w, h, chosen)
    app.data["lively"], lively = False, app.data["lively"]
    for size in ((640, 480), (480, 320), (720, 720), (854, 480), (1280, 720)):
        app.scr.w, app.scr.h = size
        for some in (rows, rows[2:]):
            del drawn[:]
            press("b", of=some)
            check("menu: all of it is on a screen of %d x %d" % size, all(x >= 0 and y >= 24 and x + w <= size[0] and y + h <= size[1] - 20 and h >= 30 for x, y, w, h in drawn)
                  and all(a[1] + a[3] <= b[1] or a[1] == b[1] and a[0] + a[2] <= b[0] for a, b in zip(drawn, drawn[1:])), drawn)
    app.scr.w, app.scr.h = was
    app.draw_cell, app.data["lively"] = real, lively


def recent(app, base, play, check, script):
    """History, the start page, suggestions, and Google's robot check."""
    def target(test):
        return next(n for n, t in enumerate(app.layout.targets) if test(t[0]))

    browser.ENGINES[:] = [("Test", base + "find?q=")]
    app.go(base)
    play()
    app.scroll_to(700)
    share = app.view.scroll / float(app.layout.height - app.body)
    app.go("about:home")
    play()
    words = " ".join(i[1] for i in app.view.page.items if i[0] == "word")
    check("start page offers to continue", "Continue where you left off" in words and "Shop" in words, words)
    check("the place is remembered", abs(app.past.find(base)["place"] - share) < 0.01, (app.past.visits[0], share))
    app.view.focus = target(lambda t: getattr(t, "url", "") == base)
    play("a")
    check("and it opens there", app.view.url == base and abs(app.view.scroll - 700) < 12, (app.view.url, app.view.scroll))
    app.scroll_to(300)
    app.go("about:history")
    play()
    check("history page", any(getattr(t[0], "url", "") == base for t in app.layout.targets))
    play("b")
    check("back from it", app.view.url == base and abs(app.view.scroll - 300) < 12, (app.view.url, app.view.scroll))

    play("y", ("text", "game boy"), "start")
    check("words are searched for", app.view.url.endswith("/find?q=game+boy"), app.view.url)
    app.go("about:home")
    play()
    app.view.focus = target(lambda t: getattr(t, "kind", "") == "search")
    play("a", "up", "up", "a")
    check("an earlier search is offered", app.view.url.endswith("/find?q=game+boy"), app.view.url)
    app.go("about:home")
    play()
    app.view.focus = target(lambda t: getattr(t, "kind", "") == "search")
    typed = base + "find?box"
    play("a", *([("text", typed[i:i + 20]) for i in range(0, len(typed), 20)] + ["start"]))
    check("the search box takes addresses", app.view.url == typed, app.view.url)

    sorry = "https://www.google.com/sorry/index?continue=https://www.google.com/search%3Fq%3Dred%2Bpanda&q=x"
    script.append("a")
    check("Google's robot check: search elsewhere", app.turned_away(sorry) and app.view.url.endswith("/find?q=red+panda"),
          app.view.url)
    check("only for Google", not app.turned_away("https://google.example.org/sorry/index")
          and not app.turned_away("https://www.google.com/search?q=a"))
    play()
    app.data["engine"] = "Google"
    script.append("a")
    check("not with Google again", app.turned_away(sorry) and app.view.url.endswith("/find?q=red+panda"), app.view.url)
    app.data["engine"] = "DuckDuckGo"
    play()
    script.extend(["down", "a"])                # Always do that
    check("it can be told to do so always", app.turned_away(sorry) and app.view.url.endswith("/find?q=red+panda") and app.load_data()["elsewhere"], app.view.url)
    play()
    asked, menu = [], app.menu
    app.menu = lambda title, *_, **__: asked.append(title)
    check("then without a question, but it says so", app.turned_away(sorry.replace("panda", "fox")) and app.view.url.endswith("/find?q=red+fox")
          and not asked and "DuckDuckGo" in app.toast[0], (app.view.url, asked, app.toast))
    check("without words it asks", not app.turned_away("https://www.google.com/sorry/index") and len(asked) == 1)
    app.menu, app.data["elsewhere"] = menu, False
    play()
    kept = []
    for value in ("CAAaBgiAk9HZ", "CAESHAgBEhIaAB"):
        browser.net.set_page_cookie(browser.GOOGLE, "SOCS=%s; Domain=.google.com; Path=/; Secure" % value)
        app.keep_answer("https://www.google.com/search?q=a")
        kept.append(app.data["google"])
    check("the answer about Google's cookies is kept", kept == ["", "CAESHAgBEhIaAB"] and app.load_data()["google"] == kept[1], kept)
    play()                                  # the page has to be there before a menu gets keys
    path = app.past.path
    kept = os.path.exists(path)
    script.extend(["a", "a"])
    app.history_settings()
    app.keep_answer("https://www.google.com/")
    check("and with it Google's cookie", app.data["google"] == "" and browser.net.page_cookies(browser.GOOGLE) == "")
    check("history can be deleted", kept and not app.past.visits and not app.past.searches and not os.path.exists(path))
    play()
    script.extend(["down", "a", "a"])
    app.history_settings()
    app.go(base)
    play()
    check("and turned off", not app.past.visits and not os.path.exists(path) and app.load_data()["history"] is False)


def background(app, base, play, check, script):
    """Downloads that go on while other pages are open."""
    def until(test, seconds=10):
        end = time.time() + seconds * SLOW
        while not test() and time.time() < end:
            play()
            time.sleep(0.02)
        return test()

    def later(keys, start=0.5):
        """Press keys while the download is on the screen."""
        real, began = app.events, time.time()

        def events(wait=30):
            out = real(wait)
            return out + [keys.pop(0)] if keys and time.time() - began > start * SLOW and app.working else out
        app.events = events
        return lambda: setattr(app, "events", real)

    def words():
        return " ".join(str(i[1]) for i in app.view.page.items if i[0] == "word")

    def pick(start):
        app.view.focus = next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "url", "").startswith(start))

    app.go(base)
    play()
    GATE.clear()
    script.append("a")                          # Save in gb
    done = later(["a"])                         # keep browsing
    app.go(base + "slow.gb")
    done()
    check("a download can go on in the background", len(app.downloads.active()) == 1 and app.view.url == base
          and "Goes on" in app.toast[0], (app.view.url, app.toast))
    app.go(base + "find?meanwhile")
    play()
    check("while other pages open", app.view.url.endswith("/find?meanwhile") and app.downloads.active())
    app.collect()
    check("the corner below says how far it is", app.shown_downloads == "0%" and app.draw_downloads() > 100, app.shown_downloads)
    check("and the start page names it", app.downloads.active()[0].name in app.home_html())
    script.append("a")
    done = later(["a"])
    app.go(base + "slow2.gb")
    done()
    check("two at once", app.downloads.summary() == "2: 0%" and [d.state for d in app.downloads.all] == ["running"] * 2,
          app.downloads.summary())
    script.append("a")
    done = later(["a"])
    app.go(base + "slow3.gb")
    done()
    check("the third waits", app.downloads.all[2].state == "waiting", app.downloads.all[2].state)
    script.extend(["a", "a"])                   # the same name: it is already coming; twice, then
    done = later(["b"], 1)
    app.go(base + "slow.gb")
    done()
    check("a file on its way is not overwritten, and B cancels", len(app.downloads.all) == 3
          and not os.path.exists(ROMS + "/gb/slow (2).gb.part"), app.downloads.all)
    app.go("about:downloads")
    play()
    check("the list shows them", "slow.gb" in words() and "Waiting for another download" in words(), words())
    script.append("b")
    check("leaving asks first", not app.may_leave() and len(app.downloads.active()) == 3)
    pick("about:download?%d" % app.downloads.all[2].number)
    done = later(["b"])
    play("a")
    done()
    check("one can be cancelled from the list", len(app.downloads.all) == 2 and "slow3" not in words(), words())
    GATE.set()
    check("they finish", until(lambda: not app.downloads.all))
    check("complete, in the right folder", all(os.path.exists(ROMS + "/gb/" + n) and os.path.getsize(ROMS + "/gb/" + n) == 400000
                                               for n in ("slow.gb", "slow2.gb")), os.listdir(ROMS + "/gb"))
    play()
    check("the list follows, and it is saved", "slow2.gb" in words() and "of" not in words().split() and app.new_games
          and ROMS + "/gb/slow2.gb" in app.load_data()["downloads"], words())
    check("the bar is clear again", app.shown_downloads == "" and "is saved" in app.toast[0], app.toast)

    GATE.clear()
    script.append("a")                          # Download
    done = later(["a"])
    app.go(base + "slow.zip")
    done()
    GATE.set()
    check("a zip waits to be placed", until(lambda: not app.downloads.all) and "slow.zip is here" in app.toast[0], app.toast)
    play()
    check("the list offers to unpack it", "Unpack or move" in words(), words())
    os.remove(ROMS + "/nes/homebrew.nes")
    app.acted = time.time()
    check("nothing is asked under a button being pressed", app.unasked and not app.ask_unpack() and app.unasked)
    app.acted = 0
    script.append("b")
    check("then it asks, and the zip can wait", app.ask_unpack() and not app.unasked and not app.ask_unpack()
          and os.listdir(ROMS + "/downloads") == ["slow.zip"], os.listdir(ROMS + "/downloads"))
    play()
    app.unasked.append(ROMS + "/downloads/slow.zip")
    script.append("a")                          # Unpack in nes
    app.acted = 0
    app.ask_unpack()
    until(lambda: not app.unpackings)
    check("and does", os.listdir(ROMS + "/nes") == ["homebrew.nes"] and os.listdir(ROMS + "/downloads") == [],
          (os.listdir(ROMS + "/nes"), os.listdir(ROMS + "/downloads")))
    play()                                      # the list is drawn up again

    script.extend(["a", "a"])                   # Save in gb, OK
    app.go(base + "once", b"id=1", referer=base)
    check("a form is sent only once", Server.asked.count(("POST", "/once")) == 1 and os.path.getsize(ROMS + "/gb/once.gb") == 3000,
          Server.asked[-3:])
    GATE.clear()
    script.append("a")
    done = later(["a"])
    app.go(base + "slow4.gb")
    done()
    began = time.time()
    app.downloads.stop(keep=False)
    check("a silent server does not hold it up", time.time() - began < 2, time.time() - began)
    check("closing leaves no partial files, if they are not wanted", not [n for n in os.listdir(ROMS + "/gb") if n.endswith(".part")]
          and not app.downloads.active(), os.listdir(ROMS + "/gb"))
    GATE.set()
    play()


def placing(app, base, play, check, script):
    """7z files, games that find their folder by themselves, sorting, and the list of games on the card."""
    def there(folder):
        return sorted(os.listdir(os.path.join(ROMS, folder)))
    made = [f for f in ("gba", "psx", "segacd", "arcade") if not os.path.isdir(ROMS + "/" + f)]
    for folder in made:
        os.mkdir(ROMS + "/" + folder)
    game = "Pok\u00e9mon Demo.gba"
    play()
    script.extend(["a", "a", "a"])              # Download, Unpack in gba, OK
    app.go(base + "demo.7z")
    check("a 7z is unpacked into the right folder", there("gba") == [game] and there("downloads") == []
          and app.data["downloads"][-1] == ROMS + "/gba/" + game, there("gba"))
    os.remove(ROMS + "/gba/" + game)
    app.data["placing"] = True
    play()
    script.append("a")                          # Download, and no more questions
    app.go(base + "demo.7z")
    check("or without a question", there("gba") == [game] and "is in gba" in app.toast[0] and not script, app.toast)
    play()
    script.extend(["a", "down", "a", "a"])      # Download, there already: Cancel, OK
    app.go(base + "demo.7z")
    check("but it asks before it replaces a game", there("downloads") == ["demo.7z"] and there("gba") == [game], there("downloads"))
    app.data["placing"] = False
    os.remove(ROMS + "/gba/" + game)

    # in the background
    inbox = ROMS + "/downloads/"
    os.rename(inbox + "demo.7z", ROMS + "/demo.7z")
    real, gate, begun = browser.archive.unpack, threading.Event(), []

    def slowly(path, folder, replace=False, progress=lambda got, total: None, cancelled=lambda: False):
        begun.append(os.path.basename(path))
        progress(30, 100)
        while not gate.wait(0.02):
            if cancelled():
                raise net.Cancelled()
        return real(path, folder, replace, progress, cancelled)

    def wait(ready):
        end = time.time() + 10 * SLOW
        while not ready() and time.time() < end:
            app.collect()
            app.draw_page()
            time.sleep(0.01)
        return ready()

    def pressed(key, act):
        """Do something that shows how far it is, and press a key there."""
        poll, since, keys = app.events, [time.time()], [key]

        def events(wait=30):
            out = poll(wait)
            if not app.working:                 # it only listens after a moment
                since[0] = time.time()
            return out + [keys.pop()] if keys and time.time() - since[0] > 0.5 else out
        app.events = events
        try:
            act()
        finally:
            del app.events
        return not keys

    def came(name, data=test_games.GBA):
        path = test_games.zipped(inbox + name, [(name[:-4] + ".gba", data)])
        app.data["downloads"].append(path)
        return path
    browser.archive.unpack = slowly
    try:
        first, second = came("One.zip"), came("Two.zip")
        took = 0
        for path in (first, second):
            play()
            app.unasked.append(path)
            app.acted = 0
            script.append("a")                  # Unpack in gba
            began = time.time()
            app.ask_unpack()
            took += time.time() - began
        check("unpacking does not hold up the reader", len(app.unpackings) == 2 and took < 3 * SLOW and there("gba") == [], (took, there("gba")))
        wait(lambda: begun)
        time.sleep(0.3)
        check("one at a time", begun == ["One.zip"] and [j.state for j in app.unpackings] == ["running", "waiting"], begun)
        check("the corner tells", app.meanwhile()[0] == "Unpacking 2 files" and app.meanwhile()[1] == "30%", app.meanwhile())
        app.go("about:downloads")
        text = app.downloads_html()
        check("and so does the list", text.count("about:unpacking?") == 2 and "about:unpack?" not in text and not app.waiting_files(), text[-900:])
        play()
        script.append("a")                      # OK
        check("nobody else touches it meanwhile", not app.manage_game(first, False) and os.path.exists(first))
        script.append("b")                      # Stay here
        check("closing asks first", not app.may_leave() and not script)
        check("one can be cancelled from the list", pressed("b", lambda: app.go("about:unpacking?%d" % app.unpackings[1].number)) and wait(lambda: len(app.unpackings) == 1) and os.path.exists(second), app.unpackings)
        gate.set()
        check("it ends by itself", wait(lambda: not app.unpackings) and there("gba") == ["One.gba"] and not os.path.exists(first)
              and ROMS + "/gba/One.gba" in app.data["downloads"] and "is in gba" in app.toast[0], (there("gba"), app.toast))
        gate.clear()
        play()                                  # a key waits for the list to be laid out
        script.append("a")                      # Unpack in gba; then keep browsing
        went = pressed("a", lambda: app.unpack_later(app.data["downloads"].index(second)))
        check("one that is watched can go on by itself", went and len(app.unpackings) == 1 and not script)
        gate.set()
        check("and does", wait(lambda: not app.unpackings) and there("gba") == ["One.gba", "Two.gba"], there("gba"))
        again = came("One.zip", test_games.GBA + b"new")
        play()
        app.unasked.append(again)
        script.append("a")
        app.acted = 0
        app.ask_unpack()
        wait(lambda: not app.unpackings)
        check("an older file is not replaced without a question", os.path.exists(again) and len(app.clashes) == 1 and
              os.path.getsize(ROMS + "/gba/One.gba") == len(test_games.GBA))
        app.acted = 0
        script.append("a")                      # Replace
        app.ask_unpack()
        check("but with one", wait(lambda: not app.unpackings) and os.path.getsize(ROMS + "/gba/One.gba") == len(test_games.GBA) + 3 and not os.path.exists(again))
        bad = came("Bad.zip")
        with open(bad, "r+b") as fh:
            fh.seek(60)
            fh.write(b"\xff" * 40)
        try:
            app.start_unpacking(bad, ROMS + "/gba", False, True)
        except browser.Later:
            pass
        check("a damaged one stays, and it is said", wait(lambda: not app.unpackings) and os.path.exists(bad) and "Not unpacked" in app.toast[0]
              and there("gba") == ["One.gba", "Two.gba"], (app.toast, there("gba")))
        os.remove(bad)
        came("Three.zip")
        play()
        script.append("a")                      # OK
        app.go("about:sort")
        check("sorting unpacks in the background too", wait(lambda: not app.unpackings) and "Three.gba" in there("gba") and not script, there("gba"))
    finally:
        browser.archive.unpack = real
    for name in there("gba"):
        os.remove(ROMS + "/gba/" + name)
    os.rename(ROMS + "/demo.7z", inbox + "demo.7z")

    disc = test_games.disc(b"PLAYSTATION")
    for name, data in (("Quest (Disc 1).bin", disc), ("Quest (Disc 2).bin", disc), ("odd.bin", bytes(3000)), ("notes.pdf", b"x")):
        test_games.write(inbox + name, data)
    test_games.zipped(inbox + "tiles.zip", [("ic1.rom", b"1"), ("ic2.rom", b"2")])
    app.go("about:downloads")
    play()
    script.extend(["down", "a"])                # Leave the rest
    app.go("about:sort")
    wait(lambda: not app.unpackings)
    check("everything that is certain is sorted at once", there("gba") == [game] and there("psx") == [
        "Quest (Disc 1).bin", "Quest (Disc 1).cue", "Quest (Disc 2).bin", "Quest (Disc 2).cue", "Quest.m3u"], there("psx"))
    check("and the rest stays", there("downloads") == ["notes.pdf", "odd.bin", "tiles.zip"], there("downloads"))
    play()
    check("the list offers it", "Put 2 games in their folders" in " ".join(i[1] for i in app.view.page.items if i[0] == "word"))
    script.append("a")                          # Keep zipped in arcade
    check("an arcade game stays zipped", app.settle(inbox + "tiles.zip") == ROMS + "/arcade/tiles.zip" and there("arcade") == ["tiles.zip"])

    app.keyboard = lambda title, value="", **more: "Renamed"
    script.extend(["down", "a"])                # Rename (after Move), OK
    script.append("a")
    check("a game can get another name", app.manage_game(ROMS + "/gba/" + game, False) and there("gba") == ["Renamed.gba"], there("gba"))
    del app.keyboard
    script.extend(["down", "down", "a", "a"])   # Delete, Keep it
    check("deleting asks first", not app.manage_game(ROMS + "/psx/Quest.m3u", False) and len(there("psx")) == 5)
    script.extend(["down", "down", "a", "down", "a"])
    check("and takes all discs", app.manage_game(ROMS + "/psx/Quest.m3u", False) and there("psx") == [], there("psx"))
    menus, real = [], app.menu
    app.menu = lambda title, options, note="", start=0, signs=(): menus.append((title, options, note))
    app.browse_games()
    del app.menu
    check("the folders with games are listed", menus[0][1][0].startswith("downloads   (") and "gba   (1)" in menus[0][1]
          and "free" in menus[0][2] and not [o for o in menus[0][1] if o.startswith("ports")], menus)
    for name in ("odd.bin", "notes.pdf"):
        os.remove(inbox + name)
    os.remove(ROMS + "/gba/Renamed.gba")
    os.remove(ROMS + "/arcade/tiles.zip")
    for folder in made:
        os.rmdir(ROMS + "/" + folder)
    app.go(base)
    play()


def library(app, base, play, check, script):
    """A site that offers files through a form, with a word about its ads in between."""
    def button(label):
        return next((n for n, t in enumerate(app.layout.targets) if getattr(t[0], "kind", "") == "submit" and t[0].label() == label), None)

    def press(label):
        app.view.focus = button(label)
        play("a")

    def loaded():
        until = time.time() + 12 * SLOW
        while app.engine and app.engine.loading and time.time() < until:
            play()
        play()

    app.go(base + "library")
    loaded()
    press("Download")
    check("the site's own question shows", button("Continue") is not None and app.view.url.endswith("/library"))
    real = app.menu                             # keys would wait for the page, and the page for the menu
    app.menu = lambda title, options, *more, **named: 0     # Save in downloads, OK
    press("Continue")
    app.menu = real
    check("and the file comes, by its address", ("GET", "/get?id=7&token=a%2B%2F%3D%3D") in Server.asked
          and os.listdir(ROMS + "/downloads") == ["9"], (Server.asked[-4:], os.listdir(ROMS + "/downloads")))
    os.remove(ROMS + "/downloads/9")

    asked = []
    app.menu = lambda title, options, *more, **named: asked.append(options) or len(options) - 1
    app.go(base + "wall")
    loaded()
    app.menu = real
    words = [i[1] for i in app.view.page.items if i[0] == "word"]
    check("a site's scripts can be turned off from its question", app.engine is None and "words" in words and len(asked) == 1 and "scripts" in asked[0][-1]
          and app.load_data()["scriptless"] == ["127.0.0.1"], words)
    app.go(base + "library")
    play()
    script.extend(["a", "a"])                   # Save in gb, OK
    press("Download")
    check("forms work without them", Server.sent == (b"id=7&token=a%2B%2F%3D%3D", base + "library")
          and "once.gb" in os.listdir(ROMS + "/gb"), Server.sent)
    app.toggle_scripts()
    loaded()
    check("and they can be turned on again", app.engine is not None and not app.load_data()["scriptless"])


def main(styled):
    print("--- %s pages" % ("styled" if styled else "simple"))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % httpd.server_address[1]
    app = browser.Browser(True)
    fails = []
    script = []
    real_get, stuck, polled = app.inp.get, [time.time()], [0]

    def get(wait=0):
        """One scripted press per poll, but only once nothing is loading.

        On a slow computer a layout may come while a dialog is open, which leaves it waiting: not for ever, then."""
        if not busy() or time.time() - polled[0] > 1:        # nobody asked for keys meanwhile
            stuck[0] = time.time()
        polled[0] = time.time()
        if script and (not busy() or time.time() - stuck[0] > 5 * SLOW):
            key = script.pop(0)
            if isinstance(key, tuple):
                push(0x303, key[1].encode())
            elif key in ("l2", "r2"):           # these are axes
                for value in (30000, 0):
                    push(0x650, struct.pack("<BBBBh", 4 if key == "l2" else 5, 0, 0, 0, value))
            else:
                push(0x651, struct.pack("<BB", BUTTONS[key], 1))
                push(0x652, struct.pack("<BB", BUTTONS[key], 0))
        return real_get(1)
    app.inp.get = get
    def busy():
        """A page or file is being fetched (the app's own worker threads do not count)."""
        p = app.painter
        return app.working or app.waiting or app.zoom_at or app.engine and not app.engine.events.empty() or p and p.alive and (p.sent or app.queued or not p.layouts.empty())

    def play(*keys):
        """The main loop, until the script runs out."""
        script.extend(keys)
        idle = 0
        while script or idle < 3 or busy():
            idle = 0 if script else idle + 1
            for key in app.events(1):
                app.handle(key)
            app.collect()
            app.draw_page()
            app.scr.show()

    def stick(axis, value):
        push(0x650, struct.pack("<BBBBh", axis, 0, 0, 0, value))
        for _ in range(3):
            real_get(1)

    def check(name, ok, detail=""):
        print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
        if not ok:
            fails.append(name)

    app.data["styled"] = styled
    app.go("about:home")
    app.go(base)
    check("page opens", app.view.page.title == "Shop")
    play("down", "a", "a", "a")
    check("ROM goes to its console folder", os.listdir(ROMS + "/gb") == ["free.gb"], os.listdir(ROMS + "/gb"))
    play("a", "a", "a", "a")                # same file again: Keep both
    check("existing file is kept", sorted(os.listdir(ROMS + "/gb")) == ["free (2).gb", "free.gb"],
          os.listdir(ROMS + "/gb"))
    # Download, unpack in nes (guessed from the contents), OK
    play("down", "a", "a", "a", "a")
    check("zip is unpacked into the right folder", os.listdir(ROMS + "/nes") == ["homebrew.nes"],
          os.listdir(ROMS + "/nes"))
    check("the zip is gone afterwards", os.listdir(ROMS + "/downloads") == [])
    def typing(value, *keys):
        script.extend(keys)
        return app.keyboard("Test", value)
    check("the keyboard: capitals, once", typing("", "l1", "a", "a", "start") == "Qq")
    check("the keyboard: letters with marks", typing("", "r1", "r1", "up", "a", "l1", "right", "a", "a", "start") == "ąČč")
    check("the keyboard: in the middle", typing("vim.net", "l2", "l2", "l2", "l2", "a", "r2", "x", "start") == "vimqnet")
    check("the keyboard: ends of an address", typing("lrt", "up", "up", "right", "right", "right", "a", "a", "start").startswith("lrt.")
          and typing("lrt", "up", "up", "right", "right", "right", "a", "start") == "lrt.com" and typing("a", "up", "up", "right", "right", "a", "a", "start") == "a  ")
    check("the keyboard: cancel", typing("a", "b") is None)
    # a, Space, a on the on-screen keyboard: row 2 is asdf...
    play("down", "a", "down", "a", "y", "a", "start")
    check("typed form is submitted", app.view.url.endswith("/find?q=a+a"), app.view.url)
    play("b")
    check("back", app.view.page.title == "Shop")
    play("r1", "r1")
    check("paging scrolls", app.view.scroll > 400, app.view.scroll)
    play(*["down"] * 60)
    end = app.view.focus is not None and app.layout.targets[app.view.focus][0]
    check("d-pad reaches the last link", getattr(end, "url", "").endswith("/end"), end)
    play("start", "up", "right", "a")       # above the tiles: what can be done with the page
    check("bookmark saved", any(b[1] == base for b in app.load_data()["bookmarks"]))
    app.toggle_pin()
    check("pinned, and large on the start page", app.load_data()["pinned"][0][1] == base and 'big pin" href="%s"' % base in app.home_html())
    app.toggle_pin()
    check("unpinned", not app.data["pinned"] and "big pin" not in app.home_html())
    opened, own = [], phone.own_address
    phone.own_address = lambda: "127.0.0.1"
    real_box, boxes, really = phone.Mailbox, [], app.open_text

    def mailbox(address, *more):
        box = real_box(address, *more)
        boxes.append(box)

        def ask(path="", data=None, **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(box.url + path, data, headers), timeout=5) as resp:
                    return resp.status
            except urllib.error.HTTPError as exc:
                return exc.code
        box.seen = [ask(), ask("x"), ask(Host="evil.test"), ask(data=b"text=+"), box.text, ask(data=b"text=" + b"x" * 20000), box.text,
                    ask(data=b"text=" + urllib.parse.quote(base + "find?phone").encode())]
        return box
    phone.Mailbox, app.open_text = mailbox, lambda text: opened.append(text) or really(text)
    app.from_phone()
    check("an address from a phone", opened == [base + "find?phone"] and app.view.url.endswith("/find?phone"), opened)
    check("only for who scanned the code", boxes[0].seen == [200, 404, 404, 200, None, 413, None, 200], boxes[0].seen)
    play()
    script.append("b")
    phone.Mailbox = real_box
    app.from_phone()
    phone.own_address, app.open_text = own, really
    check("or cancelled", len(opened) == 1)
    typed = base + "find?typed"             # SDL hands text over 31 bytes at a time
    play("y", *([("text", typed[i:i + 20]) for i in range(0, len(typed), 20)] + ["start"]))
    check("address bar", app.view.url.endswith("/find?typed"), app.view.url)
    app.go(base + "app")
    until = time.time() + 12 * SLOW
    while app.engine and app.engine.loading and time.time() < until:
        play()
    play("down", "a")
    label = lambda: [i[1].label() for i in app.view.page.items if i[0] == "field"]
    check("script reacts to a button", label() == ["1"], label())
    play("a", "a")                          # opens confirm(); second A says OK
    words = [i[1] for i in app.view.page.items if i[0] == "word"]
    check("confirm() dialog", label() == ["2"] and "true" in words, words)
    play("down", "a")
    check("script can stop a link", app.view.url.endswith("/app"), app.view.url)
    play("a")
    check("and let it through", app.view.url.endswith("/find?x"), app.view.url)
    play("b")
    check("back restarts the page", app.view.page.title == "App" and app.engine is not None)
    pointer(app, base, play, check, stick, styled)
    settings(app, base, play, check)
    menu_board(app, check)
    background(app, base, play, check, script)
    os.remove(ROMS + "/gb/once.gb")
    placing(app, base, play, check, script)
    library(app, base, play, check, script)
    recent(app, base, play, check, script)
    play("start", "up", "b")
    stick(3, 30000)
    check("right stick", app.inp.stick > 0.8, app.inp.stick)
    stick(3, 0)
    push(0x651, struct.pack("<BB", 4, 1))
    push(0x651, struct.pack("<BB", 6, 1))
    try:
        app.events(1)
        app.events(1)
        check("Start + Select exits", False)
    except browser.Quit:
        check("Start + Select exits", True)
    check("rendering helper", bool(app.painter and app.painter.alive) == styled)
    app.stop_painter()
    app.stop_engine()
    print("\nFAILED: " + ", ".join(fails) if fails else "\nall checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    code = main("--simple" not in sys.argv)
    import shutil
    shutil.rmtree(TMP)
    sys.exit(code)
