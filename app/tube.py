"""YouTube without its website, which is far too big for this console.

The browser draws its own pages for searches and channels, and plays the films in its own
player. What is on YouTube, and where a film is, comes from yt-dlp (https://github.com/yt-dlp/yt-dlp,
public domain). It is not part of the browser: the user is asked before it is downloaded, from its
makers and with their checksum. It runs in a process of its own, and only while it is asked something.

No signing in, and no way around it when YouTube wants to know whether a person is there.
"""

import hashlib
import html
import importlib.util
import io
import json
import marshal
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile

import memory
import net
import update

API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
TRUSTED = "https://github.com/yt-dlp/yt-dlp/releases/download/"
STILLS = "https://i.ytimg.com/vi/"
OLDEST = (3, 11)                # the Python it needs
MOST = 40 * 1024 * 1024         # unpacked
TALL = 360                      # lines of a film: more only makes this console stutter
AT_ONCE, AT_MOST = 20, 100      # films in a list
HOSTS = ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com")
FILM = re.compile(r"[\w-]{11}$")

FRESH = 900                     # seconds for which a list is shown again without asking
IDLE = 300                      # seconds without a question until it ends
NEWS, CHANNELS, EACH = 60, 30, 6        # films on the page of what is new, channels asked for it, films of each
HINTS = "https://www.google.com/complete/search?client=firefox&ds=yt&q="       # what YouTube's own search field asks
CHANNEL = re.compile(r"UC[\w-]{22}$")
LIST = re.compile(r"(PL|UU|OL|FL)[\w-]{8,60}$")
TABS = (("videos", "Videos"), ("shorts", "Shorts"), ("streams", "Live"), ("playlists", "Playlists"))
SORTS = (("", "All"), ("EgIQAQ==", "Videos"), ("EgIQAg==", "Channels"), ("EgIQAw==", "Playlists"), ("EgJAAQ==", "Live now"))
IDEAS = ("retro games", "game soundtracks", "game trailers", "music", "live news", "documentary", "lofi", "comedy", "science", "football")

# Starting Python and yt-dlp takes this console seconds, so it stays for further questions: one line of JSON each, and one back.
ASK = r"""
import concurrent.futures, json, os, select, sys
os.environ["YTDLP_NO_PLUGINS"] = "1"
sys.path.insert(0, sys.argv[1])
answers, sys.stdout = sys.stdout, sys.stderr
import yt_dlp
kept = {}

def make(films, page):
    # Lists come without the website around them, which is more than a megabyte. A few only work with it.
    return yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "cachedir": False, "noplaylist": not films, "skip_download": True, "socket_timeout": 20,
        "extract_flat": "in_playlist", "playlistend": films or 1, "check_formats": False,
        "extractor_args": {"youtube": {"skip": ["translated_subs"]}, "youtubetab": {"approximate_date": [""], "skip": [] if page else ["webpage"]}}})

def image(e):
    found = [t for t in e.get("thumbnails") or () if t.get("url")]
    face = [t["url"] for t in found if t.get("id") == "avatar_uncropped"]
    return face[0].replace("=s0", "=s88-c-k-c0x00ffffff-no-rj") if face else found[0]["url"] if found else None

def short(e):
    keep = ("id", "title", "channel", "channel_id", "uploader", "duration", "view_count", "concurrent_view_count", "channel_follower_count", "playlist_count", "live_status", "timestamp")
    return dict({k: e.get(k) for k in keep}, image=image(e))

def ask(what, films, page=False, own=False):
    y = make(films, page) if own else kept.get((bool(films), page)) or kept.setdefault((bool(films), page), make(films, page))
    y.params["playlistend"] = films or 1
    d = y.extract_info(what, download=False, process=bool(films))     # sorting out the kinds of a film takes long, and we do that
    out = short(d)
    out["entries"] = [short(e) for e in d.get("entries") or () if e]
    out["formats"] = [{k: f.get(k) for k in ("format_id", "url", "protocol", "vcodec", "acodec", "width", "height", "fps", "tbr", "language_preference", "has_drm", "available_at", "manifest_url")}
                      for f in d.get("formats") or ()]
    return out

def one(what, films, own=False):
    try:
        return ask(what, films, page="/search?" in str(what), own=own)     # the short way forgets what to look for in a channel
    except Exception as exc:
        if not films or "not a bot" in str(exc) or "does not have a" in str(exc):
            raise
        return ask(what, films, page=True, own=own)

def several(addresses, films):
    def work(a):
        try:
            return one(a, films, own=True)
        except Exception as exc:
            return {"error": str(exc)[:600]}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        found = list(pool.map(work, addresses))
    good = [f for f in found if not f.get("error")]
    if not good:
        return found[0]
    return {"entries": [dict(e, channel=f.get("channel"), channel_id=f.get("channel_id"), turn=n) for f in good for n, e in enumerate(f["entries"])]}

while select.select([sys.stdin], [], [], float(sys.argv[2]))[0]:
    line = sys.stdin.readline()
    if not line:
        break
    what, films = json.loads(line)
    try:
        out = several(what, films) if isinstance(what, list) else one(what, films)
    except Exception as exc:
        out = {"error": str(exc)[:600]}
    answers.write(json.dumps(out) + "\n")
    answers.flush()
"""


