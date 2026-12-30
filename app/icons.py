"""Icons of visited sites, for the start page. Kept on the card, and deleted with the history."""

import base64
import os
import re
import shutil
import struct
import threading
import zlib

import cache
import engine
import history
import sdl
from page import resolve

SIZE, MOST, LARGEST = 48, 150, 300 * 1024
LINK = re.compile(r"<link\b[^>]{0,1000}>", re.I)


def candidates(source, base):
    """Addresses to try: what the page names, larger ones first, then the usual place."""
    found = []
    for tag in LINK.findall(source[:200000])[:60]:
        a = {k.lower(): (x or y or z) for k, x, y, z in re.findall(r"""([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", tag)}
        kind = a.get("rel", "").lower().split()
        if ("icon" in kind or "apple-touch-icon" in kind) and a.get("href") and "svg" not in a.get("type", "") + a["href"][-5:]:
            size = re.match(r"\d+", a.get("sizes", ""))
            size = int(size.group()) if size else 180 if "apple-touch-icon" in kind else 16
            url = resolve(base, a["href"].replace("&amp;", "&"))
            if url and url.startswith("http"):
                found.append((size < SIZE, abs(size - SIZE), url))      # large enough, but no larger than needed
    return [url for _, _, url in sorted(found)][:2] + [resolve(base, "/favicon.ico")]


def png(w, h, bgra):
    """PNG from the BGRA bytes that decode_image() gives."""
    rgba = bytearray(bgra)
    rgba[0::4], rgba[2::4] = bgra[2::4], bgra[0::4]

    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
            part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


class Icons:
    def __init__(self, folder):
        self.folder, self.on = folder, True
        self.held = {}              # host -> data: address, or "" for none
        self.busy = set()

    def path(self, name):
        return os.path.join(self.folder, re.sub(r"[^a-z0-9.-]", "_", name.lower())[:100] + ".png")

    def get(self, url):
        """A data: address, or "". Looks on the card only."""
        name = history.host(url)
        if name not in self.held:
            try:
                with open(self.path(name), "rb") as fh:
                    raw = fh.read(LARGEST)
                self.held[name] = "data:image/png;base64," + base64.b64encode(raw).decode() if raw else ""
            except OSError:
                self.held[name] = ""
        return self.held[name]

    def learn(self, url, source):
        """Called with every page that opens. Fetches the icon of a new site, from that site, in the background."""
        name = history.host(url)
        if self.on and name and name not in self.busy and not os.path.exists(self.path(name)):
            self.busy.add(name)         # once for each start of the browser
            threading.Thread(target=self.fetch, args=(name, url, source), daemon=True).start()

    def fetch(self, name, url, source):
        for address in candidates(source, url):
            try:
                if engine.private(address) and not engine.private(url):
                    continue
                raw = cache.get(address, engine.origin(url), "image/png,image/*;q=0.8", LARGEST, url)[0]
                got = sdl.decode_image(raw, SIZE, SIZE)
                if not got or got[2] < 8 or not any(got[4][3::4]):
                    continue
                if not self.on:
                    return
                os.makedirs(self.folder, exist_ok=True)
                have = sorted((os.path.join(self.folder, f) for f in os.listdir(self.folder)), key=os.path.getmtime)
                for old in have[:max(0, len(have) - MOST + 1)]:
                    os.remove(old)
                with open(self.path(name) + ".tmp", "wb") as fh:
                    fh.write(png(*got[2:]))
                os.replace(self.path(name) + ".tmp", self.path(name))
                self.held.pop(name, None)
                return
            except Exception as exc:            # any site, any failure: there is always the letter
                print("no icon from", address[:120], type(exc).__name__)

    def clear(self):
        self.held.clear()
        self.busy.clear()
        shutil.rmtree(self.folder, ignore_errors=True)
