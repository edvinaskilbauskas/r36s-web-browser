"""Fetching pages and downloading files. Standard library only, no SDL."""

import email.message
import gzip
import http.client
import http.cookiejar
import io
import os
import random
import re
import select
import shutil
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib

from page import clean_url

USER_AGENT = "Mozilla/5.0 (Linux; aarch64) HandheldBrowser/1.0"
MAX_PAGE = 4 * 1024 * 1024
MAX_IMAGE = 3 * 1024 * 1024
KEEP_FREE = 50 * 1024 * 1024        # never fill the card completely
CHUNK = 128 * 1024

# Extension -> folders under /roms that make sense for it, best first.
ROM_DIRS = {
    ".gb": ["gb"], ".gbc": ["gbc", "gb"], ".sgb": ["sgb", "gb"], ".gba": ["gba"], ".nes": ["nes", "famicom"], ".unf": ["nes", "famicom"],
    ".fds": ["fds", "nes"], ".sfc": ["snes", "sfc"], ".smc": ["snes", "sfc"], ".fig": ["snes", "sfc"], ".swc": ["snes", "sfc"],
    ".bs": ["satellaview"], ".md": ["megadrive", "genesis"], ".gen": ["megadrive", "genesis"], ".smd": ["megadrive", "genesis"],
    ".68k": ["megadrive", "genesis"], ".sms": ["mastersystem"], ".gg": ["gamegear"], ".32x": ["sega32x"], ".sg": ["sg-1000"],
    ".a26": ["atari2600"], ".a52": ["atari5200"], ".a78": ["atari7800"], ".j64": ["atarijaguar"], ".jag": ["atarijaguar"],
    ".lnx": ["atarilynx"], ".st": ["atarist"], ".xex": ["atari800"], ".atr": ["atari800"],
    ".pce": ["pcengine", "turbografx"], ".sgx": ["supergrafx"], ".ws": ["wonderswan"], ".wsc": ["wonderswancolor", "wonderswan"],
    ".ngp": ["ngp"], ".ngc": ["ngpc"], ".vb": ["virtualboy"], ".z64": ["n64"],
    ".n64": ["n64"], ".v64": ["n64"], ".ndd": ["n64dd"], ".nds": ["nds"], ".d64": ["c64"], ".t64": ["c64"], ".crt": ["c64"], ".prg": ["c64"],
    ".adf": ["amiga"], ".ipf": ["amiga"], ".lha": ["amiga"], ".hdf": ["amiga"], ".wad": ["doom"], ".pk3": ["doom"],
    ".tzx": ["zxspectrum"], ".z80": ["zxspectrum"], ".mx1": ["msx"], ".mx2": ["msx2", "msx"], ".cdt": ["amstradcpc"],
    ".pbp": ["psx", "psp"], ".cue": ["psx", "segacd", "saturn"], ".cso": ["psp"], ".gdi": ["dreamcast"], ".cdi": ["dreamcast"],
    ".chd": ["psx", "segacd", "dreamcast", "saturn"], ".vec": ["vectrex"], ".mgw": ["gameandwatch"], ".sv": ["supervision"],
    ".p8": ["pico-8"], ".tic": ["tic80"], ".uze": ["uzebox"], ".min": ["pokemonmini"], ".col": ["coleco"], ".int": ["intellivision"],
}


MAX_UPLOAD = 20 * 1024 * 1024       # all files of one form


class Upload(bytes):
    """The body of a request that is not a simple form. Pages keep it for a reload."""
    type = "multipart/form-data"


def multipart(pairs):
    """pairs: [(name, text)] and [(name, (file name, type, path or None))]."""
    mark, out = "----handheld%032x" % random.SystemRandom().getrandbits(128), []

    def named(text):
        return re.sub(r"\r?\n|\r", "%0D%0A", text).replace('"', "%22").encode("utf-8")
    for name, value in pairs:
        out.append(b"--" + mark.encode() + b'\r\nContent-Disposition: form-data; name="' + named(name) + b'"')
        if isinstance(value, tuple):
            raw = b""
            if value[2]:
                with open(value[2], "rb") as fh:
                    raw = fh.read(MAX_UPLOAD + 1)
                if len(raw) > MAX_UPLOAD:
                    raise FetchError("The file is too large to send.")
            out += [b'; filename="' + named(value[0]) + b'"\r\nContent-Type: ' + value[1].encode() + b"\r\n\r\n", raw, b"\r\n"]
        else:
            out += [b"\r\n\r\n", re.sub(r"\r?\n|\r", "\r\n", value).encode("utf-8"), b"\r\n"]
    out.append(b"--" + mark.encode() + b"--\r\n")
    body = Upload(b"".join(out))
    body.type = "multipart/form-data; boundary=" + mark
    return body


