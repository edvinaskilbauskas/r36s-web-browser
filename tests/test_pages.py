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
               "<iframe src='https://player.vimeo.com/video/7' style='display:block'></iframe><p>end</p>",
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
        if "favicon" not in self.path:          # that of the page before may still be on its way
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

    def menu(title, options, note="", start=0, signs=()):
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


def link_menu(app, base, how):
    """X: what can be done with a link."""
    kept = app.data["bookmarks"], app.data["pinned"], list(app.others), app.history
    app.data["bookmarks"], app.data["pinned"] = [["First", base + "/login"]], []
    said = lambda: [w for t, o in app.questions[-1:] for w in o]

    def press(url, *answers):
        app.pointed = 0
        app.view.focus = next(i for i, (t, _) in enumerate(app.layout.targets) if getattr(t, "url", None) == url)
        app.answers += answers
        app.handle("x")
        settle(app)

    app.go(base + "/words")
    settle(app)
    story = next(t.url for t, _ in app.layout.targets if getattr(t, "url", "").endswith("/story"))
    press(story, "Bookmark the link")
    name = app.data["bookmarks"][-1][0]
    check(how + "X: a link is bookmarked under its words", app.data["bookmarks"][-1][1] == story and len(app.data["bookmarks"]) == 2 and
          name in " ".join(str(i[1]) for i in app.view.page.items if i[0] == "word"), app.data["bookmarks"])
    press(story, "Open the link in a new page")
    check(how + "X: a link opens in a new page", app.view.url == story and len(app.others) == len(kept[2]) + 1, app.view.url)
    app.handle("b")
    settle(app)
    app.go("about:home")
    settle(app)
    press(story, "Rename the bookmark", "  My   story ")
    check(how + "X: a bookmark gets another name", app.data["bookmarks"][-1] == ["My story", story] and app.view.url == "about:home" and
          "My story" in app.view.page.html, app.data["bookmarks"])
    press(story, "Move the bookmark")
    check(how + "X: a bookmark moves to the front", [b[0] for b in app.data["bookmarks"]] == ["My story", "First"], app.data["bookmarks"])
    press(story, "Remove the bookmark")
    check(how + "X: the first one needs no moving", not any(w.startswith("Move") for w in said()), said())
    check(how + "X: a bookmark is removed, and only that one", [b[0] for b in app.data["bookmarks"]] == ["First"] and
          not any(getattr(t, "url", "") == story and "My story" in app.view.page.html for t, _ in app.layout.targets), app.data["bookmarks"])
    app.view.focus = None
    app.answers.append("Zoom")
    app.answers.append("100%")
    app.handle("x")
    check(how + "X: the whole menu where there is no link", any("Settings" in o for _, o in app.questions[-2:]), app.questions[-2:])
    del app.answers[:]
    app.set_zoom(browser.DEFAULTS["zoom"])
    settle(app, lambda: not app.zoom_at)
    app.data["bookmarks"], app.data["pinned"] = kept[:2]
    app.others[:], app.history = kept[2], []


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
        check(how + "embedded pages are links", [u for u, _ in shown] == ["/story", "/x", "/words", "https://player.vimeo.com/video/7"], shown)
    else:
        k = app.size() / 16.0
        want = [("/story", (10, 20, 100, 60)), ("/words", (0, 100, 120, 90)), ("https://player.vimeo.com/video/7", (0, 190, 300, 150))]
        check("embedded pages are boxes where the page's styles put them", [(u, tuple(int(round(v / k)) for v in b)) for u, b in shown] == want, (shown, k))
    said, app.message = [], lambda title, text: said.append(title)
    pick = lambda url: next(n for n, t in enumerate(app.layout.targets) if getattr(t[0], "url", "").endswith(url))
    app.view.focus = pick("video/7")
    app.activate()
    check(how + "it says what does not work", said == ["Vimeo video"] and app.view.url.endswith("/frames"), said)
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

    def leave():
        raise browser.Quit()
    app.collect, app.stumbled = leave, 0
    try:
        app.browse()
        ended = False
    except browser.Quit:
        ended = True
    check("closing is no mistake: once is enough", ended and not app.stumbled)
    app.collect, app.downloads.all, app.stumbled = real, [], 0


