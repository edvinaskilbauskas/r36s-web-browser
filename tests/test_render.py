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


def woff(ttf):
    """The same font as a WOFF file."""
    count = struct.unpack(">H", ttf[4:6])[0]
    at, heads, body = 44 + 20 * count, b"", b""
    for i in range(count):
        tag, total, start, size = struct.unpack(">4sIII", ttf[12 + 16 * i:28 + 16 * i])
        raw = ttf[start:start + size]
        packed = min(zlib.compress(raw), raw, key=len)
        heads += struct.pack(">4sIIII", tag, at + len(body), len(packed), size, total)
        body += packed + bytes(-len(packed) % 4)
    return struct.pack(">4s4sIHHIHHIIIII", b"wOFF", ttf[:4], at + len(body), count, 0, len(ttf), 1, 0, 0, 0, 0, 0, 0) + heads + body


def woff2(ttf):
    """The same font as a WOFF2 file, in Brotli's form for what does not get smaller."""
    def base128(n):
        out = [n & 127]
        while n > 127:
            n >>= 7
            out.insert(0, n & 127 | 128)
        return bytes(out)
    count = struct.unpack(">H", ttf[4:6])[0]
    heads, body = b"", b""
    for i in range(count):
        tag, _, start, size = struct.unpack(">4sIII", ttf[12 + 16 * i:28 + 16 * i])
        heads += bytes([63 | (0xc0 if tag in (b"glyf", b"loca") else 0)]) + tag + base128(size)
        body += ttf[start:start + size]
    # Window of 16 MB, one piece with five digits of length, stored as it is, then the end.
    assert 1 << 16 < len(body) <= 1 << 20
    bits = 0xf | 0 << 4 | 1 << 5 | (len(body) - 1) << 7 | 1 << 27
    packed = struct.pack("<I", bits) + body + b"\x03"
    pad = bytes(-(48 + len(heads) + len(packed)) % 4)
    size = 48 + len(heads) + len(packed + pad)
    return struct.pack(">4s4sIHHIIHHIIIII", b"wOF2", ttf[:4], size, count, 0, len(ttf), len(packed), 1, 0, 0, 0, 0, 0, 0) + heads + packed + pad


