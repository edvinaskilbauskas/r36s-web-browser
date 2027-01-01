#!/usr/bin/env python3
"""Embedded pages with scripts of their own, as "are you human" checks are: the reader completes one in place.

The check here is made up. The real ones belong to other companies and are not asked by tests.
"""

import http.server
import os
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
import engine  # noqa: E402
import live  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, ASKED = [], []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %s" % (detail,)), flush=True)
    if not ok:
        FAILS.append(name)


# The page: a form that can only be sent with a token.
PAGE = """<!DOCTYPE html><style>body{margin:0}#out{color:#c00000}</style><p>Prove it</p><form action=/in method=get><div id=here></div><input type=hidden name=token id=token><input type=submit value=Enter></form>
<p id=out>nothing</p><script src="%s/check/api.js"></script>"""
# What the provider gives the page: a frame in a closed shadow root, a hidden one, and messages.
API = """const from = new URL(document.currentScript.src).origin, root = here.attachShadow({mode: 'closed'}), say = [];
const add = (name, style) => { const f = document.createElement('iframe'); f.name = name; f.setAttribute('style', style); f.src = from + '/check/' + name; f.onload = () => say.push('load ' + name); root.append(f); return f; };
const box = add('box', 'width:300px;height:65px;border:0'), help = add('help', 'display:none');
let port;
addEventListener('message', e => {
  if (e.origin !== from) return say.push('stranger ' + e.origin);
  if (e.data === 'ready' && e.source === box.contentWindow) {
    const c = new MessageChannel(); port = c.port1; port.onmessage = m => { say.push('port ' + m.data.get('token') + ' ' + m.data.get('raw').length); token.value = m.data.get('token'); out.textContent = say.join(', '); };
    box.contentWindow.postMessage({hello: new Date(5), list: [1, undefined]}, from, [c.port2]);
    box.contentWindow.postMessage('not for you', 'https://elsewhere.test');
    try { box.contentWindow.document; } catch (err) { say.push(err.name); }
  }
});"""
BOX = """<!DOCTYPE html><style>body{margin:0;background:#00a000}#b{position:fixed;left:10px;top:10px;width:40px;height:40px;background:#0000c0}</style><div id=b role=button tabindex=0></div><span id=s>I am human</span><script>
const seen = []; let port;
parent.postMessage('ready', '*');
onmessage = e => { if (e.source !== parent) return; seen.push(e.origin, e.source === parent, typeof e.data === 'object' && e.data.hello instanceof Date && 1 in e.data.list, String(e.data).slice(0, 3)); port = e.ports[0]; port.onmessage = () => {}; };
b.addEventListener('click', e => {
  const r = b.getBoundingClientRect();
  if (!e.isTrusted) { s.textContent = 'not pressed by anybody'; return; }
  s.textContent = 'asking'; parent.frames['help'].postMessage([seen.join('|'), top === parent, document.referrer, innerWidth, r.left, r.top, r.width, document.cookie, location.ancestorOrigins[0], [e.clientX, e.clientY].join('x')], location.origin);
});
addEventListener('message', e => { if (e.source === parent.frames['help']) { s.textContent = 'done'; port.postMessage(new Map([['token', e.data], ['raw', new Uint8Array(3)]])); } });
document.cookie = 'follow=me'; localStorage.x = '1'; b.click();
</script>"""
HELP = """<script>onmessage = e => { if (e.origin === location.origin) fetch('/check/verify', {method: 'POST', body: JSON.stringify(e.data)}).then(r => r.text()).then(t => e.source.postMessage(t, e.origin)); }</script>"""


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.partition("?")[0]
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        ASKED.append((path, self.headers.get("Cookie"), body))
        found = {"/page": PAGE % OTHER[0], "/check/api.js": API, "/check/box": BOX, "/check/help": HELP, "/check/verify": "good-1", "/refused": PAGE.replace("api.js", "no.js") % OTHER[0],
                 "/check/no.js": API.replace("'box'", "'none'"), "/check/none": "nothing for you", "/wall": "<p>Checking you<script src=x.js></script>"}.get(path, "<p>here " + self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if path.endswith(".js") else "text/html; charset=utf-8")
        self.send_header("Set-Cookie", "k=1")
        if path == "/wall" and not WALL:
            self.send_header("cf-mitigated", "challenge")
        if path == "/check/none":
            self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(found.encode())
    do_POST = do_GET

    def log_message(self, *args):
        pass


