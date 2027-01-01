"""Downloads that keep going while other pages are open.

Each runs in a thread of its own and touches neither the screen nor the settings:
the main loop looks at them now and then (collect), and does the rest.
What is not complete when the browser closes goes on without it, see background.py,
or next time, as after an empty battery.
"""

import base64
import errno
import hashlib
import http.client
import json
import os
import threading
import time
import urllib.error

import archive
import games
import net

AT_ONCE = 2                         # the rest wait: the card and the wifi are slow
CARD = (errno.EFBIG, errno.ENOSPC, errno.EROFS, errno.EACCES, errno.EPERM, errno.ENOENT, errno.EIO)      # trouble that does not pass


class Download:
    def __init__(self, number, res, path, reserved):
        self.number, self.res, self.path, self.reserved = number, res, path, reserved
        self.name = os.path.basename(path)
        self.unsorted = archive.is_one(res.name) or games.ext(res.name) in games.DISCS    # look at it before it gets a place
        self.mark = {"keep": False}     # what is safe on the card, see net.download
        self.retries = 4
        self.due, self.tried = 0, 0     # when it is tried again by itself, and how often it was since something came
        self.pace = None                # called with (bytes, stopped) after each piece, to slow it down
        self.again()

    def again(self):
        self.due = 0
        self.state = "waiting"      # then running, and at last done, failed or cancelled
        self.got, self.total, self.began, self.error = self.mark.get("got") or 0, self.mark.get("total") or self.res.size, time.time(), ""
        self.first = self.got           # before this time
        self.passing = False            # it failed, but may work a little later
        self.mark["keep"] = False
        self.stopped = threading.Event()
        self.over = threading.Event()

    active = property(lambda self: self.state in ("waiting", "running"))

    def missing(self):
        """Bytes it still has to write, as far as anyone knows."""
        return max(0, self.total - self.got) if self.active else 0

    def share(self):
        return min(1.0, self.got / float(self.total)) if self.total else None

    def words(self):
        """How far it is: "1.2 MB of 8.0 MB   300.0 KB/s"."""
        if self.state == "waiting":
            return "Waiting for another download"
        speed = max(0, self.got - self.first) / max(0.5, time.time() - self.began)
        return "%s%s   %s/s" % (net.human(self.got), " of " + net.human(self.total) if self.total else "",
                                net.human(speed))

    def progress(self, got, total):
        came, self.got, self.total = got - self.got, got, total
        self.first = min(self.first, got)
        if self.pace and came > 0:
            self.pace(came, self.stopped)

    kept = property(lambda self: not self.active and self.state != "done" and bool(self.mark.get("got")))

    def saved(self):
        """What to write down of it."""
        res = self.res
        return {"url": res.source, "at": res.url, "data": None if res.data is None else base64.b64encode(res.data).decode("ascii"), "referer": res.referer or "",
                "name": res.name, "size": res.size, "sum": res.sum, "path": self.path, "mark": {k: self.mark.get(k) for k in ("got", "total", "same", "type")}}

    def verify(self):
        """Throw it away if it is not the file that was promised."""
        if self.res.sum:
            total = hashlib.sha256()
            with open(self.path, "rb") as fh:
                for block in iter(lambda: fh.read(net.CHUNK), b""):
                    total.update(block)
            if total.hexdigest() != self.res.sum:
                os.remove(self.path)
                raise net.FetchError("This is not the file that was expected. It was deleted.")

    def run(self):
        try:
            net.download(self.res, self.path, self.progress, self.stopped.is_set, self.retries, self.reserved, self.mark)
            self.verify()
            self.state = "done"
        except net.Cancelled:
            self.state = "cancelled"
        except Exception as exc:                # network, card full, read-only card...
            print("download failed:", type(exc).__name__, exc)
            self.passing = isinstance(exc, (OSError, http.client.HTTPException)) and (
                exc.code >= 500 or exc.code == 429 if isinstance(exc, urllib.error.HTTPError) else getattr(exc, "errno", None) not in CARD)
            self.error, self.state = net.explain(exc), "failed"
        finally:
            self.over.set()