# ---------------------------------------------------------------- addresses
def wants(url):
    """What we do instead of loading an address: ("home", ""), ("search", words), ("list", address),
    ("film", id), ("new", "") for the channels one follows, ("follow", id of a channel), ("later", id of a film), or None."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or (parts.hostname or "") not in HOSTS:
        return None
    asked, steps = urllib.parse.parse_qs(parts.query), [s for s in parts.path.split("/") if s]
    first = steps[0] if steps else ""
    if parts.hostname == "youtu.be":
        film = first
    elif first == "watch":
        film = asked.get("v", [""])[0]
    elif first in ("embed", "shorts", "live", "v") and len(steps) > 1:
        film = steps[1]
    else:
        film = ""
    if film:
        return ("film", film) if FILM.match(film) else None
    if first == "results":
        words = (asked.get("search_query") or asked.get("q") or [""])[0].strip()
        return ("search", words) if words else ("home", "")
    if first == "playlist" and re.match(r"[\w-]+$", asked.get("list", [""])[0]):
        return "list", "https://www.youtube.com/playlist?list=" + asked["list"][0]
    if first.startswith("@") or first in ("channel", "c", "user") and len(steps) > 1:
        n = 1 if first.startswith("@") else 2
        base = "https://www.youtube.com/" + "/".join(urllib.parse.quote(urllib.parse.unquote(s), safe="@") for s in steps[:n])
        tab, words = "".join(steps[n:n + 1]), (asked.get("query") or [""])[0].strip()
        if tab == "search" and words:
            return "list", base + "/search?" + urllib.parse.urlencode({"query": words})
        return "list", "%s/%s" % (base, "streams" if tab == "live" else tab if tab in dict(TABS) else "videos")
    if steps == ["feed", "subscriptions"]:
        return "new", ""
    for name, kind in (("follow", CHANNEL), ("later", FILM)):       # the buttons on our own pages
        if not steps and kind.match(asked.get(name, [""])[0]):
            return name, asked[name][0]
    return ("home", "") if not steps or first == "feed" else None


def sort_of(url):
    """What kind of things a search is for: one of SORTS."""
    sort = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("sp", [""])[0]
    return sort if sort in dict(SORTS) else ""


def results(words, sort=""):
    return "https://www.youtube.com/results?" + urllib.parse.urlencode([("search_query", words)] + ([("sp", sort)] if sort else []))


def channel(number):
    return "https://www.youtube.com/channel/%s/videos" % number


def channel_home(url):
    """Without the tab. About is the one that every channel has."""
    return url.partition("?")[0].rpartition("/")[0] + "/featured"


def address(number):
    return "https://www.youtube.com/watch?v=" + number


def how_many(url):
    n = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("films", [""])[0]
    return max(AT_ONCE, min(AT_MOST, int(n))) if n.isdigit() else AT_ONCE


# ---------------------------------------------------------------- the helper
class Helper:
    def __init__(self, folder):
        self.folder = folder
        # What is compiled only suits the Python that did it.
        self.path = os.path.join(folder, "yt-dlp-%s.zip" % (sys.implementation.cache_tag or "python"))
        self.proc, self.said, self.lock = None, "", threading.Lock()

    def ready(self):
        return os.path.exists(self.path)

    def age(self):
        """Days since it was fetched."""
        try:
            return (time.time() - os.path.getmtime(self.path)) / 86400.0
        except OSError:
            return 1e9

    @staticmethod
    def possible():
        return sys.version_info >= OLDEST

    def get(self, status=lambda share, text: None, cancelled=lambda: False):
        """Download it, compare the checksum, and compile what is always needed, or that would take long each time."""
        status(None, "Looking for the newest version")
        with net.request(API, headers={"Accept": "application/vnd.github+json"}, cookies=False, timeout=15) as resp:
            found = json.loads(net.read_limited(resp, 2 * 1024 * 1024, cancelled).decode("utf-8"))
        assets = {a.get("name"): str(a.get("browser_download_url")) for a in found.get("assets") or []}
        source, sums = assets.get("yt-dlp", ""), assets.get("SHA2-256SUMS", "")
        if not (source.startswith(TRUSTED) and sums.startswith(TRUSTED)):
            raise net.FetchError("Its download was not found.")
        with net.request(sums, cookies=False) as resp:
            lines = net.read_limited(resp, 100000, cancelled).decode("ascii", "replace").splitlines()
        wanted = [line.split()[0] for line in lines if line.split()[1:] == ["yt-dlp"]]
        os.makedirs(self.folder, exist_ok=True)
        raw = os.path.join(self.folder, "download")
        try:
            net.download(net.Result("file", source, source=source, data=None, referer=None), raw,
                         lambda got, total: status(0.5 * got / total if total else None, "Downloading, %s" % net.human(got)), cancelled)
            with open(raw, "rb") as fh:
                data = fh.read()
        finally:
            for name in (raw, raw + ".part"):
                if os.path.exists(name):
                    os.remove(name)
        if wanted != [hashlib.sha256(data).hexdigest()]:
            raise net.FetchError("The download arrived damaged. Try again.")
        try:
            self.keep(data, status, cancelled)
        finally:
            if os.path.exists(self.path + ".tmp"):
                os.remove(self.path + ".tmp")

    def keep(self, data, status, cancelled):
        with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(self.path + ".tmp", "w", zipfile.ZIP_STORED) as new:
            members = [m for m in old.infolist() if not m.is_dir()]
            if sum(m.file_size for m in members) > MOST:
                raise net.FetchError("The download is bigger than expected.")
            for n, m in enumerate(members):
                if cancelled():
                    raise net.Cancelled()
                name, body = m.filename, old.read(m)
                site = re.match(r"yt_dlp/extractor/(?!youtube/|common|lazy_extractors|extractors|openload|__init__)", name)
                if name.endswith(".py") and not site:
                    if n % 5 == 0:
                        status(0.5 + 0.5 * n / len(members), "Getting it ready, needed once")
                    code = compile(body, name, "exec", dont_inherit=True)
                    name, body = name + "c", importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code)
                new.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), body)
        for other in os.listdir(self.folder):   # for an older Python
            if other.startswith("yt-dlp-") and other.endswith(".zip"):
                os.remove(os.path.join(self.folder, other))
        os.replace(self.path + ".tmp", self.path)

    # ------------------------------------------------------------ the process
    def warm(self):
        """Start it, if it does not run: whoever looks at YouTube's page will ask something soon."""
        with self.lock:
            if self.ready() and not self.runs():
                self.begin()

    def runs(self):
        return self.proc is not None and self.proc.poll() is None

    def begin(self):
        self.rest()
        self.proc = proc = memory.first(subprocess.Popen([sys.executable, "-I", "-c", ASK, self.path, str(IDLE)], stdin=subprocess.PIPE,
                                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd="/"), 800)
        self.said = ""

        def listen():
            with proc.stderr:
                for line in proc.stderr:
                    if proc is self.proc:
                        self.said = (self.said + line.decode("utf-8", "replace"))[-1500:]
        threading.Thread(target=listen, daemon=True).start()

    def rest(self):
        """End it, to have its memory back."""
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:                 # a question it did not read
                    pass

    def ask(self, what, films=0, cancelled=lambda: False):
        """What yt-dlp says about an address or a search, or about several addresses. films: how many of a list."""
        with self.lock:
            for again in (False, True):
                old = self.runs()
                if not old:
                    self.begin()
                line = self.exchange(json.dumps([what, films]).encode("ascii") + b"\n", cancelled)
                if line or not old:             # one that waited may just have ended
                    break
            try:
                answer = json.loads(line.decode("utf-8"))
            except ValueError:
                print("yt-dlp:", self.said)
                self.rest()
                raise net.FetchError("The YouTube helper stopped by itself.")
        if answer.get("error"):
            print("yt-dlp:", answer["error"])
            raise Refused(answer["error"])
        for e in answer.get("entries") or ():       # the lists of a channel do not say whose films they are
            if answer.get("channel_id") and not e.get("channel_id"):
                e.update(channel=answer.get("channel"), channel_id=answer["channel_id"])
        return answer

    def exchange(self, question, cancelled):
        proc, out = self.proc, []

        def work():
            try:
                proc.stdin.write(question)
                proc.stdin.flush()
                out.append(proc.stdout.readline())
            except (OSError, ValueError):       # it is gone
                pass
        reader = threading.Thread(target=work, daemon=True)
        reader.start()
        end = time.time() + 90
        while reader.is_alive():
            if cancelled() or time.time() > end:
                proc.kill()
                reader.join()
                self.rest()
                raise net.Cancelled() if cancelled() else net.FetchError("YouTube takes too long to answer.")
            reader.join(0.05)
        return out[0] if out else b""

    def search(self, words, films, cancelled=lambda: False, sort=""):
        return self.ask(results(words, sort), films, cancelled)

    def channel_or_list(self, url, films, cancelled=lambda: False):
        try:
            return self.ask(url, films, cancelled)
        except Refused as exc:
            if not exc.empty:
                raise
            found = self.ask(channel_home(url), 1, cancelled)       # without that tab, but with a name and a picture
            return dict(found, entries=[])

    def news(self, channels, cancelled=lambda: False):
        """The newest films of these channels, newest first."""
        found = self.ask([channel(c) for c in channels[:CHANNELS]], EACH, cancelled)
        found["entries"].sort(key=lambda e: (-(e.get("timestamp") or 0), e.get("turn") or 0))    # YouTube only tells the day
        del found["entries"][NEWS:]
        return found

    def film(self, number, cancelled=lambda: False):
        film = Film(self.ask(address(number), 0, cancelled))
        end = time.time() + 30
        while time.time() < min(film.opens, end):       # YouTube refuses whoever comes earlier
            if cancelled():
                raise net.Cancelled()
            time.sleep(0.05)
        return film


