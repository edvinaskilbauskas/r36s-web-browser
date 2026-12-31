#!/usr/bin/env python3
"""Tests for finding words, the reading view, several open pages, kept logins, and scripts that never stop.

Needs SDL2, SDL2_ttf and SDL2_image. Run: python3 tests/test_pages.py
"""

import http.server
import json
import os
import shutil
import signal
import stat
import struct
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="browser-pages-")
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import engine  # noqa: E402
import net  # noqa: E402
import page  # noqa: E402
import reader  # noqa: E402
import styled  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS = []
LONG = "The console was made for old games, and people kept writing new ones for it. " * 5
PAGES = {
    "/words": "<title>Words</title><style>.no{display:none}.shut{height:0;overflow:hidden}</style><p>First Apple here</p><p class=no>apple</p>"
              "<div class=shut><p>apple</p></div>" + "<p>filler</p>" * 60 + "<p>An <b>app</b>le and a red\n apple</p><p>&Auml;pfel</p><p id=end><a href=/story>story</a></p>",
    "/story": "<html class='with-toc menu'><title>Story - Site</title><body><nav><a href=/a>Home</a> <a href=/b>Shop</a></nav><div class=sidebar><p>" + "Buy this now, it is cheap. " * 40 + "</p></div>"
              "<div id=wrap><article><h1>The Story</h1><p>" + LONG + "<a href='/more?a=1&amp;b=2'>more</a></p><div class='share-buttons'>Share me</div>"
              "<img data-src=/x.png src='data:image/gif;base64,R0lGOD'><p>" + LONG + "<p>Unclosed &lt;tags&gt; " + LONG + "</article></div>"
              "<script>var evil = '<p>nothing</p>'</script><footer>Imprint</footer>",
    "/frames": "<title>Frames</title><style>body{margin:0}.w{position:relative;height:100px;width:200px}.w iframe{position:absolute;left:10px;top:20px;width:50%;height:60px}.no iframe{display:none}</style>"
               "<div class=w><iframe src=/story></iframe></div><div class=no><iframe src=/x></iframe></div><iframe src=/words width=120 height=90 style='display:block'>none</iframe>"
               "<iframe src='https://www.youtube.com/embed/x' style='display:block'></iframe><p>end</p>",
    "/long": "<title>Long</title><body><form><input name=q value=old></form>" + "".join("<div class=c%d><p>Paragraph <a href=/%d>%d</a> %s</p></div>" % (n % 7, n, n, "of some words " * 12) for n in range(450)) + "<h2 id=end>The end</h2>",
    "/film": "<title>Film</title><meta property=og:video content=/film.mp4>loading",
    "/made": "<title>Made</title><body><script>const f = document.createElement('iframe'); f.src = '/film'; f.title = 'made'; document.body.append(f)</script>",
    "/login": "<title>Login</title>in",
    "/busy": "<title>Busy</title><p>text <a href=/words>link</a></p><script>setTimeout(function f() { const t = Date.now(); while (Date.now() - t < 200); setTimeout(f, 0) }, 300)</script>",
    "/keep": "<title>Keep</title><p id=p></p><script>localStorage.n = +(localStorage.n || 0) + 1; p.textContent = 'visits: ' + localStorage.n</script>",
}


