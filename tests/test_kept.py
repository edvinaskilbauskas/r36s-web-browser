#!/usr/bin/env python3
"""Pages kept on the card and opened without a network, and connections that are made before a link is pressed."""
import http.server
import os
import shutil
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp()
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=TMP + "/data/data.json")
os.makedirs(TMP + "/data")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser
import icons
import net
import styled

FAILS, ASKED, CAME = [], [], []
SLOW = float(os.environ.get("SLOW", 1))
PICTURE = icons.png(40, 30, bytes([30, 160, 60, 255]) * 1200)
CSS = b"@charset \"utf-8\"; @import 'more.css'; h1{height:150px;background:url(back.png)}"
STORY = b"""<!DOCTYPE html><title>A story</title><link rel=stylesheet href=/look/a.css><h1>Title</h1><p id=p>text</p><img src=/x.png width=40 height=30>
<img src=/gone.png width=9 height=9><a href=/next>next</a><p>end"""
LIVE = STORY.replace(b"<p>end", b"<script>document.getElementById('p').textContent='made by a script';document.title='Live'</script><noscript>no scripts</noscript>")


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        CAME.append(time.time())
        http.server.BaseHTTPRequestHandler.setup(self)

    def log_message(self, *args):
        pass

    def do_GET(self):
        ASKED.append(self.path)
        found = {"/story": (STORY, "text/html"), "/live": (LIVE, "text/html"), "/next": (b"<title>Next</title>next", "text/html"), "/look/a.css": (CSS, "text/css"),
                 "/look/more.css": (b"p{height:90px;color:#123456}", "text/css"), "/x.png": (PICTURE, "image/png"), "/look/back.png": (PICTURE, "image/png")}.get(self.path)
        body, kind = found or (b"no", "text/plain")
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def settle(app, until=lambda: True, seconds=12):
    end, idle = time.time() + seconds * SLOW, 0
    while time.time() < end and idle < 8:
        app.events(5)
        app.collect()
        app.draw_page()
        app.scr.show()
        p = app.painter
        idle = 0 if p and (p.sent or app.queued or not app.layout.ready) or app.engine and app.engine.loading or not until() else idle + 1
    return until()


