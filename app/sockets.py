"""Lines a page keeps open: WebSocket (RFC 6455) and EventSource, for chats, scores and news as they happen."""

import base64
import hashlib
import os
import socket
import struct
import threading
import time
import urllib.parse
import urllib.request

import net

MOST = 6                        # at the same time, per page
MAX_MESSAGE = 1024 * 1024
WAITING = 100                   # messages the page has not read yet; then the server has to wait
MAGIC = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def tls():
    """The same settings and certificates as for pages."""
    return next(h.tls for h in net.OPENER.handlers if isinstance(h, net._Https))


class Line:
    """What both have in common. Tells the page: open, message, error, close."""

    file = None

    def __init__(self, eng, number, url):
        self.eng, self.number, self.url = eng, number, url
        self.alive = True
        threading.Thread(target=self.run, daemon=True).start()

    def going(self):
        return self.alive and self.eng.alive

    def tell(self, what, **more):
        while self.going() and self.eng.letters.qsize() > WAITING:
            time.sleep(0.05)
        if self.eng.alive:
            self.eng.post(dict(more, t="line", n=self.number, what=what))

    def run(self):
        code, why = 1006, ""
        try:
            code, why = self.talk()
        except Exception as exc:                # any site, any failure
            if self.going():
                print("line failed:", self.url[:200], type(exc).__name__, exc)
                self.tell("error")
        self.shut()
        if self.file:
            self.file.close()
        self.eng.lines.pop(self.number, None)
        self.tell("close", code=code, reason=why)

    def shut(self):
        pass


