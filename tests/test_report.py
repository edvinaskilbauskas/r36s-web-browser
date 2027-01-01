#!/usr/bin/env python3
"""Problem reports and what may not be in them, and what happens when memory, the card or the wifi give out.

Run: python3 tests/test_report.py
"""
import faulthandler
import http.server
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

TMP = os.path.realpath(tempfile.mkdtemp(prefix="browser-report-"))
ROMS = TMP + "/roms"
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json")
for name in ("gb", "ports", "downloads"):
    os.makedirs(ROMS + "/" + name)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import browser  # noqa: E402
import downloads  # noqa: E402
import memory  # noqa: E402
import net  # noqa: E402
import phone  # noqa: E402
import report  # noqa: E402
import sdl  # noqa: E402
from test_phone import Phone  # noqa: E402
os.environ.update(BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json")       # it has its own
browser.DATA_FILE = TMP + "/data.json"

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


def until(what, seconds=15):
    end = time.time() + seconds * SLOW
    while not what() and time.time() < end:
        time.sleep(0.02)
    return what()


LOG = """\
    0.3  speed: private.example: page 1.2, styled 2.0 s, 12 requests on 3 connections, 0 from the card, 300 KB
    1.0  speed: myrouter: page 0.2 s, 1 requests on 1 connections, 0 from the card, 3 KB
    1.1  load failed: HTTPError HTTP Error 404: Not Found
    1.2  js: Hello Jane Doe, your order 4711 is on its way
    1.3  js: TypeError: cannot read property 'foo' of undefined
    1.4  js: page ready, 2.3 s
    1.5  image failed: https://user:geheim@private.example/a/b.png?token=abc123
    1.6  not kept: https://private.example/x HTTP Error 500
    1.7  cannot save: [Errno 28] No space left on device: '/roms/gbc/Secret Game (USA).gbc.part'
    1.8  from the phone: OSError /roms/gbc/Secret Game (USA).gbc is gone
    1.9  yt-dlp: ERROR: [youtube] dQw4w9WgXcQ: Sign in to confirm
    2.0  ytsearch20:my strange hobby
    2.1  sound: not playable
    2.1      title           : My Love Song
    2.1    Duration: 00:03:10.00, start: 0.0, bitrate: 128 kb/s
    2.2  line failed: wss://chat.private.example/room?me=jane URLError timed out
    2.3  asked 192.168.1.23 and fe80::1ff:fe23:4567:890a, b8:27:eb:01:02:03
    2.4  mail to jane.doe@private.example
    2.5  Traceback (most recent call last):
    2.5    File "/roms/ports/webbrowser/browser.py", line 4581, in browse
    2.5      self.main_loop()
    2.5      ~~~~~~~~~~~~~~^^
    2.5  urllib.error.URLError: <urlopen error [Errno -3] Temporary failure in name resolution>
    2.6  unpacking failed: FetchError Secret Game is damaged
    2.7  js: bad message: KeyError 'node'
    2.8  picture failed: data:image/png;base64,iVBORw0KGgoAAAANSUhEUg ValueError
step: Jane's diary, page 3
ALSA lib pcm_dmix.c:1032:(snd_pcm_dmix_open) unable to open slave
Fatal Python error: Segmentation fault
  File "/roms/ports/webbrowser/sdl.py", line 12 in text
ended with status 139"""
SECRETS = ("private", "myrouter", "Jane", "jane", "4711", "geheim", "abc123", "Secret", "dQw4", "hobby", "Love", "192.168", "fe80", "b8:27", "diary", "iVBOR", "/roms")
NEEDED = ("page 1.2, styled 2.0 s, 12 requests", "HTTP Error 404", "cannot read property 'foo' of undefined", "page ready, 2.3 s", "[Errno 28] No space left on device", ".part",
          "Sign in to confirm", "Duration: 00:03:10", "URLError timed out", 'File "browser.py", line 4581, in browse', "self.main_loop()", "urllib.error.URLError", "name resolution",
          "KeyError 'node'", "pcm_dmix.c:1032", "Segmentation fault", 'File "sdl.py", line 12 in text', "status 139", "FetchError")


def cleaning():
    text = report.clean(LOG, names=["Secret Game"])
    check("nothing private stays in a log", not [s for s in SECRETS if s in text], [line for line in text.split("\n") if any(s in line for s in SECRETS)])
    check("and what helps to find the mistake does", not [s for s in NEEDED if s not in text], ([s for s in NEEDED if s not in text], text))
    text = report.clean(LOG, site="private.example", names=["Secret Game"])
    check("a website that the reader names is called by its name", "speed: private.example:" in text and "(address on private.example)" in text and "geheim" not in text and "abc123" not in text, text)
    old = report.clean("\n".join(line[9:] if line[:1] == " " and line[8:9] == " " and line[7:8] == " " else line for line in LOG.split("\n")), names=["Secret Game"])
    check("the same with a log of an older version, without times", not [s for s in SECRETS if s in old], old)


def logging():
    path = TMP + "/a log.txt"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    log = report.Log(fd)
    print("one", "two", file=log)
    threads = [threading.Thread(target=lambda n=n: [print("thread", n, file=log) for _ in range(50)]) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with open(path) as fh:
        lines = fh.read().split("\n")
    check("lines in the log are whole, and have a time", len(lines) == 202 and all(report.STAMP.match(line) for line in lines[:-1]) and lines[0].endswith("one two"), lines[:5])
    block = "x" * 999
    for n in range(1200):
        print(n, block, file=log)
    size = os.path.getsize(path)
    os.write(fd, b"from a helper\n")
    with open(path) as fh:
        text = fh.read()
    check("a long log is cut at its beginning", size < report.MOST_LOG and "older lines" in text[:60] and text.rstrip().endswith("from a helper") and "\n" in text and " 1199 xxx" in text and "\0" not in text, (size, text[:80]))
    os.close(fd)
    full = report.Log(os.open("/dev/full", os.O_WRONLY))
    try:
        print("there is no room for this", file=full)
        fine = True
    except OSError:
        fine = False
    check("a full card does not stop who writes into the log", fine)
    code = "import sys; sys.path.insert(0, %r); import report; report.keep_log(); print('hello'); report.STUCK = 0.3; report.alive(); import time; time.sleep(1); import ctypes; ctypes.string_at(0)" % report.APP
    with open(TMP + "/crash", "wb") as fh:
        subprocess.call([sys.executable, "-B", "-c", code], stdout=fh, stderr=fh)
    with open(TMP + "/crash") as fh:
        text = fh.read()
    check("the log says where the browser got stuck, and where a library crashed", "hello" in text and "Timeout" in text and "Segmentation fault" in text and "string_at" in text, text)


def marking():
    mark = report.Mark(TMP)
    first = mark.begin()
    again = report.Mark(TMP).begin()
    with open(TMP + "/.running", "w") as fh:
        fh.write("another start of the console")
    other = report.Mark(TMP).begin()
    mark.end()
    after = report.Mark(TMP)
    check("it knows whether the last run ended by itself", (first, again, other, after.begin()) == (False, True, False, False), (first, again, other))
    after.end()


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(w, h):
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + b"\x40" * (w * 3)) * h)) + chunk(b"IEND", b"")


