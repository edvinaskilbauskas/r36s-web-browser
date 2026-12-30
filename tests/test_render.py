#!/usr/bin/env python3
"""Tests for the styled pages: layout, painting, and the lock-down of pagehost.

Needs SDL2 and SDL2_image. Run: python3 tests/test_render.py
"""

import concurrent.futures
import http.server
import os
import struct
import sys
import tempfile
import threading
import time
import zlib

os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=tempfile.gettempdir(),
                  BROWSER_DATA=os.path.join(tempfile.mkdtemp(prefix="browser-render-"), "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import styled  # noqa: E402
from page import Link, Page  # noqa: E402

FAILS = []
SLOW = float(os.environ.get("SLOW", "1"))


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def png(w, h, rgb):
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            part(b"IDAT", zlib.compress((b"\0" + bytes(rgb) * w) * h)) + part(b"IEND", b""))


FILES = {
    "/a.css": ("text/css", b"@import 'b.css'; #two{background:url(green.png)}"),
    "/b.css": ("text/css", b"#one{background:#ff0000}"),
    "/other.css": ("text/css", b"#one{background:#0000ff!important}"),
    "/green.png": ("image/png", png(8, 8, (0, 200, 0))),
    "/blue.png": ("image/png", png(300, 50, (0, 0, 220))),
}


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        ctype, body = FILES.get(self.path, ("text/plain", b""))
        self.send_response(200 if self.path in FILES else 404)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Scr:
    w, h = 640, 480


# Each rule should turn a box green. Current sites are built from these.
MODERN = {
    'tw border': '@property --bs{syntax:"*";inherits:false;initial-value:solid}#t{width:80px;height:20px;border:10px;border-style:var(--bs);border-width:10px;border-color:green;background:green}',
    'tw noinherit': '@property --p{syntax:"*";inherits:false;initial-value:green}body{--p:red}#t{background:var(--p)}',
    'inherit prop': '@property --p{syntax:"*";inherits:true;initial-value:red}body{--p:green}#t{background:var(--p)}',
    'lab': '#t{background:lab(46.2775% -47.5521 48.5837)}',
    'lch': '#t{background:lch(46.2775% 67.9842 134.3838)}',
    'p3': '#t{background:color(srgb 0 .50196 0)}',
    'mix oklab': '#t{background:color-mix(in oklab,green,green)}',
    'mix transparent': '#t{background:color-mix(in oklab,rgb(0 128 0) 100%,transparent)}',
    'mix var': ':root{--g:oklch(51.98% 0.1769 142.5)}#t{background:color-mix(in oklab,var(--g) 100%,transparent)}',
    'ld dark kept light': ':root{color-scheme:light dark}#t{background:light-dark(green,red)}',
    'dark off': '#t{background:green}@media (prefers-color-scheme:dark){#t{background:red}}',
    'motion': '@media (prefers-reduced-motion:reduce){#t{background:green}}',
    'no-pref': '#t{background:green}@media (prefers-reduced-motion:no-preference){#t{background:red}}',
    'nested supports': '#t{@supports (display:grid){background:green}}',
    'nested deep': '#t{@media (min-width:1px){&:not(.z){background:green}}}',
    'nested layer': '#t{@layer q{background:green}}',
    'rotate': '#t{rotate:0deg;background:green}',
    'scale': '#t{scale:1;background:green}',
    'translate pct': '#t{margin-left:100px;translate:-100% 0;background:green}',
    'calc dvh': '#t{height:0;height:calc(100dvh - 300px);background:green}',
    'supports oklch': '@supports (color:oklch(0% 0 0)){#t{background:green}}',
    'supports badsel': '#t{background:green}@supports selector(::zz-foo:::){#t{background:red}}',
    '@layer': '@layer a{#t{background:green}}',
    '@layer order': '@layer a,b;@layer b{#t{background:green}}@layer a{#t{background:red}}',
    'unlayered wins': '#t{background:green}@layer a{#t#t{background:red}}',
    'nesting &': 'body{& #t{background:green}}',
    'nesting plain': 'body{#t{background:green}}',
    'nesting media': '#t{@media (min-width:1px){background:green}}',
    ':is': ':is(#t,.q){background:green}',
    ':where': ':where(#t){background:green}',
    ':has': 'body:has(#t) #t{background:green}',
    ':not list': '#t:not(.a,.b){background:green}',
    'oklch': '#t{background:oklch(51.98% 0.1769 142.5)}',
    'oklab': '#t{background:oklab(0.5198 -0.1403 0.1077)}',
    'color-mix': '#t{background:color-mix(in srgb,green 100%,red)}',
    'rgb space': '#t{background:rgb(0 128 0 / 100%)}',
    'hsl space': '#t{background:hsl(120deg 100% 25.1%)}',
    'light-dark': '#t{background:light-dark(green,red)}',
    'var fallback': '#t{background:var(--x,green)}',
    '@property': '@property --p{syntax:"<color>";inherits:false;initial-value:green}#t{background:var(--p)}',
    '@supports': '@supports (display:grid){#t{background:green}}',
    '@supports not': '#t{background:green}@supports not (display:grid){#t{background:red}}',
    '@supports sel': '@supports selector(:has(a)){#t{background:green}}',
    'media range': '@media (width>=100px){#t{background:green}}',
    'media not': '#t{background:green}@media not all and (min-width:10px){#t{background:red}}',
    'prefers': '@media (prefers-color-scheme:light){#t{background:green}}',
    'hover none': '#t{background:green}@media (hover:none) and (pointer:foo){#t{background:red}}',
    'clamp': '#t{width:0;width:clamp(100px,50vw,200px);background:green}',
    'min()': '#t{width:0;width:min(200px,50vw);background:green}',
    'calc nested': '#t{width:0;width:calc(calc(10px + 2em)*3);background:green}',
    'calc var': ':root{--s:.25rem}#t{width:0;width:calc(var(--s)*20);background:green}',
    'aspect': '#t{height:auto;aspect-ratio:1;background:green}',
    'inset': '#t{position:absolute;inset:0;width:auto;height:auto;background:green}',
    'logical': '#t{width:0;inline-size:100px;background:green}',
    'padding-inline': '#t{width:0;padding-inline:50px;background:green}',
    'dvh': '#t{height:0;height:50dvh;background:green}',
    'gradient oklch': '#t{background:linear-gradient(in oklab,green,green)}',
    'currentcolor': '#t{color:green;background:currentColor}',
    ':root vars in is': ':is(:root){--c:green}#t{background:var(--c)}',
    '::before': '#t::before{content:"";display:block;width:100px;height:40px;background:green}',
    'important layer': '@layer a{#t{background:green!important}}#t{background:red}',
    'translate': '#t{translate:0 0;background:green}',
    'transform': '#t{margin-left:300px;transform:translateX(-300px);background:green}',
    'translate prop': '#t{margin-left:300px;translate:-300px;background:green}',
    'mask none': '#t{background:green;mask:none}',
    'sticky': '#t{position:sticky;top:0;background:green}',
    'minmax grid': 'body{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,100px),1fr))}#t{background:green}',
    'subgrid': '#t{display:grid;grid-template-columns:subgrid;background:green}',
    'attr cs': '[ID="t" i]{background:green}',
    ':focus-visible': '#t{background:green}#t:focus-visible{background:red}',
    'content-visibility': '#t{content-visibility:auto;background:green}',
    'starting-style': '#t{background:green;@starting-style{background:red}}',
    'relative color': '#t{background:rgb(from green r g b)}',
    'round': '#t{width:round(103px,10px);background:green}',
}


