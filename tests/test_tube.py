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
import hls  # noqa: E402
import net  # noqa: E402
import tube  # noqa: E402
import video  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS, FILES = [], {}
FILM = "abcdefghijk"

FAKE = '''
import os, time
class YoutubeDL:
    def __init__(self, options): self.options = self.params = options
    def extract_info(self, what, download, process):
        assert download is False and process == bool(self.options["noplaylist"] is False) and self.options["cachedir"] is False
        if "slow" in what: time.sleep(60)
        if "gone" in what: os._exit(3)
        if "/shorts" in what: raise Exception("ERROR: [youtube:tab] @me: This channel does not have a shorts tab")
        short = self.options["extractor_args"]["youtubetab"]["skip"] == ["webpage"]
        if "whole" in what and short: raise Exception("ERROR: [youtube:tab] x: Only with the website")
        assert ("/search?" in what or "whole" in what) != short or what[-11:] == "abcdefghijk" or "broken" in what
        if "robot" in what: raise Exception("\\x1b[0;31mERROR:\\x1b[0m [youtube] abcdefghijk: Sign in to confirm you\\u2019re not a bot. Use --cookies")
        if "broken" in what: raise Exception("ERROR: [youtube] abcdefghijk: Unable to extract something; please report this issue")
        n = self.options["playlistend"]
        if "/channel/UC" in what:
            number = what.split("/")[4]
            return {"title": "C - Videos", "channel": "C" + number[-1], "channel_id": number, "entries": [{"id": "%sfilm%06d" % (number[-1], i), "title": "New %d" % i,
                    "timestamp": time.time() - 86400 * (i * 2 + int(number[-1])) - 60} for i in range(n)]}
        if "/results?" in what or "/videos" in what or "/featured" in what or "/search?" in what or "/playlist?" in what:
            return {"title": "Some <b>Channel</b> - Videos", "channel": None if "/results" in what else "Some <b>Channel</b>", "channel_id": None if "/results" in what else "UC" + "m" * 22, "pid": os.getpid(),
                    "playlist_count": os.getpid(), "channel_follower_count": 1500, "thumbnails": [{"url": "//localhost/face.jpg"}], "entries": [{"id": "film%07d" % i, "title": "Film <%d>" % i, "channel": "Me & you", "duration": 61 + i,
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
            y + "@me/search?query=a+b&x=1": ("list", y + "@me/search?query=a+b"), y + "@me/live": ("list", y + "@me/streams"), y + "@me/playlists": ("list", y + "@me/playlists"),
            y + "feed/subscriptions": ("new", ""), y + "?follow=UC" + "a" * 22: ("follow", "UC" + "a" * 22), y + "?later=" + FILM: ("later", FILM), y + "?follow=x": ("home", ""), y + "channel/UC1/about": ("list", y + "channel/UC1/videos"), y + "playlist?list=PL1&x=2": ("list", y + "playlist?list=PL1"),
            "https://youtube.com.evil.test/watch?v=" + FILM: None, "https://notyoutube.com/": None, "ftp://youtube.com/": None, y + "t/terms": None,
            "https://accounts.google.com/": None, "about:home": None}
    got = {u: tube.wants(u) for u in want}
    check("which addresses are ours", got == want, [u for u in want if got[u] != want[u]])
    check("how many films", [tube.how_many(y + "results?films=" + n) for n in ("40", "9999", "-1", "x")] == [40, 100, 20, 20])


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
    upright = [f("18", "avc1.42", "mp4a.40.2", 640, width=360), f("17", "avc1.42", "mp4a.40.2", 256, width=144)]
    check("shorts are as sharp as other films", tube.Film({"formats": upright}).url[-2:] == "18")
    check("also in pieces", hls.choose(hls.variants("#EXT-X-STREAM-INF:BANDWIDTH=9,RESOLUTION=360x640,CODECS=\"avc1\"\na\n#EXT-X-STREAM-INF:BANDWIDTH=5,RESOLUTION=144x256,CODECS=\"avc1\"\nb\n", "https://x.test/"), 360)[4] == "https://x.test/a")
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
    check("a search", app.view.url == y + "results?search_query=cats" and links()[5] == y + "watch?v=film0000000" and len(links()) == 26, links())
    check("what it says", "Film <0>" in words() and "Me & you" in words() and "1.2M views" in words() and "1:01" in words(), words()[:300])
    check("it looks like our pages", app.ours() and app.size() >= browser.OWN_ZOOM and app.engine is None)
    app.go(links()[-1])
    check("more of them", len(links()) == 46 and "films=60" in links()[-1], links()[-1])
    app.go(y + "@me")
    check("a channel", app.view.page.title == "Some <b>Channel</b>" and "Some <b>Channel</b>" in words() and len([u for u in links() if "watch?v=" in u]) == 20, app.view.page.title)
    app.back()
    check("back", len(links()) == 46 and not said, said)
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
        channel, channel_id = "Me", "UC" + "m" * 22
        title, length, rate, lines, url, sound = "A film", 3.0, 25.0, 360, base + "/p.mp4", base + "/s.m4a"
    seen, said, real, Player = [], [], app.tube.film, video.Player

    class Watched(Player):
        def run(self):
            seen.append(self)
            how = Player.run(self)
            self.heard = self.fed
            return how
    video.Player, app.message = Watched, lambda title, text: said.append(text)
    app.tube.film = lambda number, cancelled: Film
    private, browser.engine.private = browser.engine.private, lambda url: False
    here = app.view
    app.go("https://youtu.be/" + FILM)
    check("a film plays, with sound from another address", len(seen) == 1 and seen[0].shown > 10 and seen[0].heard > video.SECOND and not said, (said, seen and vars(seen[0])))
    check("and the list is still there", app.view is here)
    app.go("https://www.youtube.com/")
    links = lambda: [t.url for t in app.view.page.targets if getattr(t, "url", None)]      # noqa: E731
    check("the start of YouTube lists it", tube.address(FILM) in links() and app.films.place(FILM) == (0.0, 1.0), links())

    # how films follow each other, without playing them
    shown, answers = [], ["next", "previous", "end", "end", "back"]
    watch, up_next = app.watch, app.up_next
    app.watch = lambda url, referer, film: shown.append((film.before, film.after, film.start)) or answers.pop(0)
    app.up_next = lambda entry: shown.append(entry["id"]) or True
    app.go("https://www.youtube.com/playlist?list=PL1")
    app.watch_tube("film0000000")
    check("in a playlist the next one follows", shown == [(False, True, 0.0), (True, True, 0.0), (False, True, 0.0), "film0000001", (True, True, 0.0), "film0000002", (True, True, 0.0)], shown)
    del shown[:]
    answers[:] = ["end"]
    app.go("https://www.youtube.com/@me")
    app.films.note({"id": "film0000003", "title": "Film 3"}, 40, 100)
    app.watch_tube("film0000003")
    check("elsewhere it does not, and a film goes on where it was left", shown == [(True, True, 40.0)], shown)
    app.watch, app.up_next = watch, up_next
    app.events, real_events = lambda wait=30: ["b"], app.events
    check("B stops the row", app.up_next({"title": "x"}) is False)
    app.events = real_events
    # the buttons of the player
    Film.before = Film.after = True
    Film.start, Film.length, notes = 1.5, 30.0, []
    Film.note = lambda at, length: notes.append((at, length))
    began, sent = time.time(), ["up", "r1"]
    app.events = lambda wait=30: real_events(wait) + ([sent.pop(0)] if sent and time.time() - began > 1.0 else [])
    how = app.watch(Film.url, "https://www.youtube.com/", Film)
    app.events = real_events
    check("it begins there, R1 leads to the next, and the place is noted", how == "next" and len(notes) == 1 and notes[0][0] >= 1.5 and notes[0][1] == 30.0, (how, notes))
    video.Player, app.tube.film, browser.engine.private = Player, real, private


def process(app):
    """The helper stays for further questions, and comes back if it ended."""
    helper = app.tube
    who = lambda what="https://www.youtube.com/results?search_query=x": helper.ask(what, 2)["playlist_count"]      # noqa: E731
    first = who()
    check("one process answers several questions", who() == first and helper.proc.pid == first)
    helper.proc.kill()
    helper.proc.wait()
    check("it is started again", who() != first)
    try:
        helper.ask("gone", 2)
        check("its end is noticed", False)
    except net.FetchError as exc:
        check("its end is noticed", "stopped by itself" in str(exc), exc)
    check("and the next question works", who() > 0 and who("https://www.youtube.com/@whole/videos") > 0)
    found = helper.channel_or_list("https://www.youtube.com/@me/shorts", 20)
    check("a channel without shorts", found["entries"] == [] and found["channel"] == "Some <b>Channel</b>", found)
    helper.rest()
    check("it can rest", not helper.runs())
    helper.warm()
    check("and be there before it is asked", helper.runs())
    tube.IDLE, idle = 0.3, tube.IDLE
    helper.rest()
    helper.warm()
    end = time.time() + 5 * SLOW
    while helper.runs() and time.time() < end:
        time.sleep(0.05)
    check("it ends when nobody asks", not helper.runs())
    tube.IDLE = idle


def channels(app):
    y, said, one, two = "https://www.youtube.com/", [], "UC" + "a" * 21 + "1", "UC" + "a" * 21 + "0"
    app.message = lambda title, text: said.append(text)
    links = lambda: [t.url for t in app.view.page.targets if getattr(t, "url", None)]      # noqa: E731
    app.go(y + "feed/subscriptions")
    check("nothing is new without channels", app.view.url.endswith("subscriptions") and "Follow a channel" in app.view.page.html, said)
    for number in (one, two):
        app.go(tube.channel(number))
        app.go(y + "?follow=" + number, referer=app.view.url)
    check("channels can be followed", [c["id"] for c in app.films.channels] == [two, one] and ">Following<" in app.view.page.html, app.films.channels)
    app.go(y + "feed/subscriptions")
    got = [u[-11:] for u in links() if "watch?v=" in u]
    check("their films, the newest first", got[:4] == ["0film000000", "1film000000", "0film000001", "1film000001"] and len(got) == 12, got)
    app.go("about:home")
    app.view.url = "https://a.test/"
    app.go(y + "?follow=" + one)
    check("a link on a website cannot change that", len(app.films.channels) == 2)
    app.view.url = "about:home"
    app.go(y + "feed/subscriptions")
    app.go(y + "?later=0film000000")
    again = tube.Shelf(app.films.path)
    check("it is all on the card", [c["id"] for c in again.channels] == [two, one] and again.later[0]["channel_id"] == two and again.seen.keys() == app.films.seen.keys(), vars(again))
    app.go(y)
    check("and on the first page", tube.channel(one) in links() and y + "watch?v=0film000000" in links() and y + "feed/subscriptions" in links(), links())
    end = time.time() + 10 * SLOW
    while app.painter and not app.layout.ready and time.time() < end:
        app.collect()
        time.sleep(0.02)
    app.move("down")
    app.looked = app.looked and app.looked - 9
    app.mind_memory()                       # once both used the same name, and a press ended in the simple view
    check("the D-pad does not disturb the watch over the memory", isinstance(app.looked, float) and app.numbered is app.layout or not app.painter, app.looked)
    picks = []
    app.menu = lambda title, options, *_, **__: picks.append(options)
    target = next(t for t in app.view.page.targets if getattr(t, "url", "") == y + "watch?v=0film000000")
    check("what X offers", app.tube_menu(target) and picks[0][:2] == ["Play", "Remove from what is for later"] and "Remove from my channels" in picks[0], picks)
    app.go(y + "?follow=" + one)
    check("and not any more", [c["id"] for c in app.films.channels] == [two])
    app.films.forget()
    check("the history can be deleted, channels stay", not app.films.seen and app.films.channels and app.films.later)
    shelf = tube.Shelf(os.path.join(TMP, "none.json"))
    for at, length, want in ((5, 100, 0.0), (50, 100, 50), (95, 100, 0.0), (3595, 3600, 0.0), (7, 0, 0.0)):
        shelf.note({"id": FILM, "title": "x"}, at, length)
        check("go on at %d of %d" % (at, length), shelf.place(FILM)[0] == want, shelf.place(FILM))
    shelf.on = False
    shelf.note({"id": "film0000009", "title": "x"}, 50, 100)
    check("nothing is remembered without a history", "film0000009" not in shelf.seen)
    day = 86400
    check("how old", [tube.ago(0, n * day) for n in (0.5, 1, 3, 7, 20, 45, 800, -3)] == ["today", "yesterday", "3 days ago", "1 week ago", "2 weeks ago", "1 month ago", "2 years ago", ""])


def hints(base):
    FILES["/s?q=super%20m"] = b'["super m",["super mario","super metroid","super man"]]'
    tube.HINTS, real = base + "/s?q=", tube.HINTS
    offers = tube.Hints(lambda typed, limit: [("super meat", "search", "super meat")][:limit])
    offers("super")
    check("own words at once", offers("super m") == [("super meat", "search", "super meat")])
    end = time.time() + 5 * SLOW
    while not offers.news and time.time() < end:
        time.sleep(0.02)
    check("those of YouTube a little later", [o[2] for o in offers("super m")] == ["super meat", "super mario", "super metroid"], offers("super m"))
    check("and what still fits while more is typed", [o[2] for o in offers("super ma")] == ["super meat", "super mario", "super man"], offers("super ma"))
    offers.close()
    tube.HINTS = real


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
    process(app)
    channels(app)
    hints(base)
    play(app, base)
    app.tube.rest()
    app.stop_painter()
    app.stop_engine()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
