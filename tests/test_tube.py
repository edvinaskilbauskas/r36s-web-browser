#!/usr/bin/env python3
"""YouTube, without asking YouTube: a stand-in for yt-dlp, and films made here. Run: python3 tests/test_tube.py"""

import hashlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

TMP = tempfile.mkdtemp(prefix="browser-tube-")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", BROWSER_ROMS=TMP, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402
import net  # noqa: E402
import tube  # noqa: E402
import video  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, FILES = [], {}
FILM = "abcdefghijk"

FAKE = '''
import time
class YoutubeDL:
    def __init__(self, options): self.options = options
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def extract_info(self, what, download, process):
        assert download is False and process == bool(self.options["noplaylist"] is False) and self.options["cachedir"] is False
        if "slow" in what: time.sleep(60)
        if "robot" in what: raise Exception("\\x1b[0;31mERROR:\\x1b[0m [youtube] abcdefghijk: Sign in to confirm you\\u2019re not a bot. Use --cookies")
        if "broken" in what: raise Exception("ERROR: [youtube] abcdefghijk: Unable to extract something; please report this issue")
        n = self.options["playlistend"]
        if what.startswith("ytsearch") or "/videos" in what:
            return {"title": "Some <b>Channel</b> - Videos", "entries": [{"id": "film%07d" % i, "title": "Film <%d>" % i, "channel": "Me & you", "duration": 61 + i,
                    "view_count": 1234567} for i in range(n)] + [{"id": "UCchannel", "title": "A channel"}, None]}
        return {"id": what[-11:], "title": "A film", "duration": 3, "formats": [{"format_id": "18", "url": "https://x.test/18", "vcodec": "avc1", "acodec": "mp4a", "height": 360, "available_at": time.time() + 1}]}
'''


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        body = FILES.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")


def addresses():
    y = "https://www.youtube.com/"
    want = {y: ("home", ""), "https://m.youtube.com/watch?v=" + FILM + "&t=3": ("film", FILM), "https://youtu.be/%s?si=x" % FILM: ("film", FILM),
            y + "shorts/" + FILM: ("film", FILM), "https://www.youtube-nocookie.com/embed/" + FILM: ("film", FILM), y + "watch?v=../../etc": None,
            y + "results?search_query=a+b": ("search", "a b"), y + "@me": ("list", y + "@me/videos"), y + "@me/videos?films=40": ("list", y + "@me/videos"),
            y + "channel/UC1/about": ("list", y + "channel/UC1/videos"), y + "playlist?list=PL1&x=2": ("list", y + "playlist?list=PL1"),
            "https://youtube.com.evil.test/watch?v=" + FILM: None, "https://notyoutube.com/": None, "ftp://youtube.com/": None, y + "t/terms": None,
            "https://accounts.google.com/": None, "about:home": None}
    got = {u: tube.wants(u) for u in want}
    check("which addresses are ours", got == want, [u for u in want if got[u] != want[u]])
    check("how many films", [tube.how_many(y + "results?films=" + n) for n in ("40", "9999", "-1", "x")] == [40, 60, 20, 20])


