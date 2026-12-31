#!/usr/bin/env python3
"""What page scripts learn about sizes, places and scrolling, through the whole app.

Needs SDL2 and the built helpers. Run: python3 tests/test_places.py
"""

import http.server
import json
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="browser-places-")
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import icons  # noqa: E402
import sdl  # noqa: E402
import styled  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, PAGES = [], {}


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGES.get(self.path, "")
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "image/png" if self.path.endswith("png") else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# The page writes what it knows into its title, as JSON.
PAGES["/sizes"] = """<title>-</title><style>body{margin:0}#a{margin-left:50px;width:200px;height:90px}#in{position:absolute;left:30px;top:40px;width:70px;height:20px}
 #none{display:none}#dim{opacity:0;width:33px;height:44px}</style><p style="height:100px;margin:0">words</p>
 <div id=a><button id=go type=button>go</button></div><div style="position:relative"><div id=in></div></div><div id=none>x</div><div id=dim></div><div style="height:3000px"></div>
 <div id=end style="height:50px">end</div><script>
 const q = s => document.querySelector(s), box = e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
 let resized = 0, scrolls = 0;
 new ResizeObserver(l => { resized++; }).observe(q('#a'));
 addEventListener('scroll', () => { scrolls++; });
 q('#go').onclick = () => { q('#a').style.height = '140px'; q('#end').scrollIntoView(); };
 setInterval(() => { document.title = JSON.stringify({ a: box(q('#a')), in: box(q('#in')), none: q('#none').offsetParent === null && q('#none').offsetHeight === 0,
   dim: q('#dim').offsetHeight, end: q('#end').offsetTop, y: Math.round(scrollY), resized, scrolls, view: [innerWidth, document.documentElement.clientHeight],
   all: document.documentElement.scrollHeight }); }, 200);</script>"""
PAGES["/feed"] = """<title>-</title><style>body{margin:0}.p{height:300px}</style><p>feed</p><div id=list></div><div id=more></div><img id=lazy><script>
 let n = 0, gone = [];
 const add = k => { while (k--) { const d = document.createElement('div'); d.className = 'p'; d.innerHTML = '<a href="/x' + ++n + '">post ' + n + '</a>'; list.append(d); } document.title = String(n); };
 add(4);
 new IntersectionObserver(l => { if (l[0].isIntersecting) add(4); }, { rootMargin: '50px' }).observe(document.getElementById('more'));</script>"""

