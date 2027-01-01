#!/usr/bin/env python3
"""Music that goes on after its page was left, radio stations and podcasts, against a small server. Needs ffmpeg and the built helpers."""
import gzip
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import urllib.parse

TMP = os.path.realpath(tempfile.mkdtemp())
os.makedirs(TMP + "/roms/gb")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", BROWSER_ROMS=TMP + "/roms", BROWSER_DATA=TMP + "/data.json")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import browser
import engine
import listen
import net
import video
from test_sound import song

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))
LONG, EFFECT = song(60), song(2)


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   %r" % (detail,)), flush=True)
    if not ok:
        FAILS.append(name)


PLAYER = """<title>Player</title><h1 id=what>nothing</h1><p id=n>songs: 0</p><button id=go>go</button> <button id=short>short</button> <a href=/other>other</a> <a href=/rival>rival</a><script>
const a=new Audio();let k=0;const next=()=>{k++;a.src='/song'+k+'.wav';a.play();what.textContent='song '+k;n.textContent='songs: '+k;navigator.mediaSession.metadata=new MediaMetadata({title:'Song '+k,artist:'Somebody'})};
go.onclick=next;short.onclick=()=>{new Audio('/effect.wav').play()};a.onended=next;navigator.mediaSession.setActionHandler('nexttrack',next);
a.onpause=()=>{document.title='paused'};a.onplay=()=>{document.title='plays'};</script>"""
PAGES = {"/player": PLAYER, "/other": "<title>Other</title><h1>Other page</h1><p id=o>-</p><script>o.textContent='ready'</script>", "/rival": PLAYER.replace("Somebody", "Rival")}
FEED = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>
<title>A &amp; B talk</title><itunes:author>Two people</itunes:author><image><title>Not this</title></image>
<item><title>Third &lt;one&gt;</title><guid>c</guid><enclosure url="%(base)s/long.wav?c" type="audio/x-wav" length="5"/><itunes:duration>1:00</itunes:duration><pubDate>Fri, 01 Jan 2027 08:00:00 GMT</pubDate><description>&lt;p&gt;About &lt;b&gt;it&lt;/b&gt;&lt;/p&gt;</description></item>
<item><title>A film</title><enclosure url="%(base)s/film.mp4" type="video/mp4"/></item>
<item><title>At home</title><enclosure url="http://192.168.1.1/x.mp3" type="audio/mpeg"/></item>
<item><title>Second</title><enclosure url="%(base)s/long.wav?b" type="audio/x-wav"/></item>"""


class Server(http.server.BaseHTTPRequestHandler):
    asked, agents, live, drops = [], set(), 0, 0

    def log_message(self, *args):
        pass

    def send(self, kind, data, code=200, **more):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for k, v in more.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        Server.asked.append(self.path)
        base, path = "http://" + self.headers["Host"], self.path.partition("?")[0]
        query = dict(urllib.parse.parse_qsl(self.path.partition("?")[2]))
        try:
            if path in PAGES:
                self.send("text/html", PAGES[path].encode())
            elif path == "/live":               # a station: no length, no end, and it cannot start in the middle
                Server.live += 1
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                head, body = LONG[:44], LONG[44:]
                self.wfile.write(head[:4] + b"\xff\xff\xff\xff" + head[8:40] + b"\xff\xff\xff\xff" + body[:160000])
                if Server.drops:
                    Server.drops -= 1
                    return
                while True:
                    self.wfile.write(body[:8000])
                    time.sleep(0.4)
            elif path.endswith(".wav"):
                data, at = EFFECT if path == "/effect.wav" else LONG, int((self.headers.get("Range") or "bytes=0-")[6:].split("-")[0])
                self.send("audio/wav", data[at:], 206 if at else 200, Accept_Ranges="bytes", Content_Range="bytes %d-%d/%d" % (at, len(data) - 1, len(data)))
            elif path == "/json/stations/search":
                Server.agents.add(self.headers["User-Agent"])
                one = {"stationuuid": "1", "name": "  Live\n<b>FM</b> ", "url": base + "/x", "url_resolved": base + "/live", "tags": "jazz,swing", "country": "Lithuania", "codec": "MP3", "bitrate": 128, "hls": 0, "homepage": base + "/other"}
                answer = [one, dict(one, name="Pieces", hls=1), dict(one, name="Inside", url_resolved="http://10.0.0.1/a"), dict(one, name="List", url_resolved=base + "/a.m3u"), "nonsense", {}]
                self.send("application/json", json.dumps(answer if query.get("name") == "live" or "tag" in query else []).encode())
            elif path == "/search":
                found = [{"collectionName": "A & B talk", "artistName": "Two people", "feedUrl": base + "/feed", "artworkUrl100": ""}, {"collectionName": "No feed"}]
                self.send("text/javascript", json.dumps({"resultCount": 2, "results": found}).encode())
            elif path == "/feed":
                more = "".join('<item><title>Old %d</title><enclosure url="%s/long.wav?%d" type="audio/mpeg"/></item>' % (i, base, i) for i in range(5000))
                self.send("application/rss+xml", gzip.compress((FEED % {"base": base} + more + "</channel></rss>").encode()), Content_Encoding="gzip")
            elif path == "/bomb":
                self.send("text/xml", b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><rss><channel><title>&b;</title></channel></rss>')
            else:
                self.send("text/plain", b"no", 404)
        except OSError:
            pass


def words(app):
    return " ".join(i[1] for i in app.view.page.items if i[0] == "word")


def until(app, ready, limit=10):
    end = time.time() + limit * SLOW
    while not ready() and time.time() < end:
        app.collect()
        app.draw_page()
        time.sleep(0.02)
    return bool(ready())


def spend(app, seconds):
    end = time.time() + seconds
    until(app, lambda: time.time() > end, seconds + 1)


def press(app, name):
    """A on something of the page."""
    def find():
        return next((n for n, t in enumerate(app.layout.targets) if name in (getattr(t[0], "value", "") or "") or isinstance(t[0], browser.Link) and name in app.words_of(t[0])), None)
    until(app, lambda: app.layout.ready and find() is not None and (not app.engine or app.layout.targets[find()][0].jsid))
    app.view.focus, app.acted = find(), time.time()
    app.activate()


def leaving(app, base):
    app.go(base + "/player")
    press(app, "go")
    check("a page plays", until(app, lambda: app.engine.sounds.music(sure=True) and "song 1" in words(app)), words(app))
    eng, page = app.engine, app.view
    app.collect()
    check("the bar shows it", app.sounding == ("Song 1", True) and any(t[4] == "music" for t in app.tools()), app.sounding)
    app.go(base + "/other")
    check("the music goes on after its page was left", until(app, lambda: "ready" in words(app)) and app.engine is not eng and app.music.eng is eng and eng.alive and eng.sounds.music(), words(app))
    at = lambda: max([s.place for s in eng.sounds.all.values()] or [0])
    before = at()
    check("... and does not stand still", until(app, lambda: at() > before + 0.3))
    eng.newest = None
    app.answers = ["Next"]
    app.music_menu()
    check("its own button for the next song works", until(app, lambda: app.sounding == ("Song 2", True) and "/song2.wav" in Server.asked), app.sounding)
    check("... and the page is not drawn meanwhile", eng.newest is None)
    check("the menu tells who plays", "Somebody" in app.questions[-1][2], app.questions[-1])
    app.answers = ["Pause"]
    app.music_menu()
    until(app, lambda: not app.sounding[1])
    check("pause gives the speaker back", not any(s.speaker for s in eng.sounds.all.values()) and app.sounding == ("Song 2", False), app.sounding)
    app.answers = ["Play"]
    app.music_menu()
    check("play", until(app, lambda: app.sounding[1]))
    for s in eng.sounds.all.values():
        s.order({"do": "seek", "at": 59.5})
    check("the page's scripts choose the next song", until(app, lambda: app.sounding == ("Song 3", True)), app.sounding)
    app.back()
    check("back at its page, the same scripts go on", app.engine is eng and app.music is None and app.view is page and until(app, lambda: "songs: 3" in words(app)), words(app))
    press(app, "go")
    check("... and its buttons work", until(app, lambda: "songs: 4" in words(app)), words(app))

    app.go("about:home")
    app.go(base + "/player")
    check("the same address opens the page that plays", app.engine is eng and until(app, lambda: "songs: 4" in words(app)), words(app))
    app.go(base + "/other")
    low, front = browser.memory.available, app.engine
    browser.memory.available = lambda: 30 << 20
    app.tight, app.looked, app.lightened = 1, 0.0, time.monotonic()
    app.mind_memory()
    check("with too little memory the page that is not shown goes first", app.music is None and not eng.alive and app.engine is front and front.alive)
    browser.memory.available = low
    app.go(base + "/player")
    press(app, "go")
    until(app, lambda: app.engine.sounds.music(sure=True))
    eng = app.engine
    app.go(base + "/rival")
    press(app, "short")
    spend(app, 1)
    check("a short effect of another page does not end the music", app.music and app.music.eng is eng)
    press(app, "go")
    check("but other music does", until(app, lambda: app.music is None and app.engine.sounds.music()) and not eng.alive)
    eng = app.engine
    app.use("reload")
    check("loading the page again ends its music", not eng.alive and app.music is None and until(app, lambda: "songs: 0" in words(app)))

    press(app, "short")
    spend(app, 0.5)
    eng = app.engine
    app.go(base + "/other")
    check("a short effect does not keep a page", not eng.alive and app.music is None)
    app.data["onward"] = False
    app.go(base + "/player")
    press(app, "go")
    until(app, lambda: app.engine.sounds.music(sure=True))
    eng = app.engine
    app.go(base + "/other")
    check("and no page is kept if the reader does not want it", not eng.alive and app.music is None)
    app.data["onward"] = True


def radio(app, base):
    app.go("about:listen")
    check("the page for radio and podcasts", "Podcasts" in words(app), words(app))
    app.go("about:listen?find=live")
    got = app.tuned["about:listen?find=live"][1]
    check("stations that can be played are listed once", [s["title"] for s in got] == ["Live <b>FM</b>"] and "Lithuania \u00b7 jazz, swing \u00b7 128 kbit/s" in words(app), got)
    check("the directory is told which program asks", all(a.startswith("EddieKBrowser/") for a in Server.agents), Server.agents)
    press(app, "Live")
    check("a station plays", until(app, lambda: app.music and app.music.running and app.music.state() == "Live"), app.music and app.music.sound.flow and app.music.sound.flow.said[-300:])
    app.go(base + "/other")
    spend(app, 0.5)
    check("... also on other pages", app.music.playing and app.sounding == ("Live <b>FM</b>", True))
    app.answers = ["Add"]
    app.music_menu()
    check("it can be kept", [s["title"] for s in json.load(open(TMP + "/listen.json"))["stations"]] == ["Live <b>FM</b>"])
    count = Server.live
    app.music.pause()
    app.music.sound.end_flow()                  # as after a longer pause
    app.music.play()
    check("after a pause it starts at what is on now", until(app, lambda: app.music.running and Server.live > count))
    Server.drops = 1
    app.music.sound.flow.proc.kill()
    check("a broken connection is made again", until(app, lambda: not app.music.running) and until(app, lambda: app.music.running and not app.music.again, 20), (app.music.tries, app.music.failed))
    app.answers = ["Stop"]
    app.music_menu()
    app.collect()
    check("stop", app.music is None and not app.sounding)
    app.go("about:listen")
    check("my stations are on the page", "My stations" in words(app) and "Live" in words(app), words(app))


def podcasts(app, base):
    app.go("about:listen?shows=talk")
    check("podcasts are found", "A & B talk" in words(app) and "No feed" not in words(app), words(app))
    press(app, "B talk")
    found = app.tuned[app.view.url][1]
    check("its episodes, without films and the home network", [e["title"] for e in found["episodes"]][:3] == ["Third <one>", "Second", "Old 0"] and len(found["episodes"]) == listen.EPISODES, [e["title"] for e in found["episodes"]][:4])
    first = found["episodes"][0]
    check("what is said about one", (first["by"], first["length"], first["day"], first["about"]) == ("A & B talk", 60, "01.01.2027", "About it") and found["by"] == "Two people", first)
    app.go(listen.link(follow=found["feed"]))
    check("it can be followed", app.tuner.has("podcasts", found["feed"]) and "Remove from my podcasts" in words(app), words(app)[:100])
    press(app, "Third")
    check("an episode plays", until(app, lambda: app.music and app.music.running))
    app.answers = ["Forward"]
    app.music_menu()
    check("30 seconds on", until(app, lambda: app.music.running and 29.9 < app.music.at < 34) and "1:00" in app.music.state(), app.music.state())
    app.go(base + "/player")
    press(app, "go")
    check("music of a page pauses it", until(app, lambda: not app.music.playing and app.engine.sounds.music()) and app.music.sound.speaker is None)
    app.change_music(None)
    place = app.tuner.place(first)
    check("its place is remembered", 29.9 < place[0] < 40 and 0.49 < place[1] < 0.7 and listen.Shelf(TMP + "/listen.json").place(first) == place, place)
    app.listen_to(first)
    check("it goes on from there, and the page is silent", until(app, lambda: app.music.running and app.music.at >= place[0] - 1) and not app.engine.sounds.music(), app.music.at)
    app.music.sound.order({"do": "seek", "at": 59.6})
    check("at the end it is over", until(app, lambda: app.music is None) and app.tuner.place(first) == (0.0, 1.0), app.tuner.place(first))
    app.go("about:listen")
    check("what was heard last is offered", "Listen on" in words(app) and "My podcasts" in words(app))
    app.tuner.on = False
    app.tuner.forget()
    app.listen_to(first)
    until(app, lambda: app.music.running)
    app.change_music(None)
    check("nothing is remembered without a history", not json.load(open(TMP + "/listen.json"))["heard"] and not app.tuner.last and app.tuner.podcasts)

    app.said.clear()
    app.go("about:listen?shows=" + urllib.parse.quote(base + "/bomb"))
    app.go("about:listen?shows=" + urllib.parse.quote(base + "/other"))
    check("what is not a feed is refused", [t for _, t in app.said] == ["This is not a podcast."] * 2, app.said)
    app.go("about:listen?shows=" + urllib.parse.quote(base + "/feed"))
    check("the address of a feed can be typed", listen.asked(app.view.url).get("feed") == base + "/feed", app.view.url)


def main():
    if not video.ffmpeg() or not engine.available():
        print("SKIP  no ffmpeg or no helpers")
        return
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    listen._servers[:], listen.SHOWS = ["http://127.0.0.1:1", base], base + "/search"      # the first one is down
    private, engine.private = engine.private, lambda url: "127.0.0.1" not in url and private(url)
    check("times", [listen.seconds(t) for t in ("90", "1:30", "1:02:03", "", "x", "1:2:3:4", "12.7")] == [90, 90, 3723, 0, 0, 0, 12])
    check("countries", [listen.country(w) for w in ("lithuania", "lt", "UK")] == [{"country": "Lithuania"}, {"countrycode": "LT"}, {"countrycode": "GB"}])
    check("addresses", listen.allowed("file:///etc/passwd") is None and listen.allowed("http://192.168.0.1/") is None and listen.allowed("https://example.com/a b") == "https://example.com/a%20b")
    with open(TMP + "/broken.json", "w") as fh:
        fh.write('{"stations": [{"kind": "station", "url": "file:///x"}, 5], "podcasts": [], "heard": {}}')
    check("a damaged file does no harm", listen.Shelf(TMP + "/broken.json").stations == [])
    app = browser.Browser(True)
    app.questions, app.answers, app.said = [], [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((n for n, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu, app.message = menu, lambda title, text: app.said.append((title, text))
    app.go("about:home")
    try:
        leaving(app, base)
        radio(app, base)
        podcasts(app, base)
    finally:
        app.stop_engine()
        app.change_music(None)
        app.stop_painter()
    check("nothing unexpected was said", not app.said[2:], app.said)
    print("\n%d failed" % len(FAILS) if FAILS else "\nall passed")
    sys.stdout.flush()
    os._exit(bool(FAILS))


if __name__ == "__main__":
    main()
