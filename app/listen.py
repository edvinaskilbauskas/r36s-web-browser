"""Music that goes on while other pages are read, radio stations, and podcasts.

One thing plays at a time. It is a page that was left (Away: its scripts go on, so that the next song follows),
or a station or an episode that we play ourselves (Own). Both are used the same way by browser.py. Stations come from
radio-browser.info, a directory that its users fill; podcasts are found through Apple's, and read from their own feeds.
"""

import concurrent.futures
import email.utils
import hashlib
import html
import json
import os
import random
import re
import socket
import time
import urllib.parse
import xml.etree.ElementTree as ElementTree
import zlib

import engine
import net
import sound
import update
import video

SERVERS = ["https://%s.api.radio-browser.info" % n for n in ("de1", "de2", "fi1")]      # if their own list cannot be had
SHOWS = "https://itunes.apple.com/search"
STATIONS, EPISODES, FOUND = 50, 100, 30         # most in one list
MAX_FEED = 24 * 1024 * 1024     # unpacked; read only as far as the newest episodes need
FRESH = 600                     # seconds for which a list is shown again without asking
MAX_HEARD = 300                 # episodes whose place is remembered
JUMP = 30                       # seconds
TAGS = ("pop", "rock", "jazz", "classical", "electronic", "chiptune", "ambient", "80s", "metal", "hip hop", "news", "talk")
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def words_of(text, most=200):
    """What a stranger wrote, as one plain line."""
    return " ".join(re.sub(r"[\0-\x1f\x7f]", " ", str(text or "")).split())[:most]


def allowed(url, by=""):
    """An address from a list or a feed. It may not lead into the home network, unless the feed itself came from there."""
    try:
        url = net.clean_url(str(url or ""))
        parts = urllib.parse.urlsplit(url)
        fine = parts.scheme in ("http", "https") and parts.hostname and len(url) < 2000 and (not engine.private(url) or by and engine.private(by))
        return url if fine else None
    except (ValueError, UnicodeError):
        return None


# ---------------------------------------------------------------- asking
def _ask(url, cancelled=lambda: False):
    agent = "EddieKBrowser/" + (update.current() or "dev")      # the directory asks programs to say who they are
    with net.request(url, headers={"User-Agent": agent, "Accept": "application/json", "Accept-Encoding": "gzip"}, timeout=12, cookies=False) as resp:
        return json.loads(net.read_limited(resp, net.MAX_PAGE, cancelled).decode("utf-8", "replace"))


_servers = []


def servers():
    """Those of the directory, in any order. They ask to be looked up by name, since they come and go."""
    if not _servers:
        names = set()
        try:
            for found in socket.getaddrinfo("all.api.radio-browser.info", 443, 0, socket.SOCK_STREAM):
                name = socket.gethostbyaddr(found[4][0])[0]
                if re.match(r"[\w-]+\.api\.radio-browser\.info$", name):
                    names.add("https://" + name)
        except OSError:
            pass
        _servers[:] = names or SERVERS
        random.shuffle(_servers)
    return list(_servers)


def _directory(query, cancelled):
    failed = None
    for server in servers():
        try:
            return _ask(server + "/json/stations/search?" + urllib.parse.urlencode(query), cancelled)
        except net.Cancelled:
            raise
        except (OSError, ValueError, net.FetchError) as exc:
            failed = exc
            if server in _servers:              # the others first from now on
                _servers.remove(server)
                _servers.append(server)
    raise failed


def station(s):
    """One of the directory's answers as we keep it, or None if it cannot be played here."""
    url, title = allowed(s.get("url_resolved") or s.get("url")), words_of(s.get("name"), 100)
    codec = str(s.get("codec") or "").upper()
    if not url or not title or s.get("hls") or "H.26" in codec or re.search(r"\.(m3u8?|pls|asx)$", urllib.parse.urlsplit(url).path, re.I):
        return None
    tags = [t.strip() for t in words_of(s.get("tags")).split(",") if t.strip()][:3]
    rate = s.get("bitrate")
    about = [words_of(s.get("country"), 40), ", ".join(tags), "%d kbit/s" % rate if isinstance(rate, int) and 0 < rate < 5000 else ""]
    return {"kind": "station", "id": hashlib.sha1(url.encode("utf-8")).hexdigest()[:16], "title": title, "by": " \u00b7 ".join(a for a in about if a),
            "url": url, "site": allowed(s.get("homepage")) or ""}


