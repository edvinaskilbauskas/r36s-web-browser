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


PAGES["/hover"] = """<html><head><style>body{margin:0;background:#fff}a{display:block;height:40px;width:200px;background:#eee}#red:hover{background:#c00000}
 li{display:block;margin-top:20px;width:200px;height:40px;background:#eee}ul{display:none;position:absolute;left:200px;top:60px;width:200px;height:200px;margin:0;padding:0;background:#0000c0}
 li:hover ul{display:block}#pale{visibility:hidden}#box:hover #pale{visibility:visible}#box{height:60px;margin-top:20px;background:#eee}#pale{background:#00c000}
 #grow{height:40px;background:#eee}#grow:hover{height:140px}</style></head><body><a id=red href=/red>red</a><li>menu<ul><a href=/in>in</a></ul></li>
 <div id=box><a id=pale href=/pale>pale</a></div><div id=grow>grow</div><a href=/last>last</a><i id=n></i><script>
 document.getElementById('red').onclick = e => { e.preventDefault(); document.getElementById('n').textContent += 'words '; };</script></body></html>"""
PAGES["/hidden"] = """<html><head><style>body{margin:0;height:600px}a{position:absolute;left:0;width:200px;height:30px;background:#eee}</style></head><body><a href=/1 style="top:0">1</a>
 <a href=/2 style="top:50px">2</a><a href=/3 style="top:100px">3</a><a href=/4 style="top:300px">4</a>
 <div style="position:absolute;z-index:3;left:0;top:45px;width:300px;height:200px;background:#ddf"><a href=/5 style="top:120px">5</a></div></body></html>"""
PAGES["/stay"] = """<html><head><style>body{margin:0;background:#fff}#h{position:fixed;top:0;left:0;right:0;height:40px;background:#c00000}#w{display:flex;padding-top:60px}
 #m{position:sticky;top:50px;width:150px;height:200px;background:#0000c0;align-self:flex-start}#t{flex:1;height:3000px}#f{position:fixed;bottom:0;left:0;right:0;height:50px;background:#00c000}
 a{display:block;height:20px}</style></head><body><div id=h>top</div><div id=w><div id=m><a href=/menu>menu</a></div><div id=t>%s</div></div><div id=f><a href=/foot>foot</a></div></body></html>""" % (
     "".join('<a href="/t%d">t%d</a><br>' % (n, n) for n in range(40)))


# A player at the bottom of the screen, with a list that scrolls by itself. The songs have a mark for their place.
PAGES["/player"] = """<html style="overflow:hidden"><head><style>body{margin:0;background:#fff;font:16px/20px sans-serif}#p{position:fixed;bottom:10px;left:0;width:100%%;background:#0000c0}#q{height:260px;overflow:hidden}
 #l{height:100%%;overflow-y:auto}#l a{display:block;height:40px;background:#eee}#l a:nth-child(20){background:#00c000}.n{display:inline-block}.n input{height:60px;border:0}</style></head><body><p><a href=/page>page</a></p>
 <span class=n id=n><input type=submit value=Go id=go></span><div style="height:3000px"></div><div id=p><div id=q><div id=l>%s</div></div><a href=/play>play</a></div><script>
 setTimeout(() => { document.title = JSON.stringify([document.getElementById('n').offsetWidth, document.getElementById('go').offsetWidth]); }, 300);</script></body></html>""" % (
     "".join('<a href="/s%d">song %d</a>' % (n, n) for n in range(1, 31)))
PAGES["/empty"] = """<html><head><style>body{margin:0;background:#fff}#ad{position:fixed;bottom:0;left:0;right:0;height:60px;background:#000}</style></head><body>
 <div style="height:3000px">words</div><div id=ad><div><ins></ins></div></div><script>1</script></body></html>"""


PAGES["/side"] = """<html><head><style>body{margin:0;font:16px/20px sans-serif}.row{display:flex;overflow-x:auto;width:600px;height:60px}.row a{flex:0 0 200px;height:40px}
 pre{overflow:auto;margin:10px;width:500px;white-space:pre;background:#eee}.tall{height:30px;overflow:auto}#in{overflow-x:scroll;width:300px}#in div{width:2000px;height:50px;background:linear-gradient(90deg,#f00 50%%,#00f 50%%)}</style></head>
 <body><p><a href=/first>first</a></p><div class=row>%s</div><p><a href=/after>after</a> <b id=n>0</b> <i id=m></i></p><pre>%s</pre><div class=tall><p>a<p>b<p>c <a href=/deep>deep</a></div><div id=in><div></div></div>
 <div style="overflow:hidden;width:300px"><div style="width:900px">cut</div></div><button id=do onclick="n.textContent='changed'">do</button><button id=more onclick="var s=document.createElement('style');s.textContent='#m{color:red}.row{outline:1px solid red}';document.head.appendChild(s);m.innerHTML='<p>new</p>'">more</button></body></html>""" % ("".join("<a href=/r%d>r%d</a>" % (n, n) for n in range(8)), "long " * 60)