def has(megabytes):
    """A made-up amount of free memory."""
    with open(TMP + "/meminfo", "w") as fh:
        fh.write("MemTotal:  900000 kB\nMemAvailable:  %d kB\n" % (megabytes << 10))
    memory.INFO = TMP + "/meminfo"


def remembering(app):
    jpeg = b"\xff\xd8\xff\xe0\x00\x10" + b"JFIF" + b"\0" * 10 + b"\xff\xc4\x00\x04\0\0" + b"\xff\xc2\x00\x11\x08" + struct.pack(">HH", 3000, 4000) + b"\3" + b"\0" * 20
    webp = b"RIFF\0\0\0\0WEBPVP8X\x0a\0\0\0\0\0\0\0" + (1999).to_bytes(3, "little") + (999).to_bytes(3, "little")
    found = [memory.picture_size(raw) for raw in (png(30, 20), jpeg, webp, b"GIF89a" + struct.pack("<HH", 7, 9) + b"\0" * 9, b"<svg>", b"\xff\xd8\xff", b"")]
    check("the size of a picture is known before it is unpacked", found == [(30, 20), (4000, 3000), (2000, 1000), (7, 9), None, None, None], found)
    has(300)
    small, large = sdl.decode_image(png(1000, 800), 900, 900), sdl.decode_image(png(6000, 5000), 900, 900)
    check("one that would use up the memory is left out", small and small[:2] == (1000, 800) and large is None, (small and small[:2], large and large[:2]))
    has(3000)
    check("with enough of it, it shows", bool(sdl.decode_image(png(5000, 4000), 900, 900)))

    proc = subprocess.Popen(["sleep", "5"])
    memory.first(proc, 700)
    with open("/proc/%d/oom_score_adj" % proc.pid) as fh:
        score = fh.read().strip()
    proc.kill()
    proc.wait()
    check("helpers end before the browser does", score == "700", score)

    page = browser.Visit("http://127.0.0.1/old")
    page.page, page.source = browser.Page(page.url, "<title>Old</title>text"), "text"
    app.others, app.history = [[[], page]], []

    class Proc:
        killed = 0

        def kill(self):
            Proc.killed += 1

    class Engine:
        proc, loading, family = Proc(), False, type("Family", (), {"lighten": staticmethod(lambda: False), "frames": []})
    real, app.engine = app.engine, Engine()
    app.looked = -9
    app.mind_memory()
    plenty = page.page is not None
    has(60)
    app.looked = -9
    app.mind_memory()
    check("when memory is short, pages that are not shown are let go", plenty and page.page is None and page.title == "Old" and app.view.page and not Proc.killed, (plenty, page.page))
    has(20)
    for _ in range(3):
        app.looked = -9
        app.mind_memory()
    check("when there is nearly none, the scripts end", Proc.killed == 1, Proc.killed)
    app.engine, app.others = real, []
    memory.INFO = "/proc/meminfo"


