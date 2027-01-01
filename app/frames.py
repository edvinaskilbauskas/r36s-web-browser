"""Small embedded pages shown in place: an <iframe> with a form, a table or some words, and no scripts.

What another website wrote goes into the middle of a page here, so it is written anew: every tag gets closed, and nothing
can end the box it is in. pagehost keeps the style sheets apart. What does not fit stays a box that opens the page.
"""

import html
import re
import urllib.parse
from html.parser import HTMLParser

import engine
import net
from page import NO_FRAME, NO_FRAME_AT, Field, Page, film_in, frame_name, resolve

MOST = 3                        # embedded pages in one page
LARGEST = 300000                # characters of one
VOID = {"area", "br", "col", "hr", "img", "input", "link", "source", "track", "wbr"}
LOOSE = {"p", "li", "dt", "dd", "option", "optgroup", "tr", "td", "th", "thead", "tbody", "tfoot", "colgroup", "caption"}      # end without an end tag
WHOLE = {"script", "template", "title", "object", "math", "foreignobject", "desc", "audio", "canvas", "iframe", "noembed", "noframes", "xmp"}      # left out with all in them
APART = {"base", "meta", "embed", "applet", "marquee", "frame", "frameset", "plaintext", "head", "noscript", "param", "image", "x-html", "x-object"}    # only the tag is
ADDRESS = {"src", "poster", "background"}
NAME = re.compile(r"[a-z][a-z0-9-]*\Z")
OF_CSS = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^\s"')]*))\s*\)|@import\s+(?:"([^"]*)"|'([^']*)')""", re.I)
FIXED = re.compile(r"position\s*:\s*fixed", re.I)
NEEDS_SCRIPTS = re.compile(r"(enable|turn on|requires?|need|without) java ?script|java ?script (is |to be )?(disabled|required|enabled|turned off)", re.I)


class Inside:
    """An embedded page that can be shown: its address, its targets, and what to write in place of the frame."""

    def __init__(self, url, targets, text):
        self.url, self.targets, self.text = url, targets, text

    def markup(self, number, first):
        """number: of the embedded page. first: of its first target among all of the page."""
        return '<object data-in="%d">%s</object>' % (number, re.sub("\0(\\d+)", lambda m: str(first + int(m.group(1))), self.text))


class Rewrite(HTMLParser):
    def __init__(self, page, numbers=None):
        self.numbers = numbers              # of a page with scripts: where the numbers of its elements begin, see live.py
        HTMLParser.__init__(self, convert_charrefs=True)
        self.base, self.count = page.base, len(page.targets)
        self.out, self.open, self.skip, self.style, self.body = [], [], None, False, False
        self.feed(page.styled_html())
        self.close()
        while self.open:
            self.out.append("</%s>" % self.open.pop())

    def css(self, text):
        if self.numbers is not None:            # what stands still in its window does so in its box
            text = FIXED.sub("position:absolute", text)

        def there(m):
            url = next((g for g in m.groups() if g is not None), "")
            if not url.startswith(("data:", "#")):
                url = resolve(self.base, url) or ""
            url = '"%s"' % url.replace('"', "%22").replace("\\", "%5C").replace("\n", "")
            return "@import " + url if m.group()[0] == "@" else "url(%s)" % url
        return OF_CSS.sub(there, text)

    def attributes(self, tag, attrs):
        out, seen = [], set()
        for name, value in attrs:
            value = value or ""
            if name in seen or not re.match(r"[a-z_:@][\w:.@-]*\Z", name) or name.startswith("on") or name in ("data-in", "data-full", "data-live", "data-jsid") \
                    or self.numbers is None and name in ("data-drawn", "data-jsn", "data-scope"):
                continue
            if name == "data-jsn":
                number = value[:-1] if value.endswith("s") else value       # "s": and how it looks
                if not (number.isascii() and number.isdigit()) or int(number) >= 10000000:
                    continue
                value = str(self.numbers + int(number)) + value[len(number):]
            seen.add(name)
            if name == "data-t":
                if not (value.isdigit() and int(value) < self.count):
                    continue
                value = "\0" + value
            elif name == "style":
                value = self.css(value)
            elif name in ADDRESS or name == "href" and tag == "link":
                value = value if value.startswith("data:") else resolve(self.base, value) or ""
            elif name == "srcset":
                value = re.sub(r"(^|,\s+|\s,)\s*([^\s,]\S*)", lambda m: m.group(1) + (resolve(self.base, m.group(2)) or m.group(2)), value)
            if name != "data-t":
                value = value.replace("\0", "")
            out.append(' %s="%s"' % (name, html.escape(value, quote=True)))
        return "".join(out)

    def handle_starttag(self, tag, attrs):
        if self.skip:
            self.skip[1] += tag == self.skip[0]
            return
        if tag in WHOLE and not (tag == "canvas" and self.numbers is not None):
            self.skip = [tag, 1]
            return
        if tag in APART and not (tag == "image" and self.numbers is not None and "svg" in self.open) or not NAME.match(tag) or self.style or self.open and self.open[-1] == "textarea":
            return
        if tag in ("html", "body"):
            if "x-" + tag in self.open or tag == "html" and self.open:
                return
            tag = "x-" + tag
        elif tag == "link" and "stylesheet" not in (dict(attrs).get("rel") or "").lower():
            return
        elif tag == "x-frame" and not any(k == "data-t" and (v or "").isdigit() and int(v) < self.count for k, v in attrs):
            return
        if not self.open and tag != "x-html":
            self.out.append("<x-html>")
            self.open.append("x-html")
        if "x-body" not in self.open and tag not in ("x-html", "x-body", "style", "link"):
            self.out.append("<x-body>")
            self.open.append("x-body")
        self.out.append("<%s%s>" % (tag, self.attributes(tag, attrs)))
        if tag not in VOID:
            self.open.append(tag)
        self.style = tag == "style"

    def handle_startendtag(self, tag, attrs):
        if tag in WHOLE:
            return
        before = len(self.open)
        self.handle_starttag(tag, attrs)
        if "svg" in self.open[:before] and len(self.open) > before:     # elsewhere <div/> is open
            self.out.append("</%s>" % self.open.pop())

    def handle_endtag(self, tag):
        if self.skip:
            self.skip[1] -= tag == self.skip[0]
            if not self.skip[1]:
                self.skip = None
            return
        if tag not in self.open:             # also html and body: they stay open to the end
            return
        if tag in LOOSE:                        # the last one; what is open in it may go on
            for n in range(len(self.open) - 1, -1, -1):
                if self.open[n] == tag:
                    del self.open[n]
                    break
                if self.open[n] not in LOOSE and (tag != "p" or self.open[n] in ("table", "svg", "button")):
                    return                      # it ended when that began
            self.out.append("</%s>" % tag)
            return
        while self.open:
            last = self.open.pop()
            if last not in LOOSE or last == tag:
                self.out.append("</%s>" % last)
            if last == tag:
                break
        self.style = False

    def handle_data(self, data):
        if self.skip:
            return
        if self.style:
            self.out.append(re.sub(r"<(?=[/!])", r"\\3c ", self.css(data)).replace("\0", ""))
            return
        if "x-body" not in self.open:
            if not data.strip():
                return
            if not self.open:
                self.out.append("<x-html>")
                self.open.append("x-html")
            self.out.append("<x-body>")
            self.open.append("x-body")
        self.out.append(html.escape(data.replace("\0", ""), quote=False))


