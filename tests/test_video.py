#!/usr/bin/env python3
"""Moving pictures, videos, and getting ffmpeg. Never installs anything: apt-get is a stand-in.

Needs SDL2, SDL2_image and, for the parts that play, ffmpeg. Run: python3 tests/test_video.py
or only some parts of it: links install gifs play
"""

import http.server
import os
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="browser-video-")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import net  # noqa: E402
import hls  # noqa: E402
import video  # noqa: E402
from page import film_in, Link, Page  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, FILES, ASKED = [], {}, []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def gif(w, h, colors, delay=10, loop=True):
    """One plain frame for each color."""
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 0, 0, 0)
    if loop:
        out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
    for rgb in colors:
        out += b"\x21\xf9\x04\0" + struct.pack("<H", delay) + b"\0\0" + b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0x80) + bytes(rgb) + b"\0\0\0"
        bits, have, data = 0, 0, bytearray()
        for n in range(w * h):                  # 3 bit codes, starting over before they grow
            for code in ((4, 0) if n % 2 == 0 else (0,)):
                bits |= code << have
                have += 3
                while have >= 8:
                    data.append(bits & 255)
                    bits, have = bits >> 8, have - 8
        bits |= 5 << have
        data += struct.pack("<H", bits)
        out += b"\x02" + b"".join(bytes([len(data[i:i + 255])]) + data[i:i + 255] for i in range(0, len(data), 255)) + b"\0"
    return out + b";"


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        ASKED.append((self.path, self.headers.get("Referer"), self.headers.get("Cookie")))
        ctype, body = FILES.get(self.path, ("text/plain", b""))
        at = self.headers.get("Range", "")[6:].split("-")[0]
        at = int(at) if at.isdigit() else 0
        self.send_response(404 if self.path not in FILES else 206 if at else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        if at:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (at, len(body) - 1, len(body)))
        self.send_header("Content-Length", str(len(body) - at))
        self.end_headers()
        try:
            self.wfile.write(body[at:])
        except OSError:
            pass


def serve(tls=None):
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    if tls:
        httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return "%s://127.0.0.1:%d/" % ("https" if tls else "http", httpd.server_address[1])


def at(app, x, y):
    i = (y * 640 + x) * 3
    return tuple(app.scr.pixels()[i:i + 3])


def close(a, b, by=6):
    return all(abs(x - y) <= by for x, y in zip(a, b))


def watch_page(app, seconds, look):
    """What look() gave, whenever it changed: [(value, when)]"""
    seen, end = [], time.time() + seconds * SLOW
    while time.time() < end:
        app.events(5)
        app.collect()
        app.draw_page()
        value = look()
        if not seen or seen[-1][0] != value:
            seen.append((value, time.time()))
    return seen