FETCHED = []


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        FETCHED.append(self.path)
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
    'all': '#t{background:red;border:9px solid red}#t{all:unset;display:block;height:30px;background:green}',
    'placeholder of old': '#t::-webkit-input-placeholder,#t{background:green}',
    'unknown webkit part': '#t{background:green}#t::-webkit-inner-spin-button{background:red}',
    'container': 'body{width:300px;container-type:inline-size}#t{background:red}@container (min-width:250px) and (max-width:350px){#t{background:green}}',
    'container no': 'body{width:300px;container-type:inline-size}#t{background:green}@container (width > 400px){#t{background:red}}',
    'container inline': 'body{width:300px;container:side / inline-size}@container side (200px < inline-size <= 300px){#t{background:green}}',
    'container name no': 'body{container:side / inline-size}#t{background:green}@container other (width > 1px){#t{background:red}}',
    'container far': 'html{width:500px;container:page/inline-size}body{width:200px;container:in/inline-size}@container page (width=500px){@container in (width=200px){#t{background:green}}}',
    'container none': '#t{background:green}@container (width > 1px){#t{background:red}}',
    'container height': 'body{container-type:inline-size}#t{background:green}@container (height > 0px){#t{background:red}}',
    'container size': 'body{height:90px;container-type:size}@container (height:90px) and (orientation:landscape){#t{background:green}}',
    'container not': 'body{width:300px;container-type:inline-size}@container not (width > 400px){#t{background:green}}',
    'container unknown': 'body{container-type:inline-size}#t{background:green}@container style(--x: 1){#t{background:red}}',
    'container nested': 'body{width:300px;container-type:inline-size}#t{background:red;@container (width<=300px){background:green}}',
    'container var': 'body{width:300px;container-type:inline-size}#t{background:var(--c,red)}@container (width<=300px){#t{--c:green}}',
    'container media': 'body{width:300px;container-type:inline-size}@media (width>400px){@container (width<400px){#t{background:green}}}',
    'cqw': 'body{width:200px;container-type:inline-size;background:red}#t{width:100cqw;height:20cqi;background:green}',
    'cqw calc': 'body{width:50px;container-type:inline-size;background:green}#t{background:red;width:calc(20cqw - 10px)}',
    'scope': '@scope (body){#t{background:green}}',
    'scope no': '#t{background:green}@scope (.no){#t{background:red}}',
    'scope to': '#t{background:green}@scope (html) to (body){#t{background:red}}',
    'scope root': '@scope (#t){:scope{background:green}}',
    'scope child': '@scope (body){> #t{background:green}}',
    'scope and': '@scope (body){& #t{background:green}}',
    'scope nested': '@scope (body){div{&#t{background:green}}}',
    'scope head': '#t{background:green}@scope{#t{background:red}}',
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
    'empty': '#t:empty{background:green}',
    'dir': '#t:dir(ltr){background:green}',
    'defined': '#t:defined{background:green}',
    'sin': '#t{width:0;width:calc(100px*sin(90deg));background:green}',
    'pow': '#t{width:0;width:calc(pow(10,2)*1px);background:green}',
    'sqrt': '#t{width:0;width:calc(sqrt(10000)*1px);background:green}',
    'abs': '#t{width:0;width:abs(-100px);background:green}',
    'sign': '#t{width:0;width:calc(sign(5px)*100px);background:green}',
    'mod': '#t{width:0;width:mod(300px,200px);background:green}',
    'hypot': '#t{width:0;width:hypot(60px,80px);background:green}',
    'hwb': '#t{background:hwb(120 0% 49.8%)}',
    'relative calc': '#t{background:rgb(from rgb(0 28 0) r calc(g + 100) b)}',
    'gradient 2pos': '#t{background:linear-gradient(90deg,green 0 80%,red 80% 100%)}',
    'image-set': '#t{background:image-set(linear-gradient(green,green) 1x)}',
    'mix-blend': 'body{background:green}#t{background:white;mix-blend-mode:multiply}',
    'clip path()': 'body{background:green}#t{background:red;clip-path:path("M90 0H100V10H90Z")}',
    'clip shape xywh': 'body{background:green}#t{background:red;clip-path:xywh(80px 0 10px 10px)}',
    'clip rect': 'body{background:green}#t{background:red;clip-path:rect(0 100px 10px 80px)}',
    '@media resolution': '@media (resolution>=1dppx){#t{background:green}}',
    '@media update': '@media (update:slow) or (update:fast){#t{background:green}}',
    '@media dynamic': '@media (dynamic-range:standard){#t{background:green}}',
    'cos zero': '#t{width:0;width:calc(100px*cos(0));background:green}',
    'round up': '#t{width:0;width:round(up,91px,10px);background:green}',
    'rem fn': '#t{width:0;width:rem(250px,150px);background:green}',
    'hwb none': '#t{background:hwb(120deg 0% 49.8% / 1)}',
    'required kept': '#t:not(:required){background:green}',
    'invalid kept': '#t,.x:invalid{background:green}',
    'rtl no': '#t{background:green}#t:dir(rtl){background:red}',
    'gamut': '@media (color-gamut:srgb){#t{background:green}}',
    'res no': '#t{background:green}@media (min-resolution:2dppx){#t{background:red}}',
    'imgset type': '#t{background:image-set("a.avif" type("image/avif"),linear-gradient(green,green) 1x)}',
    'screen': 'body{background:green}#t{background:black;mix-blend-mode:screen}',
    'difference': 'body{background:green}#t{background:black;mix-blend-mode:difference}',
    '@media calc': '#t{background:red}@media (min-width:calc(100px + 200px)){#t{background:green}}',
    '@media calc no': '#t{background:green}@media (max-width:calc(100px + 20px)){#t{background:red}}',
    'clip path hole': 'body{background:green}#t{background:red;clip-path:path(evenodd,"M0 0H100V40H0ZM5 5H60V35H5Z")}',
}