class Refused(net.FetchError):
    """YouTube or yt-dlp said no. outdated: a newer yt-dlp may know better."""

    def __init__(self, said):
        text = re.sub(r"^ERROR: (\[[\w:]+\] )?([\w-]{11}: )?", "", re.sub(r"\x1b\[[\d;]*m", "", said))
        self.outdated, self.empty = False, bool(re.search(r"does not have a [\w ]+ tab", text))
        if self.empty:
            text = "There is nothing of this kind in the channel."
        elif re.search(r"not a bot|confirm you.re|captcha", text, re.I):
            text = "YouTube wants to check that you are a person, which needs its own website. Try again later."
        elif re.search(r"confirm your age|age.restricted", text, re.I):
            text = "YouTube only shows this one to people who signed in."
        elif re.search(r"private video|members.only|unavailable|removed|not available|premieres? in|will begin|copyright|terminated|does not exist", text, re.I):
            text = text.split("\n")[0].split(". Sign in")[0][:200]
        elif re.search(r"timed out|resolve|unreachable|connection|HTTP Error 5", text, re.I):
            text = "YouTube could not be reached. Is Wi-Fi on?"
        else:
            self.outdated, text = True, "YouTube may have changed something. " + text.split("\n")[0].split("; please report")[0][:160]
        super().__init__(text)