def moving_pictures(app, here):
    red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
    FILES["/three.gif"] = "image/gif", gif(40, 40, (red, green, blue))
    FILES["/once.gif"] = "image/gif", gif(40, 40, (red, green), loop=False)
    FILES["/three.gif?far"] = FILES["/three.gif"]
    FILES["/still.gif"] = "image/gif", gif(40, 40, (blue,))
    box = "position:absolute;width:80px;height:80px;top:%dpx;left:%dpx"
    FILES["/gifs"] = "text/html", ("""<body style="margin:0;background:#fff;height:3000px"><title>g</title><p>words
      <img src=three.gif style="%s"><div style="%s;background:#000"></div><img src=three.gif style="%s">
      <img src=once.gif style="%s"><img src=still.gif style="%s"><img src="three.gif?far" style="%s">""" % (
        box % (100, 100), box % (120, 120), box % (100, 300), box % (300, 100), box % (300, 300), box % (900, 100))).encode()
    app.data["zoom"] = 16
    app.go(here + "gifs")
    top = browser.TOP
    seen = watch_page(app, 2.5, lambda: (at(app, 105, top + 105), at(app, 305, top + 105), at(app, 150, top + 150),
                                         at(app, 105, top + 305), at(app, 305, top + 305)))
    first = [v[0] for v, _ in seen]
    order = [c for i, c in enumerate(first) if c in (red, green, blue) and (not i or first[i - 1] != c)]
    check("GIF pictures move, in order", len(order) > 9 and all((red, green, blue).index(b) == ((red, green, blue).index(a) + 1) % 3
                                                                 for a, b in zip(order, order[1:])), order)
    check("the same picture twice moves twice", all(v[0] == v[1] for v, _ in seen[-8:]), seen[-3:])
    check("what lies over it stays over it", all(v[2] == (0, 0, 0) for v, _ in seen[-8:]), seen[-3:])
    check("one that plays once stops at its last frame", seen[-1][0][3] == green, seen[-1])
    check("one with a single frame stays", seen[-1][0][4] == blue, seen[-1])
    p = app.painter
    far = [m for m in p.movies.values() if m[3]]
    check("out of sight: not painted", len(p.frames) == 2 and len(far) <= 1, (p.frames, p.movies))
    app.scroll_to(800)
    seen = watch_page(app, 1.5, lambda: at(app, 105, top + 105))
    check("moves once it is in sight", len({v for v, _ in seen} & {red, green, blue}) == 3, seen)
    app.data["motion"] = False
    FILES["/gifs?"] = FILES["/gifs"]
    app.go(here + "gifs?")
    seen = watch_page(app, 1.2, lambda: at(app, 105, top + 105))
    check("can be turned off", seen[-1][0] == red and not app.painter.movies, seen)
    app.data["motion"] = True
    FILES["/scripted"] = "text/html", b"""<title>s</title><p>words</p><div id=a></div><script>
      const v = document.createElement('video'), s = document.createElement('source');
      s.src = 'made.mp4'; s.type = 'video/mp4'; v.appendChild(s); document.getElementById('a').appendChild(v);</script>"""
    app.data["javascript"] = True
    app.go(here + "scripted")
    found = lambda: [t.url for t, _ in app.layout.targets if isinstance(t, Link) and t.video]
    end = time.time() + 8 * SLOW
    while time.time() < end and not found():
        watch_page(app, 0.1, lambda: 0)
    check("a video that a script made can be played", found() == [here + "made.mp4"], found())
    app.data["javascript"] = False


def links():
    def urls(html, **more):
        page = Page("https://a.test/b/", html, **more)
        return [(t.url, t.video) for t in page.targets if isinstance(t, Link)], page
    got, page = urls("""<video width=300 poster='p.jpg?a=1&amp;b=2' controls><source src="v.webm" type="video/webm">
        <source src='/v.mp4?x=1&amp;y=2' type='video/mp4'>No <a href=old>video</a></video><a href=next>n</a>""")
    check("a video becomes a link that plays", got == [("https://a.test/v.mp4?x=1&y=2", True), ("https://a.test/b/next", False)], got)
    check("with its picture", 'src="p.jpg?a=1&amp;b=2"' in page.styled_html() and "Play video" in page.styled_html())
    check("not without a file", urls("<video src=blob:https://a.test/1></video><video></video>")[0] == [])
    check("nor for other kinds of address", urls("<video src='file:///etc/passwd'></video><video src='javascript:x'></video>")[0] == [])
    odd = urls('<video src="a.mp4&quot; onclick=&quot;x" class="&quot;><script>"></video>')[1].styled_html()
    check("nothing breaks out of it", "<script" not in odd and 'onclick="' not in odd, odd)
    ours = '<!DOCTYPE html><html><body><video src="m.mp4" data-jsid="7" autoplay=""><p>no</p></video></body></html>'
    check("the same from scripts", urls(ours, js=True)[0] == [("https://a.test/b/m.mp4", True)], urls(ours, js=True)[0])
    began = time.time()
    Page("https://a.test/", "<video " * 20000 + "<video src=a>" * 3000)
    film_in(Page("https://a.test/", ""), "<meta property=og:video " * 12000)
    check("odd pages do not take long", time.time() - began < 5 * SLOW, time.time() - began)