class Unpacking:
    """A packed file on its way into a games folder, in a thread of its own. The card is slow, so there is one at a time."""

    count, turn = 0, threading.Lock()
    hold = staticmethod(lambda: False)          # True while it should rest

    def __init__(self, path, folder, replace=False, how="games"):
        self.how = how                  # see archive.unpack
        Unpacking.count += 1
        self.number, self.path, self.folder, self.replace = Unpacking.count, path, folder, replace
        self.name, self.state, self.got, self.total, self.began = os.path.basename(path), "waiting", 0, 0, time.time()
        self.watched = False            # somebody looks at it, and will see to what is left to do
        self.written, self.error = [], None
        self.stopped, self.over = threading.Event(), threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    active = property(lambda self: not self.over.is_set())

    def share(self):
        return min(1.0, self.got / float(self.total)) if self.total else None

    def words(self):
        if self.state == "waiting":
            return "Waiting for another one"
        return net.human(self.got) + (" of " + net.human(self.total) if self.total else "")

    def progress(self, got, total):
        self.got, self.total = got, total

    def asked(self):
        """Should it end? Rests here meanwhile, if it should."""
        while self.hold() and not self.stopped.is_set():
            self.stopped.wait(0.5)
        return self.stopped.is_set()

    def run(self):
        try:
            try:                        # the pages come first; what this starts inherits it
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            except (AttributeError, OSError):       # an older Python
                pass
            while not Unpacking.turn.acquire(timeout=0.2):
                if self.stopped.is_set():
                    raise net.Cancelled()
            try:
                if self.asked():
                    raise net.Cancelled()
                self.state = "running"
                self.written = archive.unpack(self.path, self.folder, self.replace, self.progress, self.asked,
                                              **({} if self.how == "games" else {"how": self.how}))
                os.remove(self.path)
            finally:
                Unpacking.turn.release()
        except BaseException as exc:    # damaged, card full, already there, cancelled...
            self.error = exc
        finally:
            self.over.set()

    def cancel(self):
        self.stopped.set()


def arrived(job):
    return {"note": "arrived", "file": job.path, "unsorted": job.unsorted}


def sound(note):
    """Is this a note that can be used? The card may be damaged."""
    kinds = {"arrived": {"file": str, "unsorted": bool}, "unpack": {"file": str, "folder": str, "replace": bool, "how": str}}
    kinds["unpacked"] = dict(kinds["unpack"], written=list, error=str, clash=list)
    try:
        return all(type(note[k]) is kind for k, kind in kinds[note["note"]].items()) and all(type(p) is str for k in ("written", "clash") for p in note.get(k, ()))
    except (KeyError, TypeError):
        return False


