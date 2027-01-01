"""Embedded pages that run scripts of their own, such as "are you human" checks, which the reader completes in place.

Every frame gets its own process (engine.py) with its own origin. All messages between a page and its frames go through
here, and this side says who sent one: neither a page nor a frame can claim to be another. Nothing here answers a check.
"""

import re
import threading
import urllib.error

import engine
import frames
import memory
import net
from page import CHECKS

MOST = 8                        # frames with scripts and workers in one page; each is a process
DEEPEST = 2                     # frames in frames
APART = 10000000                # numbers of elements in the first frame begin here, in the second at twice that
SIZE = lambda m: (max(1, min(2000, int(m.get("w") or 300))), max(1, min(4000, int(m.get("h") or 150))))


class Frame:
    """An <iframe> of a page: around is the engine of that page, number how it calls the frame."""

    def __init__(self, around, number, place):
        self.around, self.number, self.place = around, number, place
        self.url = self.name = ""
        self.size = (300, 150)
        self.kid = None                         # its engine, once it runs
        self.turn = 0                           # goes up with each address, so that a slow answer to an earlier one is dropped
        self.failed = None                      # why it does not run
        self.worker = None                      # a worker: a script without a page, {"code", "name", "module"}
        self.waiting = []                       # messages to it that came before it did
        self.inside = None                      # what to show in its place, a frames.Inside