def players():
    """Pages that other pages embed, to show a film."""
    film = lambda source: film_in(Page("https://a.test/embed/1", source), source)
    check("a player's page names its film", film("""<meta content='/a.mp4?x=1&amp;y=2' property="og:video"><div id=player>""") == "https://a.test/a.mp4?x=1&y=2")
    check("or is little else", film("<title>x</title><video><source src=/b.mp4></video>") == "https://a.test/b.mp4")
    check("not another player", film('<meta property="og:video:url" content="https://b.test/embed/1">') is None)
    check("nor a page with a film in it", film("<video src=/b.mp4></video><p>" + "word " * 60) is None)
    check("nor other kinds of address", film('<meta property="og:video" content="file:///x.mp4">') is None)


def commands():
    args = video.source("https://a.test/v.mp4", "https://user:pw@b.test/secret?q=1")
    check("certificates are checked", args[args.index("-tls_verify") + 1] == "1" and "-ca_file" in args)
    check("the page's address is not told", args[args.index("-referer") + 1] == "https://b.test/", args)
    for bad in ("file:///etc/passwd", "concat:/etc/passwd", "https://a.test/\r\nX: 1", "/etc/passwd", "pipe:0"):
        try:
            video.source(bad, "")
            check("refused: %r" % bad, False)
        except ValueError:
            check("refused: %r" % bad, True)


def installing():
    """apt-get and sudo are scripts here, in a PATH that has nothing else to install with."""
    folder = os.path.join(TMP, "bin")
    os.makedirs(folder)
    for tool in ("env", "sh", "sleep", "touch", "kill", "true", "cat", "chmod"):
        os.symlink(shutil.which(tool), os.path.join(folder, tool))
    log = os.path.join(TMP, "apt.log")

    def script(name, text):
        with open(os.path.join(folder, name), "w") as fh:
            fh.write("#!/bin/sh\n" + text)
        os.chmod(os.path.join(folder, name), 0o755)
    script("sudo", '[ "$1" = -n ] || exit 9\nshift\nexec "$@"\n')

    def apt(plan="Inst libavcodec59 (7:5.1 Debian)\nInst ffmpeg (7:5.1 Debian)", get="exit 0", code=0):
        script("apt-get", """echo "$*" >> %s
case " $* " in
*" update "*) exit 100;;
*" -s "*) echo '%s'; exit %d;;
*" -d "*) %s;;
*) echo '#!/bin/sh' > %s/ffmpeg; chmod 755 %s/ffmpeg;;
esac
""" % (log, plan, code, get, folder, folder))

    def attempt(cancelled=lambda: False):
        open(log, "w").close()
        said = []
        try:
            video.install(said.append, cancelled)
            result = "installed"
        except (video.CannotInstall, net.Cancelled) as exc:
            result = type(exc).__name__ + " " + str(exc)
        with open(log) as fh:
            return result, fh.read(), said
    old, os.environ["PATH"] = os.environ["PATH"], folder
    override = os.environ.pop("BROWSER_FFMPEG", None)
    usage = shutil.disk_usage
    try:
        check("no ffmpeg here yet", video.ffmpeg() is None)
        apt(plan="Inst libsdl2-2.0-0 [2.0.10] (2.26 Debian)\nInst ffmpeg (5.1 Debian)")
        got = attempt()
        check("does not replace parts of the system", "replace" in got[0] and " -d " not in got[1] and not video.ffmpeg(), got)
        apt(plan="Remv something [1.0]")
        check("does not remove any", "replace" in attempt()[0])
        apt(code=100)
        check("says when there is no such package", "do not offer" in attempt()[0])
        apt(get="exit 100")
        check("says when the download fails", "download failed" in attempt()[0])
        shutil.disk_usage = lambda path: type("U", (), {"free": 10 << 20})
        got = attempt()
        check("needs some room", "300 MB" in got[0] and not got[1], got)
        shutil.disk_usage = usage
        apt(get="exec sleep 30")
        began = time.time()
        got = attempt(lambda: time.time() > began + 1)
        check("can be stopped while downloading", got[0].startswith("Cancelled") and time.time() - began < 8 and not video.ffmpeg(), got)
        script("sudo", "exit 1\n")
        check("says when it may not", "does not let" in attempt()[0])
        script("sudo", '[ "$1" = -n ] || exit 9\nshift\nexec "$@"\n')
        apt()
        got = attempt()
        check("installs", got[0] == "installed" and video.ffmpeg() == os.path.join(folder, "ffmpeg") and
              all("--no-remove" in line for line in got[1].splitlines()[1:]), got)
    finally:
        shutil.disk_usage = usage
        os.environ["PATH"] = old
        if override:
            os.environ["BROWSER_FFMPEG"] = override