class Shown:
    """A page, laid out at one screen pixel per CSS pixel, and its first strip."""

    def __init__(self, url, html, zoom=16, height=480):
        self.page = Page(url, html)
        self.p = styled.Painter(url, Scr, 422, True)
        self.p.load(self.page, zoom, False)
        self.layout, end = None, time.time() + 15 * SLOW
        while time.time() < end and self.p.alive and not self.layout:
            self.layout = self.p.newest()
            time.sleep(0.01)
        quiet = time.time() + 0.5 * SLOW            # pictures arrive later and move things
        while time.time() < quiet:
            new = self.p.newest()
            if new:
                self.layout, quiet = new, time.time() + 0.5 * SLOW
            time.sleep(0.01)
        self.p.send(b"T", struct.pack("<iii", 0, 640, height))
        self.pixels = self.p.painted.get(timeout=15 * SLOW)[4]

    def at(self, x, y):
        b, g, r = self.pixels[(y * 640 + x) * 4:(y * 640 + x) * 4 + 3]
        return r, g, b

    def rect(self, find):
        return next(boxes[0] for t, boxes in self.layout.targets if find(t))


def close(a, b, by=6):
    return all(abs(x - y) <= by for x, y in zip(a, b))


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d/" % httpd.server_address[1]
    block = "width:100px;height:40px"
    s = Shown(here, """<html><head><link rel=stylesheet href=a.css><style>
      body{margin:0;background:#102030} .flex{display:flex;justify-content:space-between}
      .grid{display:grid;grid-template-columns:repeat(4,1fr)} .grid div{height:20px}
      :root{--c:#abcdef} @media (max-width:700px){#three{background:var(--c)}}
      .fixed{position:fixed;top:300px;left:0;width:50px;height:20px;background:#fff}
      </style></head><body><div class=flex><div id=one style="%s"></div><div id=two style="%s"></div><div id=three style="%s"></div></div>
      <div class=grid><div></div><div style="background:#00f"></div></div>
      <div style="height:20px;background:linear-gradient(90deg,#000,#fff)"></div>
      <div style="%s;background:#fff;border-radius:20px"></div>
      <div style="opacity:.5;%s;background:#fff"></div>
      <div class=fixed></div>
      <p style="margin:20px 10px"><a href="/next">go on</a> <a href="/no" style="display:none">hidden</a>
      <input name=q value=abc></p><img id=pic src=blue.png width=60 height=10 style="display:block">
      <div style="height:900px"></div><h2 id=far>far</h2></body></html>""" % ((block,) * 5))
    check("page background", s.at(630, 170) == (16, 32, 48), s.at(630, 170))
    check("linked and imported style sheets", s.at(50, 20) == (255, 0, 0), s.at(50, 20))
    check("background picture", close(s.at(320, 20), (0, 200, 0)), s.at(320, 20))
    check("variables and media queries", s.at(590, 20) == (0xab, 0xcd, 0xef), s.at(590, 20))
    check("grid", s.at(200, 50) == (0, 0, 255) and s.at(100, 50) == (16, 32, 48), (s.at(200, 50), s.at(100, 50)))
    check("gradient", close(s.at(320, 70), (128, 128, 128)), s.at(320, 70))
    check("rounded corners", s.at(1, 81) == (16, 32, 48) and s.at(50, 100) == (255, 255, 255), (s.at(1, 81), s.at(50, 100)))
    check("opacity", close(s.at(50, 140), (136, 144, 152)), s.at(50, 140))
    check("fixed boxes stay with the page", s.at(20, 310) == (255, 255, 255), s.at(20, 310))
    links = [t.url for t, _ in s.layout.targets if isinstance(t, Link)]
    check("links found, hidden ones not", links == [here + "next"], links)
    r = s.rect(lambda t: isinstance(t, Link))
    dark = sum(s.at(x, y) != (16, 32, 48) for x in range(int(r.x), int(r.x + r.w)) for y in range(int(r.y), int(r.y + r.h)))
    check("text is where the link is", 5 < r.x < 20 and 20 < r.w < 60 and dark > 60, (r.x, r.y, r.w, r.h, dark))
    check("anchors", s.layout.anchors.get("far", 0) > 1000, s.layout.anchors)
    y = s.layout.anchors["pic"]
    check("pictures", close(s.at(30, y + 5), (0, 0, 220)), s.at(30, y + 5))
    field = next(t for t in s.page.targets if getattr(t, "name", "") == "q")
    before, field.value = s.pixels, "something longer"
    s.p.set_field(field, s.page)
    s.p.send(b"T", struct.pack("<iii", 0, 640, 480))
    check("typed text shows", s.p.painted.get(timeout=10 * SLOW)[4] != before)
    if "BROWSER_PAGEHOST" not in os.environ:
        with open("/proc/%d/status" % s.p.proc.pid) as fh:
            status = dict(line.split(":\t", 1) for line in fh if ":\t" in line)
        with open("/proc/%d/limits" % s.p.proc.pid) as fh:
            limits = fh.read()
        check("no new privileges, system calls filtered",
              status["NoNewPrivs"].strip() == "1" and status["Seccomp"].strip() == "2", status.get("Seccomp"))
        check("no more files or processes", "Max open files            3 " in limits
              and "Max processes             0 " in limits, limits)
    s.p.stop()
    def green(rule):
        one = Shown("http://127.0.0.1:1/", "<html><head><style>body{margin:0}#t{width:100px;height:40px}</style><style>%s</style></head>"
                    "<body><div id=t></div></body></html>" % rule, height=96)
        seen = one.at(20, 20)
        one.p.stop()
        return close(seen, (0, 128, 0), 3)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        missing = [name for name, ok in zip(MODERN, pool.map(green, MODERN.values())) if not ok]
    check("modern CSS (%d rules)" % len(MODERN), not missing, missing)

    one = Shown("http://127.0.0.1:1/", """<style>body{margin:0}.f{display:flex;flex-direction:column}.f div{white-space:nowrap;overflow:hidden}a{display:block}</style>
        <div style="display:grid;grid-template-columns:200px 200px"><div class=f><a href=1>.</a><div>%s</div></div><a href=2>.</a></div>""" % ("long words " * 30))
    widths = [(round(b[0].x), round(b[0].w)) for t, b in one.layout.targets]
    check("long lines do not widen a column", widths == [(0, 200), (200, 200)], widths)
    one.p.stop()

    one = Shown(here, """<style>body{margin:0}</style><link rel="Preload  StyleSheet" href=a.css as=style><link rel="alternate stylesheet" href=other.css>
        <div id=one style="width:100px;height:40px"></div>""")
    check("style sheets with more than one role", one.at(50, 20) == (255, 0, 0), one.at(50, 20))
    one.p.stop()

    # A page is opened again with the same sheets, or others: parsed ones are kept, but must not leak.
    p = styled.Painter(here, Scr, 422, True)
    wrong = []
    sheet = "<style>@layer a,b;@layer b{#t{color:%s}}@layer a{#t{color:red}}@media(min-width:1px){#t{height:%dpx}}</style>"
    for n, (extra, want) in enumerate((("", 40), ("", 40), ("<style>@layer b{#t{height:90px!important}}</style>", 90), ("", 40),
                                       (sheet % ("red", 60), 60), ("", 40))):
        page = Page(here, "<style>body{margin:0}</style>%s%s<div id=t></div><a href=/x>x</a>" % (sheet % ("green", 40), extra))
        p.load(page, 16, False)
        got, end = None, time.time() + 10 * SLOW
        while time.time() < end and not (got and got.page is page):
            got = p.newest() or got
            time.sleep(0.01)
        if not got or got.page is not page or abs(got.targets[0][1][0].y - want) > 4:
            wrong.append((n, want, got and got.targets[0][1][0].y))
    check("kept style sheets", not wrong, wrong)
    p.stop()

    big = Shown(here, "<body style='margin:0'>" + "<a href=/x>x</a> <p>y" * 40, zoom=32)
    check("zoom", big.rect(lambda t: True).h > 1.8 * s.rect(lambda t: isinstance(t, Link)).h)
    big.p.stop()
    try:
        styled.Painter.check(type("P", (), {"url": "https://site.test/"})(), "http://192.168.1.1/x.css")
        check("no style sheets from the home network", False)
    except styled.net.FetchError:
        check("no style sheets from the home network", True)

    odd = ["", "<", "<table><tr><td><div><td></table></div>", "<svg><use href=#a></svg>", "<select><option>", "<svg viewBox='0 0 0 0'>",
           "<div>" * 3000, "<p style='width:1e30px;height:-5px;border:9999999px solid'>x", "\0\1\2", "<style>*{display:grid;transform:scale(1e9)}",
           "<style>@import 'a.css';@import url(//;}{{{", "<ul>" * 200 + "<li>x", "&#x110000;&#0;\udcff", "<img src=blue.png width=100000 height=100000>",
           "<div style='background:repeating-linear-gradient(red,blue 0px)'>x", "<table>" * 100 + "x", "<svg width=9999999 height=9999999><rect width=1 height=1></svg>",
           "<div style='width:0;overflow-wrap:break-word'>a <span style='margin-left:5px'>"
           "<i style='display:inline-block;width:9px;height:9px'></i>never fits</span></div>"]
    for i, html in enumerate(odd):
        try:
            one = Shown(here, html)
            ok = one.p.alive
            one.p.stop()
        except Exception as exc:
            ok = False
            html += "  -> " + type(exc).__name__
        if not ok:
            check("odd page %d survives" % i, False, html[:80])
    check("odd pages tried", True)

    app = browser.Browser(True)
    app.data["javascript"] = False

    def spin(until, limit=10):
        end = time.time() + limit * SLOW
        while time.time() < end and not until():
            app.events(5)
            app.collect()
            app.draw_page()
        return until()
    app.go("about:home")
    check("the app shows it", spin(lambda: app.layout.ready and app.painter.complete(0)) and not app.plain)
    told, tell = [], styled.Painter.set_field
    styled.Painter.set_field = lambda self, f, page: told.append(f.name) or tell(self, f, page)
    page = Page("https://a.test/", """<form><input name=text value=a><input type=submit name=go title=Search value=Go><button name=b title=Menu>Go</button>
        <input type=checkbox name=c value=1 checked><input type=radio name=r value=2><input name=typed value=b></form>""", js=True)
    app.view = browser.Visit("https://a.test/")
    app.view.page = page
    next(t for t in page.targets if t.name == "typed").value = "reader's"
    app.painter.load(page, 9, True)
    check("only what the reader changed is sent again", spin(lambda: app.layout.page is page) and told == ["typed"], told)
    styled.Painter.set_field = tell
    app.painter.proc.kill()
    check("a crash falls back to the simple page", spin(lambda: app.painter is None) and app.plain and app.layout.targets)
    app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
