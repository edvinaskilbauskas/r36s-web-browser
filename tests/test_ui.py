#!/usr/bin/env python3
"""Drives the real app with real SDL gamepad events on an invisible screen.

Needs SDL2, SDL2_ttf and SDL2_image. Run: python3 tests/test_ui.py [--simple]
"""

import http.server
import io
import os
import struct
import sys
import tempfile
import threading
import time
import zipfile

TMP = tempfile.mkdtemp(prefix="browser-ui-")
ROMS = os.path.join(TMP, "roms")
for d in ("gb", "nes", "psx", "ports"):
    os.makedirs(os.path.join(ROMS, d))
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS,
                  BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import sdl  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))      # e.g. 5 under emulation
BUTTONS = {"a": 0, "b": 1, "x": 2, "y": 3, "select": 4, "start": 6, "l1": 9, "r1": 10,
           "up": 11, "down": 12, "left": 13, "right": 14}
blob = io.BytesIO()
with zipfile.ZipFile(blob, "w") as z:
    z.writestr("homebrew.nes", b"NES\x1a")


class Server(http.server.BaseHTTPRequestHandler):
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
        elif self.path == "/pack.zip":
            body = blob.getvalue()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def push(kind, tail):
    raw = struct.pack("<IIi", kind, 0, 0) + tail
    sdl.PushEvent(raw.ljust(128, b"\0"))


def main(styled):
    print("--- %s pages" % ("styled" if styled else "simple"))
    httpd = http.server.HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % httpd.server_address[1]
    app = browser.Browser(True)
    fails = []
    script = []
    real_get = app.inp.get

    def get(wait=0):
        """One scripted press per poll, but only once nothing is loading."""
        if script and not busy():
            key = script.pop(0)
            if isinstance(key, tuple):
                push(0x303, key[1].encode())
            else:
                push(0x651, struct.pack("<BB", BUTTONS[key], 1))
                push(0x652, struct.pack("<BB", BUTTONS[key], 0))
        return real_get(1)
    app.inp.get = get
    def busy():
        """A page or file is being fetched (the app's own worker threads do not count)."""
        p = app.painter
        return app.waiting or app.engine and not app.engine.events.empty() or p and p.alive and (p.sent or app.queued or not p.layouts.empty()) or any(getattr(t, "loading", False) for t in threading.enumerate())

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
    # Download, into nes (guessed from the contents), Unpack, OK
    play("down", "a", "a", "a", "a", "a")
    check("zip is unpacked into the right folder", os.listdir(ROMS + "/nes") == ["homebrew.nes"],
          os.listdir(ROMS + "/nes"))
    check("the zip is gone afterwards", os.listdir(ROMS + "/downloads") == [])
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
    play("start", "down", "down", "down", "a")
    check("bookmark saved", any(b[1] == base for b in app.load_data()["bookmarks"]))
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
    push(0x650, struct.pack("<BBBBh", 3, 0, 0, 0, 30000))
    real_get(1)
    check("right stick", app.inp.stick > 0.8, app.inp.stick)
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
