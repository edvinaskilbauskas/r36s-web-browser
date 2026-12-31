#!/usr/bin/env python3
"""Downloads that go on while the browser is closed: handed over, slowed down by games, and taken back."""
import http.server
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

TMP = os.path.realpath(tempfile.mkdtemp(prefix="browser-background-"))
ROMS = TMP + "/roms"
FRONTEND = "games%d" % os.getpid()              # stands in for EmulationStation
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json", BROWSER_FRONTEND=FRONTEND,
                  BROWSER_RATE=str(2 << 20), BROWSER_AGAIN="0.5")
for name in ("gb", "gba", "ports", "downloads"):
    os.makedirs(ROMS + "/" + name)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import background
import browser
import downloads
import net

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))
FILE = TMP + "/downloads.json"
DATA = os.urandom(1 << 20) * 12


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


def until(what, seconds=15):
    end = time.time() + seconds * SLOW
    while not what() and time.time() < end:
        time.sleep(0.02)
    return what()


class Server(http.server.BaseHTTPRequestHandler):
    asked, pause, code, body = [], 0.0, 0, DATA

    def log_message(self, *args):
        pass

    def do_GET(self):
        sent = re.match(r"bytes=(\d+)-", self.headers.get("Range") or "")
        first = int(sent.group(1)) if sent else 0
        Server.asked.append((self.path, first, self.headers.get("Cookie")))
        code = Server.code or (403 if self.path.startswith("/mine") and self.headers.get("Cookie") != "who=me" else 0)
        if code:
            self.send_error(code)
            return
        self.send_response(206 if sent else 200)
        self.send_header("Content-Length", str(len(Server.body) - first))
        self.send_header("ETag", '"one"')
        if sent:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (first, len(Server.body) - 1, len(Server.body)))
        self.end_headers()
        try:
            for at in range(first, len(Server.body), 1 << 17):
                self.wfile.write(Server.body[at:at + (1 << 17)])
                time.sleep(Server.pause)
        except OSError:
            pass


def running():
    """The process that downloads in the background, or None."""
    sock = background.socket.socket(background.socket.AF_UNIX)
    try:
        sock.connect(background.address(FILE))
        return background.peer(sock)[0]
    except OSError:
        return None
    finally:
        sock.close()


def begin(url, name, pause=0.02):
    """A download under way, and then stopped as if the browser closed."""
    Server.pause, Server.code, Server.asked = pause, 0, []
    jobs = downloads.Downloads(FILE)
    job = jobs.add(net.Result("file", url, source=url, data=None, referer="", name=name, size=0), ROMS + "/gb/" + name)
    until(lambda: job.got > 1 << 20)
    jobs.stop()
    return job


def whole(name, folder="gb"):
    path = "%s/%s/%s" % (ROMS, folder, name)
    return os.path.exists(path) and open(path, "rb").read() == Server.body


def notes():
    with open(FILE) as fh:
        return json.load(fh)


class Menu:
    """A games menu that starts a game, and ends it."""
    def __init__(self):
        path = TMP + "/" + FRONTEND
        with open(path, "w") as fh:
            fh.write("#!/bin/bash\nwhile read -r what; do if [ $what = play ]; then sleep 1000 & else kill %1; wait; fi; done\n")
        os.chmod(path, 0o755)
        self.proc = subprocess.Popen([path], stdin=subprocess.PIPE)

    def say(self, what):
        self.proc.stdin.write(what + b"\n")
        self.proc.stdin.flush()

    def close(self):
        self.say(b"stop")
        self.proc.stdin.close()
        self.proc.wait()