def settings():
    path = TMP + "/data.json"
    with open(path, "w") as fh:
        json.dump(dict(browser.DEFAULTS, bookmarks=[["A", "http://a.example/"]]), fh)
    load = browser.Browser.__new__(browser.Browser).load_data
    good = load()["bookmarks"]
    open(path, "w").close()                     # as after a power cut
    empty = load()["bookmarks"]
    with open(path, "wb") as fh:
        fh.write(b"\0" * 300)
    zeros = load()["bookmarks"]
    os.remove(path)
    gone = load()["bookmarks"]
    check("bookmarks come back when the file with the settings is damaged", good == empty == zeros == gone != [], (good, empty, zeros, gone))


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b"GB" * 5000
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def retrying():
    server = http.server.HTTPServer(("127.0.0.1", 0), Server)
    port = server.server_address[1]
    server.server_close()                       # nobody is there now
    jobs = downloads.Downloads(again=(0.2, 0.2, 0.2, 30))
    url = "http://127.0.0.1:%d/a.gb" % port
    job = jobs.add(net.Result("file", url, source=url, data=None, referer="", name="a.gb", size=10000), ROMS + "/gb/a.gb")
    job.retries = 0
    ended = []
    until(lambda: ended.extend(jobs.collect()) or len(ended) >= 2)
    failed = [d.state for d in ended]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    until(lambda: jobs.collect() and False or job.state == "done")
    check("a download goes on by itself once the wifi is back", len(failed) >= 2 and job.state == "done" and os.path.getsize(ROMS + "/gb/a.gb") == 10000, (failed, job.state, job.error))
    jobs = downloads.Downloads()
    url = "http://127.0.0.1:1/a.gb"
    job = jobs.add(net.Result("file", url, source=url, data=None, referer="", name="a.gb", size=10000), ROMS + "/gb/b.gb")
    job.retries = 0
    until(lambda: not job.active)
    jobs.collect()
    check("but not forever", job.state == "failed" and not job.due, (job.state, job.due))
    server.shutdown()