class FetchError(Exception):
    pass


class Cancelled(Exception):
    pass


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme not in ("http", "https"):
            raise urllib.error.HTTPError(newurl, code, "unsupported redirect", headers, fp)
        return urllib.request.HTTPRedirectHandler.redirect_request(
            self, req, fp, code, msg, headers, clean_url(newurl))


# What a page cost, for the log: connections opened, requests, answers from the card.
STATS = {"opened": 0, "requests": 0, "kept": 0, "compiled": 0, "bytes": 0}


class _Response(http.client.HTTPResponse):
    """Hands its connection back once it has been read to the end."""
    lender = None

    def close(self):
        lender, self.lender = self.lender, None
        complete = self.isclosed() and not self.will_close
        http.client.HTTPResponse.close(self)
        if lender:
            lender(complete)


class _Connections:
    """Open connections, for the next request to the same server.

    A page needs 50 to 100 files from a handful of servers. Setting up a secure
    connection for each costs several round trips and a lot of processor time.
    """
    IDLE, PER_SERVER, TOTAL = 25, 6, 24         # seconds, connections

    def __init__(self):
        self.coming = {}                        # key -> set once a connection made ahead is there, or failed
        self.lock, self.free = threading.Lock(), []     # (since, key, connection), oldest first

    def take(self, key):
        found, coming = None, self.coming.get(key)
        if coming:                              # it began earlier than we could
            coming.wait(8)
        with self.lock:
            limit = time.monotonic() - self.IDLE
            stale = [c for c in self.free if c[0] < limit]
            self.free = [c for c in self.free if c[0] >= limit]
            for n in range(len(self.free) - 1, -1, -1):
                if self.free[n][1] == key:
                    found = self.free.pop(n)[2]
                    if getattr(found, "unused", False):     # the server may have greeted us; if it is closed, open() finds out
                        found.unused = False
                        return self.leave(stale, found)
                    break
        self.leave(stale)
        if found:
            try:        # nothing should arrive on an idle one, except that it was closed
                if found.sock and not select.select([found.sock], [], [], 0)[0]:
                    return found
            except (OSError, ValueError):
                pass
            found.close()
        return None

    @staticmethod
    def leave(stale, found=None):
        for _, _, old in stale:
            old.close()
        return found

    def prepare(self, key, make):
        """Connect already, for a request that is likely to come."""
        with self.lock:
            limit = time.monotonic() - self.IDLE + 5
            if key in self.coming or any(c[1] == key and c[0] > limit for c in self.free):
                return False
            done = self.coming[key] = threading.Event()
        conn = make(key[1], timeout=8)
        conn.response_class = _Response
        try:
            conn.connect()
            STATS["opened"] += 1
            conn.unused = True
            self.give(key, conn)
        except Exception:
            conn.close()
            raise
        finally:
            del self.coming[key]
            done.set()
        return True

    def give(self, key, conn):
        drop = []
        with self.lock:
            self.free.append((time.monotonic(), key, conn))
            same = [c for c in self.free if c[1] == key]
            if len(same) > self.PER_SERVER:
                drop.append(same[0])
            elif len(self.free) > self.TOTAL:
                drop.append(self.free[0])
            for c in drop:
                self.free.remove(c)
        for c in drop:
            c[2].close()

    def open(self, req, make):
        """Like urllib's do_open, but with a connection that may have been used before."""
        key = (req.type, req.host)
        headers = dict(req.unredirected_hdrs)
        headers.update({k: v for k, v in req.headers.items() if k not in headers})
        headers = {k.title(): v for k, v in headers.items()}
        STATS["requests"] += 1
        # Sending something twice could order something twice. Those get a new connection.
        conn = self.take(key) if req.data is None and req.get_method() in ("GET", "HEAD") else None
        while True:
            used = conn is not None
            if used:
                conn.sock.settimeout(req.timeout if isinstance(req.timeout, (int, float)) else None)
            else:
                conn = make(req.host, timeout=req.timeout)
                conn.response_class = _Response
                STATS["opened"] += 1
            try:
                try:
                    conn.request(req.get_method(), req.selector, req.data, headers,
                                 encode_chunked=req.has_header("Transfer-encoding"))
                except OSError as exc:
                    if used:
                        raise
                    raise urllib.error.URLError(exc)
                resp = conn.getresponse()
                break
            except (ConnectionError, http.client.BadStatusLine, ssl.SSLError):
                conn.close()
                if not used:
                    raise
                conn = None                     # it had just been closed: once more, afresh
            except BaseException:
                conn.close()
                raise

        def lender(complete, conn=conn):
            if complete and conn.sock:
                self.give(key, conn)
            else:
                conn.close()
        resp.lender = lender
        resp.url, resp.msg = req.get_full_url(), resp.reason
        return resp