class Family:
    """The frames of one page."""

    def __init__(self, top):
        self.top = top
        self.frames = []
        self.lines = {}                         # name of a port that went to another process -> the engines at its two ends
        self.lock = threading.RLock()
        self.news = threading.Event()           # something looks different

    # ------------------------------------------------------------ for browser.py
    def shown(self, around):
        """What page.py puts in place of the frames of a page."""
        with self.lock:
            return {"live:%d" % f.number: f.inside or f for f in self.frames if f.around is around}

    def member(self, eng):
        with self.lock:                         # it may be starting just now
            return next((f for f in self.frames if f.kid is eng), None)

    def collect(self):
        """True if a frame has changed. Dialogs in a frame are not shown."""
        with self.lock:
            kids = [f.kid for f in self.frames if f.kid]
        for kid in kids:
            while not kid.events.empty():
                kind, m = kid.events.get()
                if self.member(kid) and self.member(kid).worker and kind != "dead":
                    pass
                elif kind == "dialog":
                    kid.post({"id": m["id"], "value": None})
                elif kind == "nav":
                    self.navigates(kid, m)
                elif kind == "dead":
                    self.gone(kid)
                elif kind in ("player", "choose"):
                    self.top.events.put((kind, m))
        changed = self.news.is_set()
        self.news.clear()
        return changed

    def measured(self, layout, boxes):
        """Tell the frames where their elements are. Returns the boxes of the page's own."""
        own = {n: box for n, *box in boxes if n < APART}
        for inside, number in layout.page.live:
            at = own.get(number)
            if not at or not inside.kid.alive:
                continue
            edge = at[4:12] + [0.0] * 8        # the frame's page begins inside its borders and padding
            at = [at[0] + edge[0] + edge[4], at[1] + edge[1] + edge[5], max(0, at[2] - edge[0] - edge[2] - edge[4] - edge[6]), max(0, at[3] - edge[1] - edge[3] - edge[5] - edge[7])]
            first = inside.place * APART
            inside.kid.post({"t": "boxes", "n": inside.serial, "y": 0, "w": at[2], "h": at[3], "page": at[3],
                             "b": [[n - first, round(b[0] - at[0], 1), round(b[1] - at[1], 1), round(b[2], 1), round(b[3], 1)] + b[4:] for n, *b in boxes if first <= n < first + APART]})
        return [[n] + box for n, box in own.items()]

    def stop(self):
        with self.lock:
            self.top, all_, self.frames = None, self.frames, []
        for f in all_:
            if f.kid:
                f.kid.stop()

    # ------------------------------------------------------------ what a page says about its frames
    def receive(self, eng, m):
        what = m.get("do")
        if what == "open":
            self.open(eng, int(m["n"]), str(m["url"]), str(m.get("name") or "")[:200], SIZE(m))
        elif what == "worker":
            self.open(eng, int(m["n"]), str(m["url"]), "", (640, 422), {"code": m.get("code"), "name": str(m.get("name") or ""), "module": bool(m.get("module"))})
        elif what == "end":
            f = self.member(eng)
            if f and f.worker:
                f.around.post({"t": "frame", "what": "ended", "n": f.number})
                self.close(f)
        elif what == "close":
            self.close(self.find(eng, int(m["n"])))
        elif what == "size":
            f = self.find(eng, int(m["n"]))
            if f:
                f.size = SIZE(m)
                if f.kid:
                    f.kid.post({"t": "frame", "what": "size", "w": f.size[0], "h": f.size[1]})
        elif what == "post":
            self.carry(eng, m)
        elif what == "port":
            ends = self.lines.get(str(m["line"]))
            if ends and eng in ends:
                other = ends[1] if ends[0] is eng else ends[0]
                self.hand_over(eng, other, m)
                other.post({"t": "frame", "what": "port", "line": str(m["line"]), "data": m.get("data"), "ports": list(map(str, m.get("ports") or []))})
        elif what == "find":                    # parent.frames[name]
            eng.post({"id": int(m["id"]), "value": self.beside(eng, str(m["name"]))})

    def find(self, around, number):
        with self.lock:
            return next((f for f in self.frames if f.around is around and f.number == number), None)

    def beside(self, eng, name):
        """How the frame eng calls one that is in the same page."""
        me = self.member(eng)
        with self.lock:
            there = [f for f in self.frames if me and f.around is me.around]
        found = there[int(name)] if name.isdigit() and int(name) < len(there) else next((f for f in there if f.name and f.name == name), None)
        return None if not found else "me" if found is me else "s%d" % found.number

    def called(self, eng, to):
        """The engine that eng means: 0 the page around it, -1 the page at the top, 3 a frame in it, "s3" one beside it."""
        me = self.member(eng)
        if to == -1:
            return self.top
        if to == 0:
            return me and me.around
        if isinstance(to, str) and re.match(r"s\d{1,9}\Z", to):
            found = me and self.find(me.around, int(to[1:]))
        else:
            found = self.find(eng, int(to))
        return found and found.kid

    def name(self, sender, receiver):
        """The other way round: what receiver calls sender."""
        me, other = self.member(receiver), self.member(sender)
        if me and me.around is sender:
            return 0
        if sender is self.top:
            return -1
        if other and other.around is receiver:
            return other.number
        return "s%d" % other.number if me and other and me.around is other.around else None

    def carry(self, eng, m):
        with self.lock:
            f = self.find(eng, m["to"]) if isinstance(m.get("to"), int) and m["to"] > 0 else None
            if f and f.worker and not f.kid and not f.failed and len(f.waiting) < 1000:
                f.waiting.append(m)
                return
        other = self.called(eng, m.get("to"))
        if not other or m.get("origin") not in ("*", other.origin):
            return
        self.hand_over(eng, other, m)
        other.post({"t": "frame", "what": "message", "from": self.name(eng, other), "origin": eng.origin, "data": m.get("data"), "ports": list(map(str, m.get("ports") or []))})

    def hand_over(self, eng, other, m):
        """Ports that go along: this end is at the other engine from now on."""
        for line in list(map(str, m.get("ports") or []))[:20]:
            ends = self.lines.get(line)
            if ends is None and len(self.lines) < 500:
                self.lines[line] = (eng, other)
            elif ends and eng in ends:
                self.lines[line] = (ends[1] if ends[0] is eng else ends[0], other)

    # ------------------------------------------------------------ their life
    def open(self, around, number, url, name, size, worker=None):
        with self.lock:
            if not self.top:
                return
            f, deep, up = self.find(around, number), 1, self.member(around)
            while up:
                deep, up = deep + 1, self.member(up.around)
            if not f:
                places = {x.place for x in self.frames}
                if deep > DEEPEST or len(places) >= MOST:
                    print("live frame: too many", url[:80])
                    if worker:
                        around.post({"t": "frame", "what": "ended", "n": number, "why": "too many"})
                    return
                f = Frame(around, number, min(set(range(1, MOST + 1)) - places))
                self.frames.append(f)
            f.name, f.size, f.worker = name, size, worker
        self.load(f, url, around.url)

    def load(self, f, url, referer, data=None):
        self.end(f)
        f.turn += 1
        f.url, f.failed, f.inside = url, None, None
        self.news.set()
        threading.Thread(target=self._load, args=(f, f.turn, url, referer, data), daemon=True).start()

    def _load(self, f, turn, url, referer, data):
        kid, top = None, self.top
        if not top:
            return
        try:
            if memory.short():
                raise net.FetchError("There is not enough memory for it.")
            if f.worker:
                self.start_worker(f, turn, url)
                return
            if not re.match(CHECKS, url) or engine.private(url) and not engine.private(top.url):
                raise net.FetchError("not one that may run here")
            home = engine.same_site(url, top.url)
            try:
                resp = net.request(url, data, {"Accept-Encoding": "gzip"}, referer, cookies=home)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                final, kind = resp.geturl(), (resp.headers.get("Content-Type") or "").lower()
                if "html" not in kind or not re.match(CHECKS, final) or not frames.allowed(resp.headers, final, f.around.url):
                    raise net.FetchError("it does not let itself be embedded (%s, %s)" % (getattr(resp, "code", 200), kind[:40]))
                text = net.decode(net.read_limited(resp, net.MAX_PAGE, lambda: f.turn != turn), kind)
            with self.lock:
                if f.turn != turn or f not in self.frames or not self.top:
                    return
                above, up = [], f
                while up:
                    above.append(up.around.origin)
                    up = self.member(up.around)
                kid = f.kid = engine.Engine(final, text, f.size, top.ads, False, frame=(self, home, {
                    "name": f.name, "top": f.around is top, "above": above, "referrer": engine.origin(referer) + "/"}))
        except Exception as exc:                # any site, any failure
            print("live frame:", type(exc).__name__, exc)
            if f.turn == turn:
                f.failed = net.explain(exc)
                if f.worker:
                    f.around.post({"t": "frame", "what": "ended", "n": f.number, "why": "cannot load"})
                    return
                self.news.set()
                self.loaded(f)

    def start_worker(self, f, turn, url):
        around = f.around
        if f.worker["code"] is None:
            if around.elsewhere(url):
                raise net.FetchError("blocked: a worker of another site")
            f.worker["code"] = around.source(around.check(url))
        with self.lock:
            if f.turn != turn or f not in self.frames or not self.top:
                return
            f.kid = engine.Engine(url or around.url, "", f.size, self.top.ads, False, frame=(self, around.home, None), worker=f.worker, place=around.place)
            waiting, f.waiting = f.waiting, []
            for m in waiting:
                self.carry(around, m)

    def loaded(self, f):
        f.around.post({"t": "frame", "what": "loaded", "n": f.number})

    def heard(self, kid, kind, page=None):
        """From the thread that reads what a frame says: it is there, or it looks different."""
        f = self.member(kid)
        if not f or f.worker:
            return
        if kind == "loaded":
            self.loaded(f)
        elif page:
            for target in page.targets:
                target.inner, target.owner = True, kid
            f.inside = inside = frames.Inside(kid.url, page.targets, "".join(frames.Rewrite(page, f.place * APART).out))
            inside.kid, inside.place, inside.serial = kid, f.place, page.serial
            self.news.set()

    def navigates(self, kid, m):
        f, url = self.member(kid), net.clean_url(str(m.get("url")))
        if m.get("out") or not re.match(CHECKS, url):       # a link to read more: that is for the whole page, if the reader pressed it
            if m.get("user") and m.get("post") is None and self.top:
                self.top.events.put(("nav", {"url": url}))
            return
        if f and f.turn < 20:
            post = m.get("post")
            self.load(f, url, kid.url, None if post is None else kid.body(post))

    def lighten(self):
        """Memory is nearly used up: the scripts in frames end. True if there were any."""
        with self.lock:
            kids = [f.kid for f in self.frames if f.kid and f.kid.alive]
        for kid in kids:
            kid.proc.kill()                     # its reader says that it is gone
        return bool(kids)

    def gone(self, kid):
        f = self.member(kid)
        if f:
            f.failed, f.kid, f.inside = "It stopped by itself.", None, None
            self.news.set()

    def end(self, f):
        kid, f.kid = f.kid, None
        if kid:
            for inner in [x for x in self.frames if x.around is kid]:
                self.close(inner)
            self.lines = {k: v for k, v in list(self.lines.items()) if kid not in v}
            kid.stop()

    def close(self, f):
        if f:
            f.turn += 1
            with self.lock:
                self.frames = [x for x in self.frames if x is not f]
            self.end(f)
            self.news.set()
