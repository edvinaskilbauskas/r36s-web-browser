"""Videos, full screen: ffmpeg decodes, we show the pictures and play the sound.

ffmpeg is not part of the browser, because it is larger than all the rest. If the
console has none, install() gets it from the package servers of its own system.
"""

import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.parse

import hls
import memory
import net
import sdl

CERTIFICATES = "/etc/ssl/certs/ca-certificates.crt"
ROOM = 300 * 1024 * 1024        # free space the system needs before we add to it
RATE = 44100                    # of the sound: 16 bit, stereo
SECOND = RATE * 4               # its bytes
AHEAD = 12                      # decoded pictures to keep ready
FASTEST = 30.0                  # pictures a second
STEP, LEAP = 10, 60             # seconds that left and right jump, and up and down
HANDED = 2048.0 / RATE          # seconds that the speaker takes at once, see sdl.open_audio
NOTED = 20                      # seconds after which the place is noted: these consoles are often just switched off


JUMPS = {"left": -STEP, "right": STEP, "down": -LEAP, "up": LEAP}


def ffmpeg():
    return os.environ.get("BROWSER_FFMPEG") or shutil.which("ffmpeg")


warmed = False


def warm(wait=2):
    """The card needs several seconds to read ffmpeg and its two hundred libraries the first time. Done early, before anybody presses play."""
    global warmed
    if warmed or not ffmpeg() or memory.short(memory.FILM):
        return
    warmed = True

    def go():
        try:
            subprocess.Popen(["nice", "-n", "19", ffmpeg(), "-version"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, cwd="/").wait()
        except OSError:
            pass
    timer = threading.Timer(wait, go)
    timer.daemon = True
    timer.start()


# ---------------------------------------------------------------- getting ffmpeg
class CannotInstall(Exception):
    pass


def _run(args, cancelled=lambda: False):
    """(exit status, output). Runs as root, without ever asking for a password."""
    root = [] if os.geteuid() == 0 else ["sudo", "-n"]
    env = ["env", "DEBIAN_FRONTEND=noninteractive", "LC_ALL=C"]
    try:
        proc = subprocess.Popen(root + env + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
    except OSError as exc:
        raise CannotInstall("This system does not let the browser install programs.") from exc
    out = []
    reader = threading.Thread(target=lambda: out.append(proc.stdout.read()), daemon=True)
    reader.start()
    while proc.poll() is None:
        if cancelled():
            # sudo belongs to root, so only root may stop it. It passes the signal on.
            subprocess.call(root + ["kill", "-TERM", str(proc.pid)], stderr=subprocess.DEVNULL)
            proc.wait()
            raise net.Cancelled()
        time.sleep(0.1)
    reader.join(5)
    text = b"".join(out).decode("utf-8", "replace")
    print("%s: exit status %d\n%s" % (" ".join(args[:3]), proc.returncode, text[-1500:]))
    return proc.returncode, text


def install(status=lambda text: None, cancelled=lambda: False):
    """Get ffmpeg with apt. Only adds packages: the system's own ones stay as they are."""
    if not shutil.which("apt-get"):
        raise CannotInstall("This system has no apt-get to install ffmpeg with.")
    if shutil.disk_usage("/").free < ROOM:
        raise CannotInstall("The system partition has less than 300 MB left.")
    apt = ["apt-get", "-o", "DPkg::Lock::Timeout=60", "-o", "Acquire::Retries=2"]
    want = ["install", "-y", "--no-install-recommends", "--no-remove", "ffmpeg"]
    status("Looking for ffmpeg...")
    if _run(["true"])[0]:
        raise CannotInstall("This system does not let the browser install programs.")
    _run(apt + ["update"], cancelled)       # may fail for one server and still do for ours
    code, plan = _run(apt + ["-s"] + want, cancelled)
    if code:
        raise CannotInstall("The package servers of this system do not offer ffmpeg. Is Wi-Fi on?")
    # Replacing a library the maker of the system has adapted could break games.
    if re.search(r"^(Remv |Inst \S+ \[)", plan, re.M):
        raise CannotInstall("It would replace other parts of the system, so nothing was changed.")
    status("Downloading ffmpeg...")
    if _run(apt + ["-d"] + want, cancelled)[0]:
        raise CannotInstall("The download failed.")
    if cancelled():
        raise net.Cancelled()
    status("Installing. Please do not switch off...")
    if _run(apt + want)[0] or not ffmpeg():     # not to be stopped half way
        raise CannotInstall("The installation failed. See log.txt.")


# ---------------------------------------------------------------- playing
def source(url, referer):
    """The part of the command that opens the video. Nothing but web addresses."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or re.search(r"[\0-\x20]", url):
        raise ValueError("not a web address")
    args = ["-protocol_whitelist", "http,https,tls,tcp,crypto", "-user_agent", net.USER_AGENT, "-rw_timeout", "20000000"]
    if parts.scheme == "https":             # ffmpeg does not check certificates unless told to
        args += ["-tls_verify", "1", "-ca_file", CERTIFICATES]
    came = urllib.parse.urlsplit(referer or "")
    if came.scheme in ("http", "https") and not (came.scheme == "https" and parts.scheme == "http"):
        args += ["-referer", "%s://%s/" % (came.scheme, came.netloc.rpartition("@")[2])]
    return args


def describe(text):
    """What ffmpeg says about a file: (seconds or 0, pictures a second or 0 without any, sound?)"""
    found = re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", text)
    length = int(found.group(1)) * 3600 + int(found.group(2)) * 60 + float(found.group(3)) if found else 0.0
    line = re.search(r"Stream #.*Video: .*", text)
    rate = line and re.search(r"([\d.]+) (?:fps|tbr)", line.group())
    return length, line and (float(rate.group(1)) if rate else 25.0) or 0.0, bool(re.search(r"Stream #.*Audio: ", text))


def clock(seconds):
    s = int(max(0, seconds))
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


class Decoder:
    """One run of ffmpeg, from some place in the video on."""

    def __init__(self, url, referer, start, size, rate, sound, stream=None, beside=None):
        self.start, self.rate = start, rate
        self.size = size[0] * size[1] * 3 // 2
        self.pictures = queue.Queue(AHEAD)      # (time, YUV bytes), then None
        self.sound = queue.Queue()              # bytes, then None
        self.alive, self.errors = True, ""
        fit = "fps=%.3f,scale=%d:%d:force_original_aspect_ratio=decrease:flags=fast_bilinear," \
              "pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1" % ((rate,) + size + size)
        pipes = [os.pipe() for _ in range(2 if sound else 1)]
        cmd = [ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error"]
        feeds, skip = [], []
        if stream:                              # we bring the pieces; it starts with a whole one
            feeds = [os.pipe() for _ in stream.tracks]
            for r, _ in feeds:
                cmd += ["-protocol_whitelist", "pipe", "-i", "pipe:%d" % r]
            skip = ["-ss", "%.2f" % max(0, start - stream.begins(start))]
        else:
            cmd += source(url, referer) + (["-ss", "%.2f" % start] if start else []) + ["-i", url]
            if beside:                          # its sound has an address of its own
                cmd += source(beside, referer) + (["-ss", "%.2f" % start] if start else []) + ["-i", beside]
        cmd += skip + ["-map", "0:v:0", "-vf", fit, "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:%d" % pipes[0][1]]
        if sound:
            cmd += skip + ["-map", "%d:a:0" % (len(feeds) > 1 or bool(beside)), "-ac", "2", "-ar", str(RATE), "-f", "s16le", "pipe:%d" % pipes[1][1]]
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.PIPE, pass_fds=[w for _, w in pipes] + [r for r, _ in feeds], cwd="/")
            memory.first(self.proc, 600)
        except OSError:
            for end in [r for r, _ in pipes] + [w for _, w in feeds]:
                os.close(end)
            raise
        finally:
            for end in [w for _, w in pipes] + [r for r, _ in feeds]:
                os.close(end)
        for track, (_, w) in zip(stream.tracks if stream else (), feeds):
            stream.feed(track, start, w, lambda: self.alive)
        jobs = [(self.read_pictures, os.fdopen(pipes[0][0], "rb")), (self.read_errors, self.proc.stderr)]
        if sound:
            jobs.append((self.read_sound, os.fdopen(pipes[1][0], "rb")))
        self.threads = [threading.Thread(target=job, args=(pipe,), daemon=True) for job, pipe in jobs]
        for t in self.threads:
            t.start()

    def _put(self, item):
        while self.alive:
            try:
                self.pictures.put(item, timeout=0.2)
                return
            except queue.Full:
                pass

    def read_pictures(self, pipe):
        n = 0
        with pipe:
            while self.alive:
                data = pipe.read(self.size)
                if len(data) < self.size:
                    break
                self._put((self.start + n / self.rate, data))
                n += 1
        self._put(None)

    def read_sound(self, pipe):
        with pipe:
            while self.alive:
                data = pipe.read(SECOND // 20)
                if not data:
                    break
                self.sound.put(data)
        self.sound.put(None)

    def read_errors(self, pipe):
        with pipe:
            for line in pipe:
                self.errors = (self.errors + line.decode("utf-8", "replace"))[-1000:]

    def stop(self):
        self.alive = False
        self.proc.kill()
        self.proc.wait()


class Player:
    def __init__(self, app, url, referer, film=None):
        """film: what is known about it already, with length, rate and maybe the address of its sound."""
        self.film = film
        self.app, self.url, self.referer = app, url, referer
        self.size = (app.scr.w & ~1, app.scr.h & ~1)
        self.decoder = self.texture = self.speaker = None
        self.length, self.rate, self.paused, self.shown = 0.0, 0.0, False, 0
        self.place = 0.0                    # where we are, in seconds
        self.stream = hls.Stream(url, referer, film.lines if film else hls.BEST) if hls.is_stream(url) else None
        self.next = None                    # a picture whose time has not come

    def look(self, cancelled):
        """Ask ffmpeg what this is."""
        if self.film and self.film.length:
            if self.stream:
                self.stream.open(cancelled)
            self.length, self.rate = self.stream.length if self.stream else self.film.length, min(FASTEST, max(1.0, self.film.rate))
            return True
        sample = None
        if self.stream:
            self.stream.open(cancelled)
            sample = self.stream.sample(cancelled)
        what = ["-protocol_whitelist", "pipe", "-i", "pipe:0"] if self.stream else source(self.url, self.referer) + ["-i", self.url]
        proc = subprocess.Popen([ffmpeg(), "-hide_banner"] + what,
                                stdin=subprocess.PIPE if self.stream else subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, cwd="/")
        memory.first(proc, 600)
        out = []
        reader = threading.Thread(target=lambda: out.append(proc.stderr.read()), daemon=True)
        reader.start()
        if self.stream:
            threading.Thread(target=self.hand_over, args=(proc.stdin, sample), daemon=True).start()
        end = time.time() + 45
        while reader.is_alive():
            if cancelled() or time.time() > end:
                proc.kill()
                proc.wait()
                raise net.Cancelled() if cancelled() else net.FetchError("the server takes too long")
            reader.join(0.05)
        proc.wait()
        text = b"".join(out).decode("utf-8", "replace")
        self.length, rate, sound = describe(text)
        if self.stream:
            self.length, sound = self.stream.length, sound or self.stream.separate
        if not rate:
            print("video: not playable\n" + text[-1000:])
            raise net.FetchError("ffmpeg cannot play this video")
        self.rate = min(FASTEST, max(1.0, rate))
        return sound

    @staticmethod
    def hand_over(pipe, data):
        try:
            with pipe:
                pipe.write(data)
        except OSError:                     # it has seen enough
            pass

    # ------------------------------------------------------------ time
    def begin(self, at):
        if self.decoder:
            self.decoder.stop()
        if self.speaker:
            sdl.PauseAudio(self.speaker, 1)
            sdl.ClearAudio(self.speaker)
        self.decoder = Decoder(self.url, self.referer, at, self.size, self.rate, bool(self.speaker), self.stream,
                               self.film and self.film.sound)
        self.place, self.next, self.waiting, self.ended = at, None, True, False
        self.fed, self.silent, self.ticked = 0, not self.speaker, time.time()
        self.sounding = False

    def feed(self):
        """Hand sound to the speaker, half a second ahead."""
        while not self.silent and sdl.QueuedAudio(self.speaker) < SECOND // 2:
            try:
                data = self.decoder.sound.get_nowait()
            except queue.Empty:
                return
            if data is None:
                self.silent = True
                return
            sdl.QueueAudio(self.speaker, data, len(data))
            self.fed += len(data)

    def tick(self):
        """Move the time on: with the sound if there is any, else with the clock."""
        now, passed = time.time(), time.time() - self.ticked
        self.ticked = now
        if self.speaker:
            self.feed()
            run = not self.paused and not self.waiting
            if run != self.sounding:
                sdl.PauseAudio(self.speaker, 0 if run else 1)
                self.sounding = run
            left = sdl.QueuedAudio(self.speaker)
            if self.fed and (left or not self.silent):
                # The speaker takes its sound in large pieces. Between two of them the clock goes on, or pictures would be left out.
                taken = self.decoder.start + (self.fed - left) / float(SECOND)
                self.place = max(self.place, taken, min(self.place + passed, taken + HANDED) if run else 0.0)
                return
        if not self.paused and not self.waiting and (self.next or self.silent and not self.speaker):
            self.place += min(passed, 0.2)

    def picture(self):
        """The newest picture whose time has come, or None."""
        due = None
        while True:
            if self.next is None:
                try:
                    self.next = self.decoder.pictures.get_nowait()
                except queue.Empty:
                    if not self.speaker and due is None and not self.waiting:
                        self.place = min(self.place, self.last + 1 / self.rate)     # wait for it
                    return due
                if self.next is None:
                    self.ended = True
                    return due
            if not self.waiting and self.next[0] > self.place:
                return due
            due, self.next = self.next[1], None
            self.last = self.decoder.start if self.waiting else self.place
            if self.waiting:
                self.waiting = False
                return due

    def note(self):
        """Tell whoever wants to know how far it was watched."""
        if self.film and getattr(self.film, "note", None):
            self.film.note(self.place, self.length)

    # ------------------------------------------------------------ the screen
    def draw(self, jump):
        s = self.app.scr
        s.clear((0, 0, 0))
        if self.texture and self.shown:
            s.picture(self.texture, 0, 0, s.w, s.h)
        if self.waiting:
            s.spinner(s.w // 2 - 24, s.h // 2 - 24, 48, (250, 152, 32), time.time())
        if self.paused or jump is not None or time.time() < self.bar_until:
            at = self.place if jump is None else jump
            name = self.film and self.film.title
            if name:
                s.fill(0, 0, s.w, 34, (22, 26, 36))
                s.text(16, 7, self.app.fit(name, 16, s.w - 32, True), 16, (242, 244, 248), True)
            s.fill(0, s.h - 62, s.w, 62, (22, 26, 36))
            s.round(16, s.h - 50, s.w - 32, 6, 3, (50, 58, 76))
            if self.length:
                s.round(16, s.h - 50, max(6, int((s.w - 32) * min(1, at / self.length))), 6, 3, (250, 152, 32))
            text = clock(at) + (" / " + clock(self.length) if self.length else "")
            s.text(16, s.h - 34, text, 16, (242, 244, 248), True)
            keys = ["A play" if self.paused else "A pause"]
            if self.length > 2 * LEAP:
                keys.append("Y start")
            if getattr(self.film, "before", False) or getattr(self.film, "after", False):
                keys.append("L1/R1 other video")
            self.app.hints("   ".join(keys + ["B back"]), s.w - 400, s.h - 32, 390)
        s.show()

    def run(self):
        """Play until the end, or until B. Raises FetchError if that fails.

        Returns "end", "back", or "next" and "previous" if another film of the list is wanted."""
        if self.app.busy("Opening the video", self.look):
            self.speaker = sdl.open_audio(RATE)
        self.texture = sdl.CreateTexture(self.app.scr.ren, sdl.IYUV, 1, *self.size)
        jump, jump_at, self.bar_until = None, 0, time.time() + 3
        pointing, self.app.inp.pointing = self.app.inp.pointing, False
        begins = getattr(self.film, "start", 0.0) if self.length else 0.0
        begins, noted = begins if begins < self.length - 5 else 0.0, time.time()
        try:
            self.begin(begins)
            while True:
                for key in self.app.events(8):
                    if key == "b":
                        return "back"
                    if key == "r1" and getattr(self.film, "after", False):
                        return "next"
                    if key == "l1" and getattr(self.film, "before", False):
                        return "previous"
                    if key == "a":
                        self.paused = not self.paused
                    elif key == "y" and self.length:
                        jump, jump_at = 0.0, time.time()
                    elif key in JUMPS and self.length:
                        jump = (self.place if jump is None else jump) + JUMPS[key]
                        jump, jump_at = max(0.0, min(jump, self.length - 1)), time.time() + 0.4
                    self.bar_until = time.time() + 3
                if jump is not None and time.time() > jump_at:      # once, after the last press
                    self.begin(max(0.0, jump))
                    jump = None
                self.tick()
                got = self.picture()
                if got:
                    sdl.UpdateTexture(self.texture, None, got, self.size[0])
                    self.shown += 1
                if self.ended:
                    if not self.shown:
                        self.decoder.threads[1].join(1)
                        print("video: nothing came\n" + self.decoder.errors)
                        raise net.FetchError("ffmpeg cannot play this video")
                    if not self.speaker or not sdl.QueuedAudio(self.speaker):
                        if self.length:
                            self.place = self.length
                        return "end"
                if time.time() - noted > NOTED and self.shown and not self.paused:
                    noted = time.time()
                    self.note()
                self.draw(jump)
        finally:
            if self.shown:
                self.note()
            self.app.inp.pointing = pointing
            if self.decoder:
                self.decoder.stop()
            if self.speaker:
                sdl.CloseAudio(self.speaker)
            if self.texture:
                sdl.DestroyTexture(self.texture)