def handing(base):
    check("nothing runs at first", running() is None and background.take(FILE) is None)
    net.set_page_cookie(base, "who=me")
    job = begin(base + "/mine", "mine.gb", 0.05)
    check("handed over", background.start(FILE, background.packed(net.COOKIES)) and running() not in (None, os.getpid()))
    pid = running()
    if os.path.isdir("/run/systemd/system"):
        own = open("/proc/self/cgroup").read()
        print("      in", open("/proc/%d/cgroup" % pid).read().strip(), "instead of", own.strip())
        if os.geteuid() == 0 or subprocess.call(["sudo", "-n", "true"], stderr=subprocess.DEVNULL) == 0:
            check("it does not end with the games menu", open("/proc/%d/cgroup" % pid).read() != own)
    check("it goes on where the browser stopped, with its cookies", until(lambda: len(Server.asked) > 1) and Server.asked[1] == ("/mine", job.got, "who=me"), Server.asked)
    check("it is a patient program", os.getpriority(os.PRIO_PROCESS, pid) == 15 and open("/proc/%d/oom_score_adj" % pid).read().strip() == "800")
    until(lambda: os.path.getsize(ROMS + "/gb/mine.gb.part") > job.got + (1 << 20))
    began = time.time()
    cookies = background.take(FILE)
    check("taken back quickly, and it is gone", time.time() - began < 3 * SLOW and running() is None, time.time() - began)
    check("not complete, nothing lost", not whole("mine.gb") and notes()[0]["mark"]["got"] > job.got + (1 << 20), (notes(), job.got))
    check("no cookie on the card", "who" not in "".join(open(TMP + "/" + n).read() for n in os.listdir(TMP) if n.endswith((".json", ".txt"))))
    net.COOKIES.clear()                         # a new browser
    jar = browser.http.cookiejar.CookieJar()
    background.unpacked(cookies, jar)
    jobs, Server.pause = downloads.Downloads(FILE), 0
    jobs.opener = net.opener_with(jar)
    check("the next browser goes on", jobs.restore() == 1 and until(lambda: not jobs.active()) and whole("mine.gb") and Server.asked[-1][1] > job.got and Server.asked[-1][2] == "who=me", Server.asked)
    check("without being signed in elsewhere", not list(net.COOKIES))
    jobs.collect()


def ending(base):
    begin(base + "/a", "a.gb")
    background.start(FILE, [])
    check("it ends by itself once all is there", until(lambda: whole("a.gb") and running() is None))
    check("and says so", [n.get("note") for n in notes()] == ["arrived"] and notes()[0]["file"] == ROMS + "/gb/a.gb", notes())
    os.remove(FILE)

    begin(base + "/b", "b.gb")
    Server.code = 503
    background.start(FILE, [])
    until(lambda: len(Server.asked) > 3)
    check("trouble that passes: it tries again", len(Server.asked) > 3 and running())
    Server.code = 0
    check("until it works", until(lambda: whole("b.gb") and running() is None))
    os.remove(FILE)

    begin(base + "/c", "c.gb")
    Server.code = 404
    background.start(FILE, [])
    check("trouble that does not: it ends", until(lambda: running() is None) and "404" in notes()[0]["error"], notes())
    jobs = downloads.Downloads(FILE)
    check("and the next browser shows why", jobs.restore() == 0 and [(d.state, "404" in d.error) for d in jobs.all] == [("failed", True)] and not jobs.active())
    jobs.collect()

    job = begin(base + "/d", "d.gb", 0.05)
    background.start(FILE, [])
    until(lambda: os.path.getsize(ROMS + "/gb/d.gb.part") > job.got + (1 << 20))
    os.kill(running(), signal.SIGTERM)
    check("switched off: what is there is safe", until(lambda: running() is None) and notes()[0]["mark"]["got"] > job.got + (1 << 20), (notes(), job.got))
    background.start(FILE, [])
    until(lambda: len(Server.asked) > 2)
    os.kill(running(), signal.SIGSTOP)
    pid, real = running(), background._ask
    background._ask = lambda file, wish, patience: real(file, wish, 1)
    check("one that hangs is ended, so that two never write the same file", background.take(FILE) == [] and running() is None, pid)
    background._ask, Server.pause = real, 0
    jobs = downloads.Downloads(FILE)
    check("and its download goes on", jobs.restore() == 1 and until(lambda: not jobs.active()) and whole("d.gb"))
    jobs.collect()


