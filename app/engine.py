"""JavaScript for one page: starts js/jshost, answers its requests.

The host process runs code from the web. It is locked down itself, and nothing
it says is trusted here either: this side decides what may be fetched, which
cookies go along, and which answers a page may read.
"""

import base64
import hashlib
import ipaddress
import json
import os
import platform
import queue
import random
import re
import shlex
import subprocess
import threading
import time
import urllib.error
import urllib.parse

import cache
import memory
import net
import sockets
import sound
from page import CHECKS, Page, clean_url

JS_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "js")
MAX_LINE = 32 * 1024 * 1024
MAX_REQUESTS = 400              # per page
STORAGE = {}                    # (kind, origin) -> {key: value}; memory only
SCRIPTS = {}                    # url -> source, so the next page of a site is faster
SCRIPTS_MAX = 12 * 1024 * 1024
WORTH_KEEPING = 10000           # characters; smaller scripts compile fast enough
SMALL_FILE = 1536 * 1024        # what scripts may read of a chosen file; larger ones they can only send
SIMPLE_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data", "text/plain")
FORBIDDEN = {"host", "cookie", "origin", "referer", "content-length", "connection", "user-agent",
             "accept-encoding", "transfer-encoding", "upgrade", "te", "trailer", "keep-alive", "expect", "via"}


def command():
    override = os.environ.get("BROWSER_JSHOST")
    if override:
        return shlex.split(override)
    path = os.path.join(JS_DIR, "jshost-" + platform.machine())
    return [path] if os.path.exists(path) else None


def environment():
    """dom.js, compiled if possible."""
    ready = os.path.join(JS_DIR, "dom.bin")
    return ready if os.path.exists(ready) else os.path.join(JS_DIR, "dom.js")


def build():
    """Changes with the engine: compiled scripts only fit the one that made them."""
    out = []
    for path in command()[-1:] + [environment()]:
        try:
            stat = os.stat(path)
            out.append("%d %d" % (stat.st_size, stat.st_mtime))
        except OSError:
            out.append("?")
    return " ".join(out)


def origin(url):
    p = urllib.parse.urlsplit(url)
    port = p.port or {"https": 443, "http": 80}.get(p.scheme)
    default = {"https": 443, "http": 80}.get(p.scheme) == port
    return "%s://%s%s" % (p.scheme, p.hostname, "" if default else ":%d" % port)


def same_site(a, b):
    """Rough registrable-domain match; when unsure it says no."""
    a, b = (urllib.parse.urlsplit(u).hostname or "" for u in (a, b))
    if a == b:
        return True
    x, y = a.split("."), b.split(".")
    if x[-1].isdigit() or min(len(x), len(y)) < 2:
        return False
    n = 2 if len(x[-2]) > 3 else 3              # example.com, example.co.uk
    return min(len(x), len(y)) >= n and x[-n:] == y[-n:]