def allowed(headers, url, top):
    """Does the embedded page let this one show it?"""
    same = engine.origin(url) == engine.origin(top)
    policy = " ".join(headers.get_all("Content-Security-Policy") or [])
    found = re.search(r"frame-ancestors([^;,]*)", policy, re.I)
    if found:                                   # then the older header does not count
        host = urllib.parse.urlsplit(top).hostname or ""
        for word in found.group(1).lower().split():
            name = urllib.parse.urlsplit(word if "://" in word else "https://" + word).hostname or "" if "'" not in word else ""
            if word == "*" or word == "'self'" and same or word in ("https:", "http:") and top.startswith(word) \
                    or name and (host == name or name.startswith("*.") and host.endswith(name[1:])):
                return True
        return False
    old = " ".join(headers.get_all("X-Frame-Options") or []).lower()
    return not old or "allowall" in old or "sameorigin" in old and same


def fits(link, top):
    """Is this frame of the page at top worth asking for?"""
    parts = urllib.parse.urlsplit(link.url or "")
    if parts.scheme not in ("http", "https") or link.video or not link.frame or link.kind or urllib.parse.urldefrag(link.url)[0] == urllib.parse.urldefrag(top)[0]:
        return False
    return not (top.startswith("https:") and parts.scheme == "http") and (not engine.private(link.url) or engine.private(top))


def made(url, text):
    """An Inside, or None if the page needs scripts, asks for a password, or has nothing to show."""
    if len(text) >= LARGEST:
        return None
    page = Page(url, text)
    fields = [t for t in page.targets if isinstance(t, Field)]
    words = [i[1] for i in page.items if i[0] == "word"]
    if page.refresh or any(f.kind == "password" for f in fields) or film_in(page, text):
        return None
    busy = engine.wanted(text)
    if busy and NEEDS_SCRIPTS.search(" ".join(words[:300])) and len(words) < 60:
        return None
    if len(words) < (25 if busy else 1) and not (len(fields) > 1 and any(f.form and f.form.action for f in fields)) \
            and (busy or not any(i[0] == "img" for i in page.items)):
        return None
    for target in page.targets:
        target.inner = True
    return Inside(url, page.targets, "".join(Rewrite(page).out))


def load(url, top):
    """Ask for an embedded page of the one at top, and make an Inside of it, or None."""
    resp = net.request(url, None, {"Accept-Encoding": "gzip"}, top, timeout=15, cookies=engine.same_site(url, top))
    try:
        final = resp.geturl()
        parts = urllib.parse.urlsplit(final)
        host = parts.hostname or ""
        kind = (resp.headers.get("Content-Type") or "").lower()
        if getattr(resp, "code", 200) != 200 or "html" not in kind or not allowed(resp.headers, final, top) or NO_FRAME.search(host) or NO_FRAME_AT.search(host + parts.path) \
                or (engine.private(final) and not engine.private(top)) or (frame_name(final) or (0, 1))[1]:
            return None
        return made(final, net.decode(net.read_limited(resp, LARGEST), kind))
    finally:
        resp.close()