class Downloads:
    def __init__(self, path=None, alone=False, again=()):
        self.pauses = again         # seconds until one that the network interrupted is tried again: the first time, the second...
        self.file = path            # where unfinished ones are written down
        self.alone = alone          # without a browser: also write down how each one ended, for the next browser
        self.notes = []             # what else is written down, see restore_notes
        self.opener = self.pace = None      # for those that restore() finds: who asks for them, and how fast they may be
        self.noted, self.written = 0.0, ""
        self.all = []               # oldest first
        self.told = set()           # numbers whose end the main loop has heard of
        self.count = 0

    def add(self, res, path):
        self.count += 1
        job = Download(self.count, res, path, lambda: sum(d.missing() for d in list(self.all) if d is not job))
        self.all.append(job)
        self.start()
        self.save()
        return job

    def save(self):
        """Write down what is not complete, if that changed."""
        self.noted = time.time()
        jobs = [d.saved() for d in self.all if d.active or d.kept or d.state == "cancelled" and d.mark["keep"]]
        if self.alone:
            # Without an error the next browser tries it again.
            jobs += [dict(d.saved(), **({} if d.passing else {"error": d.error})) for d in self.all if d.state == "failed" and not d.kept]
        jobs += self.notes + [arrived(d) for d in self.all if self.alone and d.state == "done"]
        text = json.dumps(jobs) if jobs else ""
        if not self.file or text == self.written:
            return
        try:
            if jobs:
                with open(self.file + ".tmp", "w", encoding="utf-8") as fh:
                    fh.write(text)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(self.file + ".tmp", self.file)
            elif os.path.exists(self.file):
                os.remove(self.file)
            self.written = text
        except OSError as exc:
            print("cannot save the downloads:", exc)

    def restore(self):
        """Go on with those of last time. Returns how many."""
        try:
            with open(self.file, encoding="utf-8") as fh:
                saved = json.load(fh)
        except (OSError, TypeError, ValueError):
            return 0
        found = 0
        saved = saved if isinstance(saved, list) else []
        self.notes += [one for one in saved if sound(one)][:200]
        for one in [one for one in saved if not (isinstance(one, dict) and "note" in one)][:20]:
            try:
                path, mark = str(one["path"]), dict(one["mark"])
                if not str(one["url"]).startswith(("http://", "https://")) or not os.path.isdir(os.path.dirname(path)) or os.path.basename(path) != net.safe_name(path):
                    continue
                res = net.Result("file", str(one["at"]), source=str(one["url"]), data=None if one["data"] is None else base64.b64decode(one["data"], validate=True),
                                 referer=str(one["referer"]), name=net.safe_name(str(one["name"])), size=max(0, int(one["size"])),
                                 sum=str(one.get("sum") or ""))
                got, total = int(mark.get("got") or 0), int(mark.get("total") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            part = os.path.exists(path + ".part")
            if self.writing(path):
                continue
            self.count += 1
            job = Download(self.count, res, path, None)
            if not part and os.path.exists(path) and os.path.getsize(path) in (total, res.size) and total + res.size:
                self.notes.append(arrived(job))         # it was done just before the end
                continue
            job.reserved = lambda job=job: sum(d.missing() for d in list(self.all) if d is not job)
            job.mark.update(got=got if 0 < got and part else 0, total=total,
                            same=str(mark["same"]) if mark.get("same") else None, type=str(mark.get("type") or ""))
            job.retries = 10                    # the wifi may still be on its way
            job.pace, res.opener = self.pace, self.opener
            job.again()
            self.all.append(job)
            if one.get("error"):                # without a browser. Trying again would not help
                job.state, job.error = "failed", str(one["error"])
                continue
            found += 1
        self.start()
        self.save()
        return found

    def restore_notes(self):
        """The same, but returns the notes about the time without a browser. They stay written down until they are taken out of notes.

        "arrived": a download that was completed. "unpack": something to unpack. "unpacked": how that went.
        """
        self.restore()
        return list(self.notes)

    def start(self):
        """Begin what was waiting, if there is room."""
        for job in self.all:
            if job.state == "waiting" and sum(d.state == "running" for d in self.all) < AT_ONCE:
                job.state, job.began = "running", time.time()
                threading.Thread(target=job.run, daemon=True).start()

    def active(self):
        return [d for d in self.all if d.active]

    def find(self, number):
        return next((d for d in self.all if d.number == number), None)

    def has(self, res):
        return any(d.res is res for d in self.all)

    def writing(self, path):
        """Is this where one of them will put its file?"""
        return any(d.path == path for d in self.all if d.active or d.kept)

    def cancel(self, job):
        job.stopped.set()
        job.res.hang_up()
        if job.state == "waiting":
            job.res.close()
            job.state = "cancelled"
            job.over.set()

    def plan(self, job):
        """It ended. If that was the network, try it again after a while: a console that slept needs a moment until its wifi is back."""
        if job.state == "failed" and job.passing:
            job.tried = 0 if job.got > job.first else job.tried
            if job.tried < len(self.pauses):
                job.due, job.tried = time.monotonic() + self.pauses[job.tried], job.tried + 1

    def retry(self, job):
        if not job.active:
            job.again()
            self.told.discard(job.number)
            self.start()

    def forget(self, job):
        if not job.active and job in self.all:
            self.all.remove(job)
            if job.kept and os.path.exists(job.path + ".part"):
                os.remove(job.path + ".part")
            self.save()

    def collect(self):
        """Those that ended since the last call."""
        now = time.monotonic()
        for job in [d for d in self.all if d.state == "failed" and d.due and now >= d.due]:
            self.retry(job)
        out = [d for d in self.all if not d.active and d.number not in self.told]
        for job in out:
            self.plan(job)
        self.told.update(d.number for d in out)
        if out:
            self.start()
        if out or time.time() - self.noted > 10:
            self.save()
        return out

    def summary(self):
        """For the bar at the top: "42%", or "2: 42%" for two. Empty when nothing is going on."""
        jobs = self.active()
        if not jobs:
            return ""
        total, got = sum(d.total for d in jobs), sum(d.got for d in jobs)
        far = "%d%%" % (100 * got // total) if all(d.total for d in jobs) else net.human(got)
        return far if len(jobs) == 1 else "%d: %s" % (len(jobs), far)

    def stop(self, patience=5, keep=True):
        """End everything, and give the threads time to put their files in order. What is kept goes on next time."""
        jobs, until = self.active(), time.time() + patience
        for job in jobs:
            job.mark["keep"] = keep
            self.cancel(job)
        for job in jobs:
            # Otherwise its thread is stuck, and ends with the browser.
            if not job.over.wait(max(0, until - time.time())) and not keep and os.path.exists(job.path + ".part"):
                os.remove(job.path + ".part")
        if not keep:
            for job in [d for d in self.all if not d.active]:
                self.forget(job)
        self.save()
