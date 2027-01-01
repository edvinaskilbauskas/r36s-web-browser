"""The phone as a helper: a code to scan, and the page it opens. It sends files and addresses to the
console, and fetches saved games and screenshots from it.

The page is served by the console itself, in the home network only, and only while the code
is on the screen. Its address holds a random word, so nobody else in the network can use it.
What comes is only put into the downloads folder here; where it goes from there is up to browser.py.
"""

import hmac
import html
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.parse

import games
import net
import report
import saves

LONGEST = 4000                      # letters of a text
MOST = 1000                         # files at a time
PIECE = 64 << 20                    # the most that comes in one request; the page sends less
PICTURE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EddieKBrowser</title><style>
body{margin:0 auto;max-width:560px;padding:22px 16px 40px;font:17px/1.4 system-ui,sans-serif;background:#0b0e14;color:#eef1f7}h1{font-size:25px;letter-spacing:-1px;margin:0 0 16px}
h1 b{color:#38b6ff}h2{font-size:18px;margin:0 0 4px}section{margin:0 0 14px;padding:16px;background:#151b28;border:1px solid #2b3650;border-radius:16px}
p{color:#a7b1c5;margin:0 0 12px;font-size:15px}textarea{box-sizing:border-box;width:100%;height:76px;padding:12px;font:inherit;border:1px solid #46516a;border-radius:12px;background:#fff;color:#1e2430}
button,.go{display:block;box-sizing:border-box;width:100%;margin:10px 0 0;padding:14px;font:inherit;font-weight:bold;text-align:center;text-decoration:none;border:0;border-radius:12px;background:#38b6ff;color:#06202f}
.soft{background:#2b3650;color:#eef1f7}input[type=file]{display:none}ul{list-style:none;margin:0;padding:0}li{padding:10px 0;border-top:1px solid #2b3650;overflow-wrap:anywhere}
li small,summary small{display:block;color:#a7b1c5;font-size:14px}li.good small{color:#7fd6a0}li.bad small{color:#ff9d8f}li.ask small{color:#ffc96b}
.bar{height:6px;margin-top:7px;border-radius:3px;background:#2b3650;overflow:hidden}.bar i{display:block;height:6px;width:0;background:#38b6ff}
li a{float:right;margin-left:12px;padding:6px 14px;border-radius:10px;background:#2b3650;color:#eef1f7;text-decoration:none;font-size:15px}
summary{cursor:pointer;margin-top:12px;color:#8fd3ff}#pics{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}#pics a{display:block}#pics img{display:block;width:100%;height:76px;object-fit:cover;border-radius:8px;background:#2b3650}
#gone{display:none;position:sticky;top:0;padding:12px 14px;margin:0 0 14px;border-radius:12px;background:#5a2c1c;color:#fff;font-size:15px}[hidden]{display:none!important}
</style></head><body><h1>Eddie<b>K</b>Browser</h1>%s</body></html>"""
FORM = """<div id="gone">The console does not answer. Are both in the same Wi-Fi, and is "Phone: files and saves" still open on the console?</div>
<section><h2>Send files</h2><p>Games, packed files, saved games or anything else. Games go into their folder by themselves.</p>
<input type="file" id="pick" multiple><button id="send">Choose files</button><ul id="rows"></ul><p id="stay" hidden style="margin-top:12px">Keep this page open and the phone awake until everything is sent.</p></section>
<section><h2>Saved games</h2><p id="some">Looking...</p><a class="go" id="all" href="BASE/saves.zip" download hidden>Copy all to this phone</a>
<button class="soft" id="back">Put saved games back</button><details id="each" hidden><summary>Choose single games</summary><ul id="games"></ul></details>
<details id="older" hidden><summary>Saves that were replaced</summary><ul id="olds"></ul></details></section>
<section><h2>Open on the console</h2><form method="post"><textarea name="text" placeholder="Paste an address, or type words to search for"></textarea>
<button>Open</button></form></section>
<section id="problems" hidden><h2>Problem reports</h2><p>To have one looked at: copy it to this phone, then open GitHub, where you need an account, and attach it there. Everybody can read it there.</p>
<ul id="reports"></ul><a class="go soft" href="GITHUB" target="_blank" rel="noopener noreferrer">Open GitHub</a></section>
<section id="shots" hidden><h2>Screenshots</h2><p>Tap one to copy it to this phone.</p><div id="pics"></div></section>
<p>Everything goes straight between phone and console, not over the internet.</p>
<script nonce="NONCE">SCRIPT</script>"""
SCRIPT = r"""
'use strict';
const base = location.pathname, $ = id => document.getElementById(id), wait = ms => new Promise(r => setTimeout(r, ms));
const queue = [], mine = new Map(), SLICE = 16 << 20;
let busy = false, turn = Math.random().toString(36).slice(2, 10), count = 0;
const human = n => n < 1e3 ? n + ' B' : n < 1e6 ? (n / 1024).toFixed(0) + ' KB' : n < 1e9 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB';
const make = (tag, text, parent) => { const e = document.createElement(tag); e.textContent = text || ''; if (parent) parent.append(e); return e; };
function lost(is) { $('gone').style.display = is ? 'block' : 'none'; }
async function ask(what) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 12000);
  try {
    const r = await fetch(base + what, {cache: 'no-store', signal: stop.signal});
    if (!r.ok) throw Error(r.status);
    const out = await r.json(); lost(false); return out;
  } catch (e) { lost(true); throw e; } finally { clearTimeout(timer); }
}
function row(file) {
  const li = document.createElement('li'), one = {id: turn + count++, file, li, state: 'coming', speed: 0};
  one.drop = make('a', 'Cancel', li); one.drop.href = '#';
  make('span', file.name, li); one.words = make('small', 'Waiting', li);
  const bar = make('div', '', li); bar.className = 'bar'; one.bar = make('i', '', bar);
  one.drop.onclick = e => { e.preventDefault(); one.dropped = true; if (one.xhr) one.xhr.abort(); show(one, 'bad', 'Cancelled'); fetch(base + '/drop?id=' + one.id, {method: 'POST'}).catch(() => 0); };
  $('rows').prepend(li); mine.set(one.id, one); return one;
}
function show(one, kind, words) {
  one.words.textContent = words; one.li.className = kind;
  const over = kind !== ''; one.bar.parentNode.hidden = over; one.drop.hidden = over;
}
function far(one, got) {
  const size = one.file.size, now = Date.now();
  if (!one.began) { one.began = now; one.first = got; }
  const speed = (got - one.first) / Math.max(0.5, (now - one.began) / 1000), left = speed > 0 ? (size - got) / speed : 0;
  one.bar.style.width = (size ? 100 * got / size : 100) + '%';
  one.words.textContent = human(got) + ' of ' + human(size) + (speed > 0 && now - one.began > 1500 ? ', ' + human(speed) + '/s' + (left > 90 ? ', ' + Math.round(left / 60) + ' min left' : left > 5 ? ', ' + Math.round(left) + ' s left' : '') : '');
}
function piece(one, at) {
  return new Promise((done, fail) => {
    const x = one.xhr = new XMLHttpRequest();
    x.open('POST', base + '/file?id=' + one.id + '&size=' + one.file.size + '&at=' + at + '&left=' + queue.length + '&name=' + encodeURIComponent(one.file.name));
    x.setRequestHeader('Content-Type', 'application/octet-stream');
    x.upload.onprogress = e => { if (!one.dropped) far(one, at + e.loaded); };
    x.onload = () => { try { done(JSON.parse(x.responseText)); } catch (e) { fail(Error('bad')); } };
    x.onerror = x.onabort = () => fail(Error('lost'));
    x.send(one.file.slice(at, at + SLICE));
  });
}
async function send(one) {
  let at = 0, tries = 0, sure = true;
  while (!one.dropped) {
    try {
      if (!sure) { const r = (await ask('/state')).rows.find(r => r.id === one.id); at = r ? r.got : 0; sure = true; if (r && r.state !== 'coming') return; }
      const said = await piece(one, at);
      if (said.error) { show(one, 'bad', said.error); one.failed = true; return; }
      if (said.got > at) tries = 0;
      at = said.got; lost(false);
      if (said.state !== 'coming') return;
    } catch (e) {
      if (one.dropped) return;
      if (++tries > 40) { show(one, 'bad', 'The connection was lost.'); one.failed = true; return; }
      one.words.textContent = 'Interrupted. Trying again...'; one.began = 0; sure = false;
      await wait(Math.min(5000, 500 * tries));
    }
  }
}
async function work() {
  if (busy) return;
  busy = true; $('stay').hidden = false;
  while (queue.length) { const one = queue.shift(); if (!one.dropped) { await send(one); if (!one.dropped && !one.failed) show(one, 'ask', 'Sent'); } }
  busy = false; $('stay').hidden = true; watch();
}
let watching = false;
async function watch() {
  if (watching) return;
  watching = true;
  let misses = 0, changed = false;
  while (misses < 5) {
    const open = [...mine.values()].some(o => !o.dropped && !o.failed && !o.over);
    if (!open && !busy) break;
    try {
      for (const r of (await ask('/state')).rows) {
        const one = mine.get(r.id);
        if (!one || one.dropped || one.failed || r.state === 'coming') continue;
        show(one, {good: 'good', bad: 'bad'}[r.state] || 'ask', r.words || 'Sent');
        one.over = r.state === 'good' || r.state === 'bad';
        changed = changed || one.over;
      }
      misses = 0;
    } catch (e) { misses++; }
    await wait(1200);
  }
  watching = false;
  if (changed) fill();
}
$('send').onclick = $('back').onclick = () => $('pick').click();
$('pick').onchange = () => { for (const f of $('pick').files) queue.push(row(f)); $('pick').value = ''; work(); watch(); };
window.addEventListener('beforeunload', e => { if (busy) { e.preventDefault(); e.returnValue = ''; } });
async function fill() {
  try {
    const s = await ask('/saves');
    $('some').textContent = s.games.length ? s.files + (s.files === 1 ? ' file' : ' files') + ' of ' + s.games.length + (s.games.length === 1 ? ' game, ' : ' games, ') + human(s.size) + '. To put them back later, send the zip to the console again.'
      : 'None found yet. They show up once you saved in a game.';
    $('all').hidden = $('each').hidden = !s.games.length;
    $('games').replaceChildren(); $('olds').replaceChildren();
    for (const g of s.games) { const li = make('li', '', $('games')), a = make('a', 'Copy', li); a.download = ''; a.href = base + '/saves.zip?game=' + encodeURIComponent(g.key); make('span', g.name, li); make('small', g.words, li); }
    for (const o of s.older) { const li = make('li', '', $('olds')), a = make('a', 'Copy', li); a.download = ''; a.href = base + '/older?name=' + encodeURIComponent(o); make('span', o, li); }
    $('older').hidden = !s.older.length;
  } catch (e) { $('some').textContent = 'The saved games could not be read.'; }
}
async function pictures() {
  const names = await ask('/pictures');
  for (const p of names) { const a = make('a', '', $('pics')), i = make('img', '', a); a.download = p.name; a.href = base + '/picture?n=' + p.n + '&copy=1'; i.loading = 'lazy'; i.alt = p.name; i.src = base + '/picture?n=' + p.n; }
  $('shots').hidden = !names.length;
}
async function problems() {
  const names = await ask('/reports');
  for (const n of names) { const li = make('li', '', $('reports')), a = make('a', 'Copy', li); a.download = n; a.href = base + '/report?name=' + encodeURIComponent(n); make('span', n, li); }
  $('problems').hidden = !names.length;
}
fill().then(problems).then(pictures).catch(() => 0);
"""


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


class Row:
    """A file on its way from the phone.

    state: "coming", then "here" until browser.py has seen to it ("waiting" meanwhile), at last "good" or "bad".
    """

    def __init__(self, number, key, name, size, folder):
        self.key, self.name, self.size, self.got = key, name, size, 0
        self.state, self.words, self.path, self.job = "coming", "", None, None
        self.part = os.path.join(folder, "%s%d.part" % (PART, number))
        self.touched, self.began, self.writer = time.time(), time.time(), 0

    def over(self, good, words):
        self.state, self.words = "good" if good else "bad", words


PART = ".phone-"


class Body:
    """What a request brings, and how much of it is still to come."""

    def __init__(self, src, left):
        self.src, self.left = src, left

    def read1(self, most):
        block = self.src.read1(min(most, self.left))
        self.left -= len(block)
        return block


class Chunks:
    """Where a zip is written to while it is being sent; its size is not known before."""

    def __init__(self, out):
        self.out = out

    def write(self, data):
        if data:
            self.out.write(b"%x\r\n" % len(data) + bytes(data) + b"\r\n")
        return len(data)

    def flush(self):
        pass


class Mailbox:
    """Waits for files and for one text. url is what to scan; text is what came, or None; rows are the files.

    folder: where files go, None for none. writing(path): is that name taken by a download? reserved(): bytes that others still need.
    """

    def __init__(self, address, folder=None, roots=(), writing=lambda path: False, reserved=lambda: 0, reports=None):
        self.reports, self.moved = reports, False      # the folder of problem reports; does it follow on another one, at a new address?
        self.text, self.seen, self.closed = None, False, False
        self.folder, self.roots, self.writing, self.reserved = folder, list(roots), writing, reserved
        self.rows, self.lock, self.count, self.left = [], threading.RLock(), 0, 0
        self.found, self.shots = [], []
        word = secrets.token_urlsafe(9)
        box = self
        self.clean()

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 30
            protocol_version = "HTTP/1.1"
            server_version, sys_version = "EddieKBrowser", ""

            def log_message(self, *args):
                pass

            def allowed(self):
                """What is asked for, after the random word; None if it is not for who asks."""
                path, _, query = self.path.partition("?")
                _, first, rest = (path + "/").split("/", 2)
                # The Host header too: a website that points its own name at the console gets nowhere.
                if not box.closed and path.startswith("/") and hmac.compare_digest(first.encode("latin-1", "replace"), word.encode()) and \
                        self.headers.get("Host") == box.host:
                    self.fields = {k: v[0] for k, v in urllib.parse.parse_qs(query, keep_blank_values=True).items()}
                    return rest.rstrip("/")
                self.reply(404, "<p>This code is not valid any more. Scan the one on the console.</p>")
                return None

            def head(self, status, kind, length, *more):
                self.send_response(status)
                for name, value in (("Content-Type", kind), ("Transfer-Encoding", "chunked") if length is None else ("Content-Length", str(length)),
                                    ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                                    ("X-Content-Type-Options", "nosniff"), ("Connection", "close")) + more:
                    self.send_header(name, value)
                self.end_headers()

            def reply(self, status, inside):
                nonce = secrets.token_urlsafe(12)
                body = PAGE.replace("%s", inside.replace("NONCE", nonce, 1)).encode("utf-8")
                self.head(status, "text/html; charset=utf-8", len(body), (
                    "Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-%s'; img-src 'self'; connect-src 'self'; "
                    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'" % nonce))
                self.wfile.write(body)

            def say(self, what, status=200):
                body = json.dumps(what).encode("utf-8")
                self.head(status, "application/json", len(body))
                self.wfile.write(body)

            def form(self):
                box.seen = True
                self.reply(200, FORM.replace("BASE", "/" + word).replace("GITHUB", report.NEW).replace("SCRIPT", SCRIPT))

            def do_GET(self):
                what = self.allowed()
                if what is None:
                    return
                if what == "":
                    self.form()
                elif what == "state":
                    self.say({"rows": box.state()})
                elif what == "saves":
                    self.say(box.list_saves())
                elif what == "saves.zip":
                    self.zip(*box.pick_saves(self.fields.get("game")))
                elif what == "older":
                    path = next((p for p in saves.older(box.roots) if os.path.basename(p) == self.fields.get("name")), None)
                    self.file(path, "application/zip", True)
                elif what == "reports":
                    self.say(report.shelf(box.reports) if box.reports else [])
                elif what == "report":
                    name = self.fields.get("name", "")
                    self.file(os.path.join(box.reports, name) if box.reports and name in report.shelf(box.reports) else None, "text/plain; charset=utf-8", True)
                elif what == "pictures":
                    box.shots = games.newest_pictures(box.roots, 30) if box.roots else []
                    self.say([{"n": n, "name": os.path.basename(p)} for n, p in enumerate(box.shots)])
                elif what == "picture":
                    shots, n = box.shots, self.fields.get("n", "")
                    path = shots[int(n)] if re.match(r"[0-9]{1,4}$", n) and int(n) < len(shots) else None
                    self.file(path, PICTURE_TYPES.get(games.ext(path or ""), "application/octet-stream"), "copy" in self.fields)
                else:
                    self.say({"error": "There is no such thing."}, 404)

            def named(self, name):
                plain = re.sub(r'[^ -~]|["\\\\%]', "_", name)
                return "Content-Disposition", "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (plain, urllib.parse.quote(name, safe=""))

            def file(self, path, kind, copy):
                try:
                    fh = open(path, "rb") if path else None
                except OSError:
                    fh = None
                if not fh:
                    self.say({"error": "It is gone."}, 404)
                    return
                with fh:
                    self.head(200, kind, os.fstat(fh.fileno()).st_size, *([self.named(os.path.basename(path))] if copy else []))
                    shutil.copyfileobj(fh, self.wfile, net.CHUNK)

            def zip(self, name, files):
                if not files:
                    self.say({"error": "There are no saved games."}, 404)
                    return
                self.head(200, "application/zip", None, self.named(name))
                saves.pack(files, Chunks(self.wfile))
                self.wfile.write(b"0\r\n\r\n")          # without this the phone knows that something is missing

            def do_POST(self):
                what = self.allowed()
                if what is None:
                    return
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    size = -1
                if what == "file" and box.folder:
                    body = Body(self.rfile, size)
                    said = box.receive(self.fields, body, size)
                    while 0 < body.left <= PIECE and body.read1(net.CHUNK):     # a phone that is still sending would not hear the answer
                        pass
                    self.say(said)
                    return
                if what == "drop":
                    box.drop(self.fields.get("id"))
                    self.say({})
                    return
                if what:
                    self.say({"error": "There is no such thing."}, 404)
                    return
                if not 0 <= size <= LONGEST * 3:
                    self.reply(413, "<p>That is too long.</p>")
                    return
                fields = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8", "replace"))
                text = " ".join("".join(c for c in fields.get("text", [""])[0] if c >= " " or c == "\n").split())[:LONGEST]
                if not text:
                    self.form()
                    return
                self.reply(200, "<section><h2>Sent</h2><p>Look at your console.</p><p>%s</p></section>" % html.escape(text[:200]))
                if box.text is None:
                    box.text = text

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):        # a phone that went away is nothing special
                pass

        self.server = Server((address, 0), Handler)
        self.host = "%s:%d" % (address, self.server.server_address[1])
        self.url = "http://%s/%s" % (self.host, word)
        threading.Thread(target=self.server.serve_forever, args=(0.2,), daemon=True).start()

    # ------------------------------------------------------------ files that come
    def receive(self, fields, src, length):
        """One piece of a file. Returns what to tell the phone: how much is there, which is where it goes on."""
        key, name, error = fields.get("id", ""), net.safe_name(fields.get("name") or "file"), None
        try:
            size, at, left = (int(fields.get(k) or 0) for k in ("size", "at", "left"))
        except ValueError:
            size = at = left = -1
        if not re.match(r"[A-Za-z0-9]{1,40}$", key) or not 0 <= at <= size or not 0 <= length <= min(PIECE, size - at):
            return {"error": "That did not work."}
        with self.lock:
            row = next((r for r in self.rows if r.key == key), None)
            if row is None:
                if self.closed or len(self.rows) >= MOST:
                    return {"error": "Too many files at once."}
                self.count += 1
                row = Row(self.count, key, name, size, self.folder)
                self.rows.append(row)
            if row.state != "coming" or row.size != size or row.got != at:
                return {"got": row.got, "state": row.state, "error": row.words if row.state == "bad" else None}
            row.writer += 1                     # whoever was here before, over a connection that broke, has to stop
            mine, self.left, row.touched = row.writer, max(0, left), time.time()
        try:
            os.makedirs(self.folder, exist_ok=True)
            free = shutil.disk_usage(self.folder).free - self.reserved() - sum(r.size - r.got for r in self.rows if r.state == "coming" and r is not row)
            if size - at > free - net.KEEP_FREE:
                raise net.FetchError("Not enough free space: needs %s, the card has %s." % (net.human(size), net.human(max(0, free))))
            with open(row.part, "r+b" if at else "wb") as fh:
                fh.seek(at)
                while length:
                    block = src.read1(min(net.CHUNK, length))
                    if not block:
                        raise ConnectionError("cut off")
                    length -= len(block)
                    with self.lock:
                        if self.closed or row.state != "coming" or row.writer != mine:
                            raise ConnectionError("not wanted any more")
                        fh.write(block)
                        fh.flush()              # before another one may go on from here
                        row.got += len(block)
                        row.touched = time.time()
                fh.flush()
                os.fsync(fh.fileno())           # the card is slow: better a little after each piece than all at the end
            with self.lock:
                if self.closed or row.state != "coming" or row.writer != mine:
                    raise ConnectionError("not wanted any more")
                if row.got == size:
                    row.path = self.free(name)
                    os.rename(row.part, row.path)
                    row.state, row.words, row.touched = "here", "Sent", time.time()
                return {"got": row.got, "state": row.state}
        except ConnectionError:
            raise
        except (socket.timeout, TimeoutError):
            raise ConnectionError("too slow")
        except Exception as exc:                # card full, read-only card...
            print("from the phone:", type(exc).__name__, exc)
            error = net.explain(exc)
            with self.lock:
                row.over(False, error)
                games.remove([row.part])
            return {"error": error, "got": row.got, "state": row.state}

    def free(self, name):
        path, n = os.path.join(self.folder, name), 2
        while os.path.lexists(path) or self.writing(path):
            stem, ext = os.path.splitext(name)
            path, n = os.path.join(self.folder, "%s (%d)%s" % (stem, n, ext)), n + 1
        return path

    def drop(self, key):
        with self.lock:
            row = next((r for r in self.rows if r.key == key and r.state == "coming"), None)
            if row:
                row.over(False, "Cancelled")
                games.remove([row.part])

    def coming(self):
        """Those under way. One that stands still for a minute does not count: the phone may be gone."""
        return [r for r in self.rows if r.state == "coming" and time.time() - r.touched < 60]

    def calm(self):
        """Has everything arrived that the phone wants to send now?"""
        with self.lock:
            last = max([r.touched for r in self.rows] or [0])
            return not self.coming() and (not self.left or time.time() - last > 20)

    def state(self):
        with self.lock:
            return [{"id": r.key, "got": r.got, "state": r.state, "words": r.words} for r in self.rows]

    def clean(self):
        """Take away what never became complete, also from before a power cut."""
        try:
            for name in os.listdir(self.folder) if self.folder else ():
                if name.startswith(PART) and name.endswith(".part"):
                    os.remove(os.path.join(self.folder, name))
        except OSError:
            pass

    # ------------------------------------------------------------ saved games that go
    def list_saves(self):
        self.found = found = saves.find(self.roots)
        out = []
        for top, name, numbers in saves.groups(found):
            states = sum(bool(saves.STATE.search(found[n][0])) for n in numbers)
            rest = len(numbers) - states
            words = [w for w in (rest and "save", states and "%d state%s" % (states, "" if states == 1 else "s")) if w]
            out.append({"key": top + "/" + name, "name": name, "words": "%s: %s, %s" % (top, " and ".join(words), net.human(sum(found[n][2] for n in numbers)))})
        return {"games": out, "files": len(found), "size": sum(f[2] for f in found), "older": [os.path.basename(p) for p in saves.older(self.roots)]}

    def pick_saves(self, key):
        """(name of the zip, [(name in it, path)]) for one game, or for all of them."""
        found = saves.find(self.roots)
        if key is None:
            return time.strftime("Saved games %Y-%m-%d.zip"), [f[:2] for f in found]
        numbers = next((ns for top, name, ns in saves.groups(found) if top + "/" + name == key), [])
        return net.safe_name(key.split("/", 1)[-1] + " (saves).zip"), [found[n][:2] for n in numbers]

    def go_on(self, old):
        """In the place of one that had another address: what came there is still to be seen to."""
        self.rows, self.count, self.moved = [row for row in old.rows if row.state != "coming"], old.count, True

    def close(self):
        with self.lock:
            self.closed = True
            self.clean()
        threading.Thread(target=lambda: (self.server.shutdown(), self.server.server_close()), daemon=True).start()