def forget():
    """As after a restart: nothing is left in memory."""
    for held in (styled.CSS, styled.PICTURES, styled.FONTS):
        held.items.clear()
        held.size = 0
    browser.cache.clear()


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_port
    app = browser.Browser(True)
    app.answers, app.questions = [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((i for i, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu = menu

    def board(title, rows):
        cells = [cell for _, row in rows for cell in row]
        pick = menu(title, [cell.words for cell in cells])
        return None if pick is None else cells[pick]
    app.board = board
    app.go("about:home")
    settle(app)

    def words():
        return " ".join(str(i[1]) for i in app.view.page.items if i[0] == "word")

    def choose(*answers):
        app.answers += answers
        app.main_menu()
        settle(app)

    # connections made ahead
    app.go(base + "/story")
    settle(app)
    for opener in (net.OPENER, net.ANONYMOUS):
        for h in opener.handlers:
            if hasattr(h, "pool"):
                while h.pool.free:
                    h.pool.free.pop()[2].close()
    before, asked = len(CAME), len(ASKED)
    app.reached = {}
    app.view.focus = next(i for i, (t, _) in enumerate(app.layout.targets) if getattr(t, "url", "") == base + "/next")
    end = time.time() + 5 * SLOW
    while time.time() < end and len(CAME) == before:
        app.events(5)
        app.collect()
    check("resting on a link connects to its server, and asks for nothing", len(CAME) == before + 1 and len(ASKED) == asked, (CAME[before:], ASKED[asked:]))
    time.sleep(0.2)
    app.activate()
    settle(app)
    check("opening it uses that connection", app.view.url == base + "/next" and len(CAME) == before + 1, len(CAME) - before)
    check("once is enough", net.prepare(base + "/story") is False)
    pool = next(h.pool for h in net.OPENER.handlers if isinstance(h, net._Http))
    while pool.free:
        pool.free.pop()[2].close()
    net.prepare(base + "/story")
    pool.free[-1][2].sock.shutdown(2)           # the server lost patience meanwhile
    with net.request(base + "/next") as answer:
        check("one that was closed meanwhile does no harm", b"next" in answer.read())
    check("none to a server that is not there", net.prepare("http://127.0.0.1:1/") is False and not pool.coming)

    for styled_on in (True, False):
        how = "" if styled_on else "simple: "
        app.data["styled"] = styled_on
        app.go("about:kept")
        settle(app)
        check(how + "at first the shelf is empty", "Nothing yet" in app.view.page.html)
        for name, title, line in (("/story", "A story", "text"), ("/live", "Live", "made by a script")):
            app.go(base + name)
            settle(app, lambda: line in words())
            time.sleep(0.3)
            settle(app)
            height = app.layout.height
            choose("Keep this page offline")
            check(how + name + " is kept", len(app.shelf.all()) == 1 and app.shelf.all()[0][2] == title and "without 1" in app.toast[0], (app.shelf.all(), app.toast))
            choose("Keep this page offline")
            check(how + name + " again replaces it", len(app.shelf.all()) == 1)
            app.go("about:kept")
            settle(app)
            forget()
            ASKED[:] = []
            app.go(next(t.url for t, _ in app.layout.targets if (getattr(t, "url", "") or "").startswith("about:kept?")))
            settle(app)
            time.sleep(0.3)
            settle(app)
            check(how + name + " opens without the network", app.view.kept and line in words() and "no scripts" not in words() and not ASKED, (ASKED, words()))
            check(how + name + " looks as before", app.layout.height == height and app.view.url == base + name, (app.layout.height, height))
            if styled_on:
                p = app.painter
                sheets = "".join(e[1] for e in p.sheets.values())
                check(name + ": with styles and pictures", "150px" in sheets and "#123456" in sheets and sum(1 for n in p.held.values() if n) == 2, (sheets, p.held))
            else:
                check(how + name + ": with its picture", any(app.images.values()), app.images)
            app.go(base + "/next")
            settle(app)
            forget()
            ASKED[:] = []
            app.history[-1].page = None         # as after many more pages
            app.handle("b")
            settle(app)
            check(how + name + ": back leads to the kept one", app.view.kept and line in words() and "/next" not in app.view.url and not ASKED, ASKED)
            choose("Delete it from the card", "Delete")
            check(how + name + " can be deleted", not app.shelf.all() and not os.listdir(TMP + "/data/kept"), app.shelf.all())
    app.data["styled"] = True

    app.go(base + "/story")
    settle(app)
    choose("Keep this page offline")
    app.go("about:home")
    settle(app)
    check("the start page leads there", "about:kept" in app.view.page.html)
    httpd.shutdown()
    httpd.server_close()
    for opener in (net.OPENER, net.ANONYMOUS):
        for h in opener.handlers:
            if hasattr(h, "pool"):
                while h.pool.free:
                    h.pool.free.pop()[2].close()
    app.answers.append("Open the one kept")
    app.go(base + "/story")
    settle(app)
    check("offered when the site cannot be reached", app.view.kept and app.view.url == base + "/story", app.questions[-1:])
    app.go("about:kept")
    settle(app)
    app.view.focus = next(i for i, (t, _) in enumerate(app.layout.targets) if (getattr(t, "url", "") or "").startswith("about:kept?"))
    app.pointed = 0
    app.answers += ["Delete", "Delete"]
    app.handle("x")
    settle(app)
    check("X deletes one from the list", not app.shelf.all() and "Nothing yet" in app.view.page.html, app.questions[-2:])

    # a damaged card
    with open(TMP + "/data/kept/7.zip", "wb") as fh:
        fh.write(b"PK\3\4 nonsense")
    app.shelf.held = None
    check("a damaged file is left out", app.shelf.all() == [])
    here = app.view
    app.go("about:kept?7")
    app.go("about:kept?99")
    check("and opening it only says so", app.view is here and "cannot be read" in app.questions[-1][2], app.questions[-1])
    stop = threading.Event()
    stop.set()
    try:
        app.shelf.keep("http://a.b/", "t", "h", "http://a.b/", False, [("u", lambda: (b"1", "x", "u"))], stop.is_set)
        done = True
    except net.Cancelled:
        done = False
    check("stopped halfway: nothing is left behind", not done and os.listdir(TMP + "/data/kept") == ["7.zip"], os.listdir(TMP + "/data/kept"))
    app.stop_painter()
    app.stop_engine()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush()
    os._exit(code)