PAGES["/over"] = """<html><head><style>body{margin:0;font:16px/20px sans-serif;height:900px}.b{position:absolute;display:block;left:0;width:200px;height:60px;background:#ddd}</style></head><body>
 <a class=b href=/under style="top:0">under</a><div style="position:absolute;z-index:5;top:0;left:100px;width:300px;height:60px;background:#fff">menu <a href=/menu style="position:absolute;left:60px;top:0;width:60px;height:20px;background:#eee">m</a></div>
 <a class=b href=/top style="top:100px;z-index:2">top</a><a class=b href=/bottom style="top:100px;width:120px;height:30px">bottom</a>
 <a class=b href=/seen style="top:200px">seen</a><div style="position:absolute;z-index:9;top:200px;left:0;width:300px;height:60px"></div>
 <div style="position:absolute;top:300px;left:0;width:300px;height:80px;background:#ddf"><style>.s::after{content:"";position:absolute;top:0;left:0;right:0;bottom:0;z-index:1}</style>
  <a class=s href=/card>card</a><button style="position:absolute;z-index:2;left:200px;top:40px;width:60px;height:30px">b</button></div>
 <a class=b href=/through style="top:400px">through</a><div style="position:absolute;z-index:9;top:400px;left:0;width:300px;height:60px;background:rgba(0,0,0,.3);pointer-events:none"></div>
 <p style="position:absolute;top:500px;left:0;margin:0">some <a href=/near>near</a></p></body></html>"""


def on_top(app, base, spin):
    """The pointer chooses what lies on top, not what is behind it."""
    app.go(base + "/over")
    spin(lambda: app.layout.ready and app.painter.complete(0))
    k = app.size() / 16.0

    def at(x, y):
        app.scroll_to(max(0, int(y * k) - 100))
        app.view.focus, app.pointed = None, time.time()
        app.pointer = [x * k, y * k + browser.TOP - app.view.scroll]
        app.aim()
        spin(lambda: not app.painter.asking)
        t = app.layout.targets[app.view.focus][0] if app.view.focus is not None else None
        return t and (getattr(t, "url", None) or "button").rpartition("/")[2]
    for name, place, want in (("a link", (50, 30), "under"), ("a box over it hides it", (150, 45), None), ("what is in that box counts", (180, 10), "menu"), ("and nothing behind its edge", (112, 50), None),
                              ("the higher z-index, not the smaller box", (50, 110), "top"), ("a box that shows nothing hides nothing", (50, 230), "seen"),
                              ("a link stretched over its card", (150, 370), "card"), ("but not over a button above it", (230, 355), "button"), ("pointer-events: none", (50, 430), "through"),
                              ("close by is enough", (45, 528), "near"), ("far away is not", (400, 700), None)):
        got = at(*place)
        check("pointer: " + name, got == want, got)
    at(50, 230)
    app.pointer = [150 * k, 370 * k + browser.TOP - app.view.scroll]
    app.aim()
    app.handle("a")
    check("A opens what the pointer is on by then", app.view.url.endswith("/card"), app.view.url)
    app.pointed = 0


