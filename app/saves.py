"""Saved games: where emulators keep them, a copy of them as a zip, and putting them back.

dArkOS and ArkOS keep most saves next to the game. The exceptions are in is_save().
A save that gets replaced is never lost: the older one goes to backup/saves on the card first.
Nothing here touches the screen.
"""

import os
import re
import shutil
import time
import zipfile
import zlib

import archive
import games
import net

SAVE = re.compile(r"(\.(srm|sav|rtc|state\d*|state\.auto|eep|fla|sra|mpk|mcr|mcd|ss\d|st\d|dsv|dss|hi|nv)|\.(state\d*|state\.auto)\.png)$", re.I)
STATE = re.compile(r"\.(state.*|ss\d|st\d|dss)$", re.I)
VMU = re.compile(r"vmu_save_\w+\.bin$", re.I)      # Dreamcast
PSP = ("SAVEDATA", "PPSSPP_STATE")
PSP_KINDS = {".bin", ".sfo", ".png", ".pmf", ".at3", ".ppst", ".jpg", ".dat", ".sav", ""}
# RetroArch reads the saves of other emulators for these as they are, under another ending.
SAME_INSIDE = {"gb", "gbc", "gba", "nes", "famicom", "snes", "sfc"}
DRASTIC = {".dsv": "backup", ".dss": "savestates"}
MOST = 20000
BIGGEST = 512 << 20                 # of one saved game


def is_save(rel):
    """Is this path, seen from the games partition, a saved game? Nothing else is ever written by put_back."""
    parts = rel.split("/")
    if len(parts) < 2 or any(p in ("", ".", "..") or p.startswith(".") or p != net.safe_name(p) for p in parts):
        return False
    top, name = parts[0].lower(), parts[-1]
    if top == "bios":
        return len(parts) == 3 and parts[1] == "dc" and bool(VMU.match(name))
    if top in games.CLOSED:
        return False
    if top == "psp" and any(p in PSP for p in parts[1:-1]):
        return os.path.splitext(name)[1].lower() in PSP_KINDS
    return bool(SAVE.search(name))


def find(roots):
    """[(path seen from the partition, real path, size)], sorted."""
    out, seen = [], set()
    for root in roots:
        for base, inner, names in os.walk(root):
            rel = os.path.relpath(base, root).replace(os.sep, "/")
            parts = [] if rel == "." else rel.split("/")
            if not parts:
                inner[:] = [d for d in inner if d.lower() not in games.CLOSED]
            elif parts[0].lower() == "bios":
                inner[:] = [d for d in inner if d == "dc" and len(parts) == 1]
            elif len(parts) >= (7 if parts[0].lower() == "psp" else 3):
                inner[:] = []
            inner[:] = [d for d in inner if not d.startswith(".")]
            for name in names:
                here = "/".join(parts + [name])
                if here not in seen and is_save(here):
                    path = os.path.join(base, name)
                    try:
                        out.append((here, path, os.path.getsize(path)))
                        seen.add(here)
                    except OSError:
                        pass
    return sorted(out, key=lambda o: o[0].lower())


def groups(found):
    """By game: [(folder of the console, name of the game, [number in found])]."""
    out = {}
    for n, (rel, _, _) in enumerate(found):
        parts = rel.split("/")
        special = next((i for i, p in enumerate(parts[:-1]) if p in PSP), None) if parts[0].lower() == "psp" else None
        if special is not None and special + 2 < len(parts):
            name = parts[special + 1]
        elif parts[0].lower() == "bios":
            parts, name = ["dreamcast"], "Memory cards"
        else:
            name = SAVE.sub("", parts[-1]) or parts[-1]
        out.setdefault((parts[0], name), []).append(n)
    return [(top, name, numbers) for (top, name), numbers in sorted(out.items(), key=lambda o: (o[0][0].lower(), o[0][1].lower()))]