class Server(http.server.BaseHTTPRequestHandler):
    cookies = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGES.get(self.path.partition("?")[0], "<title>%s</title>other" % self.path).encode()
        Server.cookies.append(self.headers.get("Cookie") or "")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path == "/login":
            self.send_header("Set-Cookie", "lasting=1; Max-Age=90000; HttpOnly")
            self.send_header("Set-Cookie", "session=2")
            self.send_header("Set-Cookie", "gone=3; Max-Age=1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def make(styled):
    """A browser whose questions are answered from app.answers: the beginning of an option, or what to type."""
    app = browser.Browser(False)
    app.data.update(styled=styled, updates=False)
    app.answers, app.questions = [], []

    def menu(title, options, note="", start=0):
        app.questions.append((title, options))
        if not app.answers:
            return None
        want = app.answers.pop(0)
        return next(n for n, o in enumerate(options) if o.startswith(want))
    app.menu = menu
    app.keyboard = lambda *args, **more: app.answers.pop(0)
    return app


def settle(app, until=lambda: True, seconds=12):
    """The main loop, until nothing more is coming."""
    end, idle = time.time() + seconds * SLOW, 0
    while time.time() < end and idle < 5:
        app.events(5)
        app.collect()
        app.draw_page()
        app.scr.show()
        p = app.painter
        idle = 0 if p and (p.sent or app.queued or not app.layout.ready) or app.engine and app.engine.loading or not until() else idle + 1
    return until()


def choose(app, *answers):
    app.answers += answers
    app.main_menu()


def finding(app, base, how):
    extra = 2 if how else 0                     # simple pages show what a style sheet would hide
    app.go(base + "/words")
    settle(app)
    choose(app, "Find on this page", " APPLE ")
    settle(app, lambda: app.finding and app.finding[1] is not None)
    places = app.finding and app.finding[1] or []
    check(how + "words are found, hidden ones are not", len(places) == 3 + extra, [[(b.x, b.y) for b in p] for p in places])
    check(how + "starts at the first one", app.finding and app.finding[2] == 0 and app.view.scroll == 0)
    last = 1 + extra
    for _ in range(last):
        app.handle("a")
    check(how + "A goes to the next one", app.view.scroll > 300 and app.finding[2] == last and
          0 < places[last][0].y - app.view.scroll < app.body, (app.view.scroll, places[last][0].y))
    app.zoom(1)
    settle(app, lambda: not app.zoom_at)
    settle(app)
    now = app.finding[1]
    check(how + "still marked after a zoom", len(now) == 3 + extra and now[last][0].y != places[last][0].y, [p[0].y for p in now])
    app.draw_page()
    for _ in range(last):
        app.handle("x")
    check(how + "X goes back", app.finding[2] == 0)
    app.handle("b")
    check(how + "B ends it and stays", app.finding is None and app.view.url.endswith("/words"))
    choose(app, "Find", "red apple")
    settle(app, lambda: app.finding and app.finding[1])
    check(how + "several words", app.finding and len(app.finding[1]) == 1, app.finding)
    choose(app, "Find", "\u00c4PFEL")
    settle(app, lambda: app.finding and app.finding[1])
    check(how + "letters with accents", app.finding and len(app.finding[1]) == 1, app.finding)
    choose(app, "Find", "pear")
    settle(app, lambda: app.finding is None)
    check(how + "says when there is nothing", app.finding is None and "not on this page" in app.toast[0], app.toast)
    app.set_zoom(browser.DEFAULTS["zoom"])
    settle(app, lambda: not app.zoom_at)


def reading(app, base, how):
    app.go(base + "/story")
    settle(app)
    choose(app, "Reading view")
    settle(app)
    page = app.view.page
    text = " ".join(str(i[1]) for i in page.items if i[0] == "word")
    check(how + "the article is there", getattr(app.view, "reading", False) and text.count("The console was made") >= 15 and "<tags>" in text, text[:200])
    check(how + "and nothing else", not any(w in text for w in ("Buy", "Share", "Imprint", "Shop", "nothing")) and text.count("The Story") == 1, text[:300])
    check(how + "links and pictures work", [t.url for t in page.targets] == [base + "/more?a=1&b=2"] and
          [i[1] for i in page.items if i[0] == "img"] == [base + "/x.png"], [t.url for t in page.targets])
    app.handle("b")
    settle(app)
    check(how + "B shows the full page again", not getattr(app.view, "reading", False) and "Shop" in app.view.page.html)
    app.go(base + "/login")
    settle(app)
    choose(app, "Reading view")
    check(how + "says when there is no article", app.questions[-1][0] == "Reading view" and app.view.url.endswith("/login"), app.questions[-1])


def several(app, base, how):
    app.go(base + "/words")
    settle(app)
    app.view.focus = len(app.layout.targets) - 1
    choose(app, "Open the link in a new page")
    settle(app)
    check(how + "a link opens in a new page", app.view.url.endswith("/story") and len(app.others) == 1 and not app.history, app.view.url)
    choose(app, "Open pages: 2", "Words")
    settle(app)
    check(how + "switching shows the other one", app.view.url.endswith("/words") and len(app.others) == 1, app.view.url)
    app.scroll_to(400)
    choose(app, "Open pages", "New page")
    settle(app)
    check(how + "a new page starts at the start page", app.view.url == "about:home" and len(app.others) == 2)
    check(how + "only the last one stays in memory", [bool(v.page) for _, v in app.others] == [False, True])
    choose(app, "Open pages", "Story - Site")
    settle(app)
    check(how + "others load again", app.view.url.endswith("/story") and app.view.page.title == "Story - Site", app.view.url)
    app.handle("b")
    settle(app)
    check(how + "B closes a page without a past", app.view.url == "about:home" and len(app.others) == 1, (app.view.url, app.others))
    app.handle("b")
    settle(app)
    check(how + "and comes back where it was", app.view.url.endswith("/words") and not app.others and abs(app.view.scroll - 400) < 3 and
          app.history, (app.view.url, app.view.scroll))
    before = app.view
    app.open_beside(lambda: app.go("http://127.0.0.1:1/", replace=True))
    check(how + "one that fails changes nothing", app.view is before and not app.others and app.history)


def kept(base):
    app = make(False)
    path = os.path.join(TMP, "logins.json")
    app.go(base + "/login")
    app.logins.save()
    check("logins are not kept by themselves", not os.path.exists(path))
    app.answers.append("Stay")
    app.login_settings()
    check("until switched on", app.data["stay"] and os.path.exists(path) and app.load_data()["stay"])
    check("only this user may read them", stat.S_IMODE(os.stat(path).st_mode) == 0o600)
    engine.STORAGE[("local", base)] = {"a": "b"}
    engine.STORAGE[("session", base)] = {"c": "d"}
    time.sleep(1.1)
    app.logins.save()
    with open(path) as fh:
        saved = json.load(fh)
    check("cookies that ended are left out", sorted(c["name"] for c in saved["cookies"]) == ["lasting", "session"], saved)
    net.COOKIES.clear()
    engine.STORAGE.clear()
    app = make(False)
    app.go(base + "/after")
    check("they work after a restart", sorted(Server.cookies[-1].split("; ")) == ["lasting=1", "session=2"], Server.cookies[-1])
    check("scripts cannot read hidden ones", net.page_cookies(base) == "session=2", net.page_cookies(base))
    check("what sites stored is back", engine.STORAGE == {("local", base): {"a": "b"}}, engine.STORAGE)
    app.answers.append("Sign out")
    app.login_settings()
    app.go(base + "/after")
    check("signing out", Server.cookies[-1] == "" and not engine.STORAGE and not os.path.exists(path), Server.cookies[-1])
    app.logins.save()
    app.answers.append("Forget")
    app.login_settings()
    app.logins.save()
    check("switching it off deletes them", not app.data["stay"] and not os.path.exists(path))
    with open(path, "w") as fh:
        fh.write('{"cookies": [{"name": 5}], "stored": 3}')
    app.data["stay"] = True
    app.save_data()
    make(False)
    check("a broken file does no harm", True)
    os.remove(path)


def frames(app, base, how):
    most, browser.frames.MOST = browser.frames.MOST, 0      # as boxes; test_frames.py has the others
    app.go(base + "/frames")
    settle(app)
    shown = [(t.url.replace(base, ""), (min(b.x for b in boxes), min(b.y for b in boxes), max(b.x + b.w for b in boxes) - min(b.x for b in boxes),
              max(b.y + b.h for b in boxes) - min(b.y for b in boxes))) for t, boxes in app.layout.targets if getattr(t, "frame", None)]
    if how:
        check(how + "embedded pages are links", [u for u, _ in shown] == ["/story", "/x", "/words", "https://www.youtube.com/embed/x"], shown)
    else:
        k = app.size() / 16.0
        want = [("/story", (10, 20, 100, 60)), ("/words", (0, 100, 120, 90)), ("https://www.youtube.com/embed/x", (0, 190, 300, 150))]
        check("embedded pages are boxes where the page's styles put them", [(u, tuple(int(round(v / k)) for v in b)) for u, b in shown] == want, (shown, k))
    said, app.message = [], lambda title, text: said.append(title)
    pick = lambda url: next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "url", "").endswith(url))
    app.view.focus = pick("embed/x")
    app.activate()
    check(how + "it says what does not work", said == ["YouTube video"] and app.view.url.endswith("/frames"), said)
    app.view.focus = pick("/story")
    app.activate()
    settle(app)
    check(how + "pressing one opens it", app.view.url.endswith("/story"), app.view.url)
    app.handle("b")
    settle(app)
    check(how + "B goes back", app.view.url.endswith("/frames"), app.view.url)
    del app.message
    app.go(base + "/made")
    settle(app, lambda: any(getattr(t[0], "frame", None) for t in app.layout.targets))
    made = [n for n, t in enumerate(app.layout.targets) if getattr(t[0], "frame", None)]
    if not how or made:
        watched, app.watch = [], lambda url, referer=None: watched.append((url, referer))
        app.view.focus = made[0] if made else None
        app.activate()
        check(how + "one that a script made plays its film", watched == [(base + "/film.mp4", base + "/film")] and app.view.url.endswith("/made"), (watched, made))
        del app.watch
    browser.frames.MOST = most