class Film:
    """Where the pictures and the sound of a film are."""
    lines = TALL

    def __init__(self, info):
        self.title, self.length = str(info.get("title") or "YouTube video"), float(info.get("duration") or 0)
        self.channel, self.channel_id = str(info.get("channel") or info.get("uploader") or ""), str(info.get("channel_id") or "")
        self.url, self.sound, self.rate, self.start = None, None, 25.0, 0.0
        usable = [f for f in info.get("formats") or [] if str(f.get("url")).startswith("https://") and not f.get("has_drm")]
        plain = [f for f in usable if (f.get("protocol") or "https") == "https"]
        lines = lambda f: min(f.get("height") or 9999, f.get("width") or 9999)      # noqa: E731     shorts are upright
        shown = lambda f: str(f.get("vcodec")).startswith("avc1") and lines(f) <= TALL    # noqa: E731
        heard = lambda f: str(f.get("acodec")).startswith("mp4a")   # noqa: E731
        best = lambda some: max(some, key=lambda f: (f.get("height") or 0, -(f.get("fps") or 0), f.get("tbr") or 0))    # noqa: E731
        silent = [f for f in plain if shown(f) and f.get("acodec") == "none"]
        # The language it was made in, and no "stable volume"; 128 kbit/s are plenty.
        sounds = [f for f in plain if heard(f) and f.get("vcodec") == "none" and not str(f.get("format_id")).endswith("-drc")]
        both = [f for f in plain if shown(f) and heard(f)]
        # In pieces: the other addresses often end after the first megabyte.
        pieces = [f for f in usable if str(f.get("protocol")).startswith("m3u8") and str(f.get("manifest_url")).startswith("https://") and shown(f)]
        if pieces:
            picture = best(pieces)
            self.url = picture["manifest_url"]
        elif silent and sounds:
            picture = best(silent)
            self.sound = max(sounds, key=lambda f: (f.get("language_preference") or -1, f.get("tbr") or 0))["url"]
        elif both:
            picture = best(both)
        else:
            raise net.FetchError("YouTube offers this one in no form that this console can play.")
        self.url, self.rate = self.url or picture["url"], float(picture.get("fps") or 25)
        if info.get("live_status") == "is_live":
            self.length = 0.0
        self.opens = max([float(f.get("available_at") or 0) for f in usable if f["url"] in (picture["url"], self.sound)]) + 1


