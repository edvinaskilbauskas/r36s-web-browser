"""Downloads that keep going while other pages are open.

Each runs in a thread of its own and touches neither the screen nor the settings:
the main loop looks at them now and then (collect), and does the rest.
"""

import os
import threading
import time

import archive
import games
import net

AT_ONCE = 2                         # the rest wait: the card and the wifi are slow


class Download:
    def __init__(self, number, res, path, reserved):
        self.number, self.res, self.path, self.reserved = number, res, path, reserved
        self.name = os.path.basename(path)
        self.unsorted = archive.is_one(res.name) or games.ext(res.name) in games.DISCS    # look at it before it gets a place
        self.again()

    def again(self):
        self.state = "waiting"      # then running, and at last done, failed or cancelled
        self.got, self.total, self.began, self.error = 0, self.res.size, time.time(), ""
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
        speed = self.got / max(0.5, time.time() - self.began)
        return "%s%s   %s/s" % (net.human(self.got), " of " + net.human(self.total) if self.total else "",
                                net.human(speed))

    def progress(self, got, total):
        self.got, self.total = got, total

    def run(self):
        try:
            net.download(self.res, self.path, self.progress, self.stopped.is_set, reserved=self.reserved)
            self.state = "done"
        except net.Cancelled:
            self.state = "cancelled"
        except Exception as exc:                # network, card full, read-only card...
            print("download failed:", type(exc).__name__, exc)
            self.error, self.state = net.explain(exc), "failed"
        finally:
            self.over.set()


class Downloads:
    def __init__(self):
        self.all = []               # oldest first
        self.told = set()           # numbers whose end the main loop has heard of
        self.count = 0

    def add(self, res, path):
        self.count += 1
        job = Download(self.count, res, path, lambda: sum(d.missing() for d in list(self.all) if d is not job))
        self.all.append(job)
        self.start()
        return job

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
        return any(d.path == path for d in self.active())

    def cancel(self, job):
        job.stopped.set()
        job.res.hang_up()
        if job.state == "waiting":
            job.res.close()
            job.state = "cancelled"
            job.over.set()

    def retry(self, job):
        if not job.active:
            job.again()
            self.told.discard(job.number)
            self.start()

    def forget(self, job):
        if not job.active and job in self.all:
            self.all.remove(job)

    def collect(self):
        """Those that ended since the last call."""
        out = [d for d in self.all if not d.active and d.number not in self.told]
        self.told.update(d.number for d in out)
        if out:
            self.start()
        return out

    def summary(self):
        """For the bar at the top: "42%", or "2: 42%" for two. Empty when nothing is going on."""
        jobs = self.active()
        if not jobs:
            return ""
        total, got = sum(d.total for d in jobs), sum(d.got for d in jobs)
        far = "%d%%" % (100 * got // total) if all(d.total for d in jobs) else net.human(got)
        return far if len(jobs) == 1 else "%d: %s" % (len(jobs), far)

    def stop(self, patience=5):
        """Cancel everything, and give the threads time to remove their partial files."""
        jobs, until = self.active(), time.time() + patience
        for job in jobs:
            self.cancel(job)
        for job in jobs:
            if not job.over.wait(max(0, until - time.time())) and os.path.exists(job.path + ".part"):
                os.remove(job.path + ".part")   # its thread is stuck, and ends with the browser
