#!/usr/bin/env python3
"""Embedded pages that are shown in place: what gets in, that nothing gets out, and how they look and work."""

import http.server
import os
import re
import struct
import sys
import tempfile
import threading
import time
import urllib.parse

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ["BROWSER_DATA"] = tempfile.mkdtemp()
import browser  # noqa: E402
import frames  # noqa: E402
import styled  # noqa: E402
from page import Field, Page  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, ASKED, HEADERS = [], [], {}


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %s" % (detail,)), flush=True)
    if not ok:
        FAILS.append(name)


FORM = """<!DOCTYPE html><html class=in><head><title>Sign up</title><link rel=stylesheet href="in.css"><style>
 html{background:#ffe0a0} body{margin:0;padding:10px} p{color:#00c000;margin:0} b{display:block;height:20px;background:#0000c0} .far{height:900px}</style></head>
 <body><p>Our news by mail</p><b></b><form action="send"><input type=hidden name=list value=7><input name=mail><input type=submit value=Go></form>
 <p><a href="more">More words</a> about this.</body></html>"""
PAGES = {
    "/form": FORM,
    "/in.css": "form{border-top:20px solid #c000c0;margin:0}",
    "/words": "<p>Just <a href=/w>some words</a>" + "<br>line" * 30,
    "/no": "<p>not for others", "/player": "<div id=app></div><script src=x.js></script>", "/login": "<form action=/><input name=u><input type=password name=p></form>",
    "/one": """<html><head><style>body{margin:0;font:16px/20px sans-serif} p{color:#c00000;background:#e0e0e0} b{background:#c00000} form{display:none} iframe{border:0;height:44px;width:400px}</style></head><body>
      <p id=top>before <a href=/a>a</a></p><iframe src=/form title=News></iframe><p id=end>after <a href=/z>z</a> <input name=q value=mine></p></body></html>""",
    "/several": "<body><iframe src=/no></iframe><iframe src=/player></iframe><iframe src=/login></iframe><iframe src=/words></iframe><iframe src=https://www.openstreetmap.org/export/embed.html></iframe>",
    "/scripted": """<style>body{margin:0} b{color:red}</style><p id=n>0</p><iframe src=/words></iframe><p><button onclick="n.textContent = +n.textContent + 1">more</button></p>""",
}


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.partition("?")[0]
        ASKED.append(self.path)
        HEADERS[path] = dict(self.headers)
        found = PAGES.get(path)
        body = (found or "<title>%s</title><p>here" % self.path).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if path.endswith(".css") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "k=1")
        if path == "/no":
            self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Heads:
    def __init__(self, **all):
        self.all = {k.replace("_", "-").lower(): v for k, v in all.items()}

    def get_all(self, name):
        return [self.all[name.lower()]] if name.lower() in self.all else None


def rules():
    ok = lambda url="https://a.test/x", top="https://b.test/", **h: frames.allowed(Heads(**h), url, top)
    check("who may show it: anybody", ok())
    check("nobody", not ok(X_Frame_Options="DENY") and not ok(Content_Security_Policy="default-src *; frame-ancestors 'none'"))
    check("only its own site", not ok(X_Frame_Options="SAMEORIGIN") and ok(X_Frame_Options="sameorigin", top="https://a.test/") and not ok(Content_Security_Policy="frame-ancestors 'self'"))
    check("some", ok(Content_Security_Policy="frame-ancestors 'self' https://*.b.test b.test", X_Frame_Options="DENY") and not ok(Content_Security_Policy="frame-ancestors https://c.test *.b.test"))

    def link(url, top="https://b.test/", title=""):
        page = Page(top, "<iframe src='%s' title='%s'></iframe>" % (url, title))
        return bool(page.targets) and frames.fits(page.targets[0], top)
    check("which are asked for", link("https://a.test/form") and not link("https://www.youtube.com/embed/abcdefghijk") and not link("https://a.test/film.mp4") and not link("https://docs.google.com/forms/x"))
    check("not from the home network, nor without encryption", not link("https://192.168.1.1/") and not link("http://a.test/") and link("http://192.168.1.1/", "http://192.168.1.2/"))
    check("not the page itself", not link("https://b.test/#x"))
    check("scripts, passwords and films stay out", not frames.made("https://a.test/", PAGES["/player"]) and not frames.made("https://a.test/", PAGES["/login"]) and not frames.made(
        "https://a.test/", "<meta property=og:video content=/a.mp4><p>film") and not frames.made("https://a.test/", "<p>Please enable JavaScript<script>1</script>"))