def private(url):
    """Addresses inside the home network."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return host == "localhost" or "." not in host or host.endswith((".local", ".lan", ".home", ".internal", ".localhost"))


# Static imports in minified modules, and scripts named in the page.
IMPORTS = re.compile(r"""(?:\bfrom|\bimport)\s*["']((?:\.{0,2}/|https?://)[^"'\s]{1,300})["']""")
IN_PAGE = re.compile(r"""<(?:script\b[^>]*?\bsrc|link\b(?=[^>]*\bmodulepreload)[^>]*?\bhref)\s*=\s*["']?([^"'\s>]+)""", re.I)


class Engine:
    embedded = family = None    # see frames.py and live.py
    home, place, inner = True, "", False

    def __init__(self, url, html, size=(640, 422), ads=False, dark=False, family=None, frame=None, worker=None, place=None):
        self.url, self.origin, self.ads = url, origin(url), ads
        self.family = family(self) if family else None          # its frames that run scripts, see live.py
        self.place, self.home, about = "", True, None           # what its storage is kept under, besides its origin; may it have cookies?
        if frame:                       # it is one of them itself
            self.family, self.home, about = frame
            self.place = place if place is not None else "" if self.home else " in " + about["above"][-1]
        self.inner = bool(frame)
        self.files = {}                 # token -> path: what the reader chose for this page, see body()
        self.behind = False             # did it take long to read the last one?
        self.newest = None              # the page as its scripts wrote it last
        self.events = queue.Queue()     # for the main loop: (type, message)
        self.alive = True
        self.started = time.time()
        self.loading = True
        self.depth = 0                  # history.pushState entries to go back through
        self.requests = 0
        self.logged = 0
        self.seq = 0
        self.finished = 0
        self.build = build()
        self.lines = {}                 # number -> open WebSocket or EventSource
        self.sounds = sound.Sounds(self)
        self.playing = {}               # what the page says about its music: title, by, next, previous
        self.keys = set()               # names of scripts it may send back compiled
        self.jobs = queue.Queue()       # requests of the page
        self.letters = queue.Queue()    # messages to it; on their own, so a click never waits for a download
        self.lock = threading.Lock()
        self.flights, self.early, self.coming = {}, set(), queue.Queue()
        self.flight_lock = threading.Lock()
        self.proc = subprocess.Popen(
            command() + [environment()], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=None, close_fds=True, cwd="/")
        memory.first(self.proc, 900 if frame else 700)
        # The picture stays smooth. Not with preexec_fn: that copies this whole process first,
        # which is slow on the console, and refused when memory is short.
        try:
            os.setpriority(os.PRIO_PROCESS, self.proc.pid, os.getpriority(os.PRIO_PROCESS, 0) + 5)
        except OSError:                         # it ended already
            pass
        for _ in range(4):
            threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.writer, daemon=True).start()
        threading.Thread(target=self.reader, daemon=True).start()
        for _ in range(5):
            threading.Thread(target=self.scout, daemon=True).start()
        found = re.search(r"<base\b[^>]*?\bhref\s*=\s*[\"']?([^\"'\s>]+)", html[:50000], re.I)
        base = urllib.parse.urljoin(url, found.group(1)) if found else url
        for ref in IN_PAGE.findall(html)[:60]:
            self.ahead(base, ref.replace("&amp;", "&"))
        self.post({"t": "load", "url": url, "html": html, "ua": net.USER_AGENT,
                   "width": size[0], "height": size[1], "ads": ads, "dark": dark,
                   "cookies": self.cookies(), "frame": about, "worker": worker, "live": CHECKS if self.family else None,
                   "local": STORAGE.get(("local", self.origin + self.place), {}),
                   "session": STORAGE.get(("session", self.origin + self.place), {})})

    def cookies(self):
        """Those that scripts may see. A frame of another site has none, so that it cannot follow anybody from site to site."""
        return net.page_cookies(self.url) if self.home else ""

    def post(self, message):
        """Queued and written by a thread: a busy script must not block the screen."""
        self.letters.put(message)

    def user(self, message):
        self.seq += 1
        self.post(dict(message, seq=self.seq))
        return self.seq

    def worked(self):
        """Seconds of processor time it has used."""
        try:
            with open("/proc/%d/stat" % self.proc.pid) as fh:
                times = fh.read().rpartition(")")[2].split()
            return (int(times[11]) + int(times[12])) / float(os.sysconf("SC_CLK_TCK"))
        except (OSError, ValueError, IndexError):
            return 0.0

    def stop(self):
        self.alive = False
        if self.family and not self.inner:
            self.family.stop()
        for line in list(self.lines.values()):
            line.close()
        self.sounds.stop()
        try:
            self.proc.kill()
        except OSError:
            pass
        for _ in range(4):
            self.jobs.put(None)
        for _ in range(5):
            self.coming.put(None)
        self.letters.put(None)
        # Close our end quietly; there may be unsent data for the dead process.
        threading.Thread(target=self._close, daemon=True).start()

    def _close(self):
        with self.lock:
            try:
                self.proc.stdin.close()
            except (OSError, ValueError):
                pass

    def _write(self, message, raw=b""):
        if raw:                                 # follows right after the line; "raw" has to come first
            message = dict({"raw": len(raw)}, **message)
        data = (json.dumps(message) + "\n").encode("utf-8") + raw
        with self.lock:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def writer(self):
        while True:
            message = self.letters.get()
            if message is None or not self.alive:
                return
            self._write(message)

    def worker(self):
        while True:
            job = self.jobs.get()
            if job is None or not self.alive:
                return
            kind, m = job
            try:
                answer = self.fetch(m) if kind == "fetch" else self.script(m)
            except urllib.error.HTTPError as exc:
                answer = {"error": "http %d" % exc.code}
            except Exception as exc:            # any site, any failure
                answer = {"error": str(getattr(exc, "reason", exc))[:200]}
            answer["id"] = m["id"]
            answer["cookies"] = self.cookies()
            self._write(answer, answer.pop("code", b""))

    def reader(self):
        out = self.proc.stdout
        while self.alive:
            line = out.readline(MAX_LINE)
            if not line.endswith(b"\n"):
                break
            try:
                m = json.loads(line.decode("utf-8", "replace"))
                if m.get("t") == "code":
                    size = int(m["n"])
                    code = out.read(size) if 0 < size <= MAX_LINE else b""
                    if len(code) != size:
                        break
                    if m.get("k") in self.keys:
                        self.keys.discard(m["k"])
                        cache.save_code(m["k"], self.origin, code)
                    continue
                self.receive(m.get("t"), m)
            except Exception as exc:            # malformed on purpose, perhaps
                print("js: bad message:", type(exc).__name__, exc)
        wanted = not self.alive
        try:
            self.proc.kill()
        except OSError:             # it ended by itself just now
            pass
        code = self.proc.wait()
        if not wanted:                          # crashed, out of memory, or locked out
            print("js: engine stopped by itself, exit status", code)
        self.alive = False
        self.events.put(("dead", {"killed": not wanted and code == -9}))

    def receive(self, kind, m):
        if kind in ("fetch", "script"):
            m["id"] = int(m["id"])
            self.requests += 1
            if self.requests > MAX_REQUESTS:
                self.post({"id": m["id"], "error": "too many requests"})
            else:
                self.jobs.put((kind, m))
        elif kind == "dom":
            # Parsed here, off the main thread; only the newest one gets drawn.
            began = time.time()
            url, source = str(m.get("base") or self.url), str(m["html"])[:net.MAX_PAGE * 2]
            page = Page.follow(self.newest, url, source) if self.newest and not self.embedded and not self.newest.live and "data-live=" not in source else None
            if not page:
                page = Page(url, "", js=True, embedded=self.inside())
                page.feed(source)
                page.close()
            self.newest = page
            page.title = str(m.get("title") or "")[:300]
            page.serial = int(m.get("n") or 0)
            if self.inner:
                self.family.heard(self, "dom", page)
            else:
                self.events.put(("dom", page))
            took = time.time() - began
            if took > 0.03 or self.behind:      # the page's scripts should not be faster than we are
                self.behind = took > 0.03
                self.post({"t": "took", "ms": int(took * 1000)})
        elif kind == "cookie":
            if self.home:
                net.set_page_cookie(self.url, str(m["v"]))
        elif kind == "store":
            self.store(m)
        elif kind == "log":
            self.logged += 1
            if self.logged <= 40:
                print("js:", str(m.get("m"))[:400])
        elif kind == "loaded":
            self.loading = False
            print("js: page ready, %.1f s" % (time.time() - self.started))
            self.events.put(("loaded", m))
            if self.inner:
                self.family.heard(self, "loaded")
        elif kind == "frame":
            if self.family:
                self.family.receive(self, m)
        elif kind == "done":
            self.finished = max(self.finished, int(m["seq"]))
        elif kind == "choose":
            m["node"] = int(m["node"])
            self.events.put((kind, m))
        elif kind == "dialog":
            m["id"] = int(m["id"])
            self.events.put((kind, m))
        elif kind == "url":
            new = clean_url(str(m["url"]))
            if origin(new) == self.origin:
                self.url = new
                self.events.put((kind, dict(m, url=new)))
        elif kind == "line":
            line = self.lines.get(int(m["n"]))
            if m.get("do") == "open":
                sockets.begin(self, m)
            elif line and m.get("do") == "send":
                line.send(m)
            elif line and m.get("do") == "close":
                line.close(m)
        elif kind == "sound":
            data = m.get("data")
            self.sounds.receive(m, self.playable, None if data is None else base64.b64decode(str(data)))
        elif kind == "media":
            self.playing = {"title": str(m.get("title") or ""), "by": str(m.get("by") or ""), "next": bool(m.get("next")), "previous": bool(m.get("previous"))}
        elif kind == "scroll":
            self.events.put((kind, float(m["y"])))
        elif kind in ("nav", "back"):
            self.events.put((kind, m))

    def inside(self):
        """What to show in place of the frames in this page."""
        return dict(self.embedded or {}, **self.family.shown(self)) if self.family else self.embedded

    def store(self, m):
        if m.get("kind") not in ("local", "session"):
            return
        box = STORAGE.setdefault((m["kind"], self.origin + self.place), {})
        if m.get("k") is None:
            box.clear()
        elif m.get("v") is None:
            box.pop(str(m["k"]), None)
        elif sum(len(k) + len(v) for k, v in box.items()) + len(str(m["v"])) < 2000000:
            box[str(m["k"])] = str(m["v"])

    # ------------------------------------------------------------ requests
    def same_site(self, url):
        return same_site(self.url, url)

    def elsewhere(self, url):
        return origin(url) != self.origin

    def check(self, url):
        url = clean_url(str(url))
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            raise net.FetchError("blocked: address type")
        if private(url) and not private(self.url):
            raise net.FetchError("blocked: a website may not reach into your home network")
        if url.startswith("http:") and self.url.startswith("https:"):
            raise net.FetchError("blocked: insecure request from a secure page")
        return url

    def playable(self, url):
        """The address of a sound, checked. Like other browsers: http from a secure page becomes https."""
        return self.check("https:" + url[5:] if url.startswith("http:") and self.url.startswith("https:") else url)

    def script(self, m):
        url = self.check(m["url"])
        body = self.source(url)
        answer = {"status": 200, "url": url, "headers": {}, "size": len(body)}
        if "usingWebAudio" in body:             # Howler, see quiet.js
            answer["howler"] = True
        if len(body) >= WORTH_KEEPING and cache.FOLDER:
            what = "\n".join((self.build, "module" if m.get("module") else "", url, body))
            key = hashlib.sha256(what.encode("utf-8", "replace")).hexdigest()
            code = None if m.get("plain") else cache.load_code(key, self.origin)
            if code:
                net.STATS["compiled"] += 1
                answer["code"] = code
                return answer
            self.keys.add(key)
            answer["key"] = key
        answer["body"] = body
        return answer

    def source(self, url):
        """Text of a script. Several threads may ask for it; one fetches."""
        if url in SCRIPTS:
            return SCRIPTS[url]
        with self.flight_lock:
            mine = url not in self.flights
            flight = self.flights.setdefault(url, [threading.Event(), None, None])
        if not mine:
            flight[0].wait(30)
            if flight[1] is None:
                raise flight[2] or net.FetchError("timed out")
            return flight[1]
        try:
            raw, ctype, _ = cache.get(url, self.origin, "*/*", net.MAX_PAGE, self.url, check=self.check,
                                      cookies=same_site(self.url, url), cancelled=lambda: not self.alive)
            if "html" in ctype or "json" in ctype:      # not a script: do not hand it over
                raise net.FetchError("not a script")
            body = net.decode(raw, ctype)
        except Exception as exc:
            flight[2] = exc
            flight[0].set()
            raise
        if sum(map(len, list(SCRIPTS.values()))) + len(body) > SCRIPTS_MAX:
            SCRIPTS.clear()
        SCRIPTS[url] = flight[1] = body
        flight[0].set()
        for ref in IMPORTS.findall(body):       # what it needs will be asked for next
            self.ahead(url, ref)
        return body

    def ahead(self, base, ref):
        """Fetch a script before the page gets to it."""
        try:
            url = self.check(urllib.parse.urljoin(base, ref))
        except (ValueError, UnicodeError, net.FetchError):
            return
        with self.flight_lock:
            if url in SCRIPTS or url in self.flights or url in self.early or len(self.early) >= 150:
                return
            self.early.add(url)
        self.coming.put(url)

    def scout(self):
        while True:
            url = self.coming.get()
            if url is None or not self.alive:
                return
            try:
                self.source(url)
            except Exception:                   # reported if the page really asks for it
                pass

    def fetch(self, m):
        """fetch() / XMLHttpRequest, with the same-origin policy applied."""
        url = self.check(m["url"])
        method = str(m.get("method") or "GET").upper()
        if method not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            raise net.FetchError("blocked: method")
        headers = {}
        for k, v in dict(m.get("headers") or {}).items():
            k, v = str(k).lower(), str(v)
            if k in FORBIDDEN or k.startswith(("sec-", "proxy-")) or not k.replace("-", "").replace("_", "").isalnum() \
                    or "\n" in v or "\r" in v:
                continue
            headers[k] = v.encode("latin-1", "replace").decode("latin-1")
        body = m.get("body")
        body = self.body(body) if body is not None and method not in ("GET", "HEAD") else None
        cross = origin(url) != self.origin
        # Like SameSite=Lax cookies: never sent along to an unrelated site.
        cookies = self.home and (not cross or m.get("credentials") == "include" and same_site(self.url, url))
        sent = dict(headers)
        sent.setdefault("accept", "*/*")
        sent["accept-encoding"] = "gzip"
        if cross or method not in ("GET", "HEAD"):
            sent["origin"] = self.origin
        if cross:
            odd = [k for k in headers if k not in ("accept", "accept-language", "content-type")]
            if headers.get("content-type", "text/plain").split(";")[0].strip().lower() not in SIMPLE_TYPES:
                odd.append("content-type")
            if odd or method not in ("GET", "HEAD", "POST"):
                self.preflight(url, method, sorted(odd))
        try:
            resp = net.request(url, body, sent, self.url, cookies=cookies, method=method)
        except urllib.error.HTTPError as exc:
            resp = exc                          # a 404 is an answer too
        with resp:
            final = self.check(resp.geturl())
            if origin(final) != self.origin:
                self.allowed(resp, cookies)
            text = net.decode(net.read_limited(resp, net.MAX_PAGE, lambda: not self.alive),
                              resp.headers.get("Content-Type"))
            shown = {k.lower(): v for k, v in resp.headers.items()
                     if k.lower() not in ("set-cookie", "set-cookie2", "content-encoding", "content-length")}
            return {"status": resp.code, "body": text, "url": final, "headers": shown}

    def body(self, parts):
        """What to send: text, or a list of text, {"b": base64} and {"f": token of a chosen file, "from", "to"}."""
        if not isinstance(parts, list):
            return str(parts).encode("utf-8")
        out, room = [], net.MAX_UPLOAD + 1024 * 1024
        for p in parts:
            if not isinstance(p, dict):
                raw = str(p).encode("utf-8")
            elif "f" in p:
                path, start, end = self.files.get(str(p["f"])), int(p["from"]), int(p["to"])
                if not path or not 0 <= start <= end or end - start > room:
                    raise net.FetchError("blocked: not a file that was chosen")
                with open(path, "rb") as fh:
                    fh.seek(start)
                    raw = fh.read(end - start)
                if len(raw) != end - start:
                    raise net.FetchError("the file changed meanwhile")
            else:
                raw = base64.b64decode(str(p["b"]))
            room -= len(raw)
            if room < 0:
                raise net.FetchError("too much to send at once")
            out.append(raw)
        return b"".join(out)

    def choose(self, node, paths, kinds):
        """Tell the page which files the reader chose. Returns the message for it."""
        files = []
        for path, kind in zip(paths, kinds):
            token, stat = "%032x" % random.SystemRandom().getrandbits(128), os.stat(path)
            self.files[token] = path
            one = {"token": token, "name": os.path.basename(path), "size": stat.st_size, "type": kind, "time": int(stat.st_mtime * 1000)}
            if stat.st_size <= SMALL_FILE:      # scripts can look into it, to show a preview
                with open(path, "rb") as fh:
                    one["data"] = base64.b64encode(fh.read()).decode()
            files.append(one)
        return {"t": "files", "node": node, "files": files}

    def allowed(self, resp, credentials):
        who = (resp.headers.get("Access-Control-Allow-Origin") or "").strip()
        if who != self.origin and (credentials or who != "*"):
            raise net.FetchError("blocked: the other site does not allow it (CORS)")
        if credentials and (resp.headers.get("Access-Control-Allow-Credentials") or "").lower() != "true":
            raise net.FetchError("blocked: the other site does not allow it (CORS)")

    def preflight(self, url, method, odd):
        ask = {"origin": self.origin, "access-control-request-method": method}
        if odd:
            ask["access-control-request-headers"] = ",".join(odd)
        with net.request(url, None, ask, None, cookies=False, method="OPTIONS") as resp:
            self.allowed(resp, False)
            split = lambda name: {x.strip().lower() for x in (resp.headers.get(name) or "").split(",")}
            methods, names = split("Access-Control-Allow-Methods"), split("Access-Control-Allow-Headers")
        if method not in ("GET", "HEAD", "POST") and method.lower() not in methods and "*" not in methods:
            raise net.FetchError("blocked: method not allowed (CORS)")
        if any(h not in names and ("*" not in names or h == "authorization") for h in odd):
            raise net.FetchError("blocked: header not allowed (CORS)")


def available():
    return command() is not None


def wanted(html):
    """Is there anything to run?"""
    low = html.lower()
    return "<script" in low or "<audio" in low or " onclick=" in low or " onsubmit=" in low
