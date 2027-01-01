"""Sound of a page: what <audio> and new Audio() play, also after the reader went on to another page (see listen.py).

ffmpeg decodes, SDL plays. The page's scripts say what to do (native/jshost/media.js), engine.py has
checked the address. Each sound has a thread of its own, which also tells the page how far it is.
"""

import os
import queue
import subprocess
import tempfile
import threading
import time

import memory
import sdl
import video

RATE, SECOND = video.RATE, video.SECOND
PIECE = SECOND // 20            # bytes handed on at a time
AHEAD = 200                     # pieces kept ready, so a slow network is not heard
QUEUED = SECOND                 # with the speaker, so that a busy page does not interrupt it
ENOUGH = 8                      # pieces to begin with
MOST = 3                        # sounds that are looked at before anybody plays them
TELL = 0.5                      # seconds between two messages about the time
FORGET = 20                     # seconds of pause after which the server is let go
MUSIC = 30                      # seconds; what is shorter is only an effect
# Only files that are the sound themselves. A playlist could name addresses that nobody checked.
KINDS = "mp3,aac,mov,mp4,m4a,ogg,wav,flac,matroska,webm,aiff,amr,ac3,eac3,caf,w64,au"


class Flow:
    """One run of ffmpeg, from some second on."""

    def __init__(self, where, referer, start, rate):
        cmd = [video.ffmpeg(), "-hide_banner", "-nostdin", "-nostats", "-format_whitelist", KINDS]
        if where.startswith("/"):
            cmd += ["-protocol_whitelist", "file"]
        else:
            cmd += video.source(where, referer) + ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"]
        cmd += (["-ss", "%.2f" % start] if start else []) + ["-i", where, "-map", "0:a:0"]
        if rate != 1:
            cmd += ["-af", "atempo=%.3f" % rate]
        cmd += ["-ac", "2", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
        self.pieces, self.alive, self.said = queue.Queue(AHEAD), True, ""
        self.known = self.length = None         # known: ffmpeg has seen what it is
        self.over = False                       # all there is has been taken
        self.proc = memory.first(subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd="/"), 600)
        for job in (self.read, self.listen):
            threading.Thread(target=job, daemon=True).start()

    def read(self):
        with self.proc.stdout as pipe:
            while self.alive:
                data = pipe.read(PIECE)
                self.put(data or None)
                if not data:
                    return

    def put(self, data):
        while self.alive:
            try:
                self.pieces.put(data, timeout=0.2)
                return
            except queue.Full:
                pass

    def listen(self):
        with self.proc.stderr as pipe:
            for line in pipe:
                if len(self.said) < 20000:
                    self.said += line.decode("utf-8", "replace")
                if line.startswith(b"Output #0"):
                    self.length, self.known = video.describe(self.said)[0], True

    def take(self):
        """The next piece, or None if there is none now."""
        if self.over:
            return None
        try:
            data = self.pieces.get_nowait()
        except queue.Empty:
            return None
        self.over = data is None
        return data

    def ready(self):
        return self.over or self.pieces.qsize() >= ENOUGH or self.ended()

    def ended(self):
        return self.proc.poll() is not None and not self.pieces.empty() and self.pieces.queue[-1] is None

    def stop(self):
        self.alive = False
        self.proc.kill()
        self.proc.wait()