def top_first(app, base):
    """Of a long page the top shows while the rest is laid out."""
    seen, real = [], styled.Painter.laid_out

    def laid_out(self, body):
        before = self.layouts.qsize()
        real(self, body)
        if self.layouts.qsize() > before:
            seen.append(self.layouts.queue[-1])
            if typing and not seen[-1].whole:
                time.sleep(0.3 * SLOW)          # the reader is quick
    styled.Painter.laid_out = laid_out
    try:
        for how, act in (("", None), ("typing meanwhile: ", "type"), ("a link to a place further down: ", "jump")):
            del seen[:]
            typing = act is not None
            app.go(base + "/long")
            end = time.time() + 12 * SLOW
            while time.time() < end and (not seen or app.layout is not seen[0] and len(seen) < 2):
                app.events(1)
                app.collect()
            part = seen[0]
            check(how + "the top of a long page comes first", not part.whole and 400 < part.height < 60000 and app.view.page.title == "Long", (part.whole, part.height))
            if act == "type":
                field = next(t for t in app.view.page.targets if isinstance(t, page.Field))
                field.value = "typed"
                app.show_field(field)
            elif act == "jump":
                check(how + "it is not there yet", not app.layout.whole)
                app.jump("end")
            settle(app, lambda: app.layout.whole)
            check(how + "then all of it", seen[-1].whole and app.layout is seen[-1] and seen[-1].height > 3 * part.height and "end" in app.layout.anchors, [(l.whole, l.height) for l in seen])
            if act == "type":
                app.painter.send(b"T", struct.pack("<iii", 0, 640, 60))
                check(how + "it stays", field.value == "typed" and field.sent)
            elif act == "jump":
                check(how + "goes there", app.view.scroll > 0.8 * app.layout.height, (app.view.scroll, app.layout.height))
    finally:
        styled.Painter.laid_out = real
    top = styled.top_of
    text = "<p>" + "word " * 100 + "</p>"
    script = "<script>" + "'</p>'; " * 9000 + "</script>"
    check("short pages come at once", top("<body>" + text * 100) is None and top(text * 500) is None)
    cut = top("<html><head>" + script + "</head><body>" + script + text * 300)
    check("scripts do not count", cut and cut.endswith("</p>") and 50 < cut.count("<p>") < 70, cut and cut.count("<p>"))
    check("and are not cut", top("<body>" + text * 59 + "x" * 200 + script + text * 200) is None or top("<body>" + text * 59 + script + text * 200).count("</script>") == 1)
    began = time.time()
    top("<body>" + "<script" * 40000 + "<!--" * 40000)
    check("odd ones do not take long", time.time() - began < 3 * SLOW, time.time() - began)