class Socket(Line):
    sock = None

    def __init__(self, eng, number, url, protocols=()):
        self.protocols = [p for p in map(str, protocols) if p and all(33 <= ord(c) < 127 and c not in '(),/:;<=>?@[\\]{}"' for c in p)][:10]
        self.writing, self.closing = threading.Lock(), False
        super().__init__(eng, number, url)

    def connect(self):
        parts = urllib.parse.urlsplit(self.url)
        secure = parts.scheme == "wss"
        web = ("https" if secure else "http") + self.url[self.url.index(":"):]
        sock = socket.create_connection((parts.hostname, parts.port or (443 if secure else 80)), 15)
        self.sock = tls().wrap_socket(sock, server_hostname=parts.hostname) if secure else sock
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        key = base64.b64encode(os.urandom(16))
        ask = ["GET %s HTTP/1.1" % ((parts.path or "/") + ("?" + parts.query if parts.query else "")),
               "Host: " + parts.netloc.rpartition("@")[2], "Upgrade: websocket", "Connection: Upgrade",
               "Sec-WebSocket-Key: " + key.decode(), "Sec-WebSocket-Version: 13",
               "Origin: " + self.eng.origin, "User-Agent: " + net.USER_AGENT]
        if self.protocols:
            ask.append("Sec-WebSocket-Protocol: " + ", ".join(self.protocols))
        if self.eng.same_site(web):
            request = urllib.request.Request(web)
            net.COOKIES.add_cookie_header(request)
            if request.get_header("Cookie"):
                ask.append("Cookie: " + request.get_header("Cookie"))
        self.sock.sendall(("\r\n".join(ask) + "\r\n\r\n").encode("latin-1", "replace"))
        self.file = self.sock.makefile("rb")
        head = []
        while True:
            line = self.file.readline(8192)
            if not line.endswith(b"\n") or len(head) > 100:
                raise net.FetchError("no answer")
            if not line.strip():
                break
            head.append(line.decode("latin-1").strip())
        said = {k.strip().lower(): v.strip() for k, _, v in (h.partition(":") for h in head[1:])}
        if head[0].split()[1:2] != ["101"]:
            raise net.FetchError("refused: " + head[0][:80])
        if said.get("sec-websocket-accept") != base64.b64encode(hashlib.sha1(key + MAGIC).digest()).decode():
            raise net.FetchError("not a WebSocket")
        chosen = said.get("sec-websocket-protocol", "")
        if chosen and chosen not in self.protocols:
            raise net.FetchError("a protocol nobody asked for")
        return chosen

    def frame(self, kind, data):
        n = len(data)
        head = bytes([0x80 | kind]) + (bytes([0x80 | n]) if n < 126 else struct.pack(">BH", 0xfe, n) if n < 65536 else struct.pack(">BQ", 0xff, n))
        mask = os.urandom(4)
        if n:
            whole = (mask * (n // 4 + 1))[:n]
            data = (int.from_bytes(data, "big") ^ int.from_bytes(whole, "big")).to_bytes(n, "big")
        with self.writing:
            self.sock.sendall(head + mask + data)

    def exactly(self, n):
        data = self.file.read(n)
        if len(data) < n:
            raise EOFError("cut off")
        return data

    def talk(self):
        self.tell("open", protocol=self.connect())
        self.sock.settimeout(None)
        self.ready = True
        kind, parts, size = 0, [], 0
        while self.going():
            a, b = self.exactly(2)
            n = b & 127
            if n > 125:
                n = struct.unpack(">H", self.exactly(2))[0] if n == 126 else struct.unpack(">Q", self.exactly(8))[0]
            if a & 0x70 or b & 0x80 or size + n > MAX_MESSAGE or a & 8 and n > 125:
                raise net.FetchError("a message we cannot take")
            data = self.exactly(n)
            op = a & 15
            if op == 8:
                code = struct.unpack(">H", data[:2])[0] if n >= 2 else 1005
                if not self.closing:
                    self.frame(8, data[:2])
                return code, data[2:].decode("utf-8", "replace")
            if op == 9:
                self.frame(10, data)
            elif op in (0, 1, 2):
                if op:
                    kind, parts, size = op, [], 0
                parts.append(data)
                size += n
                if a & 0x80:
                    whole, size = b"".join(parts), 0
                    if kind == 1:
                        self.tell("message", data=whole.decode("utf-8", "replace"))
                    else:
                        self.tell("message", bytes=base64.b64encode(whole).decode())
        return 1006, ""

    ready = False

    def send(self, m):
        """From the page. Never waits long: a stuck server must not hold up the other messages."""
        if not self.ready:
            return
        data = base64.b64decode(m["bytes"]) if m.get("bytes") is not None else str(m.get("data", "")).encode("utf-8", "replace")
        try:
            self.sock.settimeout(5)
            self.frame(2 if m.get("bytes") is not None else 1, data[:MAX_MESSAGE])
            self.sock.settimeout(None)
        except OSError:
            self.shut()

    def close(self, m=None):
        """Politely, if the page asks."""
        if m is None or not self.ready:
            self.alive = False
            self.shut()
            return
        self.closing = True
        try:
            self.frame(8, struct.pack(">H", int(m.get("code") or 1000) & 0xffff) + str(m.get("reason") or "").encode("utf-8", "replace")[:120])
            self.sock.settimeout(5)
        except OSError:
            self.shut()

    def shut(self):
        for end in (lambda: self.sock.shutdown(socket.SHUT_RDWR), lambda: self.sock.close()):
            try:
                end()
            except (OSError, AttributeError):
                pass


class Events(Line):
    """EventSource. Comes back by itself when the line breaks."""
    resp = None

    def __init__(self, eng, number, url, credentials=False):
        self.credentials = credentials
        super().__init__(eng, number, url)

    def talk(self):
        last, wait, fails = "", 3.0, 0
        while self.going():
            try:
                headers = {"Accept": "text/event-stream", "Cache-Control": "no-cache"}
                cross = self.eng.elsewhere(self.url)
                if cross:
                    headers["Origin"] = self.eng.origin
                if last:
                    headers["Last-Event-ID"] = last
                cookies = not cross or self.credentials and self.eng.same_site(self.url)
                with net.request(self.url, headers=headers, referer=self.eng.url, timeout=60, cookies=cookies) as self.resp:
                    final = self.eng.check(self.resp.geturl())
                    if self.eng.elsewhere(final):
                        self.eng.allowed(self.resp, cookies)
                    if self.resp.status != 200 or "text/event-stream" not in (self.resp.headers.get("Content-Type") or ""):
                        raise net.FetchError("not a stream of events")
                    self.tell("open")
                    fails, kind, data, size = 0, "", [], 0
                    while self.going():
                        line = self.resp.readline(MAX_MESSAGE)
                        if not line:
                            break
                        name, _, value = line.decode("utf-8", "replace").rstrip("\r\n").partition(":")
                        value = value[1:] if value.startswith(" ") else value
                        if not line.strip():
                            if data:
                                self.tell("message", data="\n".join(data), event=kind, id=last)
                            kind, data, size = "", [], 0
                        elif name == "data" and size < MAX_MESSAGE:
                            data.append(value)
                            size += len(value)
                        elif name == "event":
                            kind = value
                        elif name == "id" and "\0" not in value:
                            last = value
                        elif name == "retry" and value.isdigit():
                            wait = min(60.0, max(1.0, int(value) / 1000.0))
            except (OSError, ValueError) as exc:
                if isinstance(exc, urllib.request.HTTPError):
                    raise
                fails += 1
                if fails > 5:
                    raise
            if self.going():
                self.tell("again")
                end = time.time() + wait * (1 + fails)
                while self.going() and time.time() < end:
                    time.sleep(0.1)
        return 1000, ""

    def send(self, m):
        pass

    def close(self, m=None):
        self.alive = False


def begin(eng, m):
    """A page wants one."""
    number, url = int(m["n"]), str(m["url"])
    try:
        socketed = m.get("kind") == "socket"
        if socketed:
            scheme, _, rest = url.partition(":")
            web = {"ws": "http", "wss": "https", "http": "http", "https": "https"}[scheme.lower()]
            url = eng.check(web + ":" + rest)
        else:
            url = eng.check(url)
        if len(eng.lines) >= MOST or number in eng.lines:
            raise net.FetchError("too many open lines")
    except (KeyError, ValueError, net.FetchError) as exc:
        print("line refused:", str(m.get("url"))[:200], exc)
        eng.post({"t": "line", "n": number, "what": "error"})
        eng.post({"t": "line", "n": number, "what": "close", "code": 1006, "reason": ""})
        return
    if socketed:
        eng.lines[number] = Socket(eng, number, "ws" + url[4:], m.get("protocols") or ())
    else:
        eng.lines[number] = Events(eng, number, url, bool(m.get("credentials")))