def closed():
    """Nothing in an embedded page may end the box it is in, or be taken for something of ours."""
    bad = ["</x-body></x-html></object></x-frame><p>out", "<p>a</object></object>b", "<table><tr><td>x", "<select><option>a<option>b", "<textarea>never ends <b>", "<svg><foreignObject><p>x", "<svg><title><p>x</svg>",
           "a<!-- never ends", "a<style>b{} </styl", "a<a title='", "<ul><li>a<li><table><td><p>b</li>c", "<button><p>a<object data-in=1><b>b", "<template><p>x", "a<plaintext>b", "<b><i>a</b>c</i>", "<form><form></form><p>x", "<x-frame data-t=3 data-full>x</x-frame>y",
           "<p data-in=7 data-t=99>x</p>", "<html><body><body><html>x</html>y", "<frameset><frame src=x></frameset>x", "<math><mi><p>x", "a<xmp>b", "<svg/><p>x", "x<iframe src=/k>y", "a<title>b", "a<noscript><style>", "a<style/>b{}", "<style>x{}<!--</style>z"]
    wrong = []
    for source in bad:
        for more in ("", "words <a href=/k>k</a>"):
            inside = frames.made("http://a.test/", source + more + " word")
            text = inside.markup(2, 10) if inside else ""
            page = "<!DOCTYPE html><html><head><style>#end{width:77px;height:7px}</style></head><body><p>x<x-frame data-full=1>%s</x-frame></p><div><i></i><div id=end></div></div></body></html>" % text
            if not re.match(r'<object data-in="2">(<x-html.*</x-html>)?</object>\Z', text, re.S) and inside or re.search(r"<(object|x-frame)", text[20:]) and "/k" not in source:
                wrong.append(source)
            if any(int(n) - 10 >= len(inside.targets) or int(n) < 10 for n in re.findall(r'data-t="(\d+)"', text)):
                wrong.append("target: " + source)
            wrong += ["page: " + source] if page.count("<object") != text.count("<object") or not outside(page) else []
    check("nothing gets out of its box (%d tries)" % (2 * len(bad)), not wrong, wrong)


HOST = []


def outside(source):
    """Is #end still directly in the page, where it was written?"""
    import test_changes
    if not HOST:
        HOST.append(test_changes.Host())
    high = lambda px: struct.unpack_from("<I", dict(HOST[0].show(source.replace("<style>", "<style>body > div > #end{margin-top:%dpx}" % px))[1])["l"], 4)[0]
    return high(3000) - high(2000) == 1000


def main():
    rules()
    closed()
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

    shown = lambda n=1: app.view.embedded and len(app.view.embedded) == n and app.view.page.shown and app.layout.page is app.view.page and app.layout.whole and app.painter.complete(app.view.scroll)
    urls = lambda: [t.url[len(here):] if hasattr(t, "url") else t.name or t.kind for t, _ in app.layout.targets]
    rect = lambda name: app.layout.targets[urls().index(name)][1][0]
    app.go(here + "/one")
    check("the page is there first", spin(lambda: app.layout.ready) and "/form" in urls(), urls())
    check("then what it embeds", spin(shown) and sorted(urls()) == sorted(["/a", "mail", "submit", "/more", "/z", "q"]), urls())
    check("asked by the page's address", HEADERS["/form"].get("Referer", "").startswith(here), HEADERS["/form"])
    top = int(rect("mail").y)
    raw, w = app.scr.pixels(), app.scr.w
    at = lambda x, y: tuple(raw[((browser.TOP + int(y)) * w + int(x)) * 3:][:3])
    column = [at(300, y) for y in range(0, int(app.layout.height))]
    check("its own colors only", all(c in column for c in ((255, 224, 160), (0, 0, 192), (192, 0, 192), (224, 224, 224))) and (192, 0, 0) not in column, sorted(set(column)))
    check("its form is no hidden one", rect("mail").h > 10 and rect("/z").y > rect("/more").y > top > rect("/a").y, [(r[0].y, r[0].h) for _, r in app.layout.targets])
    if os.environ.get("SHOT"):
        with open(os.environ["SHOT"], "wb") as fh:
            fh.write(b"P6 %d %d 255\n" % (w, app.scr.h) + raw)
    field = next(t for t, _ in app.layout.targets if isinstance(t, Field) and t.name == "mail")
    mine = next(t for t, _ in app.layout.targets if isinstance(t, Field) and t.name == "q")
    field.value = "me@example.test"
    app.show_field(field)
    app.view.focus = next(n for n, (t, _) in enumerate(app.layout.targets) if isinstance(t, Field) and t.kind == "submit")
    app.activate()
    spin(lambda: app.layout.ready)
    check("the form goes where it belongs", "/send?" in app.view.url and urllib.parse.parse_qs(app.view.url.partition("?")[2]) == {"list": ["7"], "mail": ["me@example.test"]}, app.view.url)
    check("and the page's own field is not in it", mine.value == "mine" and mine.form is not field.form)
    app.back()
    count = ASKED.count("/form")
    spin(shown)
    check("back: it is still there, and not asked for again", "/more" in urls() and ASKED.count("/form") == count, (urls(), ASKED))

    ASKED[:] = []
    app.go(here + "/several")
    spin(lambda: app.layout.ready and app.view.frames and not any(callable(v) for v in app.view.frames.values()))
    spin(lambda: False, 0.5)
    check("those that may not, or cannot, stay boxes; no more than three are asked for", "/no" in urls() and "/player" in urls() and "/login" in urls() and "/words" in urls() and "/words" not in ASKED and "/x.js" not in ASKED, (urls(), ASKED))

    app.go(here + "/scripted")
    check("a page with scripts", spin(lambda: shown() and app.view.page.js) and "/w" in urls(), urls())
    height = app.layout.height
    check("shows all of it, without scrolling in it", height > 600, height)
    for n in range(2):
        before = app.layout
        app.view.focus = next(n for n, (t, _) in enumerate(app.layout.targets) if t.jsid)
        app.activate()
        spin(lambda: app.layout is not before)
    spin(lambda: app.engine.finished >= 2, 3)
    check("and keeps it when they change something", "/w" in urls() and abs(app.layout.height - height) < 2 and "2" in [i[1] for i in app.view.page.items if i[0] == "word"], (urls(), app.layout.height))
    app.stop_engine()
    app.stop_painter()
    for host in HOST:
        host.close()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