class Sound:
    def __init__(self, owner, m, where, referer, own):
        """where: a web address, or our own file (own) with what the page made itself."""
        self.owner, self.n, self.load = owner, int(m["n"]), int(m["load"])
        self.where, self.referer, self.own = where, referer, own
        self.wanted, self.begun, self.alive = False, bool(m.get("look")), True     # wanted: play
        self.place, self.length, self.rate = 0.0, None, 1.0
        self.volume = self.loud = 1.0           # wanted, and how the speaker got it
        self.jump = None                        # seconds to go to
        self.flow = self.speaker = None
        self.tail = b""                         # what the speaker got last
        self.again = b""                        # of that: not heard yet when it was paused
        self.told = self.quiet = 0.0
        self.running = self.waited = False
        self.tries, self.tried = 0, -10.0
        self.bell = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def tell(self, what, **more):
        if self.alive:
            self.owner.post(dict(more, t="sound", n=self.n, load=self.load, what=what))

    # ------------------------------------------------------------ asked for by the page
    def order(self, m):
        do = m.get("do")
        if do == "play":
            self.wanted = self.begun = True
        elif do == "pause":
            self.wanted = False
        elif do == "seek":
            self.jump = max(0.0, float(m["at"]))
        elif do == "volume":
            self.volume = max(0.0, min(1.0, float(m["v"])))
        elif do == "rate":
            self.rate = max(0.5, min(2.0, float(m["v"])))
            self.jump = self.place if self.jump is None else self.jump
        self.bell.set()

    def stop(self):
        self.alive = False
        self.bell.set()

    # ------------------------------------------------------------ its thread
    def run(self):
        try:
            while self.alive:
                self.bell.wait(0.03 if self.running else 0.05 if self.begun and self.owner.engine.seq and (self.wanted or not self.known()) else 0.5)
                self.bell.clear()
                if self.alive:
                    self.step()
        except Exception as exc:                # any file from anywhere
            print("sound:", type(exc).__name__, exc)
            self.tell("error")
        finally:
            self.silence()
            self.end_flow()
            if self.own:
                try:
                    os.unlink(self.where)
                except OSError:
                    pass

    def music(self, sure=False):
        """Does it play something longer? sure: only if its length is known."""
        return self.wanted and self.volume > 0 and (not sure if self.length is None else not self.length or self.length >= MUSIC)

    def known(self):
        return self.length is not None

    def end_flow(self):
        if self.flow:
            self.flow.stop()
        self.flow = None

    def silence(self, keep=False):
        """Give the speaker back: a video or another sound may need it, and not every system has several."""
        if self.speaker:
            sdl.PauseAudio(self.speaker, 1)
            left = sdl.QueuedAudio(self.speaker)
            self.again = self.tail[-left:] if keep and left else b""
            sdl.CloseAudio(self.speaker)
        elif not keep:
            self.again = b""
        self.speaker, self.running, self.tail = None, False, b""

    def step(self):
        now = time.time()
        if self.jump is not None:
            at, self.jump = self.jump, None
            self.silence()
            self.end_flow()
            self.place = min(at, self.length) if self.length else at
            self.tell("seeked", at=self.place)
        if not self.begun or not self.owner.engine.seq:     # ffmpeg sees nothing of a page before the reader has pressed something there
            return
        if not self.wanted:
            if self.speaker:
                self.silence(keep=True)
            if self.running or not self.quiet:
                self.quiet = now
            if self.known() and self.flow and now - self.quiet > FORGET:
                self.end_flow()
                self.again = b""
            if self.known():
                return
        else:
            self.quiet = 0.0
        if not video.ffmpeg():                  # the reader is asked, see Browser.get_player
            if self.wanted:
                self.owner.need_player()
            return
        if not self.flow:
            self.flow = Flow(self.where, self.referer, 0 if self.length == 0 else self.place, self.rate)     # 0: a live station, which has no places
        if not self.known() and self.flow.known:
            self.length = self.flow.length
            self.tell("meta", length=self.length or None)
        if not self.wanted:
            if not self.known() and self.flow.ended():
                self.fail()
            return
        self.play(now)

    def fail(self):
        print("sound: not playable\n" + self.flow.said[-600:])
        self.tell("error", wanted=self.wanted)
        self.end_flow()
        self.wanted = self.begun = False

    def play(self, now):
        flow = self.flow
        if not self.running:
            if not self.known() and not flow.ended() or not flow.ready() and not self.again:
                if not self.waited:
                    self.waited = True
                    self.tell("waiting")
                return
            if not self.known():
                self.fail()
                return
            if not self.speaker:
                self.speaker = sdl.open_audio(RATE)
                if not self.speaker:            # another one may just be giving it back
                    self.tries += 1
                    if self.tries > 20:
                        self.fail()
                    return
                self.tries = 0
            if self.again:
                self.give(self.again)
                self.again = b""
        if self.volume != self.loud:            # at once, not when what is waiting has been heard
            left = sdl.QueuedAudio(self.speaker)
            sdl.ClearAudio(self.speaker)
            if left:
                waiting, self.tail = self.tail[-left:], self.tail[:-left]
                self.give(waiting)
            self.loud = self.volume
        while sdl.QueuedAudio(self.speaker) < QUEUED:
            data = flow.take()
            if data is None:
                break
            self.place += len(data) / float(SECOND) * self.rate
            self.give(data)
        left = sdl.QueuedAudio(self.speaker)
        if not left:
            if flow.over:
                self.finish(now)
            elif self.running:                  # the network is slower than the music
                self.running = False
                self.waited = True
                sdl.PauseAudio(self.speaker, 1)
                self.tell("waiting")
            return
        if not self.running:
            self.running, self.waited, self.told = True, False, now
            sdl.PauseAudio(self.speaker, 0)
            self.tell("playing", at=self.heard(left))
        elif now - self.told >= TELL:
            self.told = now
            self.tell("time", at=self.heard(left))

    def heard(self, left):
        return max(0.0, self.place - left / float(SECOND) * self.rate)

    def give(self, data):
        self.tail = (self.tail + data)[-(QUEUED + 2 * PIECE):]
        if self.volume < 1:
            data = sdl.quieter(data, self.volume)
        sdl.QueueAudio(self.speaker, data, len(data))

    def finish(self, now):
        """Nothing more comes: that was all, or the connection broke."""
        if self.length and self.place < self.length - 5 and self.place > self.tried + 1:
            self.tried = self.place
            self.silence()
            self.end_flow()
            return                              # goes on from there
        self.silence()
        self.end_flow()
        self.wanted, self.place = False, 0.0
        self.tell("ended")


