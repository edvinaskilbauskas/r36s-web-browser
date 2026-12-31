"""Games on the card: which console a file is for, what belongs together, and moving it around.

Names alone do not tell enough: a .bin or .iso can be for a dozen consoles, so this
looks at how the file begins. Nothing here touches the screen.
"""

import os
import re
import shutil
import struct

import net

# Discs, whose extension says little.
DISCS = {".iso", ".bin", ".img", ".cue", ".chd", ".pbp", ".ccd", ".mds", ".mdf", ".m3u"}
HEAD = 64 * 1024                    # enough for the first sectors of a disc
ARCADE = ["arcade", "mame", "fbneo", "mame2003", "neogeo", "cps1", "cps2", "cps3"]
BIOS = re.compile(r"(scph[-\w]*|gba_bios|gbc?_bios|bios_cd_[uej]|dc_(boot|flash)|syscard\d|disksys|bios[79]|firmware|"
                  r"lynxboot|saturn_bios|sega_101|mpr-\d+\w*|kick\w*|panafz\w*|neocd\w*|ps1_rom)\.(bin|rom|pce|img|zip)$", re.I)
# What a console keeps next to a game.
KEPT = re.compile(r"\.(srm|sav|rtc|state\d*|state\.auto|state\d*\.png|state\.auto\.png|eep|fla|sra|mpk|mcr|mcd|ss\d|cht|opt)$", re.I)
README = re.compile(r"(readme|read me|license|changelog|changes)\b.*\.md$", re.I)     # not for the Mega Drive
LEAFLETS = {".txt", ".nfo", ".diz", ".url", ".htm", ".html", ".md5", ".sfv", ".lnk", ".webloc"}
SYSTEM = {"gamelist.xml", "gamelist.xml.old", "thumbs.db", "desktop.ini", ".ds_store"}
CLOSED = {"ports", "tools", "themes", "launchimages", "bgmusic", "backup", "images", "videos", "media", "system volume information"}


def ext(name):
    name = name.lower()
    return ".p8" if name.endswith(".p8.png") else os.path.splitext(name)[1]


def known(name):
    """Does it look like a game?"""
    return not README.match(os.path.basename(name)) and (ext(name) in net.ROM_DIRS or ext(name) in DISCS)


def _sfo_category(head):
    """PSP files carry a small table; "ME" in it means a PlayStation game."""
    try:
        base = struct.unpack_from("<I", head, 8)[0]
        if head[base:base + 4] != b"\0PSF":
            return ""
        keys, values, count = struct.unpack_from("<III", head, base + 8)
        for n in range(min(count, 64)):
            key, _, size, _, at = struct.unpack_from("<HHIII", head, base + 20 + 16 * n)
            name = head[base + keys + key:].split(b"\0", 1)[0]
            if name == b"CATEGORY":
                return head[base + values + at:base + values + at + size].rstrip(b"\0").decode("ascii", "replace")
    except (struct.error, IndexError):
        pass
    return ""


def recognize(name, head=b"", size=0):
    """Folders this game could go to, best first, from its name and its first bytes."""
    kind = ext(name)
    if BIOS.match(os.path.basename(name)):
        return ["bios"]
    raw = head[:12] == b"\0" + b"\xff" * 10 + b"\0"         # sectors with their header, 2352 bytes each
    start = head[16:80] if raw else head[:64]
    if start.startswith((b"SEGADISCSYSTEM", b"SEGABOOTDISC")):
        return ["segacd", "megacd"]
    if start.startswith(b"SEGA SEGASATURN"):
        return ["saturn"]
    if start.startswith(b"SEGA SEGAKATANA"):
        return ["dreamcast"]
    if start.startswith(b"\x01ZZZZZ\x01"):
        return ["3do"]
    if b"PC Engine CD-ROM SYSTEM" in head[:3 * 2352]:
        return ["pcenginecd", "turbografxcd"]
    for sector, skip in ((2048, 0), (2352, 24), (2352, 16)):
        table = head[16 * sector + skip:][:64]
        if table[1:6] == b"CD001":
            system = table[8:40]
            if system.startswith(b"PLAYSTATION"):
                return ["psx"]
            if system.startswith(b"PSP GAME"):
                return ["psp"]
    if kind in (".bin", ".md", ".gen") and head[0x100:0x104] == b"SEGA":
        return ["sega32x"] if head[0x105:0x108] == b"32X" else ["megadrive", "genesis"]
    if kind == ".pbp" and head[:4] == b"\0PBP":
        return ["psx"] if _sfo_category(head) == "ME" else ["psp"]
    if kind == ".chd" and head[:8] == b"MComprHD":
        return ["dreamcast"] if head[-4:] in (b"CHGD", b"CHGT") else net.ROM_DIRS[".chd"]     # see head()
    if kind == ".bin":
        return ["atari2600"] if head and size in (2048, 4096, 8192, 16384, 32768) else ["psx", "segacd", "saturn"]
    if kind == ".iso":
        return ["psp", "psx", "segacd"]
    if kind in DISCS:
        return net.ROM_DIRS.get(kind, ["psx", "segacd", "saturn"])
    return net.ROM_DIRS.get(kind, [])


