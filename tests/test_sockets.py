#!/usr/bin/env python3
"""WebSocket and EventSource, as page scripts see them, against small servers of our own.

Needs the built helpers. Run: python3 tests/test_sockets.py
"""

import base64
import hashlib
import os
import struct
import sys
import threading
import time
import socketserver

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import engine  # noqa: E402
import net  # noqa: E402
import sockets  # noqa: E402
from test_scripts import Tab  # noqa: E402

FAILS, HEADS, CLOSES = [], [], []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def frame(op, data, last=True):
    n = len(data)
    return bytes([op | (128 if last else 0)]) + (bytes([n]) if n < 126 else struct.pack(">BH", 126, n) if n < 65536 else struct.pack(">BQ", 127, n)) + data


class Server(socketserver.StreamRequestHandler):
    def handle(self):
        first, head = self.rfile.readline().decode(), {}
        for line in iter(lambda: self.rfile.readline().decode().strip(), ""):
            k, _, v = line.partition(":")
            head[k.lower()] = v.strip()
        path = first.split()[1]
        HEADS.append((path, head))
        if path.startswith("/events"):
            self.events(path, head)
        elif path == "/refuse":
            self.wfile.write(b"HTTP/1.1 403 No\r\n\r\n")
        else:
            key = head["sec-websocket-key"] if path != "/liar" else "x"
            accept = base64.b64encode(hashlib.sha1(key.encode() + sockets.MAGIC).digest()).decode()
            chosen = "Sec-WebSocket-Protocol: chat\r\n" if "chat" in head.get("sec-websocket-protocol", "") else ""
            self.wfile.write(("HTTP/1.1 101 Go\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n%s\r\n" % (accept, chosen)).encode())
            getattr(self, "do_" + path[1:], self.do_echo)()

    def read(self):
        a, b = self.rfile.read(2)
        assert b & 128, "what a browser sends has to be masked"
        n = b & 127
        n = struct.unpack(">H", self.rfile.read(2))[0] if n == 126 else struct.unpack(">Q", self.rfile.read(8))[0] if n == 127 else n
        mask = self.rfile.read(4)
        return a & 15, bytes(c ^ mask[i % 4] for i, c in enumerate(self.rfile.read(n)))

    def do_echo(self):
        while True:
            op, data = self.read()
            self.wfile.write(frame(op, data))
            if op == 8:
                CLOSES.append(data)
                return

    def do_pieces(self):
        self.wfile.write(frame(1, b"one ", False) + frame(9, b"hi") + frame(0, b"message"))
        op, data = self.read()
        self.wfile.write(frame(1, b"pong " + data if op == 10 else b"nothing"))
        self.wfile.write(frame(8, struct.pack(">H", 4001) + b"enough"))
        self.read()

    def do_cut(self):
        self.wfile.write(frame(1, b"x"))

    def do_huge(self):
        self.wfile.write(struct.pack(">BBQ", 129, 127, 1 << 40))
        time.sleep(1)

    def events(self, path, head):
        self.wfile.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: text/event-stream\r\n\r\n")
        if head.get("last-event-id") == "7":
            self.wfile.write(b"data: back again\n\n")
        else:
            self.wfile.write(b": note\nretry: 1000\n\ndata: a\ndata: b\nid: 7\n\nevent: score\ndata: 2-1\n\n")


def page(url, script):
    return Tab(url, "<p id=o></p><script>const say = x => { o.textContent += ' ' + x; }; const at = '%s';%s</script>" % (url.replace("http", "ws"), script))


def main():
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Server)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d" % server.server_address[1]
    net.set_page_cookie(here + "/", "who=me")

    tab = page(here, """const w = new WebSocket(at + '/echo?a=1', ['chat', 'other']); w.binaryType = 'arraybuffer'; say(w.readyState);
      try { w.send('early'); } catch (e) { say(e.name); }
      w.onopen = () => { say('open ' + w.protocol); w.send('žąsis'); w.send(new Uint8Array([0, 200, 255])); w.send('x'.repeat(70000)); };
      w.addEventListener('message', e => { if (typeof e.data !== 'string') say([...new Uint8Array(e.data)]); else if (e.data.length > 1000) { say(e.data.length); w.close(1000, 'bye'); } else say(e.data); });
      w.onclose = e => say(`closed ${e.code} ${e.wasClean} ${w.readyState}`);""")
    tab.wait(lambda: "closed" in tab.text())
    check("there and back", tab.text() == "0 InvalidStateError open chat žąsis 0,200,255 70000 closed 1000 true 3", tab.text())
    path, head = HEADS[0]
    check("what the server is told", path == "/echo?a=1" and head["origin"] == here and "who=me" in head.get("cookie", ""), head)
    check("a polite goodbye", CLOSES and CLOSES[0] == struct.pack(">H", 1000) + b"bye", CLOSES)
    check("nothing stays open", not tab.eng.lines)
    tab.eng.stop()

    names = ("pieces", "cut", "huge", "refuse", "liar")
    tab = page(here, "for (const k of %r) { const w = new WebSocket(at + '/' + k); w.onmessage = e => say(k + ':' + e.data.replace(/ /g, '_')); w.onerror = () => say(k + ':error'); w.onclose = e => say(k + ':' + e.code + e.reason); }" % (list(names),))
    tab.wait(lambda: tab.text().count(":1006") == 4 and "4001" in tab.text())
    said = tab.text().split()
    check("messages in pieces, and answers to pings", [s for s in said if s.startswith("pieces")] == ["pieces:one_message", "pieces:pong_hi", "pieces:4001enough"], said)
    check("cut off", [s for s in said if s.startswith("cut")] == ["cut:x", "cut:error", "cut:1006"], said)
    for name in names[2:]:
        check("not accepted: " + name, [s for s in said if s.startswith(name)] == [name + ":error", name + ":1006"], said)
    tab.eng.stop()

    tab = page(here, """const s = new EventSource('/events'); s.onmessage = e => { say(e.data.replace(/\\s/g, '+') + e.lastEventId); if (e.data === 'back again') { s.close(); say(s.readyState); } };
      s.addEventListener('score', e => say(e.type + e.data));""")
    tab.wait(lambda: "back" in tab.text())
    tab.settle(0.3)
    check("events, and again after a break", tab.text() == "a+b7 score2-1 back+again7 2", tab.text())
    tab.eng.stop()

    tab = page(here, "for (let i = 0; i < 9; i++) { const w = new WebSocket(at + '/echo'); w.onopen = () => say('open'); w.onclose = () => say('no'); }")
    tab.wait(lambda: len(tab.text().split()) == 9)
    check("a limit for each page", tab.text().split().count("open") == sockets.MOST, tab.text())
    held = list(tab.eng.lines.values())
    tab.eng.stop()
    time.sleep(0.5)
    check("all closed with the page", len(held) == sockets.MOST and all(line.sock.fileno() == -1 for line in held))

    # Whatever a page may have made of its process.
    eng, sent = tab.eng, []
    eng.url, eng.origin, eng.lines = "https://site.test/", "https://site.test", {}
    eng.post = sent.append
    for bad in ("ws://192.168.1.1/", "wss://router.local/", "ws://plain.example.com/", "file:///etc/passwd", "gopher://a.b/"):
        del sent[:]
        sockets.begin(eng, {"n": 1, "kind": "socket", "url": bad})
        check("blocked: " + bad, not eng.lines and [m["what"] for m in sent] == ["error", "close"], sent)
    assert engine
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