def bar(app, base):
    """The bar at the top, menus and the keyboard, all with the pointer."""
    def at(x, y):
        app.pointer, app.pointed = [float(x), float(y)], time.time()
        app.aim()

    def tool(name):
        x, y, w, h = next(t[:4] for t in app.tools() if t[4] == name)
        at(x + (w / 2 if name != "address" else 30), y + h / 2)
        return app.over

    def press(name):
        tool(name)
        app.handle("a")
        settle(app)
    app.history, app.ahead, app.others = [], [], []
    app.data["bookmarks"] = []
    app.go(base + "/words")
    settle(app)
    names = ["back", "forward", "reload", "home", "mark", "address", "pages", "menu"]
    check("bar: every part can be pointed at", [tool(n) for n in names] == names, [tool(n) for n in names])
    app.draw_page()
    check("bar: no link is chosen meanwhile", app.view.focus is None)
    x, y, w, h = [t[:4] for t in app.tools() if t[4] == "address"][0]
    check("bar: it fits", x > 130 and w > 200 and all(t[0] + t[2] <= app.scr.w for t in app.tools()), app.tools())
    app.go(base + "/story")
    settle(app)
    check("bar: back, and nothing to go forward to", app.can("back") and not app.can("forward"))
    press("back")
    check("bar: back works", app.view.url.endswith("/words") and app.can("forward"), app.view.url)
    press("forward")
    check("bar: and forward", app.view.url.endswith("/story") and not app.can("forward") and app.can("back"), app.view.url)
    press("back")
    app.go(base + "/keep")
    settle(app)
    check("bar: a new page ends going forward", not app.can("forward"))
    view = app.view
    press("reload")
    check("bar: reload", app.view is not view and app.view.url == view.url and len(app.history) == 2, len(app.history))
    press("mark")
    check("bar: bookmark", [b[1] for b in app.data["bookmarks"]] == [app.view.url])
    press("mark")
    check("bar: and not", app.data["bookmarks"] == [])
    app.questions = []
    press("pages")
    press("menu")
    check("bar: open pages and the menu", [q[0] for q in app.questions] == ["Open pages", "Menu"], app.questions)
    asked = []
    keys, app.keyboard = app.keyboard, lambda title, value="", **more: asked.append((value, more.get("whole"))) or base + "/story"
    press("address")
    app.keyboard = keys
    check("bar: the address, to change or to type over", asked == [(base + "/keep", True)] and app.view.url.endswith("/story"), asked)
    press("home")
    check("bar: home", app.view.url == "about:home" and not any(t[4] == "mark" for t in app.tools()))
    app.pointed = 0
    check("bar: the directions leave it", app.over is None)

    # B: back, then the start page, and only there out of the browser
    asked, app.confirm = [], lambda title, *more: asked.append(title) or True
    app.history, app.ahead, app.others = [], [], []
    app.go(base + "/words")
    app.history = []                        # like a page that was there from the start
    app.go(base + "/story")
    settle(app)
    app.handle("b")
    check("B: back", app.view.url.endswith("/words") and not asked, app.view.url)
    app.handle("b")
    settle(app)
    check("B: then the start page, without a question", app.view.url == "about:home" and not asked and app.can("forward"), (app.view.url, asked))
    app.forward()
    settle(app)
    check("B: the way back is still there", app.view.url.endswith("/words"), app.view.url)
    app.go("about:home")
    try:
        app.handle("b")
        closed = False
    except browser.Quit:
        closed = True
    check("B: closes the browser on the start page", closed and asked == ["Exit"], asked)
    del app.confirm

    # menus and the keyboard: the stick is pushed until the pointer is there
    del app.menu, app.keyboard
    real, wanted = app.events, []

    def events(wait=0):
        out = [k for k in real(1) if False]
        if not wanted:
            return out + ["b"]
        goal = wanted[0]
        if isinstance(goal, str):
            app.inp.left = [0.0, 0.0]
            return [wanted.pop(0)]
        dx, dy = goal[0] - app.pointer[0], goal[1] - app.pointer[1]
        far = max(abs(dx), abs(dy))
        if far < 6:
            app.inp.left = [0.0, 0.0]
            wanted.pop(0)
        else:
            size = min(1.0, max(0.25, far / 60.0))
            app.inp.left = [dx / far * size, dy / far * size]
        return out
    app.events = events
    options = ["Number %d" % n for n in range(30)]
    middle = app.scr.w / 2.0
    try:
        app.pointer, app.pointed = [middle, 300.0], time.time()
        wanted[:] = [(middle, 8 + 46 + 30 * 2 + 14), "a"]
        got = app.menu("Many", options)
        check("menu: the row under the pointer", got == 2, got)
        wanted[:] = [(3, 200), "a"]
        check("menu: a press beside it closes it", app.menu("Many", options) is None and not wanted)
        wanted[:] = ["down", "down", "a"]
        check("menu: the directions still work", app.menu("Many", options) == 2)
        app.pointer = [middle, 300.0]
        wanted[:] = [(middle, app.scr.h - 2)] + ["none"] * 1 + ["a"]
        push = time.time() + 20
        real_events = events

        def down(wait=0):               # held at the lower end, the list goes on
            app.inp.left = [0.0, 1.0] if app.pointer[1] < app.scr.h - 95 else [0.0, 0.02]
            time.sleep(0.01)
            if time.time() > push or seen and seen[-1] == "Number 29":
                app.inp.left = [0.0, 0.0]
                return ["b"]
            return []
        seen, text = [], app.scr.text

        def note(x, y, words, *more):
            if str(words).startswith("Number "):
                seen.append(words)
            return text(x, y, words, *more)
        app.scr.text, app.events = note, down
        app.menu("Many", options)
        del app.scr.text
        check("menu: a long one moves on at its end", seen[-1] == "Number 29", seen[-1])
        app.events = events
        x = (app.scr.w - 600) / 2.0 + 18 if app.scr.w > 624 else 30
        w = min(app.scr.w - 24, 600) - 36
        top = (app.scr.h - 330) // 2 + 46 + 44
        wanted[:] = [(x + w * 0.05, top + 38 + 19), "a", (x + w * 0.95, top + 38 + 19), "a", (x + w * 0.95, top + 4 * 38 + 19), "a"]
        got = app.keyboard("Type", "old", whole=True)
        check("keyboard: keys under the pointer, typed over what was marked", got == "qp", got)
        wanted[:] = ["x", "start"]
        check("keyboard: delete takes all that is marked", app.keyboard("Type", "old", whole=True) == "")
        wanted[:] = ["r2", "x", "start"]
        check("keyboard: moving on keeps it", app.keyboard("Type", "old", whole=True) == "ol")
        wanted[:] = ["start"]
        check("keyboard: nothing typed, nothing changed", app.keyboard("Type", "old", whole=True) == "old")
        flip = [0]
        wanted[:] = [(middle, app.scr.h / 2.0 - 74 + 46 + 34 + 16), "a", "b"]
        app.switches("Two", lambda: [("one", ["off", "on"], 0, lambda v: flip.append("one")), ("two", ["off", "on"], flip[0], lambda v: flip.__setitem__(0, v))])
        check("settings: a press changes the row under the pointer", flip == [1], flip)
    finally:
        del app.events
        app.inp.left = [0.0, 0.0]


