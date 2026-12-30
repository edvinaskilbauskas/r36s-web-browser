#!/usr/bin/env python3
"""Kept connections, files kept on the card, and the order pictures are fetched in.

Needs SDL2 and SDL2_image. Run: python3 tests/test_speed.py
"""

import http.server
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import zlib

TMP = tempfile.mkdtemp(prefix="browser-speed-")
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import cache  # noqa: E402
import engine  # noqa: E402
import net  # noqa: E402
import sdl  # noqa: E402
import styled  # noqa: E402
from page import Page  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def png(w, h):
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(b"".join(b"\0" + b"\x20\x80\x20" * w for _ in range(h)))) + part(b"IEND", b""))


PICTURE = png(20, 20)


class Server(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    asked, peers, cookies = [], [], []
    drop = False

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?")[0]
        Server.asked.append(self.path)
        Server.peers.append(self.client_address[1])
        Server.cookies.append(self.headers.get("Cookie"))
        code, body, headers = 200, b"body of " + path.encode(), {"Content-Type": "text/css"}
        if path == "/keep":
            headers["Cache-Control"] = "max-age=1000"
        elif path == "/tag":
            headers.update({"Cache-Control": "no-cache", "ETag": '"v1"'})
            if self.headers.get("If-None-Match") == '"v1"':
                code, body = 304, b""
        elif path == "/never":
            headers["Cache-Control"] = "no-store, max-age=1000"
        elif path == "/personal":
            headers.update({"Cache-Control": "max-age=1000", "Set-Cookie": "a=b"})
        elif path == "/varies":
            headers.update({"Cache-Control": "max-age=1000", "Vary": "Accept-Encoding, Cookie"})
        elif path == "/moved":
            code, headers["Location"] = 302, "/keep"
        elif path == "/missing":
            code = 404
        elif path.startswith("/pic"):
            body, headers = PICTURE, {"Content-Type": "image/png", "Cache-Control": "max-age=1000"}
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        if code != 304:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if Server.drop or path == "/hangup":    # closes without having said so
            self.close_connection = True


def connections(base):
    def get(path, data=None, cookies=True):
        with net.request(base + path, data, cookies=cookies) as resp:
            return net.read_limited(resp, 10000)
    ports = lambda: len(set(Server.peers))
    for _ in range(5):
        get("/a")
    get("/moved")
    check("one connection for many requests", ports() == 1, Server.peers)
    get("/a", cookies=False)
    check("not shared with requests without cookies", ports() == 2, Server.peers)
    Server.peers[:] = []
    try:
        get("/missing")
    except net.urllib.error.HTTPError as exc:
        with exc:
            exc.read()
    get("/a")
    check("an error page does not cost the connection", ports() == 1, Server.peers)

    get("/hangup")
    time.sleep(0.1)
    check("a connection the server closed is replaced", get("/a") == b"body of /a")
    # Closed between our look and our request: the look is made to miss it.
    get("/hangup")
    time.sleep(0.1)
    real, net.select.select = net.select.select, lambda *a: ([], [], [])
    before = len(Server.asked)
    try:
        check("closed at the last moment: asked again", get("/a") == b"body of /a" and len(Server.asked) == before + 1)
    finally:
        net.select.select = real

    before, opened = len(Server.asked), net.STATS["opened"]
    get("/a", b"order=1")
    check("a form goes out once, on a new connection", len(Server.asked) == before + 1
          and net.STATS["opened"] == opened + 1)
    with net.request(base + "/a") as resp:
        resp.read(3)                            # not to the end: useless for the next request
    check("a half read answer does not mix with the next", get("/b") == b"body of /b")
    pool = [h for h in net.OPENER.handlers if isinstance(h, net._Http)][0].pool
    results = []

    def many():
        for n in range(15):
            results.append(get("/x%d" % n) == b"body of /x%d" % n)
    threads = [threading.Thread(target=many) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check("many at once get their own answers", len(results) == 180 and all(results))
    check("few connections stay open", len(pool.free) <= pool.PER_SERVER, len(pool.free))
    pool.IDLE = -1
    opened = net.STATS["opened"]
    get("/a")
    check("old connections are not used", net.STATS["opened"] == opened + 1)
    del pool.IDLE


def certificates():
    tls = [h for h in net.OPENER.handlers if isinstance(h, net._Https)][0].tls
    check("certificates and names are checked", tls.verify_mode == net.ssl.CERT_REQUIRED and tls.check_hostname
          and bool(tls.get_ca_certs() or net.ssl.get_default_verify_paths().capath))


def files(base):
    def get(path, site="https://one.test", **more):
        return cache.get(base + path, site, "*/*", 100000, **more)[0]

    def asked(path):
        return Server.asked.count(path)
    get("/keep")
    check("off: nothing is kept", not os.path.exists(os.path.join(TMP, "cache")))
    cache.FOLDER = os.path.join(TMP, "cache")
    Server.asked[:] = []
    check("a file is fetched once", get("/keep") == get("/keep") == b"body of /keep" and asked("/keep") == 1, Server.asked)
    get("/keep", "https://two.test")
    check("other sites cannot tell that it is there", asked("/keep") == 2)
    for path in ("/never", "/personal", "/varies", "/plain"):
        get(path), get(path)
        check("not kept: " + path, asked(path) == 2, Server.asked)
    kept = net.STATS["kept"]
    check("the server is asked whether it changed", get("/tag") == get("/tag") == b"body of /tag" and asked("/tag") == 2
          and net.STATS["kept"] == kept + 1)

    def refuse(url):
        raise net.FetchError("blocked")
    try:
        get("/keep", check=refuse)
        check("address rules hold for kept files", False)
    except net.FetchError:
        check("address rules hold for kept files", True)

    path = cache._path(base + "/keep", "https://one.test")
    with open(path, "rb") as fh:
        good = fh.read()
    for name, bad in (("cut short", good[:-3]), ("zeros", b"\0" * len(good)), ("one letter", good[:-1] + b"?"), ("empty", b"")):
        with open(path, "wb") as fh:
            fh.write(bad)
        before = asked("/keep")
        check("damaged file is fetched again: " + name, get("/keep") == b"body of /keep" and asked("/keep") == before + 1)
    real, now = time.time, time.time()
    for name, moved in (("too old", now + 2000), ("clock was reset", now - 90000)):
        time.time = lambda: moved
        try:
            before = asked("/keep")
            get("/keep")
            check("asked again: " + name, asked("/keep") == before + 1)
        finally:
            time.time = real
    limits = cache.MAX_FILES
    cache.MAX_FILES = 8
    for n in range(30):
        get("/keep?%d" % n)
    left = len(os.listdir(cache.FOLDER))
    check("the oldest files make room", left <= 10, left)
    cache.MAX_FILES = limits
    with open(os.path.join(cache.FOLDER, "mine.txt"), "w") as fh:
        fh.write("x")
    cache.clear()
    check("clearing removes only its own files", os.listdir(cache.FOLDER) == ["mine.txt"])
    cache.FOLDER = os.path.join(TMP, "data.json", "no")     # cannot be made
    with open(os.path.join(TMP, "data.json"), "w") as fh:
        fh.write("{}")
    check("works on a card that cannot be written to", get("/keep") == b"body of /keep")
    cache.FOLDER = None


def pictures(base, screen):
    Server.asked[:] = []
    html = "".join("<p style='height:400px;margin:0'><img width=20 height=20 src=/pic%02d>" % n for n in range(40))
    page = Page(base + "/", html)
    painter = styled.Painter(base + "/", screen, 422, True)
    painter.load(page, 16, False)
    painter.layouts.get(timeout=20 * SLOW)

    def settle():
        count, quiet = -1, time.time()
        while time.time() - quiet < 0.5 * SLOW:
            if len(Server.asked) != count:
                count, quiet = len(Server.asked), time.time()
            time.sleep(0.02)
        return {int(p[4:]) for p in Server.asked}
    got = settle()
    check("pictures on the screen come first", {0, 1} <= got and max(got) < 8, sorted(got))
    painter.draw(0, 8000, 16000)
    got = settle()
    check("the others when the reader gets there", {20, 21} <= got and not got & set(range(9, 16)) and max(got) < 26, sorted(got))
    check("each one once", len(Server.asked) == len(set(Server.asked)))
    painter.stop()
    time.sleep(0.2)
    check("nothing keeps waiting after the page is left",
          not [t for t in threading.enumerate() if getattr(t, "_target", None) == painter.fetcher])


def compiled(base):
    """Large scripts are kept as the engine compiled them, for one site only."""
    folder, cache.FOLDER = cache.FOLDER, os.path.join(TMP, "compiled")
    texts = {}
    real, engine.Engine.source = engine.Engine.source, lambda self, url: texts[url]
    pad = "function unused%d() { return 'x'.repeat(%d); }\n"
    texts[base + "/big.js"] = "".join(pad % (n, n) for n in range(400)) + "var big = 1; document.title = 'big ' + unused7().length + unused7.toString().length;"
    texts[base + "/mod.js"] = "".join(pad % (n, n) for n in range(400)) + "import { b } from '/dep.js'; document.body.id = 'mod' + b + import.meta.url.slice(-7);"
    texts[base + "/dep.js"] = "".join(pad % (n, n) for n in range(400)) + "export const b = 5;"
    texts[base + "/bad.js"] = "syntax error here " * 1000

    def visit(site=base):
        before, titles = net.STATS["compiled"], []
        eng = engine.Engine(site + "/", """<body><script src="%s/big.js"></script><script src="%s/bad.js"></script>
            <script type=module src="%s/mod.js"></script><p>x</p></body>""" % (base, base, base))
        end = time.time() + 10 * SLOW
        while time.time() < end and not any("mod5/mod.js" in t for t in titles):
            try:
                kind, m = eng.events.get(timeout=0.1)
            except engine.queue.Empty:
                continue
            if kind == "dom":
                titles.append(m.title + " " + m.html)
        time.sleep(0.2 * SLOW)                  # what it compiled arrives
        eng.stop()
        return titles[-1][:9] if titles else "", any("mod5/mod.js" in t for t in titles), net.STATS["compiled"] - before

    try:
        first, second = visit(), visit()
        check("scripts run, and next time from their compiled form", first[0].startswith("big 7") and first[1:] == (True, 0)
              and second == (first[0], True, 3), (first, second))
        kept = cache._files()
        check("a broken script is not kept", len(kept) == 3, len(kept))
        other = visit(base.replace("127.0.0.1", "localhost"))
        check("another site does not get them", other[2] == 0, other)
        for _, _, path in kept:                 # intact for the card, nonsense for the engine
            cache._save(path, {}, zlib.compress(b"nonsense" * 50))
        third = visit()
        check("unusable copies: the source is used", third[:2] == first[:2] and third[2] == 3, third)
        for _, _, path in cache._files():
            with open(path, "r+b") as fh:
                fh.seek(-20, 2)
                fh.write(b"\0" * 20)
        check("damaged copies are not handed over", visit()[1:] == (True, 0))
        texts[base + "/big.js"] += "document.title += '!'"
        changed = visit()
        check("a changed script is compiled again", changed[1:] == (True, 2), changed)
        cache.FOLDER = None
        check("nothing is kept when that is off", visit()[1:] == (True, 0))
    finally:
        cache.FOLDER, engine.Engine.source = folder, real


def clicks():
    """A click must reach the page while all its requests are still waiting."""
    hold, got = threading.Event(), []
    eng = engine.Engine.__new__(engine.Engine)
    eng.alive, eng.jobs, eng.letters, eng.seq = True, engine.queue.Queue(), engine.queue.Queue(), 0
    eng.url = "http://a.test/"
    eng.fetch = lambda m: hold.wait(5) and {}
    eng._write = lambda message, raw=b"": got.append(message)
    for f in [eng.worker] * 4 + [eng.writer]:
        threading.Thread(target=f, daemon=True).start()
    for n in range(8):
        eng.jobs.put(("fetch", {"id": n}))
    eng.user({"t": "click"})
    time.sleep(0.2)
    check("a click does not wait for downloads", [m.get("t") for m in got] == ["click"], got)
    hold.set()
    eng.alive = False


def main():
    http.server.ThreadingHTTPServer.daemon_threads = True
    http.server.ThreadingHTTPServer.request_queue_size = 50
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    connections(base)
    certificates()
    files(base)
    compiled(base)
    clicks()
    pictures(base, sdl.Screen("test", os.path.join(styled.HERE, "fonts"), True))
    httpd.shutdown()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    try:
        result = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(result)