# ---------------------------------------------------------------- what is kept
class Shelf:
    """The channels one follows, films for later, and how far films were watched. In a file beside the settings; YouTube learns nothing of it."""
    SEEN, LATER = 300, 100

    def __init__(self, path):
        self.path, self.on, self.changed = path, True, False    # on: may it remember what was watched?
        self.channels, self.later, self.seen = [], [], {}
        try:
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.channels = [self.plain(c) for c in saved["channels"] if CHANNEL.match(str(c["id"]))]
            self.later = [self.plain(f) for f in saved["later"] if FILM.match(str(f["id"]))]
            self.seen = {str(f["id"]): dict(self.plain(f), at=float(f["at"]), duration=float(f["duration"]), when=int(f["when"])) for f in saved["seen"] if FILM.match(str(f["id"]))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    @staticmethod
    def plain(e):
        """What is worth keeping of a film or a channel."""
        out = {k: str(e.get(k) or "")[:300] for k in ("id", "title", "channel", "channel_id", "image")}
        out["duration"] = e["duration"] if isinstance(e.get("duration"), (int, float)) else 0
        return out

    def save(self):
        if not self.changed:
            return
        self.changed = False
        try:
            what = {"channels": self.channels, "later": self.later, "seen": list(self.seen.values())}
            update._write(self.path, json.dumps(what).encode("utf-8"))      # whole, even if the power goes now
        except OSError as exc:
            print("cannot save what belongs to YouTube:", exc)

    def has(self, what, number):
        """what: "channels" or "later"."""
        return any(e["id"] == number for e in getattr(self, what))

    def toggle(self, what, entry):
        """Keep it, or not any more. True if it is kept now."""
        rest = [e for e in getattr(self, what) if e["id"] != entry["id"]]
        kept = len(rest) == len(getattr(self, what))
        setattr(self, what, ([self.plain(entry)] + rest)[:self.LATER] if kept else rest)
        self.changed = True
        self.save()
        return kept

    def note(self, entry, at, length):
        """How far a film was watched. length: 0 for what is live."""
        if not self.on:
            return
        self.seen.pop(entry["id"], None)
        self.seen[entry["id"]] = dict(self.plain(entry), at=round(at, 1), duration=round(length, 1), when=int(time.time()))     # the newest last
        for old in list(self.seen)[:-self.SEEN]:
            del self.seen[old]
        self.changed = True
        self.save()

    def place(self, number):
        """(seconds to go on from, share that was watched)"""
        e = self.seen.get(number)
        if not e or not e["duration"]:
            return 0.0, 0.0
        left = e["duration"] - e["at"]
        if left < min(30, e["duration"] * 0.1):         # the end is only names
            return 0.0, 1.0
        return (e["at"] if e["at"] > 10 else 0.0), min(1.0, e["at"] / e["duration"])

    def unfinished(self):
        return [e for e in reversed(list(self.seen.values())) if 0 < self.place(e["id"])[1] < 1 and self.place(e["id"])[0]]

    def drop(self, number):
        """Forget that it was watched."""
        if self.seen.pop(number, None):
            self.changed = True
            self.save()

    def forget(self):
        self.seen, self.changed = {}, True
        self.save()


# ---------------------------------------------------------------- while typing
class Hints:
    """Offers words while somebody types: own searches at once, and what YouTube suggests as soon as it answers."""
    WAIT = 0.25                     # seconds without another letter before it asks

    def __init__(self, own):
        self.own = own              # own(typed, limit) -> [(shown, note, words)]
        self.known, self.typed, self.news = {}, None, 0         # news: counts answers, so that the keyboard sees them
        self.more, self.over = threading.Event(), False
        threading.Thread(target=self.work, daemon=True).start()

    def __call__(self, typed):
        typed = " ".join(typed.lower().split())
        if typed != self.typed:
            self.typed = typed
            self.more.set()
        theirs = self.known.get(typed)
        if theirs is None:          # until the answer is there: what still fits of the one before
            theirs = next((self.known[typed[:n]] for n in range(len(typed) - 1, 0, -1) if typed[:n] in self.known), [])
            theirs = [w for w in theirs if w.startswith(typed)]
        out = self.own(typed, 1 if theirs else 3)
        said = [o[2].lower() for o in out]
        return (out + [(w, "YouTube", w) for w in theirs if w not in said and w != typed])[:3]

    def work(self):
        while True:
            self.more.wait()
            self.more.clear()
            if self.over:
                return
            typed = self.typed
            if len(typed) < 2 or typed in self.known or self.more.wait(self.WAIT):
                continue
            try:
                with net.request(HINTS + urllib.parse.quote(typed), timeout=6, cookies=False) as resp:
                    found = json.loads(net.read_limited(resp, 100000).decode("utf-8", "replace"))
                self.known[typed] = [" ".join(str(w).lower().split())[:100] for w in found[1][:8]]
                self.news += 1
            except Exception as exc:        # typing goes on without them
                print("no suggestions:", type(exc).__name__, exc)
                self.known[typed] = []

    def close(self):
        self.over = True
        self.more.set()


# ---------------------------------------------------------------- pages
STYLE = """<style>form{margin:0 0 12px}h4{margin:20px 0 9px}
.film{display:flex;gap:12px;padding:8px;margin:0 0 8px;background:#1d2536;border:1px solid #2b3650;border-radius:12px}.film:hover{background:#2a3954;border-color:#4d7fae}
.still{position:relative;width:176px;height:99px;border-radius:8px;overflow:hidden;background:#2b3349}.still img{display:block;width:176px;height:99px}
.still span{position:absolute;right:5px;bottom:7px;padding:1px 5px;border-radius:4px;background:#0d1119;color:#ffffff;font-size:12px;font-weight:bold}.still .live{background:#d02b2b}
.still i{position:absolute;left:0;bottom:0;height:4px;background:#38b6ff}
.film b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;font-size:16px;line-height:1.3;margin:2px 0 5px}
.face{width:54px;height:54px;border-radius:27px;overflow:hidden;background:#2b3650;line-height:54px;text-align:center;font-weight:bold;font-size:22px;color:#fff}.face img{display:block;width:54px;height:54px}
.tiles .face{margin:0 auto 6px}.tiles b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:13px;font-weight:normal}
.tags{line-height:2.5;margin:0 0 8px}.tags a{padding:7px 13px;margin:0 3px 0 0;border-radius:16px;background:#2b3349;font-size:14px;white-space:nowrap}.tags a:hover{background:#3a4a6b}
.tags .on{background:#38b6ff;color:#06202f;font-weight:bold}.tags .on:hover{background:#6fcbff}</style>"""
TINTS = ("#3b6fe0", "#c2456b", "#2f8f5b", "#8a55d7", "#c06a1f", "#23889c", "#a8433a", "#5b6fa8")


def count(n):
    for size, letter in ((1000000000, "B"), (1000000, "M"), (1000, "K")):
        if n >= size:
            return ("%.1f%s" % (n / float(size), letter)).replace(".0", "")
    return str(n)


def clock(seconds):
    s = int(seconds)
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


def ago(then, now=None):
    """How old a film is. Nothing if the clock of this console is clearly wrong."""
    days = ((now or time.time()) - then) / 86400.0
    if days < -1:
        return ""
    for size, name in ((365, "year"), (30, "month"), (7, "week"), (1, "day")):
        if days >= size:
            n = int(days / size)
            return "yesterday" if size == n == 1 else "%d %s%s ago" % (n, name, "" if n == 1 else "s")
    return "today"


def kind(e):
    """What an entry of a list is: "film", "channel", "playlist", or None for whatever else is in there."""
    number, title = str(e.get("id") or ""), str(e.get("title") or "")
    if not title or title in ("[Private video]", "[Deleted video]"):
        return None
    return "film" if FILM.match(number) else "channel" if CHANNEL.match(number) else "playlist" if LIST.match(number) else None


def link(e):
    """Where an entry leads."""
    return {"film": address, "channel": channel, "playlist": lambda n: "https://www.youtube.com/playlist?list=" + n}[kind(e)](e["id"])


def picture(e, w, h):
    url = str(e.get("image") or "")
    url = "https:" + url if url.startswith("//") else url
    return '<img src="%s" width="%d" height="%d" alt="">' % (html.escape(url, quote=True), w, h) if url.startswith("https://") else ""


def face(e):
    """The picture of a channel, else a letter."""
    title = str(e.get("channel") or e.get("title") or "?")
    shown = picture(e, 54, 54)
    return '<div class="face"%s>%s</div>' % ("" if shown else ' style="background:%s"' % TINTS[sum(title.encode("utf-8")) % len(TINTS)],
                                             shown or html.escape((re.sub(r"[\W_]", "", title) or "?")[0].upper()))


def card(e, shelf, by=True):
    """An entry of a list. by: say whose it is."""
    what = kind(e)
    if not what:
        return ""
    title, number = html.escape(str(e["title"])), lambda name: e[name] if isinstance(e.get(name), int) else None
    if what == "channel":
        words = [count(number("channel_follower_count")) + " followers"] if number("channel_follower_count") else []
        words += ["You follow it"] if shelf.has("channels", e["id"]) else []
        return '<a class="film" href="%s">%s<div class="words"><b>%s</b><small>%s</small></div></a>' % (link(e), face(e), title, " \u00b7 ".join(["Channel"] + words))
    who = str(e.get("channel") or e.get("uploader") or "")
    words = [html.escape(who)] if by and who and who != "Playlist" else []
    mark, bar, seen, still = "", "", 0.0, picture(e, 176, 99)
    if what == "playlist":
        mark = "<span>%s</span>" % ("%d videos" % number("playlist_count") if number("playlist_count") else "Playlist")
    else:
        live, length, seen = e.get("live_status") == "is_live", e.get("duration"), shelf.place(e["id"])[1]
        still = '<img src="%s%s/mqdefault.jpg" width="176" height="99" alt="">' % (STILLS, e["id"])
        mark = '<span class="live">LIVE</span>' if live else "<span>%s</span>" % clock(length) if length else ""
        if live and number("concurrent_view_count"):
            words.append(count(number("concurrent_view_count")) + " watching")
        elif number("view_count") is not None:
            words.append(count(number("view_count")) + " views")
        if e.get("timestamp") and not live and ago(e["timestamp"]):
            words.append(ago(e["timestamp"]))
        if seen:
            bar = '<i style="width:%dpx"></i>' % max(6, 176 * seen)
            words += ["watched"] if seen == 1 else []
    return ('<a class="film" href="%s"><div class="still">%s%s%s</div><div class="words"><b>%s</b><small>%s</small></div></a>'
            % (link(e), still, mark, bar, title, " \u00b7 ".join(words)))


def field(words="", action="https://www.youtube.com/results", name="search_query", hint="Search YouTube"):
    return ('<form action="%s"><input type="search" name="%s" value="%s" placeholder="%s"><input type="submit" value="Search"></form>'
            % (html.escape(action, quote=True), name, html.escape(words, quote=True), html.escape(hint, quote=True)))


def tags(some):
    """Buttons side by side: [(name, address, is it the chosen one)]."""
    return '<p class="tags">%s</p>' % " ".join('<a%s href="%s">%s</a>' % (' class="on"' if on else "", html.escape(url, quote=True), html.escape(name)) for name, url, on in some)


def home(shelf, seen):
    """seen: films from the history, for those who used this before films were remembered."""
    out = ["<title>YouTube</title><h1>You<span>Tube</span></h1>", field()]
    some = lambda name, entries: out.append("<h4>%s</h4>%s" % (name, "".join(card(e, shelf) for e in entries))) if entries else None
    if shelf.channels:
        out.append(tags([("New from my channels", "https://www.youtube.com/feed/subscriptions", True)]))
    going = shelf.unfinished()[:5]
    some("Continue watching", going)
    if shelf.channels:
        out.append('<h4>My channels</h4><div class="tiles">%s</div>' % "".join('<a href="%s">%s<b>%s</b></a>' % (link(c), face(c), html.escape(c["title"])) for c in shelf.channels))
    some("For later", shelf.later)
    before = [e for e in reversed(list(shelf.seen.values())) if e not in going]
    some("Watched before", (before + [e for e in seen if e["id"] not in shelf.seen])[:10])
    out += ["<h4>Look for</h4>", tags([(idea, results(idea), False) for idea in IDEAS]),
            '<div class="more"><small>X on a video: watch it later, follow its channel, and more. What you follow and watch stays on this card.</small></div>']
    return out


def page(style, url, found, shelf, seen=()):
    """The source of our own page for an address of YouTube. found: what yt-dlp said. seen: see home()."""
    what, value = wants(url)
    if what == "home":
        return "".join([style, STYLE] + home(shelf, seen))
    out, by, nothing = [style, STYLE], True, "Nothing was found."
    parts = urllib.parse.urlsplit(url)
    if what == "search":
        out += ["<title>%s - YouTube</title><h1>You<span>Tube</span></h1>" % html.escape(value), field(value),
                tags([(name, results(value, sort), sort == sort_of(url)) for sort, name in SORTS])]
    elif what == "new":
        out.append("<title>New from my channels</title><h1>New from my channels</h1>")
        nothing = "Follow a channel first: open it and choose Follow, or press X on one of its videos." if not shelf.channels else "Nothing was found."
    elif parts.path == "/playlist":
        title, who = str(found.get("title") or "Playlist"), str(found.get("channel") or "")
        out.append('<title>%s</title><h1>%s</h1>' % (html.escape(title), html.escape(title)))
        if CHANNEL.match(str(found.get("channel_id"))):
            out.append(tags([(who or "Its channel", channel(found["channel_id"]), False)]))
    else:
        base, _, tab = value.partition("?")[0].rpartition("/")
        title, number = str(found.get("channel") or re.sub(r" - \w+$", "", str(found.get("title") or "Channel"))), str(found.get("channel_id") or "")
        fans, kept, by, nothing = found.get("channel_follower_count"), shelf.has("channels", number), False, "There is nothing here."
        out.append('<title>%s</title><div class="card big" style="margin:0 0 10px">%s<div class="words"><b>%s</b><br><small>%s</small></div></div>' % (
            html.escape(title), face(found), html.escape(title), count(fans) + " followers" if isinstance(fans, int) else ""))
        out.append(tags(([("Following" if kept else "Follow", "https://www.youtube.com/?follow=" + number, not kept)] if CHANNEL.match(number) else [])
                        + [(name, "%s/%s" % (base, t), t == tab) for t, name in TABS]))
        words = urllib.parse.parse_qs(value.partition("?")[2]).get("query", [""])[0]
        out.append(field(words, base + "/search", "query", "Search in this channel"))
    entries = found.get("entries") or []
    cards = [c for c in (card(e, shelf, by) for e in entries) if c]
    out.append("".join(cards) or '<div class="card"><div class="words">%s</div></div>' % nothing)
    films = how_many(url)
    if what != "new" and len(entries) >= films - 5 and films < AT_MOST:
        query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "films"] + [("films", str(films + AT_ONCE))]
        more = urllib.parse.urlunsplit(parts[:3] + (urllib.parse.urlencode(query), ""))
        out.append('<div class="more"><a href="%s">More</a></div>' % html.escape(more, quote=True))
    return "".join(out)
