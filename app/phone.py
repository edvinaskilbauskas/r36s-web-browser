"""Send an address from a phone: a code to scan, and the small page it opens.

The page is served by the console itself, in the home network only, and only while the code
is on the screen. Its address holds a random word, so nobody else in the network can use it.
"""

import hmac
import html
import http.server
import secrets
import socket
import threading
import urllib.parse

LONGEST = 4000

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EddieKBrowser</title><style>
body{margin:0;padding:28px 20px;font:17px system-ui,sans-serif;background:#0b0e14;color:#eef1f7}h1{font-size:26px;letter-spacing:-1px;margin:0 0 18px}
b{color:#38b6ff}textarea{box-sizing:border-box;width:100%;height:110px;padding:14px;font:inherit;border:1px solid #46516a;border-radius:14px;background:#fff;color:#1e2430}
button{width:100%;margin-top:14px;padding:15px;font:inherit;font-weight:bold;border:0;border-radius:14px;background:#38b6ff;color:#06202f}p{color:#9aa5ba}</style></head>
<body><h1>Eddie<b>K</b>Browser</h1>%s</body></html>"""
FORM = """<form method="post"><textarea name="text" autofocus placeholder="Paste an address, or type words to search for"></textarea>
<button>Open on the console</button></form><p>Goes straight to your console, not over the internet.</p>"""


# ---------------------------------------------------------------- the code
# Versions 1 to 5 of the QR code with the least error correction: one block each.
ROOM, CHECKS = (19, 34, 55, 80, 108), (7, 10, 15, 20, 26)
EXP, LOG = [1] * 512, [0] * 256
for _i in range(1, 255):
    EXP[_i] = EXP[_i - 1] << 1 ^ (0x11D if EXP[_i - 1] & 128 else 0)
for _i in range(255):
    LOG[EXP[_i]] = _i
    EXP[_i + 255] = EXP[_i]


def _check_bytes(data, count):
    poly = [1]
    for n in range(count):
        poly = [a ^ (EXP[LOG[b] + n] if b else 0) for a, b in zip(poly + [0], [0] + poly)]
    rest = list(data) + [0] * count
    for i in range(len(data)):
        lead = rest[i]
        if lead:
            for j, p in enumerate(poly):
                rest[i + j] ^= EXP[LOG[p] + LOG[lead]]
    return rest[len(data):]


MASKS = (lambda x, y: (x + y) % 2, lambda x, y: y % 2, lambda x, y: x % 3, lambda x, y: (x + y) % 3,
         lambda x, y: (y // 2 + x // 3) % 2, lambda x, y: x * y % 2 + x * y % 3,
         lambda x, y: (x * y % 2 + x * y % 3) % 2, lambda x, y: ((x + y) % 2 + x * y % 3) % 2)


def _penalty(grid):
    size, total = len(grid), 0
    for lines in (grid, list(zip(*grid))):
        for line in lines:
            text = "".join("1" if v else "0" for v in line)
            run = 1
            for a, b in zip(text, text[1:] + "x"):
                if a == b:
                    run += 1
                else:
                    total += run - 2 if run >= 5 else 0
                    run = 1
            total += 40 * sum(text.startswith(p, i) for p in ("10111010000", "00001011101") for i in range(size - 10))
    total += 3 * sum(grid[y][x] == grid[y][x + 1] == grid[y + 1][x] == grid[y + 1][x + 1]
                     for y in range(size - 1) for x in range(size - 1))
    dark = sum(map(sum, grid)) * 100 // (size * size)
    return total + abs(dark - 50) // 5 * 10


def code(text):
    """Rows of True (dark) and False."""
    raw = text.encode("utf-8")
    version = next((v for v, room in enumerate(ROOM, 1) if len(raw) + 2 <= room), None)
    if not version:
        raise ValueError("too long for a code")
    room, size = ROOM[version - 1], 17 + 4 * version
    bits = "0100" + format(len(raw), "08b") + "".join(format(b, "08b") for b in raw) + "0000"
    data = [int(bits[i:i + 8].ljust(8, "0"), 2) for i in range(0, len(bits), 8)][:room]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    bits = "".join(format(b, "08b") for b in data + _check_bytes(data, CHECKS[version - 1]))

    fixed = {}                      # (x, y) -> dark

    def square(cx, cy, reach, light):
        for y in range(cy - reach, cy + reach + 1):
            for x in range(cx - reach, cx + reach + 1):
                if 0 <= x < size and 0 <= y < size:
                    fixed[x, y] = max(abs(x - cx), abs(y - cy)) not in light
    for i in range(size):
        fixed[i, 6] = fixed[6, i] = i % 2 == 0
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        square(cx, cy, 4, (2, 4))
    if version > 1:
        square(size - 7, size - 7, 2, (1,))
    for i in range(9):
        fixed.setdefault((i, 8), False)
        fixed.setdefault((8, i), False)
    for i in range(8):
        fixed.setdefault((size - 1 - i, 8), False)
        fixed.setdefault((8, size - 1 - i), False)
    fixed[8, size - 8] = True

    places, up, x = [], True, size - 1
    while x > 0:
        if x == 6:
            x -= 1
        for y in (range(size - 1, -1, -1) if up else range(size)):
            places += [(c, y) for c in (x, x - 1) if (c, y) not in fixed]
        x, up = x - 2, not up

    best = None
    for n, mask in enumerate(MASKS):
        grid = [[False] * size for _ in range(size)]
        for (px, py), dark in fixed.items():
            grid[py][px] = dark
        for i, (px, py) in enumerate(places):
            grid[py][px] = (i < len(bits) and bits[i] == "1") != (mask(px, py) == 0)
        form = rest = (1 << 3 | n) << 10            # least correction, and which mask
        for i in range(14, 9, -1):
            if rest >> i & 1:
                rest ^= 0x537 << (i - 10)
        form = (form | rest) ^ 0x5412
        for i in range(15):
            dark = bool(form >> i & 1)
            grid[i if i < 6 else i + 1 if i < 8 else size - 15 + i][8] = dark
            grid[8][size - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = dark
        cost = _penalty(grid)
        if best is None or cost < best[0]:
            best = (cost, grid)
    return best[1]


# ---------------------------------------------------------------- the page
def own_address():
    """The console's address in the home network, or None. Nothing is sent for this."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            address = s.getsockname()[0]
        except OSError:
            return None
    a, b = [int(n) for n in address.split(".")[:2]]
    return address if a == 10 or (a, b) == (192, 168) or a == 172 and 16 <= b < 32 or (a, b) == (169, 254) or a == 127 else None


class Mailbox:
    """Waits for one text. url is what to scan; text is what came, or None."""

    def __init__(self, address):
        self.text = None
        word = secrets.token_urlsafe(9)
        box = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 10
            server_version, sys_version = "EddieKBrowser", ""

            def log_message(self, *args):
                pass

            def allowed(self):
                # The Host header too: a website that points its own name at the console gets nowhere.
                if hmac.compare_digest(self.path.encode("latin-1", "replace"), ("/" + word).encode()) and self.headers.get("Host") == box.host:
                    return True
                self.reply(404, "<p>This code is not valid any more. Scan the one on the console.</p>")
                return False

            def reply(self, status, inside):
                body = PAGE.replace("%s", inside).encode("utf-8")
                self.send_response(status)
                for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                                    ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                                    ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"),
                                    ("Connection", "close")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.allowed():
                    self.reply(200, FORM)

            def do_POST(self):
                if not self.allowed():
                    return
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    size = -1
                if not 0 <= size <= LONGEST * 3:
                    self.reply(413, "<p>That is too long.</p>")
                    return
                fields = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8", "replace"))
                text = " ".join("".join(c for c in fields.get("text", [""])[0] if c >= " " or c == "\n").split())[:LONGEST]
                if not text:
                    self.reply(200, FORM)
                    return
                self.reply(200, "<p>Sent. Look at your console.</p><p>%s</p>" % html.escape(text[:200]))
                if box.text is None:
                    box.text = text

        self.server = http.server.ThreadingHTTPServer((address, 0), Handler)
        self.server.daemon_threads = True
        self.host = "%s:%d" % (address, self.server.server_address[1])
        self.url = "http://%s/%s" % (self.host, word)
        threading.Thread(target=self.server.serve_forever, args=(0.2,), daemon=True).start()

    def close(self):
        threading.Thread(target=lambda: (self.server.shutdown(), self.server.server_close()), daemon=True).start()
