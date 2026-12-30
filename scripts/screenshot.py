#!/usr/bin/env python3
"""Real screenshots of the browser, at the console's 640x480.

    scripts/screenshot.py URL STEP...

Steps run in order: a button (up, down, left, right, a, b, x, y, l1, r1, start,
select, l2, r2), stick:X,Y to tilt the left stick (-1 to 1) until the next one, a
number of seconds to wait, open:ADDRESS, film:FILE.gif to record from here on (needs
ffmpeg), or a file name ending in .png. Example:

    scripts/screenshot.py https://en.wikipedia.org/ 8 wiki.png start 1 menu.png

The app runs as it does on the console, on an invisible screen, with an empty
temporary games folder that is shown as /roms.
"""

import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib

TMP = tempfile.mkdtemp(prefix="browser-shot-")
ROMS = os.path.join(TMP, "roms")
for folder in ("gb", "gba", "gbc", "nes", "snes", "psx", "ports"):
    os.makedirs(os.path.join(ROMS, folder))
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser  # noqa: E402


def png(path, w, h, rgb):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(rgb and rows, 9)) + chunk(b"IEND", b""))


def main():
    url, steps = sys.argv[1], sys.argv[2:]
    app = browser.Browser(True)
    screen, real_events, real_show, real_text = app.scr, app.events, app.scr.show, app.scr.text
    state = {"until": 0.0, "film": None, "last": None}
    frames = []

    def text(x, y, words, *rest, **named):
        return real_text(x, y, words.replace(ROMS, "/roms"), *rest, **named)

    def show():
        real_show()
        if state["film"]:
            now = screen.pixels()
            if now != state["last"]:
                state["last"] = now
                path = os.path.join(TMP, "%05d.png" % len(frames))
                png(path, screen.w, screen.h, now)
                frames.append((time.time(), path))

    def events(wait=30):
        out = real_events(min(wait, 30))
        if time.time() < state["until"] or not app.view:
            return out
        if not steps:
            raise browser.Quit()
        step = steps.pop(0)
        if step.endswith(".png"):
            png(step, screen.w, screen.h, screen.pixels())
        elif step.startswith("film:"):
            state["film"] = step[5:]
        elif step.startswith("open:"):
            app.go(step[5:])
        elif step.startswith("stick:"):
            app.inp.left = [float(v) for v in step[6:].split(",")]
        elif step.replace(".", "").isdigit():
            state["until"] = time.time() + float(step)
        else:
            app.acted = time.time()
            state["until"] = time.time() + 0.15
            return out + [step]
        return out

    screen.text, screen.show, app.events, app.goodbye = text, show, events, lambda: None
    app.run(url)
    if frames:
        frames.append((time.time(), frames[-1][1]))
        listing = os.path.join(TMP, "frames.txt")
        with open(listing, "w") as fh:
            for (start, path), (end, _) in zip(frames, frames[1:]):
                fh.write("file '%s'\nduration %.3f\n" % (path, end - start))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-vf",
                        "fps=10,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
                        "[b][p]paletteuse=dither=none:diff_mode=rectangle", state["film"]], check=True)


if __name__ == "__main__":
    main()