def again(base, how, styled):
    """The browser is started again, after it was closed or the battery ran out."""
    path = os.path.join(TMP, "open.json")

    def start():
        app = make(styled)
        app.go("about:home")
        settle(app)
        return app, " ".join(i[1] for i in app.view.page.items if i[0] == "word")

    def end(app):
        app.stop_engine()
        app.stop_painter()
    app, words = start()
    check(how + "nothing was open yet", not os.path.exists(path) and "Continue" not in words, words)
    app.go(base + "/story")
    settle(app)
    app.open_beside(lambda: app.go(base + "/login", replace=True))
    settle(app)
    app.go(base + "/words")
    settle(app)
    app.scroll_to(400)
    app.note_place()
    app.note_open()                         # what the main loop does every 15 seconds; then the power is gone
    end(app)
    app, words = start()
    check(how + "the start page offers the pages of last time", "Continue where you left off" in words and "and 1 more open page" in words
          and app.view.url == "about:home" and not app.others, words)
    app.note_open()
    check(how + "and keeps offering them while nothing is open", len(json.load(open(path))["pages"]) == 2)
    app.view.focus = next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "url", "") == "about:resume")
    app.activate()
    settle(app)
    check(how + "the page on the screen is back, at its place", app.view.url.endswith("/words") and abs(app.view.scroll - 400) < 3,
          (app.view.url, app.view.scroll))
    check(how + "the others wait until they are needed", len(app.others) == 1 and app.others[0][1].page is None and not app.session.left)
    app.handle("b")
    settle(app)
    check(how + "B goes back as before", app.view.url.endswith("/login") and not app.history, app.view.url)
    choose(app, "Open pages: 2", "Story - Site")
    settle(app)
    check(how + "and they load", app.view.url.endswith("/story") and app.view.page.title == "Story - Site", app.view.url)
    app.go(base + "/find", data=b"a=b")
    app.note_open()
    check(how + "sent forms are not repeated", [p[-1]["url"][len(base):] for p in json.load(open(path))["pages"]] == ["/login", "/story"],
          json.load(open(path)))
    app.message = lambda *words: None
    app.past.visit(base + "/words", "Words")
    app.answers.append("Delete")
    app.history_settings()
    app.note_open()
    check(how + "deleting the history forgets them", not os.path.exists(path))
    app.go(base + "/story")
    app.note_open()
    check(how + "but not what is opened later", len(json.load(open(path))["pages"]) == 1)
    app.answers.append("Keep")
    app.history_settings()
    app.note_open()
    app.go(base + "/words")
    app.note_open()
    check(how + "nothing is written without a history", not app.data["history"] and not os.path.exists(path))
    app.data["history"] = True
    app.save_data()
    end(app)
    for broken in ('{"pages": [[{"url": 5}], 3]}', '{"pages": [[{"url": "file:///etc/passwd", "title": "x", "place": 1}]]}', "[]", "{"):
        with open(path, "w") as fh:
            fh.write(broken)
        app, words = start()
        check(how + "a broken file does no harm", not app.session.left)
        end(app)
    with open(path, "w") as fh:
        json.dump({"pages": [[{"url": "http://127.0.0.1:1/", "title": "gone", "place": 0}]]}, fh)
    app, words = start()
    app.resume()
    check(how + "without network they stay for later", app.view.url == "about:home" and len(app.session.left) == 1 and not app.history)
    end(app)
    os.remove(path)