OTHER, WALL = [], []


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    here = "http://127.0.0.1:%d" % port
    OTHER.append("http://localhost:%d" % port)          # another origin
    engine.CHECKS = live.CHECKS = r"^http://localhost:\d+/check/"
    app = browser.Browser(True)
    app.data["lively"], app.data["zoom"] = False, 16
    app.message = lambda title, text: check("no message", False, (title, text))

    def spin(until, limit=15):
        end = time.time() + limit * SLOW
        while time.time() < end and not until():
            app.events(5)
            app.collect()
            app.draw_page()
        return until()

    words = lambda: " ".join(i[1] for i in app.view.page.items if i[0] == "word")
    frame = lambda: next((inside for inside, _ in app.layout.page.live), None)
    text = lambda: frame().text if frame() else ""
    button = lambda: next((n for n, (t, _) in enumerate(app.layout.targets) if t.owner), None)
    app.go(here + "/page")
    check("the check shows in its place", spin(lambda: button() is not None and app.painter.complete(0)), app.layout.targets)
    check("a script's own click is not the reader's", spin(lambda: "not pressed by anybody" in text()), text())
    at = app.layout.targets[button()][1][0]
    raw, w = app.scr.pixels(), app.scr.w
    pixel = lambda x, y: tuple(raw[((browser.TOP + int(y)) * w + int(x)) * 3:][:3])
    check("its colors, and where it belongs", pixel(at.x + 5, at.y + 5) == (0, 0, 192) and pixel(at.x + at.w + 5, at.y + 25) == (0, 160, 0) and at.y > 20, (at.y, pixel(at.x + 5, at.y + 5)))
    if os.environ.get("SHOT"):
        with open(os.environ["SHOT"], "wb") as fh:
            fh.write(b"P6 %d %d 255\n" % (w, app.scr.h) + raw)
    spin(lambda: False, 1)
    app.pointed, app.pointer = time.time(), [at.x + 12.0, at.y + 7.0 + browser.TOP]
    app.view.focus = button()
    app.activate()
    check("the press completes it", spin(lambda: "good-1" in words()), (words(), text()))
    check("messages, ports, load, and a closed window", "SecurityError" in words() and "load box" in words() and "port good-1 3" in words() and "stranger" not in words(), words())
    asked = next(b for p, _, b in ASKED if p == "/check/verify")
    check("what the frame knows", asked.startswith('["%s|true|true|[ob",true,"%s/",300,' % (here, here)) and asked.endswith(',"follow=me","%s","22x17"]' % here), asked)
    check("sizes in it are its own", ",10,10,40," in asked, asked)
    check("nothing to follow the reader with", not any(c for p, c, _ in ASKED if p.startswith("/check/")), ASKED)
    app.view.focus = next(n for n, (t, _) in enumerate(app.layout.targets) if getattr(t, "kind", "") == "submit")
    kids = [f.kid for f in app.engine.family.frames]
    app.activate()
    check("the form goes with it", spin(lambda: app.view.url.endswith("/in?token=good-1")), app.view.url)
    check("and its processes end", len(kids) == 2 and all(k.proc.wait(5) is not None for k in kids))
    app.go(here + "/refused")
    check("one that does not come says so", spin(lambda: "does not run here" in words()), words())

    asked = []
    app.menu = lambda title, options, text="", **more: asked.append((title, options)) or 0
    for _ in range(3):
        app.go(here + "/wall")
    check("a check that comes first is a page like any other", not asked and app.view.url.endswith("/wall"), asked)
    app.go(here + "/page")
    app.go(here + "/wall")
    check("and one that was passed is forgotten", not asked, asked)
    for _ in range(3):
        app.go(here + "/wall")
    check("one that comes again and again: says that the site stays closed", len(asked) == 1 and "does not let this browser in" in asked[0][0], asked)
    app.stop_engine()
    app.stop_painter()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