class _Http(urllib.request.HTTPHandler):
    def __init__(self, pool):
        urllib.request.HTTPHandler.__init__(self)
        self.pool = pool

    def http_open(self, req):
        if req.has_proxy():
            return urllib.request.HTTPHandler.http_open(self, req)
        return self.pool.open(req, http.client.HTTPConnection)


class _Https(urllib.request.HTTPSHandler):
    def __init__(self, pool):
        # Python's usual settings, made once because reading the certificates is slow. No own
        # mix: sites such as Wikipedia take a client with unusual settings for a crawler.
        self.tls = http.client.HTTPSConnection("localhost")._context
        urllib.request.HTTPSHandler.__init__(self, context=self.tls)
        self.pool = pool

    def https_open(self, req):
        if req._tunnel_host or req.has_proxy():
            return urllib.request.HTTPSHandler.https_open(self, req)
        return self.pool.open(req, self.make)

    def make(self, host, timeout):
        return http.client.HTTPSConnection(host, timeout=timeout, context=self.tls)


def _opener(*more):
    pool = _Connections()       # one each: requests with and without cookies do not share
    return urllib.request.build_opener(_Http(pool), _Https(pool), _Redirects(), *more)


def prepare(url):
    """The reader rests on a link: connect to its server already. Sends nothing. True if there is a new connection."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc or urllib.request.getproxies():
        return False
    secure = next(h for h in OPENER.handlers if isinstance(h, _Https))
    plain = next(h for h in OPENER.handlers if isinstance(h, _Http))
    try:
        if parts.scheme == "https":
            return secure.pool.prepare(("https", parts.netloc), secure.make)
        return plain.pool.prepare(("http", parts.netloc), http.client.HTTPConnection)
    except Exception as exc:            # then the request itself will tell
        print("not connected ahead:", type(exc).__name__, exc)
        return False


# Cookies live in memory only: closing the browser signs you out everywhere.
COOKIES = http.cookiejar.CookieJar()
OPENER = _opener(urllib.request.HTTPCookieProcessor(COOKIES))
ANONYMOUS = _opener()


def opener_with(jar):
    """Asks with these cookies, instead of those of the pages."""
    return _opener(urllib.request.HTTPCookieProcessor(jar))


def page_cookies(url):
    """What document.cookie shows: everything for this address but HttpOnly."""
    COOKIES._cookies_lock.acquire()
    try:
        found = COOKIES._cookies_for_request(urllib.request.Request(url))
    finally:
        COOKIES._cookies_lock.release()
    return "; ".join("%s=%s" % (c.name, c.value) if c.value is not None else c.name for c in found
                     if not any(k.lower() == "httponly" for k in c._rest))


def set_page_cookie(url, text):
    """document.cookie = text, subject to the same domain rules as a server's."""
    message = email.message.Message()
    message["Set-Cookie"] = re.sub(r"[\r\n]", " ", re.sub(r"(?i);\s*httponly", "", text))[:4096]

    class Answer:
        @staticmethod
        def info():
            return message
    COOKIES.extract_cookies(Answer, urllib.request.Request(url))