def country(words):
    """The directory knows countries by their name, with capital letters, or by two letters."""
    short = {"usa": "US", "america": "US", "uk": "GB", "england": "GB"}.get(words.lower(), words.upper() if len(words) == 2 else "")
    return {"countrycode": short} if short else {"country": words.title()}


def stations(what, words, cancelled=lambda: False):
    """what: "find" looks at names, countries and kinds of music; "tag" only at the last; "top" are those most listened to."""
    base = {"hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": STATIONS}
    asked = {"top": [{}], "tag": [{"tag": words.lower()}], "find": [{"name": words}, country(words), {"tag": words.lower()}]}[what]
    with concurrent.futures.ThreadPoolExecutor(len(asked)) as pool:
        answers = list(pool.map(lambda more: _directory(dict(base, **more), cancelled), asked))
    out, seen = [], set()
    for answer in answers:
        for s in answer if isinstance(answer, list) else ():
            s = station(s) if isinstance(s, dict) else None
            if s and s["id"] not in seen and len(out) < STATIONS:
                seen.add(s["id"])
                out.append(s)
    return out


def shows(words, cancelled=lambda: False):
    """Podcasts by their name or maker."""
    answer = _ask(SHOWS + "?" + urllib.parse.urlencode({"media": "podcast", "entity": "podcast", "limit": FOUND, "term": words}), cancelled)
    out = []
    for p in answer.get("results") or []:
        feed = allowed(p.get("feedUrl"))
        if feed and p.get("collectionName"):
            image = allowed(p.get("artworkUrl100")) or ""
            out.append({"feed": feed, "title": words_of(p["collectionName"], 120), "by": words_of(p.get("artistName"), 80), "image": image})
    return out


def seconds(text):
    """itunes:duration: seconds, or 1:02:03."""
    parts = str(text or "").strip().split(":")
    if not 0 < len(parts) <= 3 or not all(re.match(r"\d{1,6}(\.\d*)?$", p) for p in parts):
        return 0
    total = 0
    for p in parts:
        total = total * 60 + int(float(p))
    return total


def day(text):
    try:
        return time.strftime("%d.%m.%Y", email.utils.parsedate_to_datetime(text.strip()).timetuple())
    except (TypeError, ValueError, AttributeError, IndexError):
        return ""


def _episode(item, feed, by):
    get = lambda name: words_of(item.findtext(name), 200)
    for file in item.findall("enclosure"):
        url, kind = allowed(file.get("url"), feed), (file.get("type") or "").lower()
        if url and (kind.startswith("audio/") or re.search(r"\.(mp3|m4a|aac|ogg|opus)$", urllib.parse.urlsplit(url).path, re.I)):
            name = get("guid") or url
            about = html.unescape(re.sub(r"<[^>]*>", " ", item.findtext("description") or item.findtext(ITUNES + "summary") or ""))
            return {"kind": "episode", "id": hashlib.sha1((feed + "\n" + name).encode("utf-8")).hexdigest()[:16], "title": get("title") or "Without a title", "by": by,
                    "url": url, "feed": feed, "length": seconds(item.findtext(ITUNES + "duration")), "day": day(item.findtext("pubDate")), "about": words_of(about, 400)}
    return None


