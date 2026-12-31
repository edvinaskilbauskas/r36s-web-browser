"""Pages kept on the memory card, to read without a network: each is one zip file with the page as it was, its
style sheets, pictures and fonts. Nothing of it runs scripts, and nothing it lacks is fetched.
"""
import json
import os
import re
import threading
import time
import zipfile

import net

MOST = 200                      # pages
MAX_PAGE = 30 * 1024 * 1024     # bytes of what belongs to one


class Pack:
    """What was kept with one page. get() answers like cache.get()."""

    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            self.info = json.loads(z.read("info.json").decode("utf-8"))
            self.html = z.read("page.html").decode("utf-8")
        self.parts = {str(url): (str(name), str(kind), str(final)) for url, name, kind, final in self.info["parts"]}
        self.url, self.title, self.time = str(self.info["url"]), str(self.info["title"]), float(self.info["time"])
        self.base, self.js = str(self.info["base"]), bool(self.info["js"])
        if not self.url.startswith(("http://", "https://")) or not self.base.startswith(("http://", "https://")):
            raise ValueError("not the address of a website")

    def get(self, url):
        if url not in self.parts:
            raise net.FetchError("not kept with the page")
        name, kind, final = self.parts[url]
        with zipfile.ZipFile(self.path) as z:
            return z.read(name), kind, final


class Shelf:
    def __init__(self, folder):
        self.folder, self.held, self.lock = folder, None, threading.Lock()

    def path(self, number):
        return os.path.join(self.folder, "%d.zip" % number)

    def all(self):
        """[(number, address, title, time, bytes)], the latest first."""
        with self.lock:
            if self.held is None:
                self.held = []
                try:
                    names = os.listdir(self.folder)
                except OSError:
                    names = []
                for name in names:
                    if re.match(r"\d{1,9}\.zip$", name):
                        try:
                            pack = Pack(os.path.join(self.folder, name))
                            self.held.append((int(name[:-4]), pack.url, pack.title, pack.time, os.path.getsize(pack.path)))
                        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, EOFError) as exc:
                            print("a kept page cannot be read:", name, exc)
                self.held.sort(key=lambda p: (p[3], p[0]), reverse=True)
            return list(self.held)

    def find(self, url):
        """The number of the page with this address, or None."""
        url = url.partition("#")[0]
        return next((p[0] for p in self.all() if p[1].partition("#")[0] == url), None)

    def open(self, number):
        return Pack(self.path(number))

    def keep(self, url, title, html, base, js, parts, cancelled=lambda: False, progress=lambda share: None):
        """parts: [(address, function that gets (bytes, type, final address))]. How many of them could not be had."""
        have = self.all()
        old = self.find(url)
        if old is None and len(have) >= MOST:
            raise net.FetchError("%d pages are kept. Delete one first." % MOST)
        number = old if old is not None else max([p[0] for p in have] + [0]) + 1
        os.makedirs(self.folder, exist_ok=True)
        temporary, listed, room, missing = self.path(number) + ".tmp", [], MAX_PAGE, 0
        try:
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as z:
                for n, (address, get) in enumerate(parts):
                    if cancelled():
                        raise net.Cancelled()
                    progress(float(n) / len(parts))
                    try:
                        raw, kind, final = get()
                    except net.Cancelled:
                        raise
                    except Exception as exc:        # any site, any failure
                        print("not kept:", address[:200], exc)
                        missing += 1
                        continue
                    if not raw or len(raw) > room:
                        missing += 1
                        continue
                    room -= len(raw)
                    name = "%d" % n
                    # Pictures and fonts are packed already.
                    z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), raw,
                               zipfile.ZIP_DEFLATED if kind.startswith("text/") or "svg" in kind else zipfile.ZIP_STORED)
                    listed.append([address, name, kind, final])
                z.writestr("page.html", html.encode("utf-8", "replace"))
                z.writestr("info.json", json.dumps({"url": url, "title": title, "time": int(time.time()), "base": base, "js": bool(js), "parts": listed}))
            if cancelled():
                raise net.Cancelled()
            os.replace(temporary, self.path(number))
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
            self.held = None
        return missing

    def remove(self, number):
        try:
            os.remove(self.path(number))
        except OSError as exc:
            print("cannot delete the kept page:", exc)
        self.held = None