def choices():
    def f(number, picture, sound, height=None, protocol=None, **more):
        return dict({"format_id": number, "url": "https://x.test/" + number, "vcodec": picture, "acodec": sound, "height": height, "protocol": protocol}, **more)
    many = [f("134", "avc1.4d", "none", 360, fps=30), f("135", "avc1.4d", "none", 480), f("133", "avc1.4d", "none", 240), f("243", "vp9", "none", 360),
            f("139", "none", "mp4a.40.5", tbr=48), f("140", "none", "mp4a.40.2", tbr=129), f("140-drc", "none", "mp4a.40.2", tbr=130),
            f("140-de", "none", "mp4a.40.2", tbr=131, language_preference=-1), f("140-en", "none", "mp4a.40.2", tbr=129, language_preference=10), f("251", "none", "opus", tbr=130)]
    film = tube.Film({"title": "T", "duration": 9, "formats": many})
    check("the best picture for this screen, and the sound it was made with", (film.url[-3:], film.sound[-6:], film.rate, film.length) == ("134", "140-en", 30.0, 9.0), vars(film))
    film = tube.Film({"formats": [f("18", "avc1.42", "mp4a.40.2", 360), f("251", "none", "opus")]})
    check("both in one", (film.url[-2:], film.sound) == ("18", None))

    def fails(info):
        try:
            tube.Film(info)
        except net.FetchError as exc:
            return str(exc)
    piece = f("230", "avc1.4d", "none", 360, "m3u8_native", manifest_url="https://x.test/all.m3u8", fps=30)
    film = tube.Film({"duration": 9, "formats": many + [piece]})
    check("in pieces, if there are any", (film.url, film.sound, film.rate, film.length) == ("https://x.test/all.m3u8", None, 30.0, 9.0), vars(film))
    check("live", tube.Film({"duration": 9, "live_status": "is_live", "formats": [piece]}).length == 0)
    check("nothing that plays", "no form" in fails({"formats": [f("1", "avc1", "mp4a", 360, has_drm=True), f("2", "avc1", "mp4a", 360, url="file:///etc/passwd")]}))


def getting(app, base):
    helper = app.tube
    blob = io.BytesIO()
    blob.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(blob, "a") as z:
        z.writestr("yt_dlp/__init__.py", FAKE)
        z.writestr("yt_dlp/extractor/other.py", "x = 1\n")
    FILES["/dl/yt-dlp"] = blob.getvalue()
    FILES["/api"] = json.dumps({"assets": [{"name": n, "browser_download_url": base + "/dl/" + n} for n in ("yt-dlp", "SHA2-256SUMS")]}).encode()
    FILES["/dl/SHA2-256SUMS"] = b"0" * 64 + b"  yt-dlp\n"
    tube.API, tube.TRUSTED, tube.OLDEST = base + "/api", base + "/dl/", (3, 7)
    asked, said, answer = [], [], [1]
    app.menu = lambda title, options, *_, **__: asked.append(title) or answer[0]
    app.message = lambda title, text: said.append(text)
    app.go("https://www.youtube.com/results?search_query=cats")
    check("it asks first", asked == ["YouTube"] and not helper.ready() and app.view.url == "about:home" and not said, (asked, said))
    answer[0] = 0
    app.go("https://www.youtube.com/results?search_query=cats")
    check("a damaged download is refused", not helper.ready() and "damaged" in said[-1] and os.listdir(helper.folder) == [], said)
    FILES["/dl/SHA2-256SUMS"] = ("%s  yt-dlp\n%s  yt-dlp.exe\n" % (hashlib.sha256(FILES["/dl/yt-dlp"]).hexdigest(), "1" * 64)).encode()
    tube.TRUSTED = "https://github.com/"
    app.go("https://www.youtube.com/results?search_query=cats")
    check("and one from somewhere else", not helper.ready() and "not found" in said[-1], said)
    tube.TRUSTED = base + "/dl/"
    app.go("https://www.youtube.com/results?search_query=cats")
    names = zipfile.ZipFile(helper.path).namelist() if helper.ready() else said
    check("then it is there, compiled", names == ["yt_dlp/__init__.pyc", "yt_dlp/extractor/other.py"], names)