def pack(files, out, strict=False):
    """Write a zip of [(name in it, path)] to something that only has write() and flush(). strict: none may be missing."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, path in files:
            try:
                fh = open(path, "rb")
            except OSError:                     # gone meanwhile
                if strict:
                    raise
                continue
            with fh:
                when = time.localtime(os.fstat(fh.fileno()).st_mtime)[:6]      # these consoles do not always know the date
                info = zipfile.ZipInfo(name, when if 1980 <= when[0] < 2108 else (1980, 1, 1, 0, 0, 0))
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                with zf.open(info, "w", force_zip64=True) as dst:
                    for block in iter(lambda: fh.read(net.CHUNK), b""):
                        dst.write(block)


# ---------------------------------------------------------------- putting them back
class Item:
    """One saved game that came. targets: where it could go; the first one is taken."""

    def __init__(self, name, targets, crc=None):
        self.name, self.targets, self.crc = name, targets, crc

    target = property(lambda self: self.targets[0] if self.targets else None)

    def replaces(self):
        """Is another one there?"""
        return bool(self.target) and os.path.exists(self.target) and not self.same()

    def same(self):
        if not self.target or self.crc is None or not os.path.isfile(self.target):
            return False
        return _crc(self.target) == self.crc


def _crc(path):
    total = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(net.CHUNK), b""):
            total = zlib.crc32(block, total)
    return total


class Shelf:
    """Which games are on the card, to find where a save without a folder belongs."""

    def __init__(self, roots):
        self.roots, self.games = roots, None

    def look(self):
        self.games = {}
        for root in self.roots:
            for top in _folders(root):
                if top.lower() in games.CLOSED or top.lower() in ("bios", "downloads"):
                    continue
                for base, inner, names in os.walk(os.path.join(root, top)):
                    deep = os.path.relpath(base, root).count(os.sep)
                    inner[:] = [d for d in inner if deep < 2 and not d.startswith(".")]
                    for name in names:
                        if (games.known(name) or archive.is_one(name)) and not SAVE.search(name):
                            where = self.games.setdefault(os.path.splitext(name)[0].lower(), [])
                            if (top, base) not in where:
                                where.append((top, base))

    def targets(self, name):
        """Where a save with this name can go, best first."""
        name = net.safe_name(name)
        ending = SAVE.search(name)
        if not ending:
            return []
        stem, rest = name[:ending.start()], ending.group(0)
        if rest.lower() in DRASTIC:
            return [os.path.join(r, "nds", DRASTIC[rest.lower()], name) for r in self.roots if os.path.isdir(os.path.join(r, "nds"))][:1]
        if self.games is None:
            self.look()
        out = []
        for top, folder in self.games.get(stem.lower(), ()):
            path = os.path.join(folder, name)
            if rest.lower() == ".sav" and top.lower() in SAME_INSIDE and not os.path.exists(path):
                path = os.path.join(folder, stem + ".srm")
            out.append(path)
        return sorted(out, key=lambda p: not os.path.exists(p))


def _folders(root):
    try:
        return sorted(e.name for e in os.scandir(root) if e.is_dir())
    except OSError:
        return []


def _home(rel, roots):
    """The place of a path from such a zip: where the same save is, or else where its game is."""
    there = [os.path.join(r, *rel.split("/")) for r in roots if os.path.isdir(os.path.join(r, rel.split("/")[0]))]
    return sorted(there, key=lambda p: (not os.path.exists(p), not os.path.isdir(os.path.dirname(p))))


def look(path, roots, name=None):
    """What saves are in this file that came: [Item], or None if it is something else. name: what it was called before."""
    name, shelf = name or os.path.basename(path), Shelf(roots)
    if SAVE.search(name):
        return [Item(None, shelf.targets(name), _crc(path))]
    if not name.lower().endswith(".zip"):
        return None
    try:
        with zipfile.ZipFile(path) as zf:
            inside = [m for m in zf.infolist() if not m.is_dir() and not archive.junk(m.filename)]
    except archive.TROUBLE + (OSError,):
        return None
    if not inside or len(inside) > MOST:
        return None
    tops = {t.lower() for r in roots for t in _folders(r)}
    names = [m.filename for m in inside]
    first = {n.split("/")[0] for n in names if "/" in n}
    if len(first) == 1 and all("/" in n for n in names) and not first & {"bios"} and next(iter(first)).lower() not in tops:
        names = [n.split("/", 1)[1] for n in names]         # a folder around everything
    if not all(is_save(n if "/" in n else "x/" + n) for n in names):
        return None
    out = []
    for m, rel in zip(inside, names):
        targets = _home(rel, roots) if "/" in rel else []
        if not targets and not any(p in PSP for p in rel.split("/")):
            targets = shelf.targets(rel.split("/")[-1])
        out.append(Item(m.filename, targets, m.CRC))
    return out


def put_back(path, items, roots):
    """Write them where they belong. Returns (how many were written, the zip with the older ones or None).

    Everything is read and checked first, so a damaged zip changes nothing.
    """
    todo, seen = [], set()
    for item in items:
        if item.target and item.target.lower() not in seen and not item.same():
            seen.add(item.target.lower())
            todo.append(item)
    if not todo:
        return 0, None
    old, kept, ready = [i.target for i in todo if os.path.exists(i.target)], None, []
    try:
        for n, item in enumerate(todo):
            os.makedirs(os.path.dirname(item.target), exist_ok=True)
            fresh = "%s.%d.tmp" % (item.target, n)
            ready.append((fresh, item.target))
            _copy(path, item, fresh)
        if old:
            kept = _keep_old(old, roots)
        for fresh, target in ready:
            os.replace(fresh, target)
    except archive.TROUBLE as exc:
        raise net.FetchError("The file is damaged or incomplete.") from exc
    finally:
        games.remove([fresh for fresh, _ in ready])
    return len(todo), kept


def _copy(path, item, target):
    size = os.path.getsize(path)
    if item.name is not None:
        with zipfile.ZipFile(path) as zf:
            size = zf.getinfo(item.name).file_size
            if size > BIGGEST:
                raise net.FetchError("%s is too big for a saved game." % os.path.basename(item.target))
            _room(target, size)
            with zf.open(item.name) as src:
                _write(src, target, size)
    else:
        _room(target, size)
        with open(path, "rb") as src:
            _write(src, target, size)


def _room(target, size):
    if size > shutil.disk_usage(os.path.dirname(target)).free - net.KEEP_FREE:
        raise net.FetchError("Not enough free space on the card.")


def _write(src, target, size):
    with open(target, "wb") as dst:
        for block in iter(lambda: src.read(net.CHUNK), b""):
            size -= len(block)
            if size < 0:
                raise net.FetchError("The file is damaged.")
            dst.write(block)
        dst.flush()
        os.fsync(dst.fileno())


def old_folder(roots):
    return os.path.join(roots[0], "backup", "saves")


def _keep_old(paths, roots):
    folder = old_folder(roots)
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, time.strftime("Replaced saves %Y-%m-%d %H.%M"))
    target, n = base + ".zip", 2
    while os.path.exists(target):
        target, n = "%s (%d).zip" % (base, n), n + 1
    names = []
    for path in paths:
        root = next(r for r in roots if path.startswith(r + os.sep))
        names.append((os.path.relpath(path, root).replace(os.sep, "/"), path))
    try:
        with open(target + ".tmp", "wb") as fh:
            pack(names, fh, strict=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(target + ".tmp", target)
    finally:
        games.remove([target + ".tmp"])
    return target


def older(roots):
    """Zips of saves that were replaced, newest first."""
    folder = old_folder(roots)
    try:
        names = [n for n in os.listdir(folder) if n.startswith("Replaced saves ") and n.endswith(".zip")]
    except OSError:
        return []
    return sorted((os.path.join(folder, n) for n in names), key=lambda p: (os.path.getmtime(p), p), reverse=True)[:20]