class Sounds:
    """All of a page's. Belongs to an engine."""

    def __init__(self, engine):
        self.engine, self.all, self.asked = engine, {}, False

    def post(self, message):
        self.engine.post(message)

    def need_player(self):
        if not self.asked:
            self.asked = True
            self.engine.events.put(("player", {}))

    def refused(self):
        """No ffmpeg, so nothing plays."""
        self.asked = False
        for s in list(self.all.values()):
            if s.wanted:
                s.order({"do": "pause"})
                s.tell("error")

    def receive(self, m, check, data=None):
        n, do = int(m["n"]), m.get("do")
        if do in ("load", "drop"):
            old = self.all.pop(n, None)
            if old:
                old.stop()
            if do == "drop":
                return
            if len(self.all) > 100:
                self.post({"t": "sound", "n": n, "load": int(m["load"]), "what": "error"})
                return
            own = data is not None
            try:
                if own:
                    handle, where = tempfile.mkstemp(prefix="browser-sound-")
                    with os.fdopen(handle, "wb") as fh:
                        fh.write(data)
                else:
                    where = check(str(m["url"]))
            except Exception as exc:
                print("sound:", exc)
                self.post({"t": "sound", "n": n, "load": int(m["load"]), "what": "error"})
                return
            if sum(1 for s in list(self.all.values()) if s.flow) >= MOST:
                m = dict(m, look=False)
            self.all[n] = Sound(self, m, where, self.engine.url, own)
        elif n in self.all:
            self.all[n].order(m)

    def music(self, sure=False):
        return any(s.music(sure) for s in list(self.all.values()))

    def hush(self):
        """Something else needs the speaker. The page is told that its sounds were paused."""
        busy = [s for s in list(self.all.values()) if s.wanted]
        for s in busy:
            s.order({"do": "pause"})
            s.tell("paused")
        end = time.time() + 1
        while any(s.speaker for s in busy) and time.time() < end:
            time.sleep(0.02)

    def stop(self):
        for s in list(self.all.values()):
            s.stop()
        for s in list(self.all.values()):       # the next page may want the speaker, and SDL may be about to end
            s.thread.join(0.5)
        self.all.clear()