def pages(app):
    y, said = "https://www.youtube.com/", []
    app.message = lambda title, text: said.append(text)
    links = lambda: [t.url for t in app.view.page.targets if getattr(t, "url", None)]      # noqa: E731
    words = lambda: " ".join(i[1] for i in app.view.page.items if i[0] == "word")       # noqa: E731
    check("a search", app.view.url == y + "results?search_query=cats" and links()[0] == y + "watch?v=film0000000" and len(links()) == 21, links())
    check("what it says", "Film <0>" in words() and "Me & you" in words() and "1.2M views" in words() and "1:01" in words(), words()[:300])
    check("it looks like our pages", app.ours() and app.size() >= browser.OWN_ZOOM and app.engine is None)
    app.go(links()[-1])
    check("more of them", len(links()) == 41 and "films=60" in links()[-1], links()[-1])
    app.go(y + "@me")
    check("a channel", app.view.page.title == "Some <b>Channel</b>" and "Some <b>Channel</b>" in words() and len(links()) == 21, app.view.page.title)
    app.back()
    check("back", len(links()) == 41 and not said, said)
    here = app.view
    app.go(y + "results?search_query=robot")
    check("a robot check is not got around", "person" in said[-1] and app.view is here, said)
    check("what went wrong, without its code words", str(tube.Refused("ERROR: [youtube] abcdefghijk: Private video. Sign in if you may")) == "Private video")
    fetched, app.get_tube = [], lambda: fetched.append(1) or True
    app.go(y + "results?search_query=broken")
    check("a new helper is not fetched again", not fetched and "changed something" in said[-1], said)
    os.utime(app.tube.path, (time.time() - 9 * 86400,) * 2)
    app.go(y + "results?search_query=broken")
    check("an old one is, once", fetched == [1], fetched)
    del app.get_tube
    film = app.tube.film(FILM)
    check("it waits until YouTube opens the film", film.url == "https://x.test/18" and film.opens - 0.1 <= time.time() < film.opens + 5 * SLOW, film.opens - time.time())
    real, began = app.events, time.time()
    app.events = lambda wait=30: real(wait) + (["b"] if time.time() - began > 1 else [])
    app.go(y + "results?search_query=slow")
    app.events = real
    check("B ends the wait", app.view is here and time.time() - began < 10 * SLOW)


def play(app, base):
    if not video.ffmpeg():
        print("no ffmpeg: skipped")
        return
    made = [os.path.join(TMP, n) for n in ("p.mp4", "s.m4a")]
    quiet = [video.ffmpeg(), "-loglevel", "error", "-y"]
    subprocess.check_call(quiet + ["-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=3", "-c:v", "mpeg4", "-movflags", "+faststart", made[0]])
    subprocess.check_call(quiet + ["-f", "lavfi", "-i", "sine=duration=3", "-c:a", "aac", "-movflags", "+faststart", made[1]])
    for name, path in zip(("/p.mp4", "/s.m4a"), made):
        with open(path, "rb") as fh:
            FILES[name] = fh.read()

    class Film:
        title, length, rate, lines, url, sound = "A film", 3.0, 25.0, 360, base + "/p.mp4", base + "/s.m4a"
    seen, said, real, Player = [], [], app.tube.film, video.Player

    class Watched(Player):
        def run(self):
            seen.append(self)
            Player.run(self)
            self.heard = self.fed
    video.Player, app.message = Watched, lambda title, text: said.append(text)
    app.tube.film = lambda number, cancelled: Film
    private, browser.engine.private = browser.engine.private, lambda url: False
    here = app.view
    app.go("https://youtu.be/" + FILM)
    video.Player, app.tube.film, browser.engine.private = Player, real, private
    check("a film plays, with sound from another address", len(seen) == 1 and seen[0].shown > 10 and seen[0].heard > video.SECOND and not said, (said, seen and vars(seen[0])))
    check("and the list is still there", app.view is here)
    app.go("https://www.youtube.com/")
    check("the start of YouTube lists it", [t.url for t in app.view.page.targets if getattr(t, "url", None)] == ["https://www.youtube.com/watch?v=" + FILM])


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    tube.STILLS = base + "/still/"
    addresses()
    choices()
    app = browser.Browser(True)
    app.data["updates"] = app.data["lively"] = False
    app.go("about:home")
    getting(app, base)
    pages(app)
    play(app, base)
    app.stop_painter()
    app.stop_engine()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
