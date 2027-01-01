"""HTML -> flat list of things to draw, and the layout of that list.

No SDL in here, so it can be tested on any machine. Python 3.7 compatible,
because older ArkOS images ship 3.7.
"""

import bisect
import functools
import html
import html.entities
import mimetypes
import os
import re
import urllib.parse
from html.parser import HTMLParser

SKIP = {"script", "style", "template", "svg", "iframe", "object", "video",
        "audio", "canvas", "math", "datalist"}
# Containers whose end tag is not optional, so hiding them cannot swallow the page.
HIDEABLE = {"div", "span", "section", "form", "ul", "ol", "nav", "table", "a",
            "button", "label", "aside", "dialog", "header", "footer"}
BLOCK = {"address", "article", "aside", "blockquote", "center", "dd", "details",
         "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
         "header", "hr", "main", "nav", "ol", "p", "pre", "section", "summary",
         "table", "tr", "ul", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
GAPS = {"p": 10, "h1": 14, "h2": 14, "h3": 12, "h4": 10, "h5": 10, "h6": 10,
        "ul": 6, "ol": 6, "dl": 6, "table": 6, "blockquote": 8, "pre": 8,
        "figure": 8, "hr": 6, "article": 8}
HEADS = {"h1": 3, "h2": 2, "h3": 1, "h4": 1, "h5": 0, "h6": 0}
# Zero-width characters, and the private range that icon fonts use.
INVISIBLE = re.compile("[\u200b-\u200f\u00ad\ufeff\ufe0f\ue000-\uf8ff]")
VOID = {"img", "br", "hr", "input", "wbr", "source", "area", "col", "base", "link", "meta"}
SPACE = re.compile(r"[ \t\r\n\f]+")


class Style:
    __slots__ = ("size", "bold", "kind", "link")

    def __init__(self, size=0, bold=False, kind="text", link=None):
        self.size, self.bold, self.kind, self.link = size, bold, kind, link

    def key(self):
        return (self.size, self.bold, self.kind, self.link)


class Link:
    video = False               # plays full screen, see video.py
    frame = None                # what a page has embedded: (name, does it work here)
    kind = None                 # of what is embedded: "Map", ... if it is something known
    inner = False               # part of an embedded page that is shown in place
    owner = None                # the engine of that page, if it has one, see live.py

    def __init__(self, url, download=None, jsid=0):
        self.url, self.download, self.jsid = url, download, jsid


class Form:
    files = False               # it can send files

    def __init__(self, action, method):
        self.action, self.method, self.fields = action, method, []


def decimal(text, other):
    """The number in there, or the other one."""
    try:
        n = float(text)
        return n if abs(n) < 1e12 else other    # neither inf nor nan
    except (TypeError, ValueError):
        return other


class Field:
    inner = False
    scale = (0.0, 100.0, 1.0)   # of kind "range": from, to, step

    owner = None                # as in Link

    def __init__(self, form, kind, name, value):
        self.form, self.kind, self.name, self.value = form, kind, name, value
        self.default = value
        self.checked = self.was_checked = False
        self.jsid = 0
        self.options = []      # [(label, value)]
        self.multiple, self.accept, self.files = False, "", []      # of kind "file": what may be, and the paths of what was chosen
        self.disabled = False  # shown, but not sent

    def label(self):
        if self.kind in ("submit", "button", "image"):
            return self.value or "Submit"
        if self.kind == "checkbox":
            return "[x]" if self.checked else "[  ]"
        if self.kind == "radio":
            return "(o)" if self.checked else "(  )"
        if self.kind == "select":
            for text, value in self.options:
                if value == self.value:
                    return text + "  v"
            return "choose  v"
        if self.kind == "password":
            return "*" * len(self.value) or " "
        if self.kind == "file":
            return self.value or self.hint
        return self.value or " "


def clean_url(url):
    """Percent-encode what servers will not accept raw; keep what is encoded."""
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.hostname or ""
    try:
        host.encode("ascii")
        netloc = parts.netloc
    except UnicodeEncodeError:
        netloc = host.encode("idna").decode("ascii")
        if parts.port:
            netloc += ":%d" % parts.port
    safe = "%/:=&?~+!$,;'@()*[]"
    return urllib.parse.urlunsplit((parts.scheme, netloc,
                                    urllib.parse.quote(parts.path, safe=safe),
                                    urllib.parse.quote(parts.query, safe=safe),
                                    parts.fragment))


CANDIDATE = re.compile(r"\s*,*\s*(\S*[^\s,])\s+(\d+)w\s*(?=,|$)")
WIDE = 853                      # CSS pixels across the screen at the usual zoom


def fitting(srcset, sizes):
    """The smallest picture in srcset that is wide enough here, or None if it does not say how wide they are."""
    found, at = [], 0
    while True:
        m = CANDIDATE.match(srcset, at)
        if not m:
            break
        found.append((int(m.group(2)), m.group(1)))
        at = m.end()
    if not found or srcset[at:].strip(" ,\t\n"):
        return None
    need = WIDE
    for size in re.split(r",(?![^(]*\))", sizes):
        m = re.match(r"\s*(\(.*\))?\s*([\d.]+)(px|vw|r?em)\s*$", size)
        rule = m and m.group(1)
        limit = re.match(r"\((max|min)-width:\s*([\d.]+)(px|r?em)\)$", rule) if rule else None
        if rule and not limit:
            continue
        if limit:
            edge = decimal(limit.group(2), 0) * (1 if limit.group(3) == "px" else 16)
            if (WIDE > edge) if limit.group(1) == "max" else (WIDE < edge):
                continue
        if m:
            need = decimal(m.group(2), WIDE) * {"px": 1, "vw": WIDE / 100.0}.get(m.group(3), 16)
        break
    found.sort()
    return next((url for w, url in found if w >= need * 0.9), found[-1][1])


PLAIN_PATH = re.compile(r"/(?![/.]|l/)(?:[\w~:@!$&*+,;=-]|[./](?![./]|$))*/?(?:\?[\w./~:@!$&*+,;=-]+)?(?:#[\w./~:@!$&*+,;=-]+)?\Z", re.A)
PLAIN_BASE = re.compile(r"https?://[a-z0-9.-]+(?::[1-9]\d*)?(?=/)")


@functools.lru_cache(4000)              # scripts send the same page again and again
def resolve(base, href):
    """Absolute http(s)/about URL for a link, or None if we cannot follow it."""
    if PLAIN_PATH.match(href):              # most links; nothing in them to change
        start = PLAIN_BASE.match(base)
        if start:
            return start.group() + href
    try:
        url = urllib.parse.urljoin(base, SPACE.sub(" ", href).strip())
        parts = urllib.parse.urlsplit(url)
        if parts.scheme == "about":
            # Web pages may not reach the browser's own pages.
            return url if base.startswith("about:") else None
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        # DuckDuckGo wraps results in a redirect; go straight there.
        if parts.hostname.endswith("duckduckgo.com") and parts.path == "/l/":
            target = urllib.parse.parse_qs(parts.query).get("uddg")
            if target and target[0].startswith(("http://", "https://")):
                url = target[0]
        return clean_url(url)
    except ValueError:
        return None


# What dom.js writes: values in double quotes, and no loose < anywhere.
TAG = re.compile(r'''<(?:/([a-zA-Z][\w-]*)|([a-zA-Z][\w-]*)((?: [\w:.-]+(?:="[^"]*")?)*))>''', re.A)
DOCTYPE = "<!DOCTYPE html>"
ATTRIBUTE = re.compile(r''' ([\w:.-]+)(?:="([^"]*)")?''', re.A)


# What most websites write. Anything odder is left to HTMLParser, which is three times as slow.
VALUE = r"""\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>=`]+(?=[\s>]))"""
ANY_TAG = re.compile(r"""<(?:/([a-zA-Z][a-zA-Z0-9:-]*)\s*>|([a-zA-Z][a-zA-Z0-9:-]*)((?:\s+[a-zA-Z_@:*.\[(#][^\s"'<>/=]*(?:%s)?)*)\s*(/?)>|!--(?!-?>)(.*?)--(!?)>|![dD][oO][cC][tT][yY][pP][eE][^>\["']*(?:"[^"]*"[^>"']*)*>)""" % VALUE, re.S)
ANY_VALUE = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>=`]+)))?""")
RAW_END = {tag: re.compile(r"</%s\s*>" % tag, re.I) for tag in ("script", "style")}


VIDEO = re.compile(r"""<video\b((?:[^>"']|"[^"]*"|'[^']*'){0,3000})>(.{0,20000}?)</video\s*>""", re.I | re.S)
SOURCE = re.compile(r"""<source\b((?:[^>"']|"[^"]*"|'[^']*'){0,3000})>""", re.I)
ANY_ATTRIBUTE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")


def video_link(match):
    """What stands in for a <video>: its picture, as a link that plays it full screen."""
    def read(text):
        return {k.lower(): html.unescape(a or b or c).strip() for k, a, b, c in ANY_ATTRIBUTE.findall(text)}
    a = read(match.group(1))
    files = [a] + [read(s) for s in SOURCE.findall(match.group(2))]
    files = [(f.get("src") or f.get("data-src") or "", f.get("type", "")) for f in files]
    files = [f for f in files if f[0] and not re.match(r"(?!https?:)[\w+.-]+:", f[0], re.I)]     # no blob: or data:
    # H.264 is the kindest to the console's processor.
    files.sort(key=lambda f: "av01" in f[1] or "vp9" in f[1] or "hvc1" in f[1]
               or not ("mp4" in f[1] or ".mp4" in f[0].lower()))
    say = functools.partial(html.escape, quote=True)
    poster = '<img src="%s" alt="" style="display:block;width:100%%">' % say(a["poster"]) if a.get("poster") else ""
    if not files:
        return poster
    wide = "max-width:%spx;" % a["width"] if a.get("width", "").isdigit() else ""
    return ('<a href="%s" data-video="1" class="%s" style="display:block;%sopacity:1;visibility:visible;background:#16191f;'
            'color:#ffffff;text-align:center;text-decoration:none">%s<span style="display:block;padding:9px;font:bold 16px '
            'sans-serif;color:#ffffff">\u25b6 Play video</span></a>' % (say(files[0][0]), say(a.get("class", "")), wide, poster))


# "Are you human" checks. Their frames run in place, see live.py. dom.js reads this too, so keep to what both know.
CHECKS = r"^https://(challenges\.cloudflare\.com/|([\w-]+\.)?hcaptcha\.com/|(www\.)?google\.com/recaptcha/|(www\.)?recaptcha\.net/recaptcha/)"

# Frames nobody wants to open: advertising, counters, checks for robots without scripts, buttons to share.
NO_FRAME = re.compile(r"""(^|\.)(googletagmanager\.com|google-analytics\.com|googlesyndication\.com|googleadservices\.com|doubleclick\.net|adtrafficquality\.google
    |hotjar\.com|criteo\.(com|net)|taboola\.com|outbrain\.com|amazon-adsystem\.com|adnxs\.com|hcaptcha\.com|recaptcha\.net|challenges\.cloudflare\.com
    |platform\.twitter\.com|addthis\.com|sharethis\.com)$""", re.X)
NO_FRAME_AT = re.compile(r"google\.[a-z.]+/recaptcha/|facebook\.com/(v[\d.]+/)?plugins/(like|share_button|customer_chat)|facebook\.com/tr\b|accounts\.google\.com/gsi/")
FRAMES = [(re.compile(r"(^|\.)(youtube(-nocookie)?\.com|youtu\.be)/(embed|live|shorts)/"), "YouTube video"), (re.compile(r"player\.vimeo\.com/video/"), "Vimeo video"),
          (re.compile(r"dailymotion\.com/embed/"), "Dailymotion video"), (re.compile(r"player\.twitch\.tv/"), "Twitch video"),
          (re.compile(r"(^|\.)google\.[a-z.]+/maps|maps\.google\.|openstreetmap\.org/export/embed"), "Map"),
          (re.compile(r"w\.soundcloud\.com/player|open\.spotify\.com/embed|bandcamp\.com/EmbeddedPlayer"), "Music"),
          (re.compile(r"docs\.google\.com/forms/"), "Form"), (re.compile(r"disqus\.com/embed/comments"), "Comments")]
FILM = re.compile(r"\.(mp4|m4v|webm|m3u8)$", re.I)
TOO_BIG = ("Vimeo video", "Map")        # these players and maps need what only big browsers have
FILM_NOTE = re.compile(r"""<meta\b(?=[^>]{0,2000}\b(?:property|name)\s*=\s*["']?(?:og:video(?::url|:secure_url)?|twitter:player:stream)["'\s])[^>]{0,2000}?\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)
TUBE = re.compile(r"youtube(?:-nocookie)?\.com/embed/([\w-]{11})(?:[?/]|$)")


def frame_name(url, title=""):
    """(what to call an embedded page, its kind), or None if it is not worth a box."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or NO_FRAME.search(host) or NO_FRAME_AT.search(host + parts.path):
        return None
    title = SPACE.sub(" ", title).strip()
    kind = next((name for pattern, name in FRAMES if pattern.search(host + parts.path)), None)
    if FILM.search(parts.path):
        kind = "Video"
    if title and title.lower() not in ("iframe", "embed", "frame", "youtube video player", "video player"):
        return title[:80], kind
    return kind or "Embedded page", kind


def film_in(page, source):
    """The address of the film an embedded player shows, if its page names one."""
    source = source[:300000]
    found = [a for a in (resolve(page.url, html.unescape(a or b or c)) for a, b, c in FILM_NOTE.findall(source)) if a and FILM.search(urllib.parse.urlsplit(a).path)]
    if not found and sum(i[0] == "word" for i in page.items) < 40:      # a player, not a page with a film in it
        found = [t.url for t in page.targets if isinstance(t, Link) and t.video and not t.frame]
    return found[0] if found else None


def shared(a, b):
    """How many characters the two begin with in common."""
    low, high = 0, min(len(a), len(b))
    while low < high:
        mid = (low + high + 1) // 2
        if a[low:mid] == b[low:mid]:
            low = mid
        else:
            high = mid - 1
    return low


def shared_end(a, b, start):
    """And how many they end with, not counting the first `start`."""
    low, high, x, y = 0, min(len(a), len(b)) - start, len(a), len(b)
    while low < high:
        mid = (low + high + 1) // 2
        if a[x - mid:x - low] == b[y - mid:y - low]:
            low = mid
        else:
            high = mid - 1
    return low


def plain(text):
    return text.replace("&lt;", "<").replace("&quot;", '"').replace("&amp;", "&") if "&" in text else text


@functools.lru_cache(6000)              # most tags are the same as before a change
def attributes(text):
    """Of a tag that dom.js wrote. Whoever gets them must not change them."""
    return {k.lower(): plain(v) for k, v in ATTRIBUTE.findall(text)}


@functools.lru_cache(3000)
def any_attributes(text):
    """The same, of any website."""
    return {k.lower(): REFERENCE.sub(referred, v) if "&" in v else v for k, v in ((k, a or b or c) for k, a, b, c in ANY_VALUE.findall(text))}


REFERENCE = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*)[;=]?")


def referred(match):
    """&amp; and the like, but not in "?a=1&copy=2"."""
    ref = match.group()
    return html.unescape(ref) if ref[1] == "#" or ref[-1] != "=" and ref[1:] in html.entities.html5 else ref


GONE = re.compile(r"display\s*:\s*none", re.I)


class Page(HTMLParser):
    """Parses into self.items: tuples whose first element is the kind.

    ("word", text, style, space_before)  ("br",)  ("nl",)  ("gap", px)  ("indent", n)
    ("hr",)  ("img", url, alt, w, h, link)  ("field", Field)  ("anchor", id)
    """

    def __init__(self, url, source="", js=False, scripts=False, embedded=None):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.embedded = embedded or {}      # address of a frame -> frames.Inside, to be shown in place
        self.shown = 0          # how many of them are
        self.serial = 0         # its number, if scripts made it
        self.live = []          # (frames.Inside, number of its frame) for those with scripts
        self.scripts = scripts  # they will run, so <noscript> does not apply
        self.html = ""
        self.targets = []       # every Link and Field, in reading order
        self._marks = []        # (position, tag, text to insert) for styled_html
        self._at = None         # position of the current tag, if feed_ours() is at work
        self.url = self.base = url
        self.title = ""
        self.items = []
        self.refresh = None
        self.drawn = False      # a script made a picture on it
        self.js = js            # content comes from our own dom.js, with node ids
        self._taps = []         # [tag, depth] of open clickable elements
        self._styles = []
        self._style = Style()
        self._space = False
        self._skip = None       # (tag, depth)
        self._frame = None      # (position, attributes) of an open <iframe>
        self._pre = 0
        self._lists = []
        self._mark = None
        self._form = None
        self._select = None
        self._option = None
        self._textarea = None
        self._button = None
        self._in_title = False
        self._cells = 0
        self._rests = []        # places where the parser was between things, for follow()
        if source:
            self.feed(source)
            self.close()
        self.title = SPACE.sub(" ", self.title).strip()

    def again(self, embedded):
        """The same page with these embedded pages shown. What was typed stays."""
        page = Page(self.url, self.html, self.js, self.scripts, embedded)
        page.title, page.serial, page.refresh = self.title, self.serial, self.refresh
        for old, new in zip([t for t in self.targets if not t.inner], [t for t in page.targets if not t.inner]):
            if isinstance(old, Field) and isinstance(new, Field):
                new.value, new.checked = old.value, old.checked
        return page

    def feed(self, data):
        fresh = not self.html
        if "<video" in data or "<VIDEO" in data:
            data = VIDEO.sub(video_link, data)
        self.html += data
        if not (fresh and (self.feed_ours(data) if self.js else self.feed_usual(data))):
            HTMLParser.feed(self, data)

    def feed_ours(self, data):
        """Much faster than HTMLParser, for what dom.js wrote. False if it did not."""
        done = len(DOCTYPE) if data.startswith(DOCTYPE) else 0
        tokens, sheet = [], 0
        for m in TAG.finditer(data, done):
            at = m.start()
            if at < sheet:                      # inside <style>
                continue
            if at > done:
                tokens.append((done, data[done:at], None, None))
                if data.find("<", done, at) >= 0:
                    return False
            end, tag, attrs = m.groups()
            done = m.end()
            if end:
                tokens.append((at, None, end.lower(), None))
            elif tag == "style":
                sheet = done = data.find("</style>", done) + 8
                if done < 8:
                    return False
            else:
                tokens.append((at, None, tag.lower(), attrs))
        if data.find("<", done) >= 0:
            return False
        if done < len(data):
            tokens.append((done, data[done:], None, None))
        start, end, words = self.handle_starttag, self.handle_endtag, self.handle_data
        for n in range(0, len(tokens), 50):
            if tokens[n][1] is None:
                self._rest(tokens[n][0])
            for self._at, text, tag, attrs in tokens[n:n + 50]:         # as in _take()
                if text is not None:
                    if not self._skip:
                        words(plain(text))
                elif attrs is None:
                    end(tag)
                elif self._skip and tag != self._skip[0]:
                    pass
                elif attrs:
                    start(tag, attributes(attrs) if len(attrs) < 1000 else attributes.__wrapped__(attrs))      # no long data: pictures in memory
                else:
                    start(tag, ())
        self._at = None
        return True

    def _take(self, at, text, tag, attrs):
        """One tag or text of what dom.js wrote."""
        self._at = at
        if text is not None:
            if not self._skip:
                self.handle_data(plain(text))
        elif attrs is None:
            self.handle_endtag(tag)
        elif self._skip and tag != self._skip[0]:
            pass
        elif attrs:
            self.handle_starttag(tag, attributes(attrs) if len(attrs) < 1000 else attributes.__wrapped__(attrs))      # no long data: pictures in memory
        else:
            self.handle_starttag(tag, ())

    # -- the same page once more, a little changed
    def _state(self):
        """All that what follows depends on, to compare; or None while something is open that is hard to compare."""
        if self._skip or self._frame or self._taps or self._select or self._option or self._textarea or self._button or self._in_title or self._form \
                or self._style.link or any(style.link for _, style in self._styles):
            return None
        last = self.items[-1] if self.items else None
        return (self._style.key(), tuple([(tag, style.key()) for tag, style in self._styles]), self._space, self._pre, tuple([tuple(x) for x in self._lists]),
                self._cells, self.base, self.title, self.refresh, last is not None and last is self._mark,
                last and (last[0], last[1] if last[0] == "gap" else last[0] == "word" and last[2].link is not None))

    def _rest(self, at):
        state = self._state()
        if state:
            self._rests.append((at, len(self.items), len(self.targets), len(self._marks), self.items[-1] if self.items else None, state,
                                self._style, list(self._styles)))

    @classmethod
    def follow(cls, old, url, source):
        """Page(url, source, js=True) for a source that is mostly that of `old`: only what changed is looked at. None if it cannot be done."""
        was = old.html
        if not old._rests or old.embedded or old.shown or old.url != url or "<video" in source or "<VIDEO" in source or not source.startswith(DOCTYPE):
            return None
        same = shared(was, source)
        tail = shared_end(was, source, same)
        begin = next((r for r in reversed(old._rests) if r[0] < same), None)
        if not begin:
            return None
        moved, ends = len(source) - len(was), len(was) - tail
        after = [r for r in old._rests if r[0] >= max(ends, begin[0] + 1)]
        self = cls(url, js=True)
        self.html = source
        at, items, targets, marks, last, state, self._style, styles = begin
        self._styles, self._space, self._pre, self._lists = list(styles), state[2], state[3], [list(x) for x in state[4]]
        self._cells, self.base, self.title, self.refresh = state[5:9]
        self.items, self.targets, self._marks = old.items[:items], old.targets[:targets], old._marks[:marks]
        if last and last[0] == "gap":
            self.items[-1] = last               # it may have grown later
        self._mark = self.items[-1] if state[9] else None
        self._rests = [r for r in old._rests if r[0] <= at]
        self.drawn = "data-drawn" in source

        done, sheet, count, meets = at, 0, 0, {r[0] + moved: r for r in after}
        met = None
        for m in TAG.finditer(source, at):
            here = m.start()
            if here < sheet:                    # inside <style>
                continue
            if here > done:
                if source.find("<", done, here) >= 0:
                    return None
                self._take(done, source[done:here], None, None)
            if here in meets:
                met = meets[here]
                if self._state() == met[5]:
                    break
                met = None
            count += 1
            if count % 50 == 0:
                self._rest(here)
            end, tag, attrs = m.groups()
            done = m.end()
            if end:
                self._take(here, None, end.lower(), None)
            elif tag == "style":
                sheet = done = source.find("</style>", done) + 8
                if done < 8:
                    return None
            else:
                self._take(here, None, tag.lower(), attrs)
        else:
            if source.find("<", done) >= 0:
                return None
            if done < len(source):
                self._take(done, source[done:], None, None)
        self._at = None
        kept = [(0, targets)]
        if met:
            at, items, targets, marks = met[:4]
            more, put, new = len(self.items) - items, len(self.targets) - targets, len(self._marks) - marks
            rest = old._marks[marks:]
            if (put or moved) and any(isinstance(m[1], tuple) for m in rest):      # an embedded page
                return None
            if put:
                rest = [(p, tag, ' data-t="%d"' % (int(extra[9:-1]) + put) if extra.startswith(' data-t="') else extra) for p, tag, extra in rest]
            if moved:
                rest = [(p + moved, tag, extra) for p, tag, extra in rest]
            self._marks += rest
            if items and self.items[-1][0] == "gap":
                self.items[-1] = old.items[items - 1]
            self.items += old.items[items:]
            kept.append((len(self.targets), len(self.targets) + len(old.targets) - targets))
            self.targets += old.targets[targets:]
            self._rests += [(r[0] + moved, r[1] + more, r[2] + put, r[3] + new) + r[4:] for r in old._rests if r[0] >= at]
        self._fresh_fields(kept)
        return self

    def _fresh_fields(self, kept):
        """Fields that come from an older page go back to what the source says: what was typed is not part of it."""
        new, forms = {}, {}
        for first, end in kept:
            for n in range(first, end):
                f = self.targets[n]
                if not isinstance(f, Field):
                    continue
                if id(f.form) not in forms:
                    form = forms[id(f.form)] = Form(f.form.action, f.form.method)
                    form.files = f.form.files
                    for g in f.form.fields:
                        copy = new[id(g)] = Field(form, g.kind, g.name, g.default)
                        copy.jsid, copy.submit_value, copy.disabled, copy.hint, copy.options = g.jsid, g.submit_value, g.disabled, g.hint, g.options
                        copy.multiple, copy.accept = g.multiple, g.accept
                        if g.kind in ("checkbox", "radio", "submit", "button", "image"):
                            copy.value = g.value
                            copy.checked = copy.was_checked = g.was_checked
                        form.fields.append(copy)
                self.targets[n] = new[id(f)]
        if new:
            self.items = [("field", new[id(i[1])]) if i[0] == "field" and id(i[1]) in new else i for i in self.items]

    def feed_usual(self, data):
        """Does what HTMLParser would. False if there is something in it that better goes that way."""
        done, tokens = 0, []
        match, loose = ANY_TAG.match, data.find
        while True:
            at = loose("<", done)
            if at < 0:
                break
            m = match(data, at)
            if not m or m.group(6):
                return False
            if at > done:
                tokens.append((done, data[done:at], None, None, None))
            done = m.end()
            end, tag, attrs, closed = m.group(1, 2, 3, 4)
            if end:
                tokens.append((at, None, end.lower(), None, None))
            elif tag:
                tag = tag.lower()
                if tag in ("title", "textarea", "plaintext", "xmp", "noembed", "noframes"):
                    # Tags count for nothing inside these; how much of that HTMLParser knows depends on its version.
                    if tag not in ("title", "textarea") or closed or data[loose("<", done):][:len(tag) + 3].lower() != "</%s>" % tag:
                        return False
                tokens.append((at, None, tag, attrs, closed))
                if tag in RAW_END and not closed:
                    m = RAW_END[tag].search(data, done)
                    if not m or "<!--" in data[done:m.start()] and tag == "script":
                        return False
                    if m.start() > done:
                        tokens.append((done, data[done:m.start()], None, None, "raw"))
                    tokens.append((m.start(), None, tag, None, None))
                    done = m.end()
        if done < len(data):
            tokens.append((done, data[done:], None, None, None))
        start, words = self.handle_starttag, self.handle_data
        for self._at, text, tag, attrs, more in tokens:
            if text is not None:
                if not self._skip:
                    words(html.unescape(text) if "&" in text and not more else text)
            elif attrs is None:
                self.handle_endtag(tag)
            elif self._skip and tag != self._skip[0]:
                pass
            elif not more or tag not in SKIP:   # <svg/> has no end tag to wait for
                start(tag, {} if not attrs else any_attributes(attrs) if len(attrs) < 1000 else any_attributes.__wrapped__(attrs))
        self._at = None
        return True

    def styled_html(self):
        """The source, with data-t="n" on whatever self.targets[n] stands for."""
        starts, at = [0], self.html.find("\n")
        while at >= 0:
            starts.append(at + 1)
            at = self.html.find("\n", at + 1)
        out, done = [], 0
        for at, tag, extra in self._marks:
            if isinstance(tag, tuple):          # <iframe>, up to its end tag: a box stands in for it
                at, end = [starts[p[0] - 1] + p[1] if isinstance(p, tuple) else p for p in (at, tag[0])]
                if at >= done:
                    out += [self.html[done:at], extra]
                    done = end
                continue
            if isinstance(at, tuple):           # line and column
                at = starts[at[0] - 1] + at[1]
            at += 1 + len(tag)
            if at < done or self.html[at - len(tag):at].lower() != tag:
                continue
            out += [self.html[done:at], extra]
            done = at
        return "".join(out) + self.html[done:]

    # -- helpers
    def _insert(self, tag, extra):
        """Add this to the current tag in styled_html()."""
        self._marks.append((self._here(), tag, extra))

    def _here(self):
        return self.getpos() if self._at is None else self._at

    def _target(self, tag, target):
        self._insert(tag, ' data-t="%d"' % len(self.targets))
        self.targets.append(target)
        return target

    def _box(self, at, a, end):
        """A link in place of an <iframe>. pagehost treats <x-frame> as the frame, so the page's styles for it hold."""
        src = next((a[k] for k in ("src", "data-src", "data-lazy-src") if a.get(k, "").strip() not in ("", "about:blank")), None)
        url = resolve(self.base, src) if src else None
        if not url or "hidden" in a or any(re.match(r"\s*[01](px)?\s*$", a.get(k, "")) for k in ("width", "height")) \
                or re.search(r"(display\s*:\s*none|visibility\s*:\s*hidden|(^|[;\s])(width|height)\s*:\s*[01](px)?\s*(;|$))", a.get("style", ""), re.I):
            return
        if self.js and a.get("data-live"):
            self._live(at, a, end)
            return
        named = frame_name(url, a.get("title", ""))
        if not named:
            return
        name, works = named[0], named[1] not in TOO_BIG
        host = urllib.parse.urlsplit(url).hostname
        host = host[4:] if host.startswith("www.") else host
        link = Link(url)
        link.frame, link.video = (name, works), bool(FILM.search(urllib.parse.urlsplit(url).path))
        link.kind = named[1]
        say, film = functools.partial(html.escape, quote=True), TUBE.search(url)
        kept = "".join(' %s="%s"' % (k, say(a[k])) for k in ("id", "class", "style", "width", "height", "data-jsn", "data-scope") if a.get(k))
        inside = self.embedded.get(url)
        if inside and self.shown < 5:
            self.shown += 1
            first = len(self.targets) + 1
            self._marks.append((at, (end,), '<x-frame%s data-full="1" data-t="%d">%s</x-frame>' % (kept, first - 1, inside.markup(self.shown, first))))
            self.targets.append(link)
            self.targets.extend(inside.targets)
            return
        shot = "background:#16191f url(https://i.ytimg.com/vi/%s/hqdefault.jpg) center/cover" % film.group(1) if film else "background:#16191f"
        words = ('<span style="display:block;max-width:100%%;box-sizing:border-box;padding:8px 14px;border-radius:8px;background:rgba(22,25,31,.85);'
                 'color:#ffffff;font:bold 16px/1.3 sans-serif;letter-spacing:0;text-transform:none;text-align:center">%s<span style="display:block;'
                 'font:14px/1.3 sans-serif;color:#aab4c4">%s</span></span>' % (say(name), say(("\u25b6 Open %s" if works else "%s, does not work here") % host)))
        self._marks.append((at, (end,), '<x-frame%s data-t="%d"><span style="display:flex;align-items:center;justify-content:center;box-sizing:border-box;'
                            'width:100%%;height:100%%;overflow:hidden;%s">%s</span></x-frame>' % (kept, len(self.targets), shot, words)))
        self.targets.append(link)
        self._break(6)
        self._push("\0frame", link=link)
        self.handle_data("%s (%s)" % (name, host))
        self._pop("\0frame")
        self._break(6)

    def _live(self, at, a, end):
        """A frame whose scripts run, see live.py: what it shows, or that it is on its way."""
        kept = "".join(' %s="%s"' % (k, html.escape(a[k])) for k in ("id", "class", "style", "width", "height", "data-jsn", "data-scope") if a.get(k))
        inside = self.embedded.get("live:" + a["data-live"])
        if hasattr(inside, "markup"):
            self.shown += 1
            first = len(self.targets) + 1
            self._marks.append((at, (end,), '<x-frame%s data-live="1" data-t="%d">%s</x-frame>' % (kept, first - 1, inside.markup(self.shown, first))))
            self.targets.append(Link(None))
            self.targets.extend(inside.targets)
            self.live.append((inside, int((a.get("data-jsn") or "0").rstrip("s"))))
            self._break(6)
            self.handle_data("(A check that only shows when Page style is on.)")        # for the simple view
            self._break(6)
            return
        words = "This check does not run here." if getattr(inside, "failed", None) else "Loading the check ..."
        self._marks.append((at, (end,), '<x-frame%s data-live="1" data-t="%d"><span style="display:block;padding:8px;font:14px/1.3 sans-serif;color:#444;background:#eee">%s</span></x-frame>' % (kept, len(self.targets), words)))
        self.targets.append(Link(None))
        self._break(6)
        self.handle_data(words)
        self._break(6)

    def _break(self, gap=0):
        self._space = False
        if not self.items or self.items[-1] is self._mark:     # keep a bullet with its text
            return
        if gap:
            if self.items[-1][0] == "gap":
                self.items[-1] = ("gap", max(gap, self.items[-1][1]))
            else:
                self.items.append(("gap", gap))
        elif self.items[-1][0] not in ("nl", "br", "gap"):
            self.items.append(("nl",))

    def _push(self, tag, **changes):
        self._styles.append((tag, self._style))
        s = self._style
        new = Style(s.size, s.bold, s.kind, s.link)
        for key, value in changes.items():
            setattr(new, key, value)
        self._style = new

    def _pop(self, tag):
        for i in range(len(self._styles) - 1, -1, -1):
            if self._styles[i][0] == tag:
                self._style = self._styles[i][1]
                del self._styles[i:]
                return

    # -- parser callbacks
    def handle_startendtag(self, tag, attrs):
        if tag not in SKIP:             # <svg/> has no end tag to wait for
            self.handle_starttag(tag, attrs)

    def handle_starttag(self, tag, attrs):
        if self._skip:
            if tag == self._skip[0]:
                self._skip = (tag, self._skip[1] + 1)
            return
        a = attrs if isinstance(attrs, dict) else {k: (v or "") for k, v in attrs}
        self.drawn = self.drawn or "data-drawn" in a
        jsid = int(a.get("data-jsid") or 0) if self.js else 0
        if self._taps and tag == self._taps[-1][0] and tag not in VOID:
            self._taps[-1][1] += 1
        if tag in SKIP or tag == "noscript" and self.scripts:
            self._skip = (tag, 1)
            self._frame = (self._here(), a) if tag == "iframe" else None
            return
        if tag in HIDEABLE and ("hidden" in a or "style" in a and GONE.search(a["style"])):
            self._skip = (tag, 1)
            return
        if a.get("id") or (tag == "a" and a.get("name")):
            self.items.append(("anchor", a.get("id") or a["name"]))

        if tag == "main" or tag == "h1":
            self.items.append(("anchor", "\0" + tag))

        if tag == "title" and not self.title:
            self._in_title = True
        elif tag == "base" and a.get("href"):
            self.base = resolve(self.url, a["href"]) or self.base
        elif tag == "meta" and a.get("http-equiv", "").lower() == "refresh":
            m = re.match(r"\s*(\d+)\s*[;,]\s*url\s*=\s*['\"]?([^'\"]+)", a.get("content", ""), re.I)
            if m and int(m.group(1)) <= 10:
                self.refresh = resolve(self.base, m.group(2))
        elif tag == "br":
            self.items.append(("br",))
            self._space = False
        elif tag == "hr":
            self._break(6)
            self.items.append(("hr",))
            self._break(6)
        elif tag == "a":
            self._pop("a")
            url = resolve(self.base, a["href"]) if a.get("href") else None
            if url or jsid:
                link = Link(url, a.get("download") if "download" in a else None, jsid)
                link.video = "data-video" in a and bool(url)
                self._push("a", link=self._target("a", link))
            else:
                self._push("a")
        elif tag == "img":
            self._image(a, self._target("img", Link(None, None, jsid)) if jsid else None)
        elif tag in ("input", "select", "textarea", "button"):
            self._control(tag, a)
        elif tag == "option" and self._select:
            self._end_option()
            self._option = ["", a.get("value"), "selected" in a]
        elif tag in ("b", "strong", "th"):
            self._push(tag, bold=True)
        elif tag in ("small", "sub", "sup"):
            self._push(tag, size=-1)
        elif tag in ("i", "em", "cite", "code", "kbd", "samp", "tt"):
            self._push(tag, kind="accent")
        if tag in ("td", "th"):
            if self._cells:
                self._space = True
                self._word("|", Style(kind="dim"))
                self._space = True
            self._cells += 1

        if jsid and "data-jsclick" in a and tag not in VOID and tag != "a":
            if tag in BLOCK:
                self._break(GAPS.get(tag, 0))
            self._push("\0tap", link=self._target(tag, Link(None, None, jsid)))
            self._taps.append([tag, 1])
        if tag in BLOCK and tag != "hr":
            self._break(GAPS.get(tag, 0))
            if tag in HEADS:
                self._push(tag, size=HEADS[tag], bold=True, kind="head")
            elif tag in ("ul", "ol"):
                self._lists.append([tag, 0])
                self.items.append(("indent", 1))
            elif tag in ("blockquote", "dd"):
                self.items.append(("indent", 1))
            elif tag == "li":
                mark = "\u2022"
                if self._lists:
                    self._lists[-1][1] += 1
                    if self._lists[-1][0] == "ol":
                        mark = "%d." % self._lists[-1][1]
                self._word(mark, Style(kind="dim"))
                self._mark = self.items[-1]
                self._space = True
            elif tag == "pre":
                self._pre += 1
            elif tag == "tr":
                self._cells = 0
            elif tag == "form":
                method = "POST" if a.get("method", "").lower() == "post" else "GET"
                action = resolve(self.base, a.get("action") or self.url)
                self._form = Form(action, method)
                self._form.files = a.get("enctype", "").strip().lower() == "multipart/form-data"

    def handle_endtag(self, tag):
        if self._skip:
            if tag == self._skip[0]:
                depth = self._skip[1] - 1
                self._skip = (tag, depth) if depth else None
                if self._frame and not depth:
                    (at, a), self._frame = self._frame, None
                    self._box(at, a, self._here())
            return
        if self._taps and tag == self._taps[-1][0]:
            self._taps[-1][1] -= 1
            if not self._taps[-1][1]:
                self._taps.pop()
                self._pop("\0tap")
        if tag == "title":
            self._in_title = False
        elif tag == "option":
            self._end_option()
        elif tag == "select" and self._select:
            self._end_option()
            if not self._select.value and self._select.options:
                self._select.value = self._select.options[0][1]
            self._select.default = self._select.value
            self._select = None
        elif tag == "textarea" and self._textarea:
            self._textarea.default = self._textarea.value
            self._textarea = None
        elif tag == "button" and self._button:
            field, self._button = self._button, None
            field.value = SPACE.sub(" ", field.value).strip() or field.default or "Button"
        elif tag in ("a", "b", "strong", "th", "small", "sub", "sup", "i", "em",
                     "cite", "code", "kbd", "samp", "tt"):
            self._pop(tag)
        if tag in BLOCK and tag != "hr":
            if tag in HEADS:
                self._pop(tag)
            elif tag in ("ul", "ol") and self._lists:
                self._lists.pop()
                self.items.append(("indent", -1))
            elif tag in ("blockquote", "dd"):
                self.items.append(("indent", -1))
            elif tag == "pre":
                self._pre = max(0, self._pre - 1)
            elif tag == "form":
                self._form = None
            self._break(GAPS.get(tag, 0))

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        elif self._option is not None:
            self._option[0] += data
        elif self._select:
            return
        elif self._textarea:
            self._textarea.value += data
        elif self._button:
            self._button.value += data
        elif self._pre:
            for i, line in enumerate(data.replace("\r", "").split("\n")):
                if i:
                    self.items.append(("br",))
                if line:
                    self.items.append(("word", line.expandtabs(4), self._style, False))
        else:
            parts = SPACE.split(data)
            for i, word in enumerate(parts):
                if i:
                    self._space = True
                if word:
                    self._word(word, self._style)

    def _word(self, word, style):
        word = INVISIBLE.sub("", word)
        if not word:
            return
        last = self.items[-1] if self.items else None
        if last and last[0] == "word" and last[2].link and style.link and last[2].link is not style.link:
            self._space = True          # menus rely on CSS to keep links apart
        self.items.append(("word", word, style, self._space))
        self._space = False

    def _image(self, a, link=None):
        src = a.get("src", "")
        fits = fitting(a["srcset"], a.get("sizes", "")) if " " in a.get("srcset", "").strip() else None
        if fits:
            src = fits
            self._insert("img", ' src="%s"' % html.escape(src))
        if not src or src.startswith("data:"):
            src = a.get("data-src") or a.get("data-lazy_src") or a.get("data-original") or ""
            if src:
                self._insert("img", ' src="%s"' % html.escape(src))
        url = resolve(self.base, src) if src else None

        def number(name):
            m = re.match(r"\d+", a.get(name, ""))
            return int(m.group()) if m else 0
        w, h = number("width"), number("height")
        if (w and w < 4) or (h and h < 4):      # tracking pixels, spacers
            return
        alt = SPACE.sub(" ", a.get("alt", "")).strip()
        if url or alt:
            self.items.append(("img", url, alt, w, h, link or self._style.link))
            self._space = False

    def _control(self, tag, a):
        kind = {"input": a.get("type", "text").lower(), "select": "select",
                "textarea": "textarea",
                "button": a.get("type", "submit").lower() or "submit"}[tag]
        if self.js and kind in ("button", "reset"):
            kind = "submit"             # the page's script decides what it does
        if kind == "reset" or kind == "button":
            if tag == "button":
                self._skip = (tag, 1)
            return
        form = self._form
        if form is None:
            form = Form(resolve(self.base, self.url), "GET")
        field = Field(form, kind, a.get("name", ""), a.get("value", ""))
        field.jsid = int(a.get("data-jsid") or 0) if self.js else 0
        field.submit_value = a.get("value", "")
        field.disabled = "disabled" in a
        field.hint = a.get("placeholder") or a.get("aria-label") or a.get("title") or a.get("name", "")
        if kind == "file":
            field.value = field.default = a.get("data-files", "") if self.js else ""
            field.hint = "Choose files..." if "multiple" in a else "Choose a file..."
            field.multiple, field.accept, field.files = "multiple" in a, a.get("accept", ""), []
        elif kind == "range":
            field.scale = tuple(decimal(a.get(k), d) for k, d in (("min", 0.0), ("max", 100.0), ("step", 1.0)))
        elif kind in ("checkbox", "radio"):
            field.value = a.get("value", "on")
            field.checked = field.was_checked = "checked" in a
        elif kind == "image":
            field.value = a.get("alt") or "Submit"
        elif kind == "submit" and tag == "input":
            field.value = a.get("value") or "Submit"
        elif tag == "button":
            field.value = ""
            field.default = a.get("title") or a.get("aria-label") or ""
            self._button = field
        form.fields.append(field)
        if tag == "select":
            self._select = field
            field.value = ""
        elif tag == "textarea":
            self._textarea = field
        if kind != "hidden":
            self._target(tag, field)
            if kind == "file":
                self._insert(tag, ' value="%s"' % html.escape(field.label(), quote=True))
            self.items.append(("field", field))
            self._space = True

    def _end_option(self):
        if self._option is None or not self._select:
            return
        text, value, selected = self._option
        self._option = None
        text = SPACE.sub(" ", text).strip()
        self._select.options.append((text, text if value is None else value))
        if selected:
            self._select.value = self._select.options[-1][1]


def file_type(path):
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


def form_request(form, clicked=None):
    """(url, post_body_or_None) for submitting a form."""
    pairs = []
    for f in form.fields:
        if not f.name or f.disabled:
            continue
        if f.kind in ("checkbox", "radio") and not f.checked:
            continue
        if f.kind in ("submit", "image"):
            if f is clicked:
                pairs.append((f.name, f.submit_value))
            continue
        if f.kind == "file":
            pairs += [(f.name, (os.path.basename(p), file_type(p), p)) for p in f.files] or [(f.name, ("", "application/octet-stream", None))]
            continue
        pairs.append((f.name, f.value))
    if form.files and form.method == "POST":
        import net                  # which imports this one
        return form.action, net.multipart(pairs)
    pairs = [(k, v[0] if isinstance(v, tuple) else v) for k, v in pairs]
    body = urllib.parse.urlencode(pairs)
    if form.method == "POST":
        return form.action, body.encode("ascii")
    parts = urllib.parse.urlsplit(form.action)
    return urllib.parse.urlunsplit(parts[:3] + (body, "")), None


class Box:
    __slots__ = ("x", "y", "w", "h", "kind", "data", "style", "focus", "item")

    def __init__(self, x, w, h, kind, data, style=None, focus=None, item=0):
        self.x, self.y, self.w, self.h = x, 0, w, h
        self.kind, self.data, self.style, self.focus, self.item = kind, data, style, focus, item


class Layout:
    measured, serial, zoom, ready, whole, sides, bars = None, 0, 0, True, True, (), ()      # see styled.StyledLayout
    """Places a Page's items in lines `width` pixels wide.

    measure(text, size, bold) -> (w, h);  image_size(url) -> (w, h) or None
    """

    def __init__(self, page, width, measure, image_size, margin=10):
        self.page = page
        self.lines = []         # [(top, height, [Box])]
        self.targets = []       # [(Link or Field, [Box])], in reading order
        self.anchors = {}
        self.height = 0
        self._index = {}
        self._y = 8
        left = margin
        right = width - margin
        self._line = []
        x = left
        blank = 0           # empty space already above the next line
        _, base_h = measure("Ag", 0, False)

        def flush(min_h=0):
            nonlocal x, blank
            if self._line:
                blank = 0
                h = max(b.h for b in self._line) + 3
                for b in self._line:
                    b.y = self._y + h - 3 - b.h
                self.lines.append((self._y, h, self._line))
                self._y += h
                self._line = []
            elif blank + min_h <= base_h * 2:
                self._y += min_h
                blank += min_h
            x = left

        depth = 0
        for n, item in enumerate(page.items):
            kind = item[0]
            if kind == "word":
                _, text, style, space = item
                w, h = measure(text, style.size, style.bold)
                gap = measure(" ", style.size, style.bold)[0] if space and self._line else 0
                if x + gap + w > right and self._line:
                    flush()
                    gap = 0
                while w > right - x:            # longer than a whole line
                    cut = max(1, int(len(text) * (right - x) / w))
                    while cut > 1 and measure(text[:cut], style.size, style.bold)[0] > right - x:
                        cut -= 1
                    if cut >= len(text):
                        break
                    head, text = text[:cut], text[cut:]
                    self._add(Box(x, right - x, h, "text", head, style, style.link, n))
                    flush()
                    w, h = measure(text, style.size, style.bold)
                last = self._line[-1] if self._line else None
                if last and last.kind == "text" and last.style.key() == style.key():
                    last.data += (" " if gap else "") + text      # one run, one texture
                    last.w += gap + w
                else:
                    self._add(Box(x + gap, w, h, "text", text, style, style.link, n))
                x += gap + w
            elif kind == "br":
                flush(base_h)
            elif kind == "nl":
                flush()
            elif kind == "gap":
                flush()
                if item[1] > blank:         # neighbouring gaps overlap, as in CSS
                    self._y += item[1] - blank
                    blank = item[1]
            elif kind == "indent":
                flush()
                depth = max(0, depth + item[1])
                left = margin + 18 * min(depth, 6)
                x = left
            elif kind == "hr":
                flush()
                self._add(Box(left, right - left, 2, "hr", None, item=n))
                flush()
            elif kind == "anchor":
                self.anchors.setdefault(item[1], self._y)
            elif kind == "img":
                _, url, alt, w, h, link = item
                size = image_size(url) if url else False
                if size is False:               # failed, or nothing to load
                    if alt:
                        style = Style(-1, False, "dim" if not link else "text", link)
                        tw, th = measure(alt, -1, False)
                        while tw > right - left and len(alt) > 4:
                            alt = alt[:-4].rstrip(".") + "..."
                            tw, th = measure(alt, -1, False)
                        if x + tw > right:
                            flush()
                        self._add(Box(x, tw, th, "text", alt, style, link, n))
                        x += tw + 6
                    continue
                if size and not (w and h):
                    w, h = size
                known = bool(w and h)
                w, h = (w, h) if known else (64, 40)
                scale = min(1.0, float(right - left) / w, 360.0 / h)
                w, h = max(1, int(w * scale)), max(1, int(h * scale))
                if x + w > right and self._line:
                    flush()
                self._add(Box(x, w, h, "img", (url, alt), None, link, n))
                x += w + 4
            elif kind == "field":
                field = item[1]
                tw, th = measure(field.label(), 0, False)
                if field.kind in ("checkbox", "radio"):
                    w = tw + 6
                elif field.kind in ("submit", "image", "select", "file"):
                    w = tw + 20
                else:
                    w = 260
                w = min(w, right - left)
                if x + 6 + w > right and self._line:
                    flush()
                x += 6 if self._line else 0
                self._add(Box(x, w, th + 8, "field", field, None, field, n))
                x += w + 6
        flush()
        self.height = self._y + 12

    def _add(self, box):
        self._line.append(box)
        if box.focus is not None:
            key = id(box.focus)
            if key not in self._index:
                self._index[key] = len(self.targets)
                self.targets.append((box.focus, []))
            self.targets[self._index[key]][1].append(box)

    def find(self, words):
        """Boxes of every place where some words are, as styled.Painter.find()."""
        text, boxes, starts, out = "", [], [], []
        for _, _, line in self.lines:
            end = None
            for b in line:
                if b.kind == "text" and b.data.strip():
                    if end is None or b.x - end > 1:        # else a word that is half bold, say
                        text += " "
                    starts.append(len(text))
                    boxes.append(b)
                    text += b.data.lower().strip()
                    end = b.x + b.w
        words = words.lower()
        at = text.find(words)
        while at >= 0 and len(out) < 500:
            first, last = bisect.bisect_right(starts, at) - 1, bisect.bisect_left(starts, at + len(words))
            out.append(boxes[first:last])
            at = text.find(words, at + len(words))
        return out