SPRITE = """<svg xmlns="http://www.w3.org/2000/svg"><symbol id="box" viewBox="0 0 10 10"><rect width="10" height="10"/></symbol></svg>"""
FILES["/sprite.svg"] = ("image/svg+xml", SPRITE.encode())
FILES["/parts.svg"] = ("image/svg+xml", b"""<svg xmlns="http://www.w3.org/2000/svg"><symbol id="box" viewBox="0 0 10 10"><rect width="10" height="10" fill="green"/></symbol>
<symbol id="whole" viewBox="0 0 10 10"><use href="#box" width="10" height="10"/></symbol></svg>""")
FILES["/deep/v.css"] = ("text/css", b":root{--pic:url(dot.png)}")
FILES["/deep/dot.png"] = ("image/png", png(8, 8, (0, 128, 0)))
# Each page is green at (20, 20) of a white page without margins, and red where something is not in its place.
GREEN = {
    "svg use": "<svg style='display:none'><symbol id=a viewBox='0 0 9 9'><rect width=9 height=9 /></symbol></svg><svg width=40 height=40 style='fill:green'><use href=#a /></svg>",
    "svg use elsewhere": "<svg width=40 height=40 fill=green><use href='sprite.svg#box' /></svg>",
    "svg style": "<svg width=40 height=40><style>.x{fill:green}</style><rect class=x width=40 height=40 /></svg>",
    "svg page style": "<style>.p path{fill:green}</style><svg class=p width=40 height=40><path d='M0 0H40V40H0Z'/></svg>",
    "svg currentColor": "<svg width=40 height=40 style='color:green;stroke:currentColor;stroke-width:40'><path d='M0 20H40'/></svg>",
    "svg mask": "<svg width=40 height=40><mask id=m><rect width=40 height=30 fill=#fff /></mask><rect width=40 height=40 fill=green /><rect y=30 width=40 height=40 fill=red mask='url(#m)'/><rect y=15 width=40 height=9 fill=green mask='url(#m)'/></svg>",
    "svg clip": "<svg width=40 height=40><clipPath id=k><rect width=10 height=40 /></clipPath><rect width=40 height=40 fill=green /><rect width=40 height=40 fill=red clip-path='url(#k)'/></svg>",
    "svg size in em": "<svg style='font-size:20px' width=2em height=2em viewBox='0 0 9 9'><rect width=9 height=9 fill=green /></svg>",
    "letter-spacing": "<div style='font:10px/40px monospace;letter-spacing:12px;float:left;overflow:hidden;background:green'>aa</div>",
    "word-spacing": "<div style='font:10px/40px monospace;word-spacing:30px;float:left;background:green'>a a</div>",
    "flow-root": "<div style='display:flow-root;background:green'><div style='float:left;height:40px'></div></div>",
    "flow-root beside a float": "<div style='float:left;width:15px;height:40px;background:red'></div><div style='display:flow-root'><div style='margin-left:-0px;height:40px;background:green'></div></div>",
    "margins of an empty block": "<div style='height:1px'></div><div style='margin:16px 0'></div><div style='margin:16px 0'></div><div style='height:9px;background:green'></div>",
    "spaces are no item": "<div style='display:flex;white-space:pre;width:80px;justify-content:space-between'>   <b style='width:40px;height:40px;background:green'></b>   </div>",
    "max-width in a row": "<div style='display:flex'><div><b style='display:block;width:300px;max-width:10px;height:40px'></b></div><b style='width:40px;height:40px;background:green'></b></div>",
    "address in a variable": "<link rel=stylesheet href=deep/v.css><div style='background:var(--pic);height:40px'></div>",
    "z-index calc": "<style>div{position:absolute;width:40px;height:40px}</style><div style='z-index:calc(1 + 2);background:green'></div><div style='z-index:2;background:red'></div>",
    "order calc": "<div style='display:flex'><b style='width:40px;height:40px;background:red'></b><b style='order:calc(-1 * 1);width:40px;height:40px;background:green'></b></div>",
    "main is a block": "<main style='height:40px;background:green'></main>",
    "only sideways is cut off": "<div style='height:10px;overflow-x:hidden'><div style='height:40px;background:green'></div></div>",
    "sums in a color": "<div style='height:40px;background:hsl(calc(100 + 20) 100% calc(20% + 5%))'></div>",
    "sums in rgb": "<div style='height:40px;background:rgb(0 calc(64 * 2) 0)'></div>",
    "background from the right": "<div style='width:80px;height:40px;background:linear-gradient(green,green) right 30px top 0/40px 40px no-repeat'></div>",
    "round corner of the parent": "<body style='background:green'><div style='border-top-left-radius:100px'><div style='width:100px;height:100px;background:red;border-radius:inherit'></div></div>",
    "round corner at the start": "<body style='background:green'><div style='width:100px;height:100px;background:red;border-start-start-radius:100px'></div>",
    "field with its edges": "<div style='display:flex'><input style='box-sizing:border-box;width:15px;height:40px;margin:0;padding:0 5px;border:0;flex:none;background:red'>"
                            "<b style='width:40px;height:40px;background:green'></b></div>",
    "lines of code that may break": "<pre style='margin:0;font:10px/15px monospace;word-break:break-all'>a\n<b style='background:green'>a&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;a</b></pre>",
    "float in a menu": "<ul style='display:flex;margin:0;padding:0;list-style:none'><li style='background:green'><b style='float:left;width:40px;height:40px'></b></li></ul>",
    "menu beside the screen": "<style>#x{height:40px;background:green}@media(min-width:700px){#x{background:red}}</style><div style='position:fixed;right:0;top:0;width:300px;"
                              "height:100%;transform:translate(100%)'>menu</div><div id=x></div>",
    "clip to nothing": "<body style='background:green'><b style='position:absolute;width:40px;height:40px;clip:rect(0 0 0 0);background:red'></b>",
    "svg use within a file": "<svg width=40 height=40><use href='parts.svg#whole' /></svg>",
}


class Shown:
    """A page, laid out at one screen pixel per CSS pixel, and its first strip."""

    def __init__(self, url, html, zoom=16, height=480, dark=False, motion=True):
        self.page = Page(url, html)
        self.p = styled.Painter(url, Scr, 422, True, motion, dark=dark)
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