def podcast(feed, cancelled=lambda: False):
    """{"feed", "title", "by", "image", "episodes"}, the newest first. Long feeds are read only as far as needed."""
    out = {"feed": feed, "title": "", "by": "", "image": "", "episodes": []}
    parser, size, before = ElementTree.XMLPullParser(("start", "end")), 0, b""
    with net.request(feed, headers={"Accept": "application/rss+xml,application/xml;q=0.9,*/*;q=0.5", "Accept-Encoding": "gzip"}, cookies=False) as resp:
        if not allowed(resp.geturl(), feed):
            raise net.FetchError("blocked: a website may not reach into your home network")
        unzip = zlib.decompressobj(31) if "gzip" in (resp.headers.get("Content-Encoding") or "").lower() else None
        depth = 0
        try:
            while size < MAX_FEED and len(out["episodes"]) < EPISODES:
                if cancelled():
                    raise net.Cancelled()
                block = resp.read(65536)
                if not block:
                    break
                data = unzip.decompress(block, MAX_FEED) if unzip else block
                size += len(data)
                if b"<!ENTITY" in (before + data).replace(b"\0", b"").upper():     # could grow without end, and no feed needs them
                    raise net.FetchError("This is not a podcast.")
                before = data[-32:]
                parser.feed(data)
                for event, e in parser.read_events():
                    if event == "start":
                        depth += 1
                        continue
                    depth -= 1
                    if e.tag == "item":
                        found = _episode(e, feed, out["title"]) if len(out["episodes"]) < EPISODES else None
                        if found:
                            out["episodes"].append(found)
                        e.clear()
                    elif depth == 2 and e.tag == "title":               # rss > channel > title
                        out["title"] = words_of(e.text, 120)
                    elif depth == 2 and e.tag == ITUNES + "author":
                        out["by"] = words_of(e.text, 80)
                    elif depth == 2 and e.tag == ITUNES + "image":
                        out["image"] = allowed(e.get("href"), feed) or ""
        except (ElementTree.ParseError, zlib.error, LookupError, ValueError) as exc:
            if not out["episodes"]:
                raise net.FetchError("This is not a podcast.") from exc
    if not out["title"] and not out["episodes"]:
        raise net.FetchError("This is not a podcast.")
    for e in out["episodes"]:
        e["by"] = e["by"] or out["title"]
    return out


