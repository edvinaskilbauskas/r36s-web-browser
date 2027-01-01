"""These consoles have 1 GB, and the games menu and the system need their share of it.

When nothing is left, Linux ends a program of its choice: usually the largest, which is the browser itself, with all open pages
and downloads. So the helpers say that they should go first. And before it comes to that, the browser gives back what it can.
"""

import gc
import threading

INFO = "/proc/meminfo"
TIGHT, LAST = 90 << 20, 40 << 20        # free memory at which to let go of pages that are not shown, and at which scripts have to end
FILM = 200 << 20                        # free memory below which a film does not share the console with the helper that found it
MOST = 256 << 20                        # for one picture while it is unpacked, however much there is
LARGE = 16 << 20                        # pictures that need more than this are unpacked one at a time

one_large = threading.Lock()


def known():
    """{"MemTotal": bytes, "MemAvailable": ..., "SwapFree": ...}, empty where there is no such list."""
    try:
        with open(INFO, encoding="ascii", errors="replace") as fh:
            return {line.split(":")[0]: int(line.split()[1]) << 10 for line in fh if line.rstrip().endswith("kB")}
    except (OSError, ValueError, IndexError):
        return {}


def available():
    """Bytes that can still be used, without what would go to the slow card. None if nobody knows."""
    return known().get("MemAvailable")


def short(need=TIGHT):
    left = available()
    return left is not None and left < need


def first(proc, rank):
    """If memory runs out, end this program rather than the browser. rank: up to 1000, the highest goes first."""
    try:
        with open("/proc/%d/oom_score_adj" % proc.pid, "w") as fh:
            fh.write(str(rank))
    except OSError:                         # it ended already
        pass
    return proc


def give_back(libc=None):
    """What nobody uses any more goes back to the system."""
    gc.collect()
    try:
        libc.malloc_trim(0)
    except AttributeError:                  # another C library
        pass


def picture_size(raw):
    """(width, height) as the head of a picture says, or None."""
    number = lambda at, size, order="big": int.from_bytes(raw[at:at + size], order)      # noqa: E731
    if raw.startswith(b"\x89PNG"):
        return number(16, 4), number(20, 4)
    if raw.startswith(b"GIF8"):
        return number(6, 2, "little"), number(8, 2, "little")
    if raw.startswith(b"BM"):
        return number(18, 4, "little"), abs(int.from_bytes(raw[22:26], "little", signed=True))
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        if raw[12:16] == b"VP8X":
            return number(24, 3, "little") + 1, number(27, 3, "little") + 1
        if raw[12:16] == b"VP8L":
            bits = number(21, 4, "little")
            return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
        return number(26, 2, "little") & 0x3FFF, number(28, 2, "little") & 0x3FFF
    at = 2
    while raw.startswith(b"\xff\xd8") and at + 9 < len(raw):
        if raw[at] != 0xFF:
            return None
        kind = raw[at + 1]
        if kind == 0xFF:                    # filler
            at += 1
        elif 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            return number(at + 7, 2), number(at + 5, 2)
        else:
            at += 2 if 0xD0 <= kind <= 0xD9 or kind == 1 else 2 + max(2, number(at + 2, 2))
    return None


def picture_needs(raw):
    """Bytes to unpack it: as it is, and once more with four bytes a pixel. 0 if that is not known."""
    w, h = picture_size(raw) or (0, 0)
    return w * h * 8


def fits(need):
    left = available()
    return need <= (MOST if left is None else min(MOST, left // 2))
