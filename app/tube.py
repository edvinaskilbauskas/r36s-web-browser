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

API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
TRUSTED = "https://github.com/yt-dlp/yt-dlp/releases/download/"
STILLS = "https://i.ytimg.com/vi/"
OLDEST = (3, 11)                # the Python it needs
MOST = 40 * 1024 * 1024         # unpacked
TALL = 360                      # lines of a film: more only makes this console stutter
AT_ONCE, AT_MOST = 20, 60       # films in a list
HOSTS = ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com")
FILM = re.compile(r"[\w-]{11}$")

ASK = r"""
import json, os, sys
os.environ["YTDLP_NO_PLUGINS"] = "1"
sys.path.insert(0, sys.argv[1])
import yt_dlp
films = int(sys.argv[3])
options = {"quiet": True, "no_warnings": True, "cachedir": False, "noplaylist": not films, "skip_download": True, "socket_timeout": 20,
           "extract_flat": "in_playlist", "playlistend": films or 1, "check_formats": False,
           "extractor_args": {"youtube": {"skip": ["translated_subs"]}}}
try:
    with yt_dlp.YoutubeDL(options) as y:
        d = y.extract_info(sys.argv[2], download=False, process=bool(films))     # sorting out the kinds of a film takes long, and we do that
    keep = ("id", "title", "channel", "uploader", "duration", "view_count", "live_status")
    short = lambda e: {k: e.get(k) for k in keep}
    out = short(d)
    out["entries"] = [short(e) for e in d.get("entries") or () if e]
    out["formats"] = [{k: f.get(k) for k in ("format_id", "url", "protocol", "vcodec", "acodec", "height", "fps", "tbr", "language_preference", "has_drm", "available_at", "manifest_url")}
                      for f in d.get("formats") or ()]
except Exception as exc:
    out = {"error": str(exc)[:600]}
sys.stdout.write(json.dumps(out))
"""


# ---------------------------------------------------------------- addresses
def wants(url):
    """What we do instead of loading an address: ("home", ""), ("search", words), ("list", address), ("film", id), or None."""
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
        base = steps[:1] if first.startswith("@") else steps[:2]
        return "list", "https://www.youtube.com/%s/videos" % "/".join(urllib.parse.quote(urllib.parse.unquote(s), safe="@") for s in base)
    return ("home", "") if not steps or first == "feed" else None


def how_many(url):
    n = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("films", [""])[0]
    return max(AT_ONCE, min(AT_MOST, int(n))) if n.isdigit() else AT_ONCE


