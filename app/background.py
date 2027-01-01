"""Goes on with the downloads while the browser is closed, so that games can be played meanwhile.

The browser downloads by itself as long as it is open. When it closes, it can start this program, which takes
over what is written down in downloads.json; the next browser asks for it back (take). There is one at a time,
because it holds a socket that only one can have. Cookies go through that socket, and never to the card.

While a game runs, or anything else that the games menu has started, downloads are slow and nothing is unpacked.
"""

import hashlib
import http.cookiejar
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

import archive
import downloads
import net

RATE = int(os.environ.get("BROWSER_RATE") or 1 << 20)      # bytes a second while a game runs, all downloads together
FRONTEND = os.environ.get("BROWSER_FRONTEND") or "emulationstation"
AGAIN = [float(n) for n in (os.environ.get("BROWSER_AGAIN") or "20 60 120 300").split()]       # seconds until the next try, while there is no network
PATIENCE = 3 * 3600                 # without a single byte. After that they wait for the browser
PASSED_ON = ("HOME", "LANG", "LD_LIBRARY_PATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "http_proxy", "https_proxy", "no_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY")


def address(file):
    """The socket's name. It is no file, and goes away with its program."""
    return b"\0eddiekbrowser-" + hashlib.sha256(os.path.realpath(file).encode("utf-8", "surrogateescape")).hexdigest()[:24].encode("ascii")


def peer(sock):
    """(process, user) at the other end."""
    pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return pid, uid


# ---------------------------------------------------------------- cookies on their way
def packed(*jars):
    out = []
    for jar in jars:
        with jar._cookies_lock:
            held = list(jar)
        for c in held:
            one = dict(vars(c))
            one["rest"] = one.pop("_rest")
            out.append(one)
    return out


def unpacked(cookies, jar):
    for one in cookies:
        jar.set_cookie(http.cookiejar.Cookie(**one))


# ---------------------------------------------------------------- the browser's side
def _ask(file, wish, patience):
    """What the program answers to a wish, and None if there is none."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(patience)
        try:
            sock.connect(address(file))
        except OSError:
            return None
        pid, user = peer(sock)
        if user != os.geteuid():
            return None
        try:
            sock.sendall(json.dumps(wish).encode("utf-8"))
            sock.shutdown(socket.SHUT_WR)
            return json.loads(_all(sock).decode("utf-8"))
        except (OSError, ValueError) as exc:
            print("the downloads in the background do not answer:", type(exc).__name__, exc)
            if wish["do"] == "stop":            # two must never write the same file
                try:
                    os.kill(pid, signal.SIGKILL)
                    time.sleep(0.2)
                except OSError:
                    pass
            return {}
    finally:
        sock.close()


def _all(sock):
    """Until the other one has said everything; for "stop" that is when its program has ended."""
    out = b""
    while True:
        block = sock.recv(65536)
        if not block:
            return out
        out += block


def take(file):
    """End the program. Returns the cookies that the downloads need, and None if it was not running."""
    said = _ask(file, {"do": "stop"}, 12)
    return None if said is None else said.get("cookies", [])


def start(file, cookies):
    """Hand over what is in downloads.json. True if it goes on."""
    env = {k: v for k, v in os.environ.items() if k in PASSED_ON or k.startswith("BROWSER_")}
    program = [sys.executable, "-u", "-B", os.path.realpath(__file__), os.path.realpath(file)]
    ways = []
    # The games menu is a service, and all that it ever started ends with it, also when only its list is read again.
    # So this has to be a service of its own.
    if shutil.which("systemd-run") and os.path.isdir("/run/systemd/system") and (os.geteuid() == 0 or shutil.which("sudo")):
        ways.append(([] if os.geteuid() == 0 else ["sudo", "-n"]) + [
            "systemd-run", "--quiet", "--collect", "--uid=%d" % os.getuid(), "--gid=%d" % os.getgid(), "-p", "IOSchedulingClass=idle",
            "-p", "TimeoutStopSec=8"] + ["--setenv=%s=%s" % item for item in env.items()] + program)
    ways.append((["ionice", "-c", "3"] if shutil.which("ionice") else []) + program)
    for way in ways:
        try:
            proc = subprocess.Popen(way, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
        except OSError as exc:
            print("cannot start", way[0], exc)
            continue
        until = time.time() + 10
        while time.time() < until and proc.poll() in (None, 0):
            said = _ask(file, {"do": "go", "cookies": cookies}, 10)
            if said:
                print("the downloads go on, started with", way[0])
                return True
            time.sleep(0.1)
        print("the downloads did not start with", way[0], proc.poll())
    return False


# ---------------------------------------------------------------- the program
def game_runs():
    """Has the games menu started something? None if there is no games menu."""
    parents, menus = {}, set()
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open("/proc/%s/stat" % pid, "rb") as fh:
                    head, _, tail = fh.read().rpartition(b")")
                state, parent = tail.split()[:2]
            except (OSError, ValueError):
                continue
            if head.partition(b"(")[2] == FRONTEND.encode()[:15]:      # its script and the program itself
                menus.add(pid)
            elif state != b"Z":
                parents[pid] = parent.decode()
    return any(p in menus for p in parents.values()) if menus else None


class Carrier:
    def __init__(self, file, sock):
        self.sock, self.ended = sock, False
        self.playing = game_runs()
        self.looked = self.moved = time.monotonic()
        self.lock, self.due = threading.Lock(), 0.0
        self.jobs = downloads.Downloads(file, alone=True)
        self.jobs.pace = self.pace
        self.later, self.tried, self.got = {}, {}, {}   # number of a download -> when to try again, how often it was, how far it is
        self.packs = {}                                 # place in the notes -> Unpacking
        downloads.Unpacking.hold = staticmethod(lambda: self.playing is True)

    def pace(self, count, stopped):
        """Called after every piece that came."""
        if self.playing is False:
            return
        with self.lock:
            now = time.monotonic()
            self.due = max(self.due, now) + count / float(RATE)
            wait = self.due - now
        stopped.wait(wait)

    def hear(self):
        """Wait a moment for the browser. Returns (its wish, the connection to answer), or (None, None)."""
        try:
            conn, _ = self.sock.accept()
        except OSError:                 # nobody
            return None, None
        try:
            conn.settimeout(3)
            if peer(conn)[1] == os.geteuid():
                return json.loads(_all(conn).decode("utf-8")), conn
        except (OSError, ValueError):
            pass
        conn.close()
        return None, None

    def begin(self):
        """False if there is nothing to do."""
        for note in self.jobs.restore_notes():
            if note["note"] == "unpack":
                self.packs[id(note)] = downloads.Unpacking(note["file"], note["folder"], note["replace"], note["how"])
        print("going on with %d downloads, %d to unpack" % (len(self.jobs.all), len(self.packs)))
        self.tell()
        return bool(self.jobs.all or self.packs)        # also one that has ended already: look() sees to it

    def look(self):
        """One round. False once everything is done."""
        now = time.monotonic()
        if now - self.looked > 4:
            before, self.playing, self.looked = self.playing, game_runs(), now
            if before is not self.playing:
                self.tell()
        for job in self.jobs.collect():
            print("download %d:" % job.number, job.state, net.human(job.got), job.error)
            if job.state == "failed" and job.passing:
                n = self.tried.get(job.number, 0)
                self.later[job.number], self.tried[job.number] = now + AGAIN[min(n, len(AGAIN) - 1)], n + 1
        for job in self.jobs.all:
            if job.got != self.got.get(job.number, 0):
                if job.got > self.got.get(job.number, 0):
                    self.moved = now
                    self.tried.pop(job.number, None)
                self.got[job.number] = job.got
            if self.later.get(job.number, now) < now:
                del self.later[job.number]
                self.jobs.retry(job)
        for note in self.jobs.notes:
            pack = self.packs.get(id(note))
            if pack and not pack.active:
                del self.packs[id(note)]
                self.moved = now
                print("unpacking %d:" % pack.number, type(pack.error).__name__ if pack.error else "done")
                note.update(note="unpacked", written=pack.written, error=net.explain(pack.error) if pack.error else "",
                            clash=pack.error.names if isinstance(pack.error, archive.Clash) else [])
                self.jobs.save()
        # One may have ended since collect() above. That has to be looked at first, as it may be worth another try.
        going = self.later or any(d.active or d.number not in self.jobs.told for d in self.jobs.all)
        return bool(self.packs) or bool(going) and now - self.moved < PATIENCE

    def tell(self):
        print("games menu:", "not found, downloads are slow" if self.playing is None else "a game runs, downloads are slow" if self.playing else "no game runs")

    def stop(self):
        for pack in self.packs.values():
            pack.cancel()
        self.jobs.stop(patience=4)
        for pack in self.packs.values():
            pack.over.wait(3)

    def run(self):
        """Returns the connection on which somebody waits for the end, or None."""
        began, going = time.monotonic(), False
        while not self.ended:
            wish, conn = self.hear()
            if isinstance(wish, dict) and wish.get("do") == "stop":
                self.stop()
                conn.sendall(json.dumps({"cookies": packed(net.COOKIES)}).encode("utf-8"))
                return conn
            if isinstance(wish, dict) and wish.get("do") == "go" and not going:
                unpacked(wish.get("cookies") or [], net.COOKIES)
                going = True
                some = self.begin()
                conn.sendall(b'{"going": true}')
                conn.close()
                if not some:
                    break
            elif conn:
                conn.close()
            if going and not self.look() or not going and time.monotonic() - began > 20:
                break
        self.stop()
        return None


def main(file):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for left in range(40, -1, -1):              # the one before may be about to end
        try:
            sock.bind(address(file))
            break
        except OSError:
            if not left:
                return
            time.sleep(0.1)
    sock.listen(2)
    sock.settimeout(1)
    try:
        log = os.open(os.path.join(os.path.dirname(file), "log-downloads.txt"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    except OSError:                             # a full card
        log = os.open(os.devnull, os.O_WRONLY)
    os.dup2(log, 1)
    os.dup2(log, 2)
    try:
        import report                           # it knows this file too
        report.keep_log()
    except Exception as exc:
        print("the log is a plain one:", exc)
    try:                                        # games come first, and stay when memory runs out
        os.setpriority(os.PRIO_PROCESS, 0, 15)
    except OSError:
        pass
    try:
        with open("/proc/self/oom_score_adj", "w") as fh:
            fh.write("800")
    except OSError:
        pass
    carrier = Carrier(file, sock)
    signal.signal(signal.SIGTERM, lambda *_: setattr(carrier, "ended", True))
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    carrier.waiting = carrier.run()             # stays open until the very end: that is how the browser knows
    os._exit(0)                                 # a thread may still wait for a silent server


if __name__ == "__main__":
    main(sys.argv[1])