def comes_in(here):
    """What fades or slides in once, and what a changed class moves."""
    page = """<style>body{margin:0}div{position:absolute;left:0;width:100px;height:40px;background:red}@keyframes in{from{transform:translateX(300px);opacity:0}}
        #far{top:3000px;animation:in 9s both}#one{animation:in 1s linear both}#two{top:50px;transition:transform 1s linear}#two.on{transform:translateX(300px)}</style>
        <div id=one></div><div id=two class="%s"></div><div id=far></div>"""

    def film(p, seconds):
        """Where the red parts were in each picture that came."""
        seen, end = [], time.time() + seconds * SLOW
        while time.time() < end:
            p.newest()
            try:
                number, _, _, parts = p.fresh_frames.get(timeout=0.05)
            except styled.queue.Empty:
                continue
            for x, y, w, h, pixels in parts:
                row = [x + i for i in range(w) if pixels[(h // 2 * w + i) * 4 + 2] > 200 > 150 > pixels[(h // 2 * w + i) * 4]]
                if row:
                    seen.append((y, row[0]))
        return seen
    one = Shown(here, page % "", height=96)
    first = one.at(50, 20)
    seen = [x for y, x in film(one.p, 1.5) if y < 40]
    check("a part slides in once", first == (255, 255, 255) and len(seen) > 4 and seen == sorted(seen, reverse=True) and seen[-1] < 60 < seen[0], (first, seen))
    one.p.send(b"T", struct.pack("<iii", 0, 640, 96))
    one.pixels = one.p.painted.get(timeout=15 * SLOW)[4]
    check("and then belongs to the page", one.at(50, 20) == (255, 0, 0) and not film(one.p, 0.3), one.at(50, 20))
    one.p.load(Page(here, page % "on"), 16, False)
    film(one.p, 0.3)
    one.p.send(b"T", struct.pack("<iii", 0, 640, 96))
    seen = film(one.p, 1.5)
    check("a changed class moves it there, and nothing else again", len(seen) > 4 and {y for y, x in seen} <= {48, 49, 50} and
          seen == sorted(seen) and seen[0][1] < 200 < seen[-1][1], seen)
    one.p.stop()
    # Where it rests is itself a moved place, as with windows in the middle of the screen.
    one = Shown(here, "<style>body{margin:0}div{width:100px;height:40px;background:red;transform:translateX(200px);animation:in .5s both}@keyframes in{from{opacity:0}}</style><div></div>", height=96)
    seen = film(one.p, 1)
    one.p.send(b"T", struct.pack("<iii", 0, 640, 96))
    one.pixels = one.p.painted.get(timeout=15 * SLOW)[4]
    check("a moved part that fades in stays there", seen and {x for y, x in seen} == {200} and one.at(250, 20) == (255, 0, 0) != one.at(50, 20), (seen, one.at(250, 20)))
    one.p.stop()
    one = Shown(here, page % "", height=96, motion=False)
    check("or is there at once, if nothing may move", one.at(50, 20) == (255, 0, 0) and not film(one.p, 0.3), one.at(50, 20))
    one.p.stop()


def scopes(here):
    css = "body{margin:0}i{display:block;width:100px;height:40px;background:#00f}"
    own = ":where([data-scope~='1']){&{padding-top:40px;display:block}&:is([b]) i{background:#0f0}i{background:#f00}slot>:is(i){background:#ff0}}"
    s = Shown(here, "<html><head><style>%s</style></head><body><div data-scope='1 2'><style>%s</style><i></i><slot><i></i></slot></div><i></i>"
              "</body></html>" % (css, own), height=200)
    got = [s.at(20, y) for y in (20, 60, 100, 140)]
    s.p.stop()
    check("styles of a component hold inside it only", got[1:] == [(255, 0, 0), (255, 255, 0), (0, 0, 255)], got)


def fonts(here):
    with open(os.path.join(styled.HERE, "fonts", "LiberationMono-Regular.ttf"), "rb") as fh:
        mono = fh.read()
    for name, raw in (("m.ttf", mono), ("m.woff", woff(mono)), ("m.woff2", woff2(mono)), ("bad.woff2", woff2(mono)[:5000]),
                      ("big.ttf", mono + bytes(700000))):
        FILES["/" + name] = "font/x", raw
    css = "@font-face{font-family:'My  Font';src:local(Nothing),url(m.%s)%s} body{font:20px My Font,sans-serif}"

    def width(style, text="iiiiiiiiii", **more):
        s = Shown(here, "<html><head><style>%s</style></head><body><a href=/x>%s</a></body></html>" % (style, text), **more)
        s.p.stop()
        return s.rect(lambda t: True).w
    narrow, wide = width("body{font:20px sans-serif}"), width("body{font:20px monospace}")
    check("two fonts to tell apart", wide > narrow * 2, (narrow, wide))
    for kind in ("ttf", "woff", "woff2"):
        got = width(css % (kind, ""))
        check("a site's font: " + kind, close([got], [wide], 1), got)
    got = width("@font-face{font-family:My\\ 7 Font;src:url(m.ttf)}body{font:20px 'My 7 Font',sans-serif}")
    check("a name as minified files write it", close([got], [wide], 1), got)
    del FETCHED[:]
    styled.FONTS.items.clear()
    got = width("@font-face{font-family:F;src:url(none1);unicode-range:U+0400-04FF,U+1C8?}@font-face{font-family:F;src:url(m.woff2);unicode-range:U+0-FF, U+131}"
                "@font-face{font-family:F;font-weight:700;src:url(none2)}body{font:20px F,sans-serif}")
    asked = {f for f in FETCHED if f.startswith(("/none", "/m."))}
    check("only the files that the page needs", close([got], [wide], 1) and asked == {"/m.woff2"}, (got, asked))
    for name in ("bad.woff2", "big.ttf", "missing.woff2"):
        got = width("@font-face{font-family:F;src:url(%s)}body{font:20px F,sans-serif}" % name)
        check("falls back: " + name, close([got], [narrow], 1), got)
    keep = styled.Painter.__init__.__defaults__
    styled.Painter.__init__.__defaults__ = (True, False, False, None)
    del FETCHED[:]
    check("can be turned off", close([width(css % ("ttf", ""))], [narrow], 1) and "/m.ttf" not in FETCHED, FETCHED)
    styled.Painter.__init__.__defaults__ = keep


def many_pictures(here):
    """Pictures are kept as large as they are shown, and only near the reader."""
    colors = [(40 + 5 * n, 200 - 4 * n, (n * 37) % 256) for n in range(40)]
    for n, rgb in enumerate(colors):
        FILES["/many%d.png" % n] = "image/png", png(900, 800, rgb)
    row = [(b"\0\0\0" if x // 2 % 2 else b"\xff\xff\xff") for x in range(800)]
    head = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    FILES["/fine.png"] = "image/png", b"\x89PNG\r\n\x1a\n" + head(b"IHDR", struct.pack(">IIBBBBB", 800, 40, 8, 2, 0, 0, 0)) + head(b"IDAT", zlib.compress((b"\0" + b"".join(row)) * 40)) + head(b"IEND", b"")
    one = Shown(here, "<style>body{margin:0}img{display:block;width:600px;height:500px}</style>" + "".join("<img src=many%d.png>" % n for n in range(40)))
    p, wrong, most = one.p, [], 0

    def color(y):
        """What a strip there shows in the end."""
        got, end, want, epoch = None, time.time() + 8 * SLOW, colors[y // 500], -1
        p.draw(0, y, 20000)                     # the reader is there now
        while time.time() < end and not (got and close(got, want)):
            if epoch != p.epoch:
                epoch = p.epoch
                p.send(b"T", struct.pack("<iii", y, 640, 40))
            while not p.painted.empty():
                _, top, w, h, pixels = p.painted.get()
                if top == y and h == 40:
                    got = tuple(pixels[(20 * w + 300) * 4 + k] for k in (2, 1, 0))
            p.newest()
            time.sleep(0.005)
        return got
    for at in list(range(0, 40, 3)) + [39, 20, 1, 0]:
        got = color(at * 500 + 200)
        if not got or not close(got, colors[at]):
            wrong.append((at, got, colors[at]))
        with open("/proc/%d/statm" % p.proc.pid) as fh:
            most = max(most, int(fh.read().split()[1]) * 4096 >> 20)
    check("pictures of a long page all show", not wrong, wrong)
    check("without all of them in memory", most < 75, "%d MB" % most)     # 46 MB of pixels as shown, 110 as they came
    p.stop()

    one = Shown(here, "<style>body{margin:0}img{display:block;height:40px}</style><img src=fine.png style='width:200px'><img src=fine.png style='width:640px;height:32px;object-fit:none'><div style='width:640px;height:40px;background:url(fine.png)'></div>")
    end, stripes = time.time() + 8 * SLOW, set()
    while time.time() < end and len(stripes) < 2:
        one.p.send(b"T", struct.pack("<iii", 0, 640, 480))
        one.pixels = one.p.painted.get(timeout=10 * SLOW)[4]
        stripes = {one.at(x, 90)[0] for x in range(100, 140)}
        one.p.newest()
        time.sleep(0.05)
    check("a picture shown small and large is sharp where it is large", {0, 255} <= stripes, stripes)
    one.p.stop()

    # Each is at the top too, but not to be seen there: such ones went out and came back without end.
    one = Shown(here, "<style>body{margin:0}img{display:block;width:600px;height:500px}</style><div style='width:0;height:0;overflow:hidden'>%s</div><div style='height:9000px'></div>%s" % (
        2 * ("".join("<img src=many%d.png>" % n for n in range(30)),)))
    sent, send = [], one.p.send
    one.p.send = lambda kind, body: (kind == b"I" and sent.append(time.time()), send(kind, body))
    end = time.time() + 3 * SLOW
    while time.time() < end:
        send(b"T", struct.pack("<iii", 0, 640, 40))
        one.p.newest()
        time.sleep(0.05)
    check("no picture is sent again and again", len(sent) <= 40 and not [t for t in sent if t > end - 1], len(sent))
    one.p.stop()


def where_rules_hold(here):
    """@container and @scope around more than one box."""
    card = "<div class=card><p class=x></p><div class=content><p class=x></p>%s</div></div>"
    s = Shown(here, """<html><head><style>body{margin:0} .x{height:20px;margin:0;background:#f00} .card{container-type:inline-size}
      @scope (.card) to (.content) { .x { background: #0f0 } }
      @container (width < 200px) { .x { height: 10px } } .narrow { width: 150px }
      .late .c { width: 100px; container-type: inline-size } .in { height: 20px; background: #00f; width: 50cqw }
      @container (width < 120px) { .in { background: #ff0 } .in::before { content: "x" } }</style></head><body>
      %s<div class=narrow>%s</div><p class=x></p><div class=late><div class=c><div class=in></div></div></div>
      <div><style>@scope { b { display: block; height: 20px; background: #f0f } }</style><b></b></div><b>out</b></body></html>""" % (card % card % "", card % ""))
    colors = [s.at(5, y) for y in (10, 30, 50, 70)]
    check("scopes in scopes: up to the limit of the nearest", colors == [(0, 255, 0), (255, 0, 0), (0, 255, 0), (255, 0, 0)], colors)
    colors = [s.at(5, y) for y in (85, 95, 110)]
    check("smaller boxes in a small container", colors == [(0, 255, 0), (255, 0, 0), (255, 0, 0)] and s.at(5, 119) == (255, 0, 0), colors)
    check("a container finds its size before what is in it", s.at(45, 125) == (255, 255, 0) and s.at(55, 125) == (255, 255, 255), (s.at(45, 125), s.at(55, 125)))
    check("a scope without a root is where the <style> is", s.at(300, 150) == (255, 0, 255) and s.at(300, 170) == (255, 255, 255), (s.at(300, 150), s.at(300, 170)))
    s.p.stop()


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
    shell = Shown(here, """<html><head><style>html{overflow:hidden} body{margin:0;background:#102030}
      #main{position:absolute;top:40px;left:0;right:0;bottom:60px;overflow:auto} .row{height:100px}
      #foot{position:fixed;left:0;right:0;bottom:0;height:60px;background:#f00}</style></head><body>
      <div id=main>%s<a href="/in">in</a><div id=foot></div></div></body></html>""" % ("<div class=row></div>" * 9), height=1200)
    inside = [t.url for t, _ in shell.layout.targets if isinstance(t, Link)]
    check("its links can be chosen", inside == [here + "in"], inside)
    ends = shell.layout.height
    check("page with its own scrolling area: background everywhere", all(shell.at(300, y) == (16, 32, 48) for y in range(5, 930, 25)),
          [shell.at(300, y) for y in range(5, 930, 100)])
    check("and what is fixed to the bottom comes last", 1000 <= ends <= 1030 and shell.at(300, int(ends) - 10) == (255, 0, 0), ends)
    shell.p.stop()
    bar = """<style>body{margin:0}#bar{position:fixed;left:0;width:200px;bottom:0;background:#fff}.list{overflow-y:auto}.list div{height:30px;background:#f00}
      input{position:absolute;left:300px;top:20px;appearance:none;background:none;width:100px;height:20px;margin:0;border:0;padding:0;color:#f00}</style><input type=range min=0 max=10 value=10>
      <div id=bar><div style="%s"><div class=list style="%s">%s<a href="/last">last</a></div></div><div style="height:40px;background:#00f"></div></div>"""
    held = Shown(here, "<body style='background:#000'>" + bar % ("height:100px;overflow:hidden;display:flex;flex-direction:column", "flex:1;min-height:0", "<div></div>" * 6), height=422)
    total = int(held.layout.height)
    check("a list in a player at the bottom ends above its buttons", held.at(100, 20) != (255, 0, 0) and [held.at(100, y) for y in (total - 60, total - 20)] == [(255, 0, 0), (0, 0, 255)]
          and not any(isinstance(t, Link) for t, _ in held.layout.targets), (total, [held.at(100, y) for y in range(5, min(total, 420), 20)]))
    check("a slider has a knob and no words", held.at(392, 30) == (255, 255, 255) and not any(held.at(x, y) == (255, 0, 0) for x in range(300, 380, 2) for y in range(20, 40, 2)), held.at(392, 30))
    held.p.stop()
    held = Shown(here, bar % ("", "max-height:100px", "<div></div>" * 6), height=422)
    check("... but a banner with its button in there shows all of it", any(isinstance(t, Link) for t, _ in held.layout.targets), held.layout.height)
    held.p.stop()
    shell = Shown(here, """<html><head><style>body{margin:0;background:#102030} .row{height:100px}
      #main{position:absolute;top:0;left:0;right:0;bottom:0;display:flex;flex-direction:column;overflow:hidden}
      #in{flex:1 1 auto;overflow:auto} #few{height:50px;overflow:hidden}</style></head><body>
      <div id=main><div id=few>%s</div><div id=in>%s<div class=row style="background:#0f0"></div></div></div></body></html>"""
                  % ("<div class=row></div>" * 9, "<div class=row></div>" * 8), height=1000)
    check("a scrolling area in a box that hides the rest shows whole", 948 <= shell.layout.height <= 952
          and shell.at(300, 900) == (0, 255, 0), (shell.layout.height, shell.at(300, 900)))
    shell.p.stop()
    table = Shown("http://127.0.0.1:1/", "<html><head><style>body{margin:0} a{background:#f00;color:#f00}</style></head><body><table>"
                  "<caption>Name</caption>%s</table></body></html>" % ("<tr><td><a href='/row'>row</a></td></tr>" * 8))
    middles = [boxes[0].y + boxes[0].h / 2 for t, boxes in table.layout.targets if isinstance(t, Link)]
    check("links in a table with a caption are where they are drawn", len(middles) == 8 and all(
        close(table.at(12, int(y)), (255, 0, 0)) and table.at(12, int(y) + 11) != (255, 0, 0) for y in middles), middles)
    table.p.stop()
    page = ("<html><head><style>body{margin:0;background:#fff}#a,#b{width:100px;height:40px}#b{background:light-dark(#f00,#0f0)}"
            "@media (prefers-color-scheme:dark){body{background:#102030}}</style></head><body><div id=a></div><div id=b></div></body></html>")
    seen = []
    for dark in (False, True):
        one = Shown("http://127.0.0.1:1/", page, height=96, dark=dark)
        seen.append((one.at(20, 20), one.at(20, 60)))
        one.p.stop()
    check("dark colors, for those who want them", seen == [((255, 255, 255), (255, 0, 0)), ((16, 32, 48), (0, 255, 0))], seen)
    button = Shown(here, "<html><body style='margin:0;background:#102030'><form><input type=image src=blue.png width=40 height=20 "
                         "style='display:block'></form></body></html>")
    check("picture buttons have the size they ask for", close(button.at(20, 10), (0, 0, 220)) and button.at(60, 10) == (16, 32, 48)
          and button.at(20, 30) == (16, 32, 48), (button.at(20, 10), button.at(60, 10), button.at(20, 30)))
    button.p.stop()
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
              status.get("NoNewPrivs", "1").strip() == "1" and status["Seccomp"].strip() == "2", status.get("Seccomp"))
        check("no more files or processes", "Max open files            3 " in limits
              and "Max processes             0 " in limits, limits)
    s.p.stop()
    def green(rule):
        one = Shown("http://127.0.0.1:1/", "<html><head><style>body{margin:0}#t{width:100px;height:40px}</style><style>%s</style></head>"
                    "<body><div id=t></div></body></html>" % rule, height=96)
        seen = one.at(20, 20)
        one.p.stop()
        return close(seen, (0, 128, 0), 3)
    where_rules_hold(here)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        missing = [name for name, ok in zip(MODERN, pool.map(green, MODERN.values())) if not ok]
    check("modern CSS (%d rules)" % len(MODERN), not missing, missing)

    def looks_green(name):
        one = Shown(here, "<!DOCTYPE html><style>body{margin:0}</style>" + GREEN[name], height=96)
        seen = one.at(20, 20)
        one.p.stop()
        return close(seen, (0, 128, 0), 3)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        missing = [name for name, ok in zip(GREEN, pool.map(looks_green, GREEN)) if not ok]
    check("pictures and places (%d pages)" % len(GREEN), not missing, missing)
    comes_in(here)

    # Places on a page with 100 x 40 boxes, and what color is there.
    page = """<style>body{margin:0;font:bold 40px/40px sans-serif}div{position:absolute;width:100px;height:40px;overflow:hidden}
        @keyframes in{from{opacity:0;transform:translateX(-90px)}to{opacity:1;transform:none}}@keyframes red{to{background:red}}
        @keyframes turn{to{transform:rotate(360deg)}}</style>
        <div style="left:0;background:linear-gradient(90deg,red,blue);-webkit-background-clip:text;-webkit-text-fill-color:transparent">HHHHH</div>
        <div style="left:100px;background:red;opacity:0;animation:in 1s forwards"></div><div style="left:200px;animation:red 1s both"></div>
        <div style="left:300px;background:red;filter:grayscale(1)"></div><div style="left:400px;background:red;filter:invert(1)"></div>
        <div style="left:500px;background:red;clip-path:circle(20px)"></div>
        <div style="top:50px;background:red"></div><div style="top:50px;backdrop-filter:invert(1)"></div>
        <div style="top:50px;left:100px;background:red;clip-path:polygon(0 0,50% 0,50% 100%,0 100%)"></div>
        <div style="top:50px;left:200px;font-size:10px;line-height:20px;display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;height:auto;background:red">a b c d e f g h i j k l m n o p q r s t u v w</div>
        <div style="top:50px;left:300px"><progress value=50 max=100 style="display:block;width:100px;height:40px;accent-color:red"></progress></div>
        <div style="top:50px;left:400px;overflow:visible"><canvas data-drawn width=100 height=40><svg width="100" height="40" viewBox="0 0 100 40"><path d="M0 0H50V40H0Z" fill="red"/></svg></canvas></div>
        <div style="top:50px;left:500px;width:40px"><svg width="40" height="40"><text x="0" y="36" font-size="50" font-weight="700" fill="red">H</text></svg></div>
        <div style="top:100px;left:10px;width:40px;background:red;transform:rotate(90deg);transform-origin:0 100%"></div>
        <div style="top:200px;left:50px;width:40px;background:red;animation:turn 1s linear infinite"></div>
        <div style="top:200px;left:150px;width:40px;background:red;animation:turn 1s linear 2"></div>"""
    one = Shown("http://127.0.0.1:1/", page, motion=False)
    white, red = (255, 255, 255), (255, 0, 0)
    letters = [one.at(x, 20) for x in range(100)]
    want = {"letters": any(r > 180 and b < 80 for r, g, b in letters[:30]) and any(b > 180 and r < 80 for r, g, b in letters[70:]) and one.at(50, 1) == white,
            "end of an animation": close(one.at(150, 20), red), "end color": close(one.at(250, 20), red),
            "gray": one.at(350, 20)[0] == one.at(350, 20)[1] < 200, "inverted": close(one.at(450, 20), (0, 255, 255)),
            "circle": close(one.at(550, 20), red) and one.at(520, 20) == white == one.at(505, 5), "inverted behind": close(one.at(50, 70), (0, 255, 255)),
            "polygon": close(one.at(120, 70), red) and one.at(170, 70) == white, "one line": close(one.at(201, 51), red) and one.at(201, 75) == white,
            "progress": one.at(310, 70) != one.at(390, 70), "canvas": close(one.at(420, 70), red) and one.at(480, 70) == white,
            "text in a drawing": any(close(one.at(x, 70), red) for x in range(500, 540)), "turned": close(one.at(30, 150), red) and one.at(30, 120) == white}
    check("newer CSS", all(want.values()), [k for k, v in want.items() if not v])
    one.p.stop()
    one = Shown("http://127.0.0.1:1/", page)
    check("what keeps turning is told", len(one.p.movers) == 1, one.p.movers)
    one.p.stop()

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
           "<div style='background:repeating-linear-gradient(red,blue 0px)'>x",
           "<div style='filter:blur(1e9px) hue-rotate(x) drop-shadow(1e9px -1e9px 1e9px) saturate(-1e30);backdrop-filter:blur(99999px);width:1e6px;height:1e6px'>x",
           "<div style='clip-path:polygon(0 0,nan% 1e30px,,);width:9px;height:9px'>x</div><div style='clip-path:circle(1e30px at -1e30px 0)'>y</div><div style='clip-path:inset(200%)'>z",
           "<style>@keyframes a{from{transform:scale(1e9) rotate(1e30deg)}200%{}to{opacity:nan}}@keyframes b{}@keyframes{}}</style>"
           "<div style='animation:a 0s infinite'>x</div><div style='animation:a 1e30s -1e30s infinite alternate'>x</div><div style='animation:b 1s infinite,none,a'>y",
           "<div style='transform:rotate(45deg);width:1e7px;height:1e7px;background:red'>x</div><div style='transform:matrix(0,0,0,0,0,0)'>y</div>",
           "<div style='display:-webkit-box;-webkit-line-clamp:-5'>a<br>b</div><div style='-webkit-line-clamp:99999999999;display:-webkit-box'>a</div>",
           "<progress max=0 value=nan></progress><meter min=5 max=1 value=1e30></meter><input type=range min=9 max=9>", "<canvas data-drawn><canvas><svg></canvas>",
           "<svg width=9 height=9><g id=a><use href=#b /></g><g id=b><use href=#a /><use href=#b /></g><use href='#a' /></svg>",
           "<svg width=9 height=9><mask id=m mask='url(#m)'><rect mask='url(#m)' width=1e30 height=nan /></mask><rect width=9 height=9 mask='url(#m)' fill='url(#p)'/>"
           "<pattern id=p width=1e-9 height=1e-9><rect fill='url(#p)' width=9 height=9 /></pattern></svg>",
           "<svg width=1e9em height=-5vw viewBox='nan 0 1e-30 1e30'>" + "<g transform='scale(1e9)' opacity=.5>" * 2000 + "<path d='M0 0L1e30 nan'/></svg>",
           "<svg width=9 height=9><style>" + "g " * 3000 + "{fill:red}*{}}{</style><g class=' ' style='fill:url('><circle r=1e30 stroke=red stroke-dasharray='1e-30 0'/></g></svg>",
           "<p style='letter-spacing:1e30px;word-spacing:-1e30em'>a b c</p><div style='letter-spacing:nanpx;z-index:calc(1/0);order:calc(1e99)'>x</div>",
           "<style>@keyframes a{from{opacity:0}}*{animation:a 1e30s 3;transition:all 1e30s,,x 5}#b{animation:a 1s 1e30;transition:opacity -5s}</style><i id=b>x</i>y",
           "<svg viewBox='0 0 9 9'><text>&#x110000;<tspan font-size=1e30>x</text></svg><svg width=9 height=9><text transform='matrix(1' x=1e30>y",
           "<div style='background:linear-gradient(red,blue);background-clip:text;width:1e6px;height:1e6px;color:transparent'>x", "<table>" * 100 + "x", "<svg width=9999999 height=9999999><rect width=1 height=1></svg>",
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
    scopes(here)
    fonts(here)
    many_pictures(here)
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