# ---------------------------------------------------------------- what is kept
class Shelf:
    """My stations and podcasts, and how far episodes were heard. In a file beside the settings."""

    def __init__(self, path):
        self.path, self.on, self.changed = path, True, False    # on: may it remember what was heard?
        self.stations, self.podcasts, self.heard, self.last = [], [], {}, None
        try:
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.stations = [s for s in map(self.sound, saved["stations"]) if s]
            self.podcasts = [{k: str(p.get(k) or "") for k in ("feed", "title", "by", "image")} for p in saved["podcasts"] if allowed(p["feed"], p["feed"])]
            self.heard = {str(k): [float(at), float(length), int(when)] for k, (at, length, when) in saved["heard"].items()}
            self.last = self.sound(saved.get("last"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    @staticmethod
    def sound(s):
        """A station or an episode from the file, if it is one."""
        if not isinstance(s, dict) or s.get("kind") not in ("station", "episode") or not allowed(s.get("url"), s.get("url")):
            return None
        out = {k: str(s.get(k) or "") for k in ("kind", "id", "title", "by", "url", "site", "feed", "day", "about")}
        out["length"] = s["length"] if isinstance(s.get("length"), int) else 0
        return out

    def save(self):
        if not self.changed:
            return
        self.changed = False
        try:
            what = {"stations": self.stations, "podcasts": self.podcasts, "heard": self.heard, "last": self.last}
            update._write(self.path, json.dumps(what).encode("utf-8", "replace"))       # whole, even if the power goes now
        except OSError as exc:
            print("cannot save stations and podcasts:", exc)

    def has(self, what, key):
        """what: "stations" by id, or "podcasts" by feed."""
        return any(s["id" if what == "stations" else "feed"] == key for s in getattr(self, what))

    def toggle(self, what, item):
        """Keep it, or not any more. True if it is kept now."""
        name = "id" if what == "stations" else "feed"
        rest = [s for s in getattr(self, what) if s[name] != item[name]]
        kept = len(rest) == len(getattr(self, what))
        setattr(self, what, rest + [{k: v for k, v in item.items() if k != "episodes"}] if kept else rest)
        self.changed = True
        self.save()
        return kept

    def note(self, item, at, length):
        """How far it was heard. Close to its end counts as all of it."""
        if not self.on:
            return
        self.last, self.changed = item, True
        if item["kind"] == "episode" and (at > 5 or item["id"] in self.heard):
            self.heard[item["id"]] = [round(at, 1), round(length, 1), int(time.time())]
            for old in sorted(self.heard, key=lambda k: self.heard[k][2])[:-MAX_HEARD]:
                del self.heard[old]

    def place(self, item):
        """(seconds to go on from, share that was heard)"""
        at, length, _ = self.heard.get(item["id"], (0.0, 0.0, 0))
        share = min(1.0, at / length) if length else 0.0
        return (0.0 if length and at > length - 20 else at), (1.0 if length and at > length - 20 else share)

    def forget(self):
        self.heard, self.last, self.changed = {}, None, True
        self.save()


# ---------------------------------------------------------------- what plays
class Own:
    """A station or an episode. Sound, see sound.py, takes this for the page it belongs to."""

    class engine:
        seq = 1                                 # the reader has pressed something

    visit = None

    def __init__(self, item, shelf):
        self.item, self.shelf, self.live = item, shelf, item["kind"] == "station"
        self.title, self.by = item["title"], item["by"]
        self.sound, self.load = None, 0
        self.wanted, self.failed, self.over = True, False, False
        self.at, self.length, self.running = shelf.place(item)[0], float(item.get("length") or 0), False
        self.tries, self.again, self.since, self.saved = 0, None, 0.0, time.time()
        self.begin()

    def begin(self):
        self.again, self.running, self.load = None, False, self.load + 1
        self.sound = sound.Sound(self, {"n": 1, "load": self.load, "look": True}, self.item["url"], "", False)
        if self.at and not self.live:
            self.sound.order({"do": "seek", "at": self.at})
        self.sound.order({"do": "play"})

    def need_player(self):                      # was asked for before this began
        self.failed, self.wanted = True, False

    def post(self, m):
        """From the thread of the sound."""
        if m["load"] != self.load:
            return
        what = m["what"]
        if what == "meta":
            self.length = m.get("length") or (0.0 if self.live else self.length)
        elif what in ("playing", "time"):
            self.at = m["at"]
            if not self.running:
                self.running, self.since = True, time.time()
        elif what == "waiting":
            self.running = False
        elif what in ("ended", "error"):
            self.ended(what == "error")

    def ended(self, wrong):
        good, self.running = self.running and time.time() - self.since > 30, False
        if not self.live and not wrong:
            self.at, self.over, self.wanted = self.length or self.at, True, False
            return
        self.tries = 1 if good else self.tries + 1
        if self.wanted and self.tries <= (6 if self.live else 2):       # the Wi-Fi was away, or the station began anew
            self.again = time.time() + min(20, 2 ** self.tries)
        else:
            self.failed, self.wanted = True, False

    def tick(self):
        """Now and then, from the main loop. False once it is over."""
        if self.again and self.wanted and time.time() > self.again:
            self.sound.stop()
            self.begin()
        if time.time() - self.saved > 30:       # not more often: cards wear out
            self.saved = time.time()
            if self.running and not self.live:
                self.remember()
        if self.over:
            self.remember()
        return not self.over

    def remember(self):
        self.shelf.note(self.item, self.at, self.length)
        self.shelf.save()

    # ------------------------------------------------------------ the buttons
    playing = property(lambda self: self.wanted)

    def state(self):
        if self.failed:
            return "It cannot be played now."
        if self.wanted and not self.running:
            return "Connecting..."
        if self.live:
            return "Live" if self.wanted else ""
        return video.clock(self.at) + (" of " + video.clock(self.length) if self.length else "")

    def buttons(self):
        return [] if self.live else ["Forward %d seconds" % JUMP, "Back %d seconds" % JUMP, "From the beginning"]

    def press(self, name):
        to = 0.0 if name.startswith("From") else self.at + (JUMP if name.startswith("Forward") else -JUMP)
        self.at = max(0.0, min(to, self.length - 1 if self.length else to))
        self.sound.order({"do": "seek", "at": self.at})

    def play(self):
        self.wanted = True
        if self.failed or not self.sound.alive:
            self.failed, self.tries = False, 0
            self.sound.stop()
            self.begin()
        else:
            self.sound.order({"do": "play"})

    def pause(self):
        """Gives the speaker back before it returns."""
        if self.wanted:
            self.wanted = self.running = False
            self.again = None
            self.sound.order({"do": "pause"})
            end = time.time() + 1
            while self.sound.speaker and time.time() < end:
                time.sleep(0.02)
            self.remember()

    def stop(self):
        if not self.over:
            self.remember()
        self.load += 1                          # nothing it says counts any more
        self.sound.stop()
        self.sound.thread.join(0.5)


class Away:
    """A page with its scripts: one that was left, or the one on the screen, whose music the bar shows as well."""
    SILENT = 20                     # seconds without music, and not by the reader's wish, until the page is let go
    LONGEST = 900                   # seconds of pause

    def __init__(self, eng, visit):
        self.eng, self.visit, self.failed = eng, visit, False
        self.paused, self.heard = False, time.time()

    def leave(self):
        """Its page is not on the screen any more: nothing has to be drawn."""
        self.eng.post({"t": "away", "on": True})

    def come_back(self):
        while not self.eng.events.empty():      # what it looked like before is of no use
            self.event(*self.eng.events.get())
        self.eng.post({"t": "away", "on": False})

    title = property(lambda self: words_of(self.eng.playing.get("title")) or words_of(self.visit.page.title if self.visit.page else getattr(self.visit, "title", "")) or self.site)
    by = property(lambda self: words_of(self.eng.playing.get("by")))
    site = property(lambda self: urllib.parse.urlsplit(self.eng.url).hostname or "")
    playing = property(lambda self: self.eng.sounds.music())

    def event(self, kind, m):
        if kind == "url":
            self.visit.url = m["url"]
            if m.get("push"):
                self.eng.depth += 1
        elif kind == "dialog":                  # nobody sees it
            self.eng.post({"id": m["id"], "value": None})

    def tick(self):
        eng = self.eng
        while not eng.events.empty():
            self.event(*eng.events.get())
        if eng.family:
            eng.family.collect()
        now = time.time()
        if self.playing:
            self.heard, self.paused = now, False
        return eng.alive and now - self.heard < (self.LONGEST if self.paused else self.SILENT)

    def state(self):
        return "From " + self.site

    def buttons(self):
        return [name for name, key in (("Next", "next"), ("Previous", "previous")) if self.eng.playing.get(key)]

    def press(self, name):
        self.heard = time.time()
        self.eng.post({"t": "media", "do": name.lower()})

    def play(self):
        self.heard, self.paused = time.time(), False
        self.eng.post({"t": "media", "do": "play"})

    def pause(self):
        self.paused, self.heard = True, time.time()
        self.eng.post({"t": "media", "do": "pause"})
        self.eng.sounds.hush()

    def stop(self):
        self.eng.stop()


# ---------------------------------------------------------------- our pages
def link(**what):
    return "about:listen?" + urllib.parse.urlencode(what)


def asked(url):
    """{"find": words} and the like: what an address of ours wants."""
    return {k: v[0].strip() for k, v in urllib.parse.parse_qs(url.partition("?")[2]).items()}


def _field(name, placeholder, words=""):
    return ('<form action="about:listen"><input type="search" name="%s" value="%s" placeholder="%s"><input type="submit" value="Search"></form>'
            % (name, html.escape(words, quote=True), placeholder))


def _bar(share):
    return '<div class="bar"><div style="width:%d%%"></div></div>' % max(3, share * 100) if share else ""


def _tile(app, title, image=""):
    if image.startswith("https:"):
        return '<div class="art"><img src="%s" width="54" height="54" alt=""></div>' % html.escape(image, quote=True)
    color = app.TINTS[sum(title.encode("utf-8")) % len(app.TINTS)]
    return '<div class="icon" style="background:%s">%s</div>' % (color, html.escape((re.sub(r"[\W_]", "", title) or "?")[0].upper()))


def _sound(app, item):
    """A card for a station or an episode."""
    share = app.tuner.place(item)[1]
    if item["kind"] == "station":
        star = "My station \u00b7 " if app.tuner.has("stations", item["id"]) else ""
        about, tile = star + item["by"], _tile(app, item["title"])
    else:
        length = "%d min" % max(1, item["length"] // 60) if item["length"] else ""
        about, tile = " \u00b7 ".join(a for a in (item["day"], length, "heard" if share == 1 else "") if a), ""
    return '<li><a class="card" href="%s">%s<div class="words"><b>%s</b><br><small>%s</small>%s</div></a></li>' % (
        html.escape(link(play=item["id"])), tile, html.escape(item["title"]), html.escape(about), _bar(share))


def _show(app, p):
    return '<li><a class="card" href="%s">%s<div class="words"><b>%s</b><br><small>%s</small></div></a></li>' % (
        html.escape(link(feed=p["feed"])), _tile(app, p["title"], p["image"]), html.escape(p["title"]), html.escape(p["by"]))


STYLE = ("<style>.art{width:54px;height:54px;border-radius:8px;overflow:hidden;background:#2b3650}.art img{display:block}form{margin:0 0 9px}"
         ".tags{line-height:2.5;margin:0}.tags a{padding:7px 13px;margin:0 3px 0 0;border-radius:16px;background:#2b3349;font-size:14px;white-space:nowrap}.tags a:hover{background:#3a4a6b}</style>")
SOURCE = '<div class="more"><small>%s</small></div>'


def page(app, url, found):
    """The source of the page for an address of ours. found: what was fetched for it."""
    what, shelf = asked(url), app.tuner
    out = [app.OWN_CSS, STYLE]
    listed = lambda cards, nothing: "<ul>%s</ul>" % "".join(cards) if cards else '<div class="card"><div class="words">%s</div></div>' % nothing
    if "feed" in what:
        kept = shelf.has("podcasts", found["feed"])
        out += ["<title>%s</title>" % html.escape(found["title"]), '<div class="card big" style="margin:0 0 10px">%s<div class="words"><b>%s</b><br><small>%s</small></div></div>' % (
                    _tile(app, found["title"], found["image"]), html.escape(found["title"]), html.escape(found["by"])),
                '<div class="tags" style="margin:0 0 8px"><a href="%s">%s</a></div>' % (html.escape(link(follow=found["feed"])), "Remove from my podcasts" if kept else "Add to my podcasts"),
                listed([_sound(app, e) for e in found["episodes"]], "There is nothing to hear in it.")]
    elif "shows" in what:
        out += ["<title>Podcasts: %s</title><h1>Podcasts</h1>" % html.escape(what["shows"]), _field("shows", "Name of a podcast, or the address of its feed", what["shows"]),
                listed([_show(app, p) for p in found], "Nothing was found."), SOURCE % "Found through Apple Podcasts"]
    elif found is not None:
        words = what.get("find") or what.get("tag") or ""
        out += ["<title>Radio%s</title><h1>Radio</h1>" % (": " + html.escape(words) if words else ""), _field("find", "Station, country or kind of music", words),
                listed([_sound(app, s) for s in found], "Nothing was found."), SOURCE % "From radio-browser.info. A plays, X keeps a station."]
    else:
        out.append("<title>Radio and podcasts</title><h1>Radio and podcasts</h1>")
        if shelf.last and shelf.on:
            out.append("<h4>Listen on</h4><ul>%s</ul>" % _sound(app, shelf.last))
        out += ["<h4>Radio</h4>", _field("find", "Station, country or kind of music"), '<p class="tags">',
                " ".join('<a href="%s">%s</a>' % (html.escape(link(**({"tag": t} if t else {"top": "1"}))), t or "most heard") for t in ("",) + TAGS), "</p>"]
        if shelf.stations:
            out.append("<h4>My stations</h4><ul>%s</ul>" % "".join(_sound(app, s) for s in shelf.stations))
        out += ["<h4>Podcasts</h4>", _field("shows", "Name of a podcast, or the address of its feed")]
        if shelf.podcasts:
            out.append("<h4>My podcasts</h4><ul>%s</ul>" % "".join(_show(app, p) for p in shelf.podcasts))
        out.append(SOURCE % "What plays goes on while you browse. The note in the bar at the top pauses it.")
    return "".join(out)


def fetch(url, cancelled):
    """What page() needs from the network, or None."""
    what = asked(url)
    if "feed" in what:
        feed = allowed(what["feed"], what["feed"])
        if not feed:
            raise net.FetchError("This is not a podcast.")
        return podcast(feed, cancelled)
    if "shows" in what:
        return shows(what["shows"], cancelled) if what["shows"] else None
    for name in ("find", "tag", "top"):
        if what.get(name):
            return stations(name, what[name], cancelled)
    return None