def sure(name, folders, head):
    """Is that certain enough to go ahead without asking?"""
    kind = ext(name)
    if not folders:
        return False
    if folders == ["bios"] or kind not in DISCS:
        return True
    return bool(head) and folders not in (["atari2600"], ["psx", "segacd", "saturn"], ["psp", "psx", "segacd"], net.ROM_DIRS.get(kind))


def head(path):
    """How a file begins; of a .cue, .ccd or .m3u the disc it is about."""
    for _ in range(3):
        if ext(path) not in (".cue", ".ccd", ".m3u", ".mds", ".gdi"):
            break
        parts = [p for p in belongs(path) if p != path and not KEPT.search(p)]
        if not parts:
            return b""
        path = parts[0] if ext(path) == ".m3u" else max(parts, key=os.path.getsize)
    try:
        with open(path, "rb") as fh:
            begin = fh.read(HEAD)
            if begin[:8] == b"MComprHD" and begin[15:16] == b"\5":     # where its track table is
                fh.seek(struct.unpack(">Q", begin[48:56])[0])
                begin += fh.read(4)
            return begin
    except OSError:
        return b""


def folders(names, roots, kind=""):
    """Those of these console folders that exist. Folders with such games already come first."""
    out = []
    for root in roots:
        for rank, name in enumerate(names):
            path = os.path.join(root, name)
            if os.path.isdir(path):
                try:
                    used = kind and any(f.lower().endswith((kind, ".zip", ".7z")) for f in os.listdir(path))
                except OSError:
                    used = False
                out.append((not used, rank, path))
    # Only between names of the same console: megadrive and genesis, not psx and psp.
    if len({SAME.get(n, n) for n in names}) == 1:
        out.sort(key=lambda o: o[0])
    return [o[2] for o in out]


SAME = {"genesis": "megadrive", "sfc": "snes", "famicom": "nes", "megacd": "segacd", "turbografx": "pcengine",
        "turbografxcd": "pcenginecd", "gbc": "gb"}