def endless(app, base):
    browser.ENOUGH = 1.0
    for answer, name in (("Let them", "go on"), ("Stop", "stop"), ("Never", "never")):
        app.go(base + "/busy")
        app.questions, app.acted = [], 0
        app.answers.append(answer)
        asked = settle(app, lambda: any("busy" in q[0] for q in app.questions), 20)
        alive = bool(app.engine and app.engine.alive)
        check("endless scripts are asked about: " + name, asked and alive == (name == "go on"), (asked, alive))
        if name == "go on":
            before = app.engine.worked()
            time.sleep(0.5)
            check("and they do go on", app.engine.worked() > before)
        elif name == "stop":
            app.view.focus = 0
            app.activate()
            check("links work without them", app.view.url.endswith("/words"), app.view.url)
    check("remembered for the site", app.data["scriptless"] == ["127.0.0.1"] and app.view.url.endswith("/busy"), app.data["scriptless"])
    app.data["scriptless"] = []
    browser.ENOUGH = 12.0


def late(app, base):
    """A page that takes so long to lay out that it is shown as plain text meanwhile."""
    patience, browser.PATIENCE = browser.PATIENCE, 0.2
    for path in ("/keep", "/story", "/frames"):
        load = styled.Painter.load

        def slowly(painter, *args, **more):
            painter.proc.send_signal(signal.SIGSTOP)
            return load(painter, *args, **more)
        styled.Painter.load = slowly
        try:
            app.go(base + path)
            end = time.time() + 5 * SLOW
            while not app.plain and time.time() < end:
                app.events(5)
                app.collect()
                app.draw_page()
            was = app.plain
        finally:
            styled.Painter.load = load
        browser.PATIENCE = patience
        app.painter.proc.send_signal(signal.SIGCONT)
        settle(app, lambda: not app.plain)
        check("late layout of %s: plain text, then the page" % path, was and not app.plain and app.layout.ready, (was, app.plain))
        browser.PATIENCE = 0.2
    browser.PATIENCE = patience


def stumble(app, base):
    """A mistake in the browser itself, and being told to end."""
    app.go(base + "/words")
    settle(app)
    real, wrong = app.collect, [1]

    def collect():
        if wrong[0]:
            wrong[0] -= 1
            raise AttributeError("made up by the test")
        if app.plain and len(app.downloads.all) == 1:
            os.kill(os.getpid(), signal.SIGTERM)
        return real()

    class Job:
        active, state, name, total, got = True, "running", "x.zip", 9, 1
    app.collect, app.downloads.all = collect, [Job()]
    app.questions, app.stumbled = [], 0
    began = time.time()
    try:
        app.browse()
        ended = False
    except browser.Quit:
        ended = True
    check("a mistake shows the simple view, and the browser goes on", app.plain and app.stumbled >= began and app.view.url.endswith("/words"))
    check("told to end: no questions, though something is downloading", ended and app.sure() and not app.questions and time.time() - began < 5 * SLOW, app.questions)
    app.told_to_end, wrong[0] = False, 1
    try:
        app.browse()
        again = False
    except AttributeError:
        again = True
    check("a mistake that keeps coming still ends it", again)
    app.collect, app.downloads.all, app.stumbled = real, [], 0


def articles():
    check("no article in a list of links", reader.article("<ul>" + "<li><a href=/x>A long name for a link in a list</a></li>" * 50 + "</ul>") is None)
    check("no article in nothing", reader.article("") is None)
    deep = reader.article("<div>" * 3000 + "<p>" + LONG * 3 + "</p>")
    parts = reader.article("<main>" + "".join("<div><div><section><p>part %d. %s</p></section></div></div><div class=ad>buy</div>" % (n, LONG) for n in range(3)) + "</main>")
    check("articles in several parts are whole", parts and all("part %d" % n in parts for n in range(3)) and "buy" not in parts, parts and len(parts))
    check("deep pages are no problem", deep is None or LONG[:40] in deep)
    out = reader.article("<h1>A &amp; B</h1><div><p>%s<a href='\"><script>x'>l</a></p><p onclick=evil() style=x>%s</p></div>" % (LONG, LONG))
    check("only plain markup comes out", out and "<script" not in out and "onclick" not in out and "<h1>A &amp; B</h1>" in out, out and out[-300:])


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_port
    articles()
    for styled in (True, False):
        again(base, "" if styled else "simple: ", styled)
    kept(base)
    for styled in (True, False):
        app = make(styled)
        app.go("about:home")
        how = "" if styled else "simple: "
        frames(app, base, how)
        finding(app, base, how)
        reading(app, base, how)
        several(app, base, how)
        if styled:
            top_first(app, base)
            late(app, base)
            endless(app, base)
            stumble(app, base)
        app.stop_engine()
        app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    code = main()
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