def motion(app, base):
    """What glides: it must end where it belongs, and in time."""
    def pause(until, seconds=2):
        end, frames = time.time() + seconds * SLOW, 0
        while time.time() < end and (not frames or not until()):
            app.events(5)
            app.collect()
            app.draw_page()
            app.scr.show()
            frames += 1
        return until()
    app.go(base + "/long")
    settle(app, lambda: app.layout.whole)
    check("motion: a page that came is all there", pause(lambda: not app.unsettled) and app.appeared == 0, app.appeared)
    seen, paint = [], app.painter.draw
    app.painter.draw = lambda top, scroll, *more: seen.append(scroll) or paint(top, scroll, *more)
    app.handle("r1")
    goal = app.view.scroll
    check("motion: the page is there at once", goal > 300, goal)
    settled = pause(lambda: not app.unsettled)
    check("motion: and seems to glide there", settled and seen == sorted(seen) and seen[0] < goal and len(set(seen)) > 2 and app.view.scroll == goal, seen[:20])
    app.draw_page()
    check("motion: to the very place", seen[-1] == goal and app.drift == 0, (seen[-1], goal))
    app.handle("r3")
    app.draw_page()
    check("motion: far jumps do not take longer", 0 < seen[-1] <= app.body and pause(lambda: not app.unsettled, 1), seen[-1])
    app.data["lively"] = False
    app.handle("r1")
    app.draw_page()
    check("motion: can be turned off", seen[-1] == app.view.scroll == goal and not app.unsettled, (seen[-1], goal))
    app.data["lively"] = True
    app.toast = ("Hello", time.time() + 0.6)
    app.draw_page()
    check("motion: a note comes and goes", app.unsettled and pause(lambda: time.time() > app.toast[1]) and pause(lambda: not app.unsettled))

    # the bars are drawn once, and again when they change
    drawn, paint_bar, foot = [], app.paint_bar, app.draw_foot
    app.paint_bar = lambda *a: drawn.append("bar") or paint_bar(*a)
    app.draw_foot = lambda *a: drawn.append("foot") or foot(*a)
    app.pointed = 0
    pause(lambda: not app.unsettled and not app.loading())
    app.draw_page()
    before = app.scr.pixels()
    del drawn[:]
    for y in (100, 200, 300, app.view.scroll):
        app.scroll_to(y)
        app.draw_page()
    check("motion: scrolling leaves the bars alone", drawn == [], drawn)
    row = app.scr.w * 3
    top, low = browser.TOP * row, (app.scr.h - browser.BOTTOM) * row
    app.scr.keeps.clear()
    app.draw_page()
    check("motion: kept bars look like new ones", drawn == ["bar", "foot"] and app.scr.pixels()[:top] == before[:top] and app.scr.pixels()[low:] == before[low:], drawn)
    app.toggle_bookmark()
    app.draw_page()
    check("motion: a change is seen", drawn == ["bar", "foot", "bar"] and app.scr.pixels()[:top] != before[:top], drawn)
    app.toggle_bookmark()
    app.scr.keeps.update(bar=False, foot=False)
    app.draw_page()
    check("motion: a screen that cannot keep them draws them each time", app.scr.pixels()[:top] == before[:top] and app.scr.pixels()[low:] == before[low:])
    app.scr.keeps.clear()
    del app.paint_bar, app.draw_foot

    # the right stick
    app.scroll_to(600)
    app.inp.stick = 1.0
    way = []
    for _ in range(12):
        at = app.view.scroll
        app.glide(0.016)
        way.append(app.view.scroll - at)
    app.inp.stick = 0.0
    at = app.view.scroll
    for _ in range(60):
        app.glide(0.016)
    check("motion: scrolling starts softly and rolls to a stop", way[0] < way[-1] and 0 < app.view.scroll - at < 160 and app.flow == 0, (way, app.view.scroll - at))

    # a dialog closes
    app.panel("Hello", 200, "B back")
    app.draw_page()
    check("motion: the page lights up again after a dialog", app.unsettled and pause(lambda: not app.unsettled, 1))

    # stop
    app.go(base + "/keep")
    app.pointer, app.pointed = [86.0, 18.0], time.time()
    if app.engine:
        app.engine.loading = True
        app.engine.started = time.time()
    check("bar: a page that loads can be stopped", app.over == "reload" and app.stoppable() and "Stop" in app.explain("reload"), app.over)
    view = app.view
    app.handle("a")
    check("bar: it stays as it is", app.engine is None and app.view is view and "again" in app.explain("reload"))

    # the logo at the start
    def show():
        logo = app.first_picture()
        app.go("about:home")
        began = time.time()
        app.show_logo(logo)
        return time.time() - began, logo
    took, logo = show()
    check("logo: it ends in the start page", 1.2 < took < 3 * SLOW and app.view.url == "about:home" and app.layout.ready and not logo.letters, took)
    real = app.events
    app.events = lambda wait=0: ["a"]
    took, logo = show()
    check("logo: a button skips it, and does nothing else", took < 0.8 * SLOW and app.view.url == "about:home", took)
    del app.events
    draw, browser.splash.Splash.draw = browser.splash.Splash.draw, None
    took, logo = show()
    browser.splash.Splash.draw = draw
    check("logo: if it goes wrong the browser starts all the same", took < 1 * SLOW and app.view.url == "about:home" and app.events == real, took)
    app.data["lively"] = False
    check("logo: can be turned off", app.first_picture() is None)
    app.data["lively"] = True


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
        link_menu(app, base, how)
        several(app, base, how)
        if styled:
            top_first(app, base)
            late(app, base)
            endless(app, base)
            stumble(app, base)
            bar(app, base)
            motion(app, base)
        app.stop_engine()
        app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    code = main()
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