# ---------------------------------------------------------------- what belongs together
def _lines(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(100000).decode("utf-8-sig", "replace").splitlines()
    except OSError:
        return []


def named_in(path):
    """Files that a .cue, .gdi or .m3u names, as far as they are next to it."""
    kind, out = ext(path), []
    for line in _lines(path) if kind in (".cue", ".gdi", ".m3u") else ():
        if kind == ".cue":
            found = re.match(r'\s*FILE\s+(?:"([^"]+)"|(\S+))', line, re.I)
            name = found and (found.group(1) or found.group(2))
        elif kind == ".gdi":
            found = re.match(r'\s*\d+\s+\d+\s+\d+\s+\d+\s+(?:"([^"]+)"|(\S+))', line)
            name = found and (found.group(1) or found.group(2))
        else:
            name = line.strip() if not line.startswith("#") else None
        if name and "/" not in name and "\\" not in name and name not in ("", ".", ".."):
            there = os.path.join(os.path.dirname(path), name)
            if os.path.isfile(there) and there not in out:
                out.append(there)
    return out


def belongs(path, names=None):
    """The game, and every file that has to go with it: tracks, discs, saved games."""
    if os.path.isdir(path):
        return [path]
    folder, stem = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
    out = [path]
    for part in named_in(path):
        out += [p for p in (belongs(part, names) if ext(path) == ".m3u" else [part]) if p not in out]
    if names is None:
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
    sheet = {".ccd": (".img", ".sub"), ".mds": (".mdf",)}.get(ext(path), ())
    for name in names:
        if name.startswith(stem) and name != os.path.basename(path):
            rest = name[len(stem):].lower()
            if rest in sheet or KEPT.match(rest):
                if os.path.join(folder, name) not in out:
                    out.append(os.path.join(folder, name))
    return out


def listing(folder):
    """What is in a games folder, without the files that only belong to another one."""
    try:
        entries = [e for e in os.scandir(folder)]
    except OSError:
        return []
    names, hidden, out = [e.name for e in entries], set(), []
    stems = {os.path.splitext(n)[0] for n in names if not KEPT.search(n)}
    for name in names:
        if ext(name) in (".cue", ".gdi"):
            hidden.update(os.path.basename(p) for p in named_in(os.path.join(folder, name)))
        elif ext(name) in (".ccd", ".mds"):
            stem = os.path.splitext(name)[0].lower()
            hidden.update(n for n in names if n.lower() in (stem + ".img", stem + ".sub", stem + ".mdf"))
        elif KEPT.search(name) and KEPT.sub("", name) in stems:
            hidden.add(name)
    for e in entries:
        low = e.name.lower()
        if e.name.startswith(".") or low in SYSTEM or e.name in hidden or low.endswith((".part", ".tmp")):
            continue
        folder_ = e.is_dir()
        if folder_ and low in CLOSED:
            continue
        out.append((e.name, folder_))
    return sorted(out, key=lambda o: (not o[1], o[0].lower()))


PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


def newest_pictures(roots, most=60):
    """The latest pictures next to games, where emulators put their screenshots. Not covers and the like."""
    found = []
    for root in roots:
        for base, inner, names in os.walk(root):
            deep = os.path.relpath(base, root).count(os.sep) + 1 if base != root else 0
            inner[:] = [d for d in inner if deep < 2 and not d.startswith(".") and d.lower() not in CLOSED]
            for name in names:
                if ext(name) in PICTURES and not name.startswith("."):
                    path = os.path.join(base, name)
                    try:
                        found.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
    return [p for _, p in sorted(found, reverse=True)[:most]]


def size(paths):
    total = 0
    for path in paths:
        if os.path.isdir(path):
            for base, _, files in os.walk(path):
                total += size([os.path.join(base, f) for f in files])
        else:
            try:
                total += os.path.getsize(path)
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- changes
def move(path, folder, progress=lambda got, total: None, cancelled=lambda: False):
    """Move a game with all that belongs to it. Returns where it is now. Nothing is overwritten."""
    parts = belongs(path)
    taken = [os.path.basename(p) for p in parts if os.path.exists(os.path.join(folder, os.path.basename(p)))]
    if taken:
        raise net.FetchError("%s is already in %s. Nothing was moved." % (taken[0], folder))
    os.makedirs(folder, exist_ok=True)
    if os.stat(folder).st_dev == os.stat(path).st_dev:
        done = []
        try:
            for p in parts:
                os.rename(p, os.path.join(folder, os.path.basename(p)))
                done.append(p)
        except OSError:
            for p in done:
                os.rename(os.path.join(folder, os.path.basename(p)), p)
            raise
        return os.path.join(folder, os.path.basename(path))
    total, got, made = size(parts), 0, []       # another card: copy everything, then delete
    if total > shutil.disk_usage(folder).free - net.KEEP_FREE:
        raise net.FetchError("Not enough free space: needs %s." % net.human(total))
    try:
        for p in parts:
            tree = [(p, os.path.join(folder, os.path.basename(p)))]
            made.append(tree[0][1])
            while tree:
                source, target = tree.pop()
                if os.path.isdir(source):
                    os.mkdir(target)
                    tree += [(os.path.join(source, n), os.path.join(target, n)) for n in os.listdir(source)]
                    continue
                with open(source, "rb") as src, open(target, "xb") as dst:
                    for block in iter(lambda: src.read(net.CHUNK), b""):
                        if cancelled():
                            raise net.Cancelled()
                        dst.write(block)
                        got += len(block)
                        progress(got, total)
                    dst.flush()
                    os.fsync(dst.fileno())
    except BaseException:
        remove(made)
        raise
    remove(parts)
    return os.path.join(folder, os.path.basename(path))


def remove(paths):
    for path in paths:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.lexists(path):
            os.remove(path)


def rename(path, stem):
    """Give a game another name; its saved games follow, and playlists that name it."""
    folder, old = os.path.dirname(path), os.path.basename(path)
    if os.path.isdir(path):
        new = net.safe_name(stem)
        pairs = [(path, os.path.join(folder, new))]
    else:
        before = os.path.splitext(old)[0]
        new = net.safe_name(stem + old[len(before):])
        after = os.path.splitext(new)[0]
        tracks = set(named_in(path))            # a .cue names them: they keep theirs
        pairs = [(p, os.path.join(folder, after + os.path.basename(p)[len(before):])) for p in belongs(path)
                 if p not in tracks and os.path.dirname(p) == folder and os.path.basename(p).startswith(before)
                 and (p == path or ext(path) != ".m3u" or KEPT.search(p))]
    if new == old:
        return path
    for a, b in pairs:
        if os.path.exists(b) and not (os.path.exists(a) and os.path.samefile(a, b)):
            raise net.FetchError("%s is already there. Nothing was changed." % os.path.basename(b))
    for a, b in pairs:
        os.rename(a, b)
    for name in os.listdir(folder):
        if ext(name) == ".m3u":
            lists = os.path.join(folder, name)
            lines = _lines(lists)
            if old in lines:
                _write(lists, "".join((new if line == old else line) + "\n" for line in lines))
    return os.path.join(folder, new)


def _write(path, text):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


DISC = re.compile(r"\s*[\(\[](?:disc|disk|cd)\s*([0-9]{1,2}|[a-d])(?:\s*of\s*\d+)?[\)\]]", re.I)


def finish(paths):
    """After games arrived in a folder of a disc console: what is missing to start them.

    A .cue for a disc that came without, and a playlist for games on several discs.
    Returns the files it made.
    """
    made, bases = [], {}
    for path in list(paths):
        folder, name = os.path.split(path)
        if ext(name) == ".bin" and os.path.isfile(path):
            cues = [n for n in os.listdir(folder) if ext(n) in (".cue", ".ccd", ".gdi")]
            if any(path in named_in(os.path.join(folder, n)) for n in cues):
                continue
            begin = head(path)
            if begin[:12] != b"\0" + b"\xff" * 10 + b"\0" or re.search(r"track\s*0*[2-9]|track\s*[1-9]\d", name, re.I):
                continue
            cue = os.path.splitext(path)[0] + ".cue"
            if not os.path.exists(cue):
                _write(cue, 'FILE "%s" BINARY\n  TRACK 01 MODE%d/2352\n    INDEX 01 00:00:00\n' % (name, 2 if begin[15:16] == b"\2" else 1))
                made.append(cue)
    for path in list(paths) + made:
        folder, name = os.path.split(path)
        if ext(name) in (".cue", ".chd", ".pbp", ".ccd", ".gdi") and DISC.search(name):
            bases[folder, DISC.sub("", os.path.splitext(name)[0]).strip().lower()] = 1
    for folder, base in bases:
        discs = {}
        for name in sorted(os.listdir(folder)):
            number = DISC.search(name)
            if number and ext(name) in (".cue", ".chd", ".pbp", ".ccd", ".gdi") and \
                    DISC.sub("", os.path.splitext(name)[0]).strip().lower() == base:
                discs.setdefault((len(number.group(1)), number.group(1).lower()), name)
        if len(discs) < 2:
            continue
        names = [discs[k] for k in sorted(discs)]
        sheet = os.path.join(folder, DISC.sub("", os.path.splitext(names[0])[0]).strip() + ".m3u")
        old = [line for line in _lines(sheet) if line.strip()]
        if old == names or any(line not in names for line in old if os.path.exists(os.path.join(folder, line))):
            continue                            # somebody's own list
        _write(sheet, "".join(n + "\n" for n in names))
        made.append(sheet)
    return made