def reporting(app):
    presses, asked = [], []
    real = app.events

    def events(wait=30):
        real(1)
        return [presses.pop(0)] if presses else []
    app.events = events
    app.data["downloads"] = [ROMS + "/gb/Secret Game.gb"]
    with open(TMP + "/log.txt", "w") as fh:
        fh.write(LOG)
    app.keyboard = lambda title, *rest, **more: asked.append(title) or "No sound  after the second song"
    app.view.url = "https://who:pass@private.example/topic?id=5#part"
    presses += ["right", "down", "a", "down", "down", "a"]            # about; words; not the name of the page; write
    app.report_problem()
    made = report.shelf(app.reports())
    text = report.read(app.reports(), made[0]) if made else ""
    check("a report is on the card, and on the screen", len(made) == 1 and app.view.url == "about:report?" + made[0] and "nothing was sent" in app.view.page.html, (made, app.view.url))
    check("with the console, the words, and the log", all(s in text for s in (
        "About: the browser closed by itself", "No sound after the second song", "Memory: ", "Started by: ", "== This run", "cannot read property", "styled on")) and "unknown" not in text, text)
    private = [s for s in SECRETS + (TMP, "pass@", "topic") if s in text]
    check("without the page, the game or anything else that is private", not private, (private, text))
    app.view.url = "https://who:pass@private.example/topic?id=5#part"
    presses += ["down", "down", "right", "down", "a"]
    time.sleep(1.1)
    app.report_problem()
    text = report.read(app.reports(), report.shelf(app.reports())[0])
    check("the page is in it once the reader says so", "Website: https://private.example/topic\n" in text and "pass" not in text and "id=5" not in text, text[:400])
    app.view.url = "https://private.example/"
    presses += ["b"]
    app.report_problem()
    check("B: no report", len(report.shelf(app.reports())) == 2)

    box = phone.Mailbox("127.0.0.1", ROMS + "/downloads", [ROMS], reports=app.reports())
    friend = Phone(box)
    names = json.loads(friend.ask("/reports")[1].decode())
    status, body = friend.ask("/report?name=" + names[0])
    check("the phone can copy it", names == report.shelf(app.reports()) and status == 200 and body.decode() == text and "attachment" in friend.headers["Content-Disposition"], (names, status))
    wrong = [friend.ask("/report?name=" + name)[0] for name in ("../data.json", "data.json", "", "problem-20270101-000000.txt")]
    check("and nothing else", wrong == [404] * 4, wrong)
    box.close()
    with open(app.reports() + "/keep me.txt", "w") as fh:
        fh.write("x")
    for n in range(12):
        update_name = "problem-20260101-0000%02d.txt" % n
        with open(app.reports() + "/" + update_name, "w") as fh:
            fh.write("old")
    newest = report.shelf(app.reports())[0]
    report.save(app.reports(), "new")
    check("only the newest stay, and nothing else goes", len(report.shelf(app.reports())) == report.KEPT and newest in report.shelf(app.reports()) and os.path.exists(app.reports() + "/keep me.txt"))
    app.drop_report(newest)
    check("one can be deleted", newest not in report.shelf(app.reports()))

    # The wifi comes back with another address.
    at, boxes, make = ["127.0.0.1"], [], phone.Mailbox
    address = phone.own_address
    phone.own_address = lambda: at[0]
    phone.Mailbox = lambda *args: boxes.append(make(*args)) or boxes[-1]
    seen, began = [], time.time()
    draw = app.draw_phone

    def drawn(box, code, lost):
        draw(box, code, lost)
        seen.append((box.url, lost))
        if len(boxes) == 1 and at[0] == "127.0.0.1":
            friend = Phone(box)
            friend.ask("/file?id=abc&size=3&at=0&left=0&name=a.txt", "POST", b"abc")
            at[0] = None
        elif lost and at[0] is None:
            at[0] = "127.0.0.2"
        elif len(boxes) == 2 or time.time() - began > 30 * SLOW:
            presses.append("b")
    app.draw_phone = drawn
    app.from_phone()
    phone.own_address, phone.Mailbox, app.draw_phone = address, make, draw
    check("another address in the wifi: another code, and what came is still there",
          len(boxes) == 2 and "127.0.0.2" in boxes[1].url and boxes[1].moved and [r.name for r in boxes[1].rows] == ["a.txt"] and boxes[0].closed, (len(boxes), seen[-1]))
    app.events = real


def main():
    cleaning()
    logging()
    marking()
    settings()
    retrying()
    app = browser.Browser(False)
    app.go("about:home")
    remembering(app)
    app.running.fell, app.data["lively"] = False, False
    reporting(app)
    app.stop_engine()
    app.stop_painter()
    faulthandler.cancel_dump_traceback_later()
    print("\n%d failed" % len(FAILS) if FAILS else "\nall good")
    return 1 if FAILS else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