def sideways(app, base, spin):
    """Parts of a page that scroll sideways."""
    app.go(base + "/side")
    spin(lambda: app.layout.ready)
    k = app.size() / 16.0
    sides = lambda: app.layout.sides
    still = lambda: app.painter and not app.painter.sliding and app.layout.ready and app.painter.layouts.empty()
    names = lambda: [getattr(t[0], "url", "").rpartition("/")[2] for t in app.layout.targets]
    on = lambda: names()[app.view.focus] if app.view.focus is not None else None
    check("parts that scroll sideways", [int(round(b.w / k)) for b, _, _ in sides()] == [600, 500, 300] and abs(sides()[0][2] / k - 1000) < 2 and not any(s[1] for s in sides()),
          [(b.x, b.y, b.w, b.h, a, m) for b, a, m in sides()])
    check("what scrolls down is still shown in full", "deep" in names(), names())
    check("what is out of sight cannot be chosen", "r2" in names() and "r4" not in names(), names())
    app.view.focus = names().index("r0")
    way = []
    for _ in range(9):
        app.handle("right")
        spin(still)
        way.append(on())
    check("right goes on to what was out of sight", way[:7] == ["r%d" % n for n in range(1, 8)] and way[7] in ("after", "r7"), way)
    app.view.focus = names().index("r7") if "r7" in names() else None
    way = []
    for _ in range(7):
        app.handle("left")
        spin(still)
        way.append(on())
    check("and left back", way == ["r%d" % n for n in range(6, -1, -1)] and sides()[0][1] < 1, (way, sides()[0][1]))
    app.view.focus, app.pointed = None, time.time()
    box = sides()[2][0]
    app.pointer = [box.x + 100, browser.TOP + box.y - app.view.scroll + 20]
    color = lambda: tuple(app.scr.pixels()[(int(app.pointer[1]) * app.scr.w + int(app.pointer[0]) + 40) * 3:][:3])
    settled = lambda: still() and app.painter.complete(app.view.scroll)
    spin(settled)
    before = color()
    app.inp.side, end = 1.0, time.time() + 10 * SLOW
    while time.time() < end and sides()[2][1] < sides()[2][2] - 1:
        app.glide(0.05)
        spin(still)
    app.inp.side = 0.0
    app.glide(0.05)
    spin(settled)
    check("the right stick moves the one under the pointer", sides()[2][1] >= sides()[2][2] - 1 and not sides()[0][1] and before[0] > 200 > 60 > color()[0] and color()[2] > 200,
          (sides()[2][1:], before, color()))
    app.pointed = 0
    spin(lambda: still() and all(t[0].jsid for t in app.layout.targets))     # before its scripts run, a button loads the page again
    for name in ("do", "more"):
        was = app.layout
        app.view.focus = [n for n, t in enumerate(app.layout.targets) if type(t[0]).__name__ == "Field"][("do", "more").index(name)]
        app.activate()
        spin(lambda: app.layout is not was and still())
        check("moved parts stay moved when the page changes: " + name, app.layout is not was and len(sides()) == 3 and sides()[2][1] >= 1690, [s[1:] for s in sides()])


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d" % httpd.server_address[1]
    app = browser.Browser(True)
    app.data["lively"] = False         # single pixels are looked at, not on their way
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

    sideways(app, here, spin)
    on_top(app, here, spin)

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
    spin(lambda: len(app.layout.bars) == 3 and app.painter.complete(0))
    check("headers that stay, and a tall part", sorted(int(b[0].h) for b in app.layout.bars) == [30, 50, 300] and app.covered() == 0, app.layout.bars)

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

    # ---- what changes under the pointer
    still = lambda: not app.loading() and app.painter.complete(app.view.scroll) and not app.painter.again
    pixel = lambda x, y: tuple(app.scr.pixels()[((browser.TOP + y) * app.scr.w + x) * 3:][:3])
    link = lambda: app.view.focus is not None and app.layout.targets[app.view.focus][0].url.rpartition("/")[2]

    def aim(x, y, seen, seconds=6):
        app.pointer, app.pointed = [x, browser.TOP + y], time.time()
        app.aim()
        return spin(lambda: app.collect_aim() or seen(), seconds)
    grey, white, red, blue, green = (238, 238, 238), (255, 255, 255), (192, 0, 0), (0, 0, 192), (0, 192, 0)
    app.go(here + "/hover")
    spin(lambda: still() and not app.queued and app.layout.targets and app.layout.targets[0][0].jsid and pixel(150, 30) == grey)     # what the scripts wrote is drawn
    was = app.layout
    check("a link changes its color under the pointer", pixel(150, 30) == grey and aim(100, 10, lambda: pixel(150, 30)[0] > 180 > 90 > pixel(150, 30)[1]), pixel(150, 30))
    check("without another layout", app.layout is was)
    check("and back", aim(100, 90, lambda: pixel(150, 30) == grey), pixel(150, 30))
    check("a menu opens", spin(lambda: pixel(300, 110) == blue, 6), pixel(300, 110))
    check("and stays while the pointer is in it", aim(300, 80, lambda: link() == "in") and not spin(lambda: pixel(300, 110) != blue, 1.2), (link(), pixel(300, 110)))
    check("it closes behind the pointer", aim(500, 300, lambda: pixel(300, 110) == white), pixel(300, 110))
    check("a link that shows only then can be chosen", aim(300, 130, lambda: pixel(150, 145) == green) and aim(100, 131, lambda: link() == "pale"), (link(), pixel(150, 145)))
    last = lambda: next(t[1][0].y for t in app.layout.targets if t[0].url.endswith("/last"))
    before = last()
    check("what grows moves the rest", aim(100, 190, lambda: last() == before + 100), (before, last()))
    app.move("down")
    check("nothing is pointed at with the directions", spin(lambda: last() == before, 6), (before, last()))
    app.go(here + "/hidden")
    spin(still)
    app.pointed, app.view.focus, way = 0, None, []
    for _ in range(4):
        app.move("down")
        way.append(link())
    check("the directions pass over what is hidden", way[:3] == ["1", "5", "4"], way)

    # ---- up into the bar
    app.scroll_to(0)
    app.pointed, app.view.focus = 0, None
    app.act("down")
    first, way = link(), []
    for key in ("up", "up", "right", "right", "right", "left", "left", "left", "left", "left"):
        app.act(key)
        way.append(app.over)
    check("up from the first link leads to the address, and sideways through the bar", first == "1" and app.view.focus is None and
          way == ["address", "address", "mark", "pages", "menu", "pages", "mark", "address", "home", "reload"], (first, way))
    spin(lambda: False, 0.3)
    x, y = next(t[:2] for t in app.tools() if t[4] == "reload")
    app.draw_page()
    check("the chosen part has a frame", pixel(x + 16, y - 1 - browser.TOP) == tuple(browser.FOCUS), pixel(x + 16, y - 1 - browser.TOP))
    used, use = [], app.use
    app.use = used.append
    app.act("a")
    again = app.over
    app.act("right")
    app.act("right")
    app.act("a")
    app.use = use
    check("A uses it", used == ["reload", "address"] and again == "reload" and app.over is None, (used, again, app.over))
    app.act("up")
    app.act("down")
    check("down leads back to the page", app.over is None and link() == "1", (app.over, link()))
    app.act("up")
    app.pointed, app.pointer = time.time(), [300, 200]
    check("the pointer takes over", app.over is None, app.over)
    app.pointed = app.at_bar = 0

    # ---- parts that stay
    app.go(here + "/stay")
    spin(still)
    app.view.focus, app.pointed = None, 0
    app.scroll_to(0)
    look = lambda: [pixel(*p) for p in ((600, 30), (140, 200), (140, 300), (600, app.body - 10))]
    check("a header, a menu and a bar at the bottom", spin(lambda: look() == [red, blue, white, green], 5), look())
    app.scroll_to(700)
    check("stay when the page scrolls", spin(lambda: look() == [red, blue, white, green], 5) and app.covered() == 40 and app.footed() == 50, (look(), app.covered(), app.footed()))
    check("with their links under the pointer", aim(50, 60, lambda: link() == "menu") and aim(50, app.body - 40, lambda: link() == "foot"), link())
    app.view.focus, app.pointed = None, 0
    way = []
    for _ in range(30):
        app.move("down")
        if app.view.focus is not None:
            b = app.layout.targets[app.view.focus][1][0]
            way.append(app.view.scroll + 38 <= b.y and b.y + b.h <= app.view.scroll + app.body - 48)
    check("the directions choose nothing below them", len(way) > 20 and all(way), way)
    app.scroll_to(10 ** 6)
    check("the bar has its place at the end", spin(lambda: pixel(600, app.body - 10) == green, 5) and app.footed() == 0, app.footed())

    # ---- a list in such a bar
    app.go(here + "/player")
    wells = lambda: app.layout.wells
    spin(lambda: still() and wells() and app.view.page.title != "-" and app.view.page.title)
    app.view.focus, app.pointed = None, 0
    app.scroll_to(300)
    check("a list in a bar at the bottom scrolls by itself", len(wells()) == 1 and wells()[0][1] == 0 and app.tall_foot() is not None, (wells(), app.view.scroll, app.layout.height, [(b[0].y, b[0].h) + b[1:] for b in app.layout.bars]))
    check("a button is as wide as the box around it", json.loads(app.view.page.title or "[0,1]")[0] == json.loads(app.view.page.title or "[0,1]")[1], app.view.page.title)
    way = []
    for _ in range(60):
        app.move("down")
        spin(lambda: still() and not app.painter.sliding and app.slid is None, 4)
        if link() != (way or [0])[-1]:          # the last one stays chosen while the rest of it comes into sight
            way.append(link())
        if link() == "play":
            break
    songs = [w for w in way if w != "play"]
    check("down goes through all of it, then on to what is below", songs == ["s%d" % n for n in range(1, 31)] and way[-1] == "play" and app.view.scroll == 300, (way, app.view.scroll))
    moved = wells()[0][1]
    app.move("up")
    check("and up again", spin(lambda: link() == "s30", 4) and moved > 100, (link(), moved))
    app.view.focus, app.pointer, app.pointed = None, [300, browser.TOP + app.body - 200], time.time()
    app.inp.turn = 0
    end = time.time() + 5 * SLOW
    while time.time() < end and wells()[0][1] > 0:
        app.sink_by(-60)
        spin(lambda: False, 0.05)
    check("the right stick moves it too", wells()[0][1] == 0 and app.view.scroll == 300, (wells(), app.view.scroll))
    app.pointed = 0
    app.go(here + "/empty")
    spin(lambda: still() and app.view.url.endswith("/empty"))
    check("an empty bar does not stay", app.footed() == 0 and pixel(300, app.body - 20) == white, (app.footed(), pixel(300, app.body - 20)))

    app.data["styled"] = False
    app.go(here + "/feed")
    check("the simple view still loads such pages", spin(lambda: app.view.page.title.isdigit() and int(app.view.page.title) >= 8, 12), app.view.page.title)
    app.stop_engine()
    app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