def make(name, *args):
    path = os.path.join(TMP, name)
    subprocess.check_call(["ffmpeg", "-loglevel", "error", "-y"] + list(args) + [path])
    with open(path, "rb") as fh:
        return fh.read()


def streams(here, play, steady):
    """Videos in pieces: in one file, with the sound apart, and what we refuse."""
    whole = os.path.join(TMP, "v.mp4")
    folder = os.path.join(TMP, "hls")
    os.makedirs(folder)
    cut = ["-c", "copy", "-hls_time", "1", "-hls_list_size", "0"]
    for args in (["-i", whole, "-bsf:v", "h264_mp4toannexb"] + cut + ["all.m3u8"],
                 ["-i", whole, "-map", "0:v"] + cut + ["-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "v0.mp4", "v.m3u8"],
                 ["-i", whole, "-map", "0:a"] + cut + ["-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "a0.mp4", "a.m3u8"]):
        subprocess.check_call(["ffmpeg", "-loglevel", "error", "-y"] + args, cwd=folder)
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), "rb") as fh:
            FILES["/" + name] = "video/x", fh.read()
    FILES["/main.m3u8"] = "video/x", b"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="s",NAME="en",DEFAULT=YES,URI="a.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=9000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="s"
huge.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x240,CODECS="avc1.640028,mp4a.40.2",AUDIO="s"
v.m3u8
"""
    for name in ("all.m3u8", "main.m3u8"):
        got, messages, took = play(here + name)
        check("a stream: " + name, steady(got) and not messages and 5 < took < 9 * SLOW, (got, messages, took))
    check("in the size for this screen", not any("huge" in p for p, _, _ in ASKED))
    got, _, _ = play(here + "all.m3u8", [(0.5, "right"), (1.4, "left"), (3, "b")])
    check("jumps in a stream", [n for n, _ in got] == ["red", "blue", "red"], got)
    FILES["/locked.m3u8"] = "video/x", b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k"\n#EXTINF:1,\nall0.ts\n#EXT-X-ENDLIST\n'
    _, messages, _ = play(here + "locked.m3u8")
    check("a protected one: a message", len(messages) == 1 and "protected" in messages[0], messages)
    try:
        hls.Stream("https://site.test/v.m3u8", "https://site.test/").get("http://192.168.1.1/x.ts", 100)
        check("a stream may not reach into the home network", False)
    except net.FetchError as exc:
        check("a stream may not reach into the home network", "home network" in str(exc), exc)
    # Live: three pieces at a time, and the list moves on.
    pieces = sorted((n for n in FILES if n.startswith("/all") and n.endswith(".ts")), key=lambda n: int(n[4:-3]))
    now = [0]

    def load(url, cancelled=None):
        now[0] = min(now[0] + 1, len(pieces) - 2)
        text = "#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXT-X-MEDIA-SEQUENCE:%d\n" % now[0]
        return text + "".join("#EXTINF:1,\n%s\n" % p for p in pieces[now[0]:now[0] + 3]) + ("#EXT-X-ENDLIST" if now[0] == len(pieces) - 2 else ""), here
    track = hls.Track(here, load)
    track.read()
    stream, (r, w), asked = hls.Stream(here, here), os.pipe(), []
    stream.piece = lambda item, head, cancelled: asked.append(item[1]) or b"x"
    stream.feed(track, 0, w, lambda: True)
    with os.fdopen(r, "rb") as pipe:
        count = len(pipe.read())
    check("a live one goes on, piece by piece", count == len(asked) == len(set(asked)) == len(pieces) - 1, (count, asked))


def playing(app, here):
    # Red for two seconds, then green, then blue.
    colors = ["-f", "lavfi", "-i", "color=red:s=320x240:r=20:d=2[a];color=lime:s=320x240:r=20:d=2[b];color=blue:s=320x240:r=20:d=2[c];[a][b][c]concat=n=3"]
    codec = ["-c:v", "libx264", "-g", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    FILES["/v.mp4"] = "video/mp4", make("v.mp4", *colors + ["-f", "lavfi", "-i", "sine=d=6"] + codec)
    FILES["/quiet.mp4"] = "video/mp4", make("quiet.mp4", *colors + codec)
    FILES["/bad.mp4"] = "video/mp4", b"\0\0\0\x20ftypisom" + os.urandom(5000)
    FILES["/page"] = "text/html", b"<body><title>v</title><p>words</p><video src=v.mp4 width=300></video>"
    real, keys, seen = app.events, [], []

    def play(url, plan=()):
        """Watch it, pressing keys at given times. [(color in the middle, seconds)], message"""
        plan, messages = list(plan), []
        del seen[:]
        app.events = lambda wait=30: real(wait) + ([plan.pop(0)[1]] if plan and seen and time.time() - seen[0][1] > plan[0][0] else [])
        usual, show, app.message = app.message, app.scr.show, lambda title, text: messages.append(text)

        def look():
            c = at(app, 320, 200)
            name = next((n for n, v in (("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255))) if close(c, v, 40)), None)
            if name and (not seen or seen[-1][0] != name):
                seen.append((name, time.time()))
            show()
        app.scr.show = look
        try:
            app.watch(url)
        finally:
            app.events = real
            del app.scr.show
            app.message = usual
        return [(n, t - seen[0][1]) for n, t in seen], messages, time.time() - (seen[0][1] if seen else 0)

    def steady(got):
        return [n for n, _ in got] == ["red", "green", "blue"] and all(abs(t - w) < 0.6 * SLOW for (_, t), w in zip(got, (0, 2, 4)))
    app.go(here + "page")
    ready = watch_page(app, 1.5, lambda: app.layout.ready)[-1][0]
    app.view.focus = next((n for n, (t, _) in enumerate(app.layout.targets) if t.video), None) if ready else None
    check("the page has something to press", app.view.focus is not None)
    asked, app.watch = [], asked_watch(app)
    app.activate()
    check("pressing it plays", app.watch.urls == [here + "v.mp4"], app.watch.urls)
    del app.watch
    for name in ("v.mp4", "quiet.mp4"):
        got, messages, took = play(here + name)
        check("plays at its own pace: " + name, steady(got) and not messages and 5 < took < 8 * SLOW, (got, messages, took))
    check("cookies stay out of it", all(c is None for p, _, c in ASKED if p.endswith(".mp4")))
    got, _, took = play(here + "v.mp4", [(1, "a"), (3, "a"), (5.5, "b")])     # green is due at 4, blue at 6
    check("pause and back", [n for n, _ in got] == ["red", "green"] and 3.4 < got[1][1] < 4.6 * SLOW and took < 6.5 * SLOW, (got, took))
    got, _, took = play(here + "v.mp4", [(0.5, "right"), (1.4, "left"), (3, "b")])
    check("jumps", [n for n, _ in got] == ["red", "blue", "red"], got)
    streams(here, play, steady)
    _, messages, _ = play(here + "bad.mp4")
    check("a broken file: a message", len(messages) == 1 and "cannot play" in messages[0], messages)
    _, messages, _ = play(here + "none.mp4")
    check("a missing file: a message", len(messages) == 1, messages)
    left = subprocess.run(["pgrep", "-P", str(os.getpid()), "ffmpeg"], stdout=subprocess.PIPE).stdout
    check("no ffmpeg stays behind", not left, left)

    # A certificate nobody vouches for.
    pem = os.path.join(TMP, "own.pem")
    if shutil.which("openssl"):
        subprocess.check_call(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=127.0.0.1",
                               "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", pem + ".key", "-out", pem], stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(pem, pem + ".key")
        safe = serve(tls)
        got, messages, _ = play(safe + "v.mp4")
        check("unknown certificates are refused", not got and len(messages) == 1, (got, messages))
        known, video.CERTIFICATES = video.CERTIFICATES, pem
        got, messages, _ = play(safe + "v.mp4", [(0.3, "b")])
        check("known ones are not", [n for n, _ in got] == ["red"] and not messages, (got, messages))
        video.CERTIFICATES = known


def smooth():
    """The speaker takes its sound in large pieces; no picture may be left out because of that. With a made-up speaker and clock."""
    class Made:
        fed = 0
    real = {n: getattr(video.sdl, n) for n in ("QueuedAudio", "PauseAudio", "QueueAudio")}
    clock, usual = [1000.0], video.time
    player = video.Player.__new__(video.Player)
    player.speaker, player.paused, player.waiting, player.silent, player.sounding = 1, False, False, False, True
    player.decoder, player.next, player.place, player.ticked = Made(), None, 0.0, clock[0]
    player.decoder.start, player.decoder.sound = 0.0, video.queue.Queue()
    player.fed = 10 * video.SECOND
    began, piece = clock[0], 2048 * 4

    def queued(_):
        return player.fed - min(player.fed, int((clock[0] - began) * video.SECOND) // piece * piece)
    video.sdl.QueuedAudio, video.sdl.PauseAudio, video.sdl.QueueAudio = queued, lambda *a: None, lambda *a: None
    video.time = type("Clock", (), {"time": staticmethod(lambda: clock[0])})
    places = []
    try:
        for _ in range(200):
            clock[0] += 0.016
            player.tick()
            places.append(player.place)
        player.paused, stood = True, player.place
        began += 1.0                    # the speaker takes nothing meanwhile
        for _ in range(50):
            clock[0] += 0.016
            player.tick()
        check("the time stands still in a pause", player.place == stood, (stood, player.place))
    finally:
        video.time = usual
        for name, value in real.items():
            setattr(video.sdl, name, value)
    steps = [b - a for a, b in zip(places, places[1:])]
    check("the time of a film goes on evenly", 0 <= min(steps) and max(steps) < 1 / 30.0, (min(steps), max(steps)))
    check("and stays with the sound", all(abs(p - 0.016 * (n + 1)) < 0.06 for n, p in enumerate(places)), places[-1])


def asked_watch(app):
    def watch(url):
        watch.urls.append(url)
    watch.urls = []
    return watch


def main():
    parts = sys.argv[1:] or ["links", "install", "gifs", "play"]
    here = serve()
    if "links" in parts:
        links()
        commands()
        smooth()
    if "install" in parts:
        installing()
    if "gifs" in parts or "play" in parts:
        app = browser.Browser(True)
        app.data.update(javascript=False, cache=False)
        app.message = lambda title, text: check("no message", False, (title, text))
        if "gifs" in parts:
            moving_pictures(app, here)
        if "play" in parts and shutil.which("ffmpeg"):
            playing(app, here)
        elif "play" in parts:
            print("SKIP  playing: no ffmpeg here")
        app.stop_painter()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