# ---------------------------------------------------------------- the helper
class Helper:
    def __init__(self, folder):
        self.folder = folder
        # What is compiled only suits the Python that did it.
        self.path = os.path.join(folder, "yt-dlp-%s.zip" % (sys.implementation.cache_tag or "python"))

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

    def ask(self, what, films=0, cancelled=lambda: False):
        """What yt-dlp says about an address or a search. films: how many of a list."""
        proc = subprocess.Popen([sys.executable, "-I", "-c", ASK, self.path, what, str(films)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd="/")
        memory.first(proc, 800)
        out = []
        reader = threading.Thread(target=lambda: out.extend(proc.communicate()), daemon=True)
        reader.start()
        end = time.time() + 90
        while reader.is_alive():
            if cancelled() or time.time() > end:
                proc.kill()
                reader.join()
                raise net.Cancelled() if cancelled() else net.FetchError("YouTube takes too long to answer.")
            reader.join(0.05)
        try:
            answer = json.loads(out[0].decode("utf-8"))
        except ValueError:
            print("yt-dlp:", out[1].decode("utf-8", "replace")[-1500:])
            raise net.FetchError("The YouTube helper stopped by itself.")
        if answer.get("error"):
            print("yt-dlp:", answer["error"])
            raise Refused(answer["error"])
        return answer

    def search(self, words, films, cancelled=lambda: False):
        return self.ask("ytsearch%d:%s" % (films, words), films, cancelled)

    def film(self, number, cancelled=lambda: False):
        film = Film(self.ask("https://www.youtube.com/watch?v=" + number, 0, cancelled))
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
        self.outdated = False
        if re.search(r"not a bot|confirm you.re|captcha", text, re.I):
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
        self.url, self.sound, self.rate = None, None, 25.0
        usable = [f for f in info.get("formats") or [] if str(f.get("url")).startswith("https://") and not f.get("has_drm")]
        plain = [f for f in usable if (f.get("protocol") or "https") == "https"]
        shown = lambda f: str(f.get("vcodec")).startswith("avc1") and (f.get("height") or 9999) <= TALL    # noqa: E731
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


# ---------------------------------------------------------------- pages
STYLE = """<style>form{margin:0 0 14px}
.film{display:flex;gap:12px;padding:8px;margin:0 0 8px;background:#232a3b;border:1px solid #303950;border-radius:12px}
.still{position:relative;width:176px;height:99px;border-radius:8px;overflow:hidden;background:#2b3349}.still img{display:block;width:176px;height:99px}
.still span{position:absolute;right:5px;bottom:5px;padding:1px 5px;border-radius:4px;background:#0d1119;color:#ffffff;font-size:12px;font-weight:bold}
.film b{display:block;font-size:16px;line-height:1.3;margin:2px 0 5px}</style>"""


def count(n):
    for size, letter in ((1000000000, "B"), (1000000, "M"), (1000, "K")):
        if n >= size:
            return ("%.1f%s" % (n / float(size), letter)).replace(".0", "")
    return str(n)


def clock(seconds):
    s = int(seconds)
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


def film_card(e):
    """A film in a list, or nothing for whatever else is in there."""
    number, title = str(e.get("id") or ""), str(e.get("title") or "")
    if not FILM.match(number) or not title or title in ("[Private video]", "[Deleted video]"):
        return ""
    by, seen, length = e.get("channel") or e.get("uploader"), e.get("view_count"), e.get("duration")
    words = [html.escape(str(by))] if by else []
    if isinstance(seen, int):
        words.append(count(seen) + " views")
    mark = "LIVE" if e.get("live_status") == "is_live" else clock(length) if length else ""
    return ('<a class="film" href="https://www.youtube.com/watch?v=%s"><div class="still"><img src="%s%s/mqdefault.jpg" width="176" height="99" alt="">%s</div>'
            '<div class="words"><b>%s</b><small>%s</small></div></a>' % (number, STILLS, number, "<span>%s</span>" % mark if mark else "", html.escape(title), " \u00b7 ".join(words)))


def page(style, words="", found=None, url="", films=0, title="", seen=()):
    """The source of our own page for YouTube. found: what yt-dlp said. seen: films from the history."""
    out = ["<title>%s</title>" % html.escape(title or (words + " - YouTube" if words else "YouTube")), style, STYLE,
           "<h1>%s</h1>" % (html.escape(title) or "You<span>Tube</span>"),
           '<form action="https://www.youtube.com/results"><input type="search" name="search_query" value="%s" placeholder="Search YouTube"><input type="submit" value="Search"></form>'
           % html.escape(words, quote=True)]
    if found is None:
        cards = [film_card(e) for e in seen]
        out.append("<h4>Watched before</h4>" + "".join(cards) if any(cards) else "<small>Search for something to watch. Films play full screen: "
                   "A pauses, left and right jump, B closes.</small>")
    else:
        cards = [c for c in map(film_card, found.get("entries") or []) if c]
        out.append("".join(cards) or "<small>Nothing was found.</small>")
        if len(cards) >= films - 5 and films < AT_MOST:
            parts = urllib.parse.urlsplit(url)
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "films"] + [("films", str(films + AT_ONCE))]
            more = urllib.parse.urlunsplit(parts[:3] + (urllib.parse.urlencode(query), ""))
            out.append('<div class="more"><a href="%s">More</a></div>' % html.escape(more, quote=True))
    return "".join(out)