PAGES["/bar"] = """<html><head><style>body{margin:0;background:#fff}header{position:sticky;top:0;height:50px;background:#c00000}
 #tall{position:sticky;top:0;height:300px;width:100%}section{height:700px}#sub{position:sticky;top:50px;height:30px;background:#0000c0}
 a{display:block}</style></head><body><header><a href="/home" style="width:200px">home</a></header><div style="height:400px"><a href="/under">under</a></div>
 <section><div id=sub>chapter</div><a href="/one">one</a></section><div id=tall></div><h2 id=there>there</h2><div style="height:3000px"></div></body></html>"""


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d" % httpd.server_address[1]
    app = browser.Browser(True)
    app.data["zoom"] = 16
    app.message = lambda title, text: check("no message", False, (title, text))

    def spin(until, limit=10):
        end = time.time() + limit * SLOW
        while time.time() < end and not until():
            app.events(5)
            app.collect()
            app.draw_page()
        return until()

    def told():
        try:
            return json.loads(app.view.page.title)
        except ValueError:
            return {}

    app.go(here + "/sizes")
    check("sizes and places", spin(lambda: told().get("a") == [50, 100, 200, 90] and told().get("dim") == 44), told())
    check("of a box placed in another", told().get("in") == [30, 230, 70, 20], told())
    check("hidden ones have none", told().get("none") is True, told())
    check("see-through ones do", told().get("dim") == 44, told())
    check("the page's height", told().get("all", 0) > 3200 and told().get("view", [0])[0] == 640, told())
    first = told().get("resized")
    app.scroll_to(500)
    check("scrolling is told", spin(lambda: told().get("y") == 500 and told().get("scrolls") == 1), told())
    check("and moves what was measured", spin(lambda: told().get("a") == [50, -400, 200, 90]), told())
    app.scroll_to(0)
    spin(lambda: told().get("y") == 0)
    app.view.focus = 0
    app.acted = time.time()
    app.activate()
    app.acted, app.auto = time.time(), 0
    check("a click may scroll the page", spin(lambda: app.view.scroll > 2500), app.view.scroll)
    check("new sizes are told", spin(lambda: told().get("a", [0] * 4)[3] == 140 and told().get("resized") == first + 1), (first, told()))

    app.go(here + "/feed")
    spin(lambda: app.view.page.title != "-")
    spin(lambda: False, 2.5)
    few = app.view.page.title
    check("a feed loads what is near, not everything", few.isdigit() and 4 <= int(few) <= 12, few)
    app.scroll_to(app.layout.height)
    check("and more when the reader gets there", spin(lambda: int(app.view.page.title) > int(few)), app.view.page.title)
    spin(lambda: False, 1.5)
    check("but still not everything", int(app.view.page.title) <= int(few) + 12, app.view.page.title)

    app.go(here + "/bar")
    spin(lambda: len(app.layout.bars) == 2 and app.painter.complete(0))
    check("headers that stay, nothing tall", [int(b[0].h) for b in app.layout.bars] == [50, 30] and app.stuck() == [], app.stuck())

    def colors(*heights):
        spin(lambda: app.painter.complete(app.view.scroll) and not app.loading(), 3)
        spin(lambda: False, 0.4)
        raw, w = app.scr.pixels(), app.scr.w
        return ["rgbw"[[(192, 0, 0), None, (0, 0, 192), (255, 255, 255)].index(tuple(raw[((browser.TOP + y) * w + 500) * 3:][:3]))] for y in heights]
    app.scroll_to(300)
    got = colors(5, 45, 60, 155, 200)
    check("the first is there after scrolling", got == ["r", "r", "w", "b", "w"], got)
    app.pointed = time.time()
    check("its links can be pressed", app.layout.targets[app.target_at(60, browser.TOP + 12)][0].url.endswith("/home"))
    check("but not what it hides", app.target_at(500, browser.TOP + 45) is None)
    app.scroll_to(600)
    got = colors(5, 60, 100)
    check("the second below it", got == ["r", "b", "w"] and app.covered() == 80, (got, app.covered()))
    app.scroll_to(1100)
    got = colors(5, 60)
    check("and gone with its chapter", got == ["r", "w"] or app.covered() < 80, (got, app.covered()))
    app.jump("there")
    y = app.layout.anchors["there"] - app.view.scroll
    check("jumps end below them", app.covered() <= y <= app.covered() + 12, (y, app.covered()))
    app.scroll_to(0)
    check("in its own place at the top", app.stuck() == [] and colors(5, 60) == ["r", "w"])

    picture = icons.png(64, 64, bytes((10, 200, 30, 255)) * 4096)
    PAGES["/app.png"] = picture
    PAGES["/named"] = "<title>i</title><link rel=icon sizes=16x16 href=/no.png><link rel='apple-touch-icon' href='/app.png'><p>words"
    names = icons.candidates(PAGES["/named"], here + "/named")
    check("the larger icon first, then the usual place", names == [here + "/app.png", here + "/no.png", here + "/favicon.ico"], names)
    app.icons.clear()
    app.go(here + "/named")
    spin(lambda: os.path.exists(app.icons.path("127.0.0.1")))
    app.icons.held.clear()
    check("the icon of a site is kept", app.icons.get(here).startswith("data:image/png") and "<img" in app.icon(here))
    check("a letter for the others", "<img" not in app.icon("https://b.test/"))
    app.icons.on = False
    app.icons.clear()
    app.go(here + "/named")
    spin(lambda: False, 0.7)
    check("none without a history", not os.path.exists(app.icons.folder))
    app.icons.on = app.shots.on = True
    app.shots.clear()
    app.go(here + "/named")
    path = app.shots.path(here + "/named")
    spin(lambda: os.path.exists(path), 12)
    with open(path, "rb") as fh:
        tex, seen = 0, sdl.decode_image(fh.read(), 400, 400)
    check("a small picture of a page is kept", seen and tuple(seen[:2]) == (app.shots.W, app.shots.H) and seen[4][:4] == b"\xff" * 4, seen and seen[:4])
    app.shots.held.clear()
    check("and shown on the start page", '<div class="shot"><img src="data:image/png' in app.home_html())
    app.view.shot = False
    app.shots.on = False
    app.shots.clear()
    spin(lambda: False, 1)
    check("not without a history", not os.path.exists(app.shots.folder))
    app.shots.on = True

    loads = [0]
    load = styled.Painter.load
    styled.Painter.load = lambda *a: loads.__setitem__(0, loads[0] + 1) or load(*a)
    spin(lambda: False, 2)
    check("nothing is laid out again and again", loads[0] <= 1, loads[0])
    styled.Painter.load = load

    app.data["styled"] = False
    app.go(here + "/feed")
    check("the simple view still loads such pages", spin(lambda: app.view.page.title.isdigit() and int(app.view.page.title) >= 8, 12), app.view.page.title)
    app.stop_engine()
    app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