def playing(base):
    menu = Menu()
    try:
        until(lambda: background.game_runs() is not None)
        check("no game yet", background.game_runs() is False)
        menu.say(b"play")
        check("a game runs", until(background.game_runs))
        job = begin(base + "/e", "e.gb")
        Server.pause = 0
        packed = ROMS + "/downloads/pack.zip"
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w") as z:
            z.writestr("tiny.gba", b"game" * 5000)
        with open(packed, "wb") as fh:
            fh.write(blob.getvalue())
        saved = notes()
        with open(FILE, "w") as fh:
            json.dump(saved + [{"note": "unpack", "file": packed, "folder": ROMS + "/gba", "replace": False, "how": "games"}], fh)
        left, began = len(DATA) - job.got, time.time()
        background.start(FILE, [])
        check("slowly while a game runs", until(lambda: whole("e.gb"), 30) and time.time() - began > 0.8 * left / (2 << 20), (left, time.time() - began))
        time.sleep(1)
        check("nothing is unpacked meanwhile", running() and os.listdir(ROMS + "/gba") == [] and os.path.exists(packed))
        menu.say(b"stop")
        check("but afterwards", until(lambda: running() is None) and os.listdir(ROMS + "/gba") == ["tiny.gba"] and not os.path.exists(packed), os.listdir(ROMS + "/gba"))
        check("and both are noted", sorted(n["note"] for n in notes()) == ["arrived", "unpacked"], notes())
    finally:
        menu.close()


def whole_browser(base):
    app = browser.Browser(False)
    questions, answers = [], []
    app.menu = lambda title, options, note="", *more, **named: (questions.append((title, options, note)), answers.pop(0) if answers else None)[1]
    app.message = lambda title, text: questions.append((title, text))
    app.go("about:home")
    app.data["downloads"] = [ROMS + "/downloads/pack.zip"]
    app.take_back()
    check("the browser hears of both", sorted(map(os.path.basename, app.data["downloads"])) == ["e.gb", "tiny.gba"] and app.new_games
          and "2 files" in app.toast[0] and not os.path.exists(FILE), (app.data["downloads"], app.toast))
    Server.pause, url = 0.05, base + "/f"
    job = app.downloads.add(net.Result("file", url, source=url, data=None, referer="", name="f.gb", size=0), ROMS + "/gb/f.gb")
    until(lambda: job.got > 1 << 20)
    check("B stays in the browser", not app.may_leave() and not app.aside and "play" in questions[-1][2], questions)
    answers.append(2)
    check("it can also wait for the next time", app.may_leave() and not app.aside)
    answers.append(0)
    check("closing can leave it to the background", app.may_leave() and app.aside)
    app.hand_over()
    check("and does", running() and not app.downloads.active())
    app.aside = False

    again = browser.Browser(False)
    again.go("about:home")
    again.take_back()
    check("the next browser shows how far it is", running() is None and "goes on" in again.toast[0] and "f.gb" in again.downloads_html()
          and again.downloads.all[0].got > 1 << 20, (again.toast, again.downloads.all))
    Server.pause = 0
    check("and brings it to its end", until(lambda: again.collect() is None or not again.downloads.all) and whole("f.gb"))
    again.downloads.notes = [{"note": "arrived", "file": 5}, 3]
    with open(FILE, "w") as fh:
        json.dump([3, {"note": "arrived", "file": 5}, {"note": "what"}, {"note": "unpacked", "file": "/x", "folder": "/", "replace": False, "how": "games", "written": [1], "error": "", "clash": []}], fh)
    check("a damaged list does no harm", downloads.Downloads(FILE).restore() == 0)
    again.stop_painter()
    app.stop_painter()


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_port
    try:
        for part in (handing, ending, playing, whole_browser):
            part(base)
    finally:
        if running():
            background.take(FILE)
    if FAILS and os.path.exists(TMP + "/log-downloads.txt"):
        print(open(TMP + "/log-downloads.txt").read())
    print("\n%d failed" % len(FAILS) if FAILS else "\nall good")
    sys.stdout.flush()
    os._exit(bool(FAILS))


main()