def explain(exc):
    """Turn a network exception into something worth reading on a small screen."""
    reason = getattr(exc, "reason", exc)
    if isinstance(exc, urllib.error.HTTPError):
        extra = {403: "The site refuses this browser.", 404: "That page does not exist.",
                 429: "Too many requests. Wait a little.", 503: "The site is busy or blocks simple browsers."}
        return "The site answered with error %d. %s" % (exc.code, extra.get(exc.code, ""))
    if isinstance(reason, ssl.SSLError):
        if "CERTIFICATE_VERIFY_FAILED" in str(reason):
            return ("The site's security certificate could not be verified, so nothing was loaded. "
                    "The console clock says %s. If that is wrong, stay on wifi for a minute so it "
                    "can correct itself, then reload." % time.strftime("%d %b %Y"))
        return "Secure connection failed: %s" % reason
    text = str(reason)
    if "Name or service" in text or "name resolution" in text or "unreachable" in text:
        return "Cannot reach the site. Check the address, and that wifi is connected (Options > Wifi)."
    if "timed out" in text:
        return "The site took too long to answer."
    if isinstance(reason, OSError) and reason.errno == 28:
        return "The SD card is full."
    return text or exc.__class__.__name__


def request(url, data=None, headers=None, referer=None, timeout=25, cookies=True, method=None, opener=None):
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise FetchError("Only http and https addresses are supported.")
    head = {"User-Agent": USER_AGENT, "Accept-Language": "en,*;q=0.5",
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    head.update(headers or {})
    if isinstance(data, Upload):
        head["Content-Type"] = data.type
    if referer and referer.startswith("http"):
        src, dst = urllib.parse.urlsplit(referer), urllib.parse.urlsplit(url)
        if not (src.scheme == "https" and dst.scheme == "http"):
            same = src.netloc == dst.netloc
            head["Referer"] = (clean_url(referer).split("#")[0] if same
                               else "%s://%s/" % (src.scheme, src.hostname))
    return (opener or (OPENER if cookies else ANONYMOUS)).open(
        urllib.request.Request(url, data=data, headers=head, method=method), timeout=timeout)


def read_limited(resp, limit, cancelled=lambda: False):
    out = io.BytesIO()
    while out.tell() < limit:
        if cancelled():
            raise Cancelled()
        block = resp.read(min(65536, limit - out.tell()))
        if not block:
            break
        out.write(block)
    raw = out.getvalue()
    STATS["bytes"] += len(raw)
    encoding = (resp.headers.get("Content-Encoding") or "").lower()
    if encoding in ("gzip", "x-gzip", "deflate"):
        for wbits in ((31,) if "gzip" in encoding else (15, -15)):
            try:
                return zlib.decompressobj(wbits).decompress(raw, limit)
            except zlib.error:
                continue
        raise FetchError("The page arrived damaged.")
    return raw


def decode(raw, content_type):
    m = re.search(r"charset=[\"']?([\w-]+)", content_type or "", re.I)
    names = [m.group(1)] if m else []
    m = re.search(br"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
    if m:
        names.append(m.group(1).decode("ascii"))
    for name in names + ["utf-8"]:
        try:
            # A page cut at MAX_PAGE may end mid-character; ignore just the tail.
            return raw.decode(name)
        except LookupError:
            continue
        except UnicodeDecodeError as exc:
            if exc.start > len(raw) - 4 or name.lower() != "utf-8":
                return raw.decode(name, "replace")
            if names:
                return raw.decode(name, "replace")
    return raw.decode("cp1252", "replace")


def safe_name(name):
    """A filename that is valid on FAT/exFAT and cannot leave its folder."""
    name = unicodedata.normalize("NFC", name).replace("\\", "/").split("/")[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", name).strip(" .")
    if not name:
        return "download"
    stem, ext = os.path.splitext(name)
    while len((stem + ext).encode("utf-8")) > 200:
        stem = stem[:-1]
        if not stem:
            return ext[-20:].strip(".") or "download"
    return stem + ext


def filename_for(resp, hint=None):
    disposition = resp.headers.get("Content-Disposition") or ""
    m = re.search(r"filename\*\s*=\s*([\w-]+)'[^']*'([^;]+)", disposition, re.I)
    if m:
        try:
            return safe_name(urllib.parse.unquote(m.group(2).strip(' "'), encoding=m.group(1)))
        except LookupError:
            pass
    m = re.search(r'filename\s*=\s*(?:"([^"]*)"|([^;]+))', disposition, re.I)
    if m:
        name = (m.group(1) or m.group(2) or "").strip()
        try:
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        return safe_name(urllib.parse.unquote(name))
    if hint:
        return safe_name(hint)
    path = urllib.parse.urlsplit(resp.geturl()).path
    return safe_name(urllib.parse.unquote(path.rstrip("/").split("/")[-1]))


class Result:
    """What came back: kind is "html", "image" or "file"."""

    def __init__(self, kind, url, **more):
        self.kind, self.url = kind, url
        self.__dict__.update(more)

    sum = ""                        # of a file: its SHA-256, if that is known beforehand
    opener = None                   # of a file: who asks for it again, if that has cookies of its own
    reply = None                    # of a file: the open answer, for download() to go on with

    def take(self):
        reply, self.reply = self.reply, None
        return reply

    current = None                  # what download() is reading from

    def hang_up(self):
        """From another thread: end a read that waits for a server gone quiet."""
        try:
            self.current.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError, ValueError):
            pass                    # nothing is being read

    def close(self):
        """Not wanted after all."""
        reply = self.take()
        if reply:
            reply.close()


def fetch(url, data=None, referer=None, hint=None, cancelled=lambda: False):
    headers = {"Accept-Encoding": "gzip"}
    try:
        resp = request(url, data, headers, referer)
    except urllib.error.HTTPError as exc:
        # Error pages are often useful; show them if they are HTML.
        if "html" not in (exc.headers.get("Content-Type") or "").lower():
            raise
        resp = exc
    kept = False
    try:
        final = resp.geturl()
        ctype = (resp.headers.get("Content-Type") or "").lower()
        attached = "attachment" in (resp.headers.get("Content-Disposition") or "").lower()
        if not attached and hint is None:
            if "html" in ctype or not ctype:
                return Result("html", final, script=True, check=(resp.headers.get("cf-mitigated") or "").lower() == "challenge",
                              text=decode(read_limited(resp, MAX_PAGE, cancelled), ctype))
            if ctype.startswith("image/") and "svg" not in ctype:
                return Result("image", final, raw=read_limited(resp, MAX_IMAGE, cancelled))
            name = urllib.parse.urlsplit(final).path.lower()
            # Servers label unknown files text/plain; only trust it for real text names.
            if (ctype.startswith("text/") or "json" in ctype) and (
                    os.path.splitext(name)[1] in ("", ".txt", ".json", ".log", ".xml", ".css", ".csv")):
                text = decode(read_limited(resp, MAX_PAGE, cancelled), ctype)
                return Result("html", final, script=False, text="<pre>%s</pre>" % (
                    text.replace("&", "&amp;").replace("<", "&lt;")))
        if getattr(resp, "code", 200) >= 400:
            raise FetchError("The site answered with error %d." % resp.code)
        size = resp.headers.get("Content-Length") or ""
        if resp.headers.get("Content-Encoding"):
            size = ""
        # Asking twice can fail: some links and forms work only once.
        res = Result("file", final, source=url, data=data, referer=referer, reply=resp,
                     name=filename_for(resp, hint), size=int(size) if size.isdigit() else 0)
        kept = True
        return res
    finally:
        if not kept:
            resp.close()


def download(res, dest, progress, cancelled=lambda: False, retries=4, reserved=lambda: 0, mark=None):
    """Stream to dest.part, resume after drops, rename only when complete.

    reserved() is how many bytes other downloads are still going to write.
    mark is a dict that says how much of dest.part is safe on the card, to go on from there another time: after
    an empty battery, or when mark["keep"] is set before cancelled(). Without it, what is not complete is removed.
    """
    part = dest + ".part"
    mark = {} if mark is None else mark
    got = total = 0
    failures = 0
    etag, gzipped = mark.get("same"), False
    keep, resumed = False, False
    if mark.get("got"):
        try:
            got = min(int(mark["got"]), os.path.getsize(part))
            resumed = got > 0
        except OSError:
            pass
    safe = got

    def settle(out):
        """What is written so far has reached the card."""
        out.flush()
        os.fsync(out.fileno())
        mark.update(got=0 if gzipped else got, total=total or mark.get("total") or 0, same=etag, type=kind)
        return mark["got"] > 0
    kind = mark.get("type", "")
    try:
        with open(part, "r+b" if got else "wb") as out:
            out.seek(got)
            out.truncate()
            while True:
                if got and gzipped:             # the rest would come uncompressed
                    got = safe = mark["got"] = 0
                    out.seek(0)
                    out.truncate()
                headers = {"Accept-Encoding": "identity"}
                if got:
                    headers["Range"] = "bytes=%d-" % got
                    if etag:
                        headers["If-Range"] = etag
                before = got
                try:
                    with res.take() or request(res.source, res.data, headers, res.referer, opener=res.opener) as resp:
                        res.current = resp
                        now = (resp.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
                        if resumed and "html" in now and "html" not in kind:
                            raise FetchError("The website does not send the rest any more. Open its page and download it again.")
                        kind, resumed = now if resp.status != 206 else kind, False
                        if got:
                            span = re.match(r"bytes (\d+)-\d+/(\d+|\*)", resp.headers.get("Content-Range") or "")
                            other = span and mark.get("total") and span.group(2) not in ("*", str(mark["total"]))
                            if resp.status == 206 and (not span or int(span.group(1)) != got or other):
                                # not what was asked for: once more, from the beginning
                                got = before = safe = 0
                                mark.update(got=0, total=0)
                                out.seek(0)
                                out.truncate()
                                failures += 1
                                if failures > retries:
                                    raise FetchError("The website sent the wrong part of the file.")
                                continue
                            if resp.status != 206:
                                got = before = safe = 0         # server starts over; so do we
                                mark.update(got=0, total=0)
                                out.seek(0)
                                out.truncate()
                        length = resp.headers.get("Content-Length") or ""
                        total = got + int(length) if length.isdigit() else 0
                        tag = resp.headers.get("ETag") or ""
                        etag = tag if tag.startswith('"') else resp.headers.get("Last-Modified") or None
                        gzipped = (resp.headers.get("Content-Encoding") or "").lower() in ("gzip", "x-gzip")
                        progress(got, total)
                        free = shutil.disk_usage(os.path.dirname(dest)).free - reserved()
                        if total - got > free - KEEP_FREE:
                            raise FetchError("Not enough free space: needs %s, card has %s."
                                             % (human(total - got), human(max(0, free))))
                        while True:
                            if cancelled():
                                raise Cancelled()
                            block = resp.read(CHUNK)
                            if not block:
                                if cancelled():
                                    raise Cancelled()
                                break
                            out.write(block)
                            got += len(block)
                            progress(got, total)
                            if got - safe >= 4 * 1024 * 1024:
                                settle(out)
                                safe = got
                            if not total and got % (64 * CHUNK) < CHUNK and \
                                    shutil.disk_usage(os.path.dirname(dest)).free < KEEP_FREE:
                                raise FetchError("The SD card is nearly full.")
                    if total and got < total:
                        raise http.client.IncompleteRead(b"", total - got)
                    out.flush()
                    os.fsync(out.fileno())
                    break
                except Cancelled:
                    if mark.get("keep"):
                        keep = settle(out)
                    raise
                except urllib.error.HTTPError as exc:
                    if "keep" in mark and (exc.code >= 500 or exc.code == 429):
                        keep = settle(out)
                    raise
                except FetchError:
                    raise
                except (OSError, http.client.HTTPException) as exc:
                    # errno 27/28: file too large for FAT, card full. Retrying cannot help.
                    if getattr(exc, "errno", None) in (27, 28):
                        raise
                    failures = 1 if got > before else failures + 1
                    # Certificates look wrong while the console's clock is; after a start that may take a moment.
                    if failures > retries or not resumed and isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
                        if "keep" in mark:
                            keep = settle(out)      # the wifi may come back
                        raise
                    for _ in range(10 * failures):
                        if cancelled():
                            if mark.get("keep"):
                                keep = settle(out)
                            raise Cancelled()
                        time.sleep(0.1)
        if gzipped:         # server compressed it although we asked it not to
            with gzip.open(part, "rb") as src, open(part + "2", "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(part + "2", part)
        os.replace(part, dest)
    finally:
        res.close()
        if not keep:
            mark.pop("got", None)
        for leftover in (part + "2",) if keep else (part, part + "2"):
            if os.path.exists(leftover):
                os.remove(leftover)


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024


def folders_for(name, root):
    """(suggested, everything) - existing system folders under a games root."""
    try:
        existing = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))
                          and not d.startswith((".", "System Volume")))
    except OSError:
        existing = []
    want = ROM_DIRS.get(os.path.splitext(name)[1].lower(), [])
    return [d for d in want if d in existing], existing
