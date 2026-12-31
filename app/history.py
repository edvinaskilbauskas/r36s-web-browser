"""Visited pages, with how far they were read, and search words. On the card only."""

import json
import os
import time
import urllib.parse

MAX_VISITS, MAX_SEARCHES = 300, 100
# Offered while an address is typed, after the reader's own.
KNOWN = ("wikipedia.org youtube.com google.com reddit.com github.com duckduckgo.com archive.org vimm.net romhacking.net itch.io pdroms.de zophar.net "
         "retroachievements.org gamefaqs.gamespot.com ign.com theverge.com arstechnica.com news.ycombinator.com bbc.com cnn.com theguardian.com "
         "reuters.com stackoverflow.com developer.mozilla.org openstreetmap.org weather.com imdb.com twitch.tv amazon.com ebay.com "
         "delfi.lt 15min.lt lrt.lt lrytas.lt skelbiu.lt vz.lt meteo.lt eddiekmusic.lt").split()
ENDINGS = (".com", ".lt", ".org", ".net", ".io", ".de")


def host(url):
    name = urllib.parse.urlsplit(url).hostname or ""
    return name[4:] if name.startswith("www.") else name


def site(url):
    """The name people know a site by: wikipedia for en.wikipedia.org."""
    parts = host(url).split(".")
    if len(parts) < 2 or parts[-1].isdigit():
        return parts[0]
    return parts[-3] if len(parts) > 2 and len(parts[-2]) <= 3 and len(parts[-1]) == 2 else parts[-2]


class History:
    def __init__(self, path):
        self.path, self.on = path, True
        self.visits = []        # newest first: {"url", "title", "place": 0 to 1, "time"}
        self.searches = []      # newest first
        self.changed = False
        try:
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            for v in saved["visits"][:MAX_VISITS]:
                if str(v["url"]).startswith(("http://", "https://")):
                    self.visits.append({"url": str(v["url"]), "title": str(v["title"]), "time": int(v["time"]),
                                        "place": min(1.0, max(0.0, float(v["place"])))})
            self.searches = [str(s) for s in saved["searches"][:MAX_SEARCHES]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def save(self):
        if not self.changed:
            return
        self.changed = False
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump({"visits": self.visits, "searches": self.searches}, fh)
            os.replace(self.path + ".tmp", self.path)
        except OSError as exc:
            print("cannot save the history:", exc)

    def find(self, url):
        return next((v for v in self.visits if v["url"] == url), None)

    def visit(self, url, title):
        """A page was opened. It moves to the top, and keeps its place until note() says otherwise."""
        if not self.on or not url.startswith(("http://", "https://")) or len(url) > 2000:
            return
        old = self.find(url)
        if old:
            self.visits.remove(old)
        self.visits.insert(0, {"url": url, "title": title.strip()[:200] or host(url), "time": int(time.time()),
                               "place": old["place"] if old else 0.0})
        del self.visits[MAX_VISITS:]
        self.changed = True
        self.save()

    def note(self, url, title, place):
        """How far the page on the screen was read."""
        entry = self.find(url)
        if self.on and entry:
            title, place = title.strip()[:200] or entry["title"], round(min(1.0, max(0.0, place)), 4)
            if (title, place) != (entry["title"], entry["place"]):
                entry["title"], entry["place"] = title, place
                self.changed = True

    def search(self, words):
        words = " ".join(words.split())
        if self.on and 0 < len(words) <= 200:
            self.searches = [words] + [s for s in self.searches if s.lower() != words.lower()][:MAX_SEARCHES - 1]
            self.changed = True
            self.save()

    def clear(self):
        self.visits, self.searches, self.changed = [], [], False
        for path in (self.path, self.path + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass

    def endings(self):
        """Ends of addresses for the keyboard, those of the reader's sites first."""
        count = {}
        for name in {host(v["url"]) for v in self.visits}:
            end = "." + name.rpartition(".")[2]
            if "." in name and 2 < len(end) < 8 and end[1:].isalpha():
                count[end] = count.get(end, 0) + 1
        own = [e for e in sorted(count, key=lambda e: -count[e]) if count[e] > 1 or e in ENDINGS]
        return [".com"] + [e for e in own + [e for e in ENDINGS if e not in own] if e != ".com"][:7]

    def suggest(self, typed, bookmarks=(), pages=True, limit=3):
        """What the reader may be about to type: [(shown, side note, value)]."""
        typed = " ".join(typed.lower().split())
        found, seen = [], set()

        def add(shown, note, value):
            if value.lower().rstrip("/") not in seen and value.lower() != typed:
                seen.add(value.lower().rstrip("/"))
                found.append((shown, note, value))
        if not typed:
            for s in self.searches[:limit]:
                add(s, "search", s)
            return found
        begins = [s for s in self.searches if s.lower().startswith(typed)]
        for s in begins[:limit - 1 if pages else limit]:
            add(s, "search", s)
        if pages:
            places = [(t, u) for t, u in bookmarks] + [(v["title"], v["url"]) for v in self.visits]
            for test in (lambda t, u: host(u).startswith(typed) or t.lower().startswith(typed),
                         lambda t, u: typed in t.lower() or typed in u.lower()):
                for title, url in places:
                    if len(found) < limit and test(title, url):
                        add(title, host(url), url)
        for s in self.searches:
            if len(found) < limit and typed in s.lower():
                add(s, "search", s)
        if pages and len(typed) > 1:
            for name in KNOWN:
                if len(found) < limit and name.startswith(typed) and not any(host(u) == name for _, _, u in found if "://" in u):
                    add(name, "website", "https://" + name + "/")
        return found[:limit]


class Session:
    """The pages that are open, for after a restart: [[visits to go back through, the one shown], ...], the last on the screen."""
    KEPT, BEFORE = 6, 8         # pages, and steps back in each

    def __init__(self, path):
        self.path, self.on = path, True
        self.left = []          # from last time, until they are opened again
        self.saved = None       # what the file holds
        try:
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            for entry in saved["pages"][-self.KEPT:]:
                steps = [{"url": str(v["url"]), "title": str(v["title"])[:200], "place": max(0, int(v["place"]))}
                         for v in entry[-self.BEFORE - 1:] if str(v["url"]).startswith(("http://", "https://"))]
                if steps:
                    self.left.append(steps)
            self.saved = self.left
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            self.left = []

    def save(self, pages):
        """Pages without an address to load again are left out. Nothing open yet: those of last time stay."""
        pages = [steps[-self.BEFORE - 1:] for steps in pages if steps][-self.KEPT:] or self.left
        if not self.on or pages == (self.saved or []):
            return
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump({"pages": pages}, fh)
            os.replace(self.path + ".tmp", self.path)
            self.saved = json.loads(json.dumps(pages))
        except OSError as exc:
            print("cannot save the open pages:", exc)

    def clear(self):
        self.left, self.saved = [], None
        for path in (self.path, self.path + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass
