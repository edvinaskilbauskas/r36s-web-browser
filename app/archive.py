"""Compressed files: zip, 7z, rar, tar and gz.

Python reads zip and tar itself. 7z and rar go through unpackhost, which is locked
in: it only sees the open file, and hands names and contents back over a pipe.
Either way the names are made safe here, and nothing that exists is overwritten.
"""

import bz2
import gzip
import lzma
import os
import platform
import re
import shutil
import struct
import subprocess
import tarfile
import zipfile
import zlib

import games
import net
import ports

HERE = os.path.dirname(os.path.realpath(__file__))
SINGLE = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}
TAR = re.compile(r"\.(tar|tgz|tbz2?|txz|tar\.(gz|bz2|xz))$", re.I)
PARTS = re.compile(r"\.(part\d+\.rar|r\d\d|(7z|zip)\.\d{3}|z\d\d)$", re.I)
MOST = 20000                        # files
TEMPORARY = ".unpacking"


def command():
    path = os.path.join(HERE, "unpack", "unpackhost-" + platform.machine())
    return [path] if os.path.exists(path) else None


def is_one(name):
    name = name.lower()
    return name.endswith((".zip", ".7z", ".rar")) or bool(TAR.search(name) or PARTS.search(name)) or \
        os.path.splitext(name)[1] in SINGLE


def stem(name):
    """The name without its last extensions."""
    return PARTS.sub("", TAR.sub("", name)) if TAR.search(name) or PARTS.search(name) else os.path.splitext(name)[0]


def _host(path, *args):
    """What unpackhost says: (name, size, contents) for each file."""
    if not command():
        raise net.FetchError("This copy of the browser cannot open .7z and .rar files.")
    with open(path, "rb") as fh:
        proc = subprocess.Popen(command() + list(args), stdin=fh, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd="/")
    out, state = proc.stdout, {"kind": b""}

    def exactly(count):
        data = out.read(count)
        if len(data) != count:
            raise net.FetchError("The file is damaged, or needs more memory than there is.")
        return data

    def following():
        state["kind"] = exactly(1)
        if state["kind"] == b"E":
            raise net.FetchError(_reason(exactly(min(4096, struct.unpack("=I", exactly(4))[0])).decode("utf-8", "replace")))
        return state["kind"]

    def contents():
        while state["kind"] == b"D":
            count = struct.unpack("=I", exactly(4))[0]
            if count > 64 << 20:
                raise net.FetchError("The file is damaged.")
            data = exactly(count)
            yield data
            following()
    try:
        following()
        while state["kind"] == b"F":
            size, length = struct.unpack("=qI", exactly(12))
            if length > 65536:
                raise net.FetchError("The file is damaged.")
            name = exactly(length).decode("utf-8", "replace")
            following()
            blocks = contents()
            yield name, max(0, size), blocks
            for _ in blocks:                    # what nobody wanted
                pass
        if state["kind"] != b"Z":
            raise net.FetchError("The file is damaged.")
    finally:
        out.close()
        proc.kill()
        proc.wait()


def _reason(text):
    print("unpackhost:", text)
    if "encrypt" in text.lower() or "passphrase" in text.lower():
        return "It is protected with a password."
    if "unsupported" in text.lower() or "not supported" in text.lower():
        return "It is packed in a way that this browser cannot open."
    return "The file is damaged or incomplete."


def _blocks(fh):
    return iter(lambda: fh.read(net.CHUNK), b"")


def _walk(path, one=None):
    """(name, size, contents) of every file, or only of the one with this number."""
    low = path.lower()
    if PARTS.search(low):
        raise net.FetchError("This is one of several parts. Join and unpack them on a computer.")
    if low.endswith((".7z", ".rar")):
        for item in _host(path, *(("all",) if one is None else ("one", str(one)))):
            yield item
    elif TAR.search(low):
        n = 0
        with tarfile.open(path, "r|*") as tf:
            for m in tf:
                if m.isreg():
                    if one is None or n == one:
                        yield m.name, m.size, _blocks(tf.extractfile(m))
                    n += 1
    elif low.endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            for m in members if one is None else members[one:one + 1]:
                if m.flag_bits & 1:
                    raise net.FetchError("It is protected with a password.")
                with zf.open(m) as fh:
                    yield m.filename, m.file_size, _blocks(fh)
    else:
        opener = SINGLE[os.path.splitext(low)[1]]
        with opener(path, "rb") as fh:
            yield os.path.basename(stem(path)), 0, _blocks(fh)


TROUBLE = (zipfile.BadZipFile, tarfile.TarError, zlib.error, lzma.LZMAError, EOFError, NotImplementedError, RuntimeError, struct.error)


def _explained(exc):
    if isinstance(exc, NotImplementedError):
        return net.FetchError("It is packed in a way that this browser cannot open.")
    return net.FetchError("The file is damaged or incomplete.")


def contents(path, cancelled=lambda: False):
    """[(name, size)] of the files inside, in the order that _walk has them."""
    low, out = path.lower(), []
    try:
        if low.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                return [(m.filename, m.file_size) for m in zf.infolist() if not m.is_dir()]
        for name, size, _ in _host(path, "list") if low.endswith((".7z", ".rar")) and not PARTS.search(low) else _walk(path):
            out.append((name, size))
            if cancelled():
                raise net.Cancelled()
            if len(out) > MOST:
                raise net.FetchError("There are too many files in it.")
        return out
    except TROUBLE as exc:
        raise _explained(exc)
    except OSError as exc:
        if exc.errno is None:                   # gzip and bz2 say it this way
            raise _explained(exc)
        raise


def head(path, number):
    """How one of the files inside begins."""
    out, walk = b"", _walk(path, number)
    try:
        for _, _, blocks in walk:
            for block in blocks:
                out += block
                if len(out) >= games.HEAD:
                    return out[:games.HEAD]
            break
    except TROUBLE + (net.FetchError, OSError):
        pass                                    # it will be said when unpacking
    finally:
        walk.close()
    return out


def junk(name):
    parts = name.replace("\\", "/").split("/")
    return "__MACOSX" in parts or parts[-1].lower() in games.SYSTEM or parts[-1].startswith("._")


def plan(names, title):
    """Where each file goes, below the console's folder; None for what is left out.

    Games end up next to the other games. A folder is kept, or made, where names
    would mean nothing outside of it (track01.bin), or where it is a whole program.
    """
    parts = [None if junk(n) else [net.safe_name(p) for p in n.replace("\\", "/").split("/") if p not in ("", ".", "..")] for n in names]
    parts = [p or None for p in parts]
    if any(p and games.known(p[-1]) for p in parts):
        parts = [None if p and (games.ext(p[-1]) in games.LEAFLETS or games.README.match(p[-1])) else p for p in parts]
    real = [p for p in parts if p]
    if not real:
        return parts
    while all(len(p) > 1 for p in real) and len({p[0] for p in real}) == 1:     # a folder around everything
        real = [p[1:] for p in real]
        parts = [p and p[1:] for p in parts]
    lonely = re.compile(r"(track|disc|disk|image|eboot|game|cd)?[\s_-]*\d*\.\w+$", re.I)
    simple = all(games.known(p[-1]) or games.ext(p[-1]) == ".sub" or games.KEPT.search(p[-1]) for p in real)
    flat = {p[-1].lower() for p in real}
    if simple and len(flat) == len(real) and not any(lonely.match(p[-1]) or games.ext(p[-1]) == ".gdi" for p in real):
        return [p and p[-1:] for p in parts]
    if len(real) == 1 and simple:               # game.gba: better the name of the archive
        return [p and [net.safe_name(title + os.path.splitext(p[-1])[1])] for p in parts]
    return [p and [net.safe_name(title)] + p for p in parts]


def unpack(path, folder, replace=False, progress=lambda got, total: None, cancelled=lambda: False, how="games"):
    """Unpack into a games folder. All or nothing: it is put together out of sight first.

    how: "port" for one that goes into the ports folder, "files" to keep names and folders as they are. Returns the files, the most important first. Raises Clash if some exist already.
    """
    inside = contents(path, cancelled)
    names = [n for n, _ in inside]
    places = ports.plan(names) if how == "port" else ports.as_is(names) if how == "files" else plan(names, stem(os.path.basename(path)))
    wanted = [p for p in places if p]
    if not wanted:
        raise net.FetchError("There is nothing in it.")
    if not replace:
        there = [p[-1] for p in wanted if os.path.exists(os.path.join(folder, *p))]
        if there:
            raise Clash(there)
    need, got = sum(s for (_, s), p in zip(inside, places) if p), 0
    free = shutil.disk_usage(folder).free
    if need > free - net.KEEP_FREE:
        raise net.FetchError("Not enough free space to unpack: needs %s, the card has %s." % (net.human(need), net.human(free)))
    work = os.path.join(folder, TEMPORARY)
    games.remove([work])
    written = []
    try:
        for (name, size, blocks), place in zip(_walk(path), places):
            if not place:
                continue
            target = os.path.join(work, *place)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "xb") as dst:
                for block in blocks:
                    if cancelled():
                        raise net.Cancelled()
                    dst.write(block)
                    before, got = got, got + len(block)
                    if got // (32 << 20) != before // (32 << 20) and shutil.disk_usage(folder).free < net.KEEP_FREE:
                        raise net.FetchError("The SD card is nearly full.")     # some lie about their size
                    progress(got, need)
                dst.flush()
                os.fsync(dst.fileno())
            written.append(place)
        if len(written) != len(wanted):
            raise net.FetchError("The file is damaged or incomplete.")
        for place in written:
            target = os.path.join(folder, *place)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.replace(os.path.join(work, *place), target)
            if how != "games":
                ports.runnable(target)
        if how != "games" and path.lower().endswith(".zip"):        # folders that somebody has to put files in
            with zipfile.ZipFile(path) as zf:
                empty = [m.filename for m in zf.infolist() if m.is_dir()][:2000]
            for place in ports.folders(empty, names, how):
                os.makedirs(os.path.join(folder, *place), exist_ok=True)
    except TROUBLE as exc:
        raise _explained(exc)
    except OSError as exc:
        if exc.errno is None:
            raise _explained(exc)
        raise
    finally:
        games.remove([work])
    out = [os.path.join(folder, *p) for p in written]
    if how == "port":
        return sorted(out, key=lambda p: (os.path.dirname(p) != folder, not p.lower().endswith(".sh")))
    rank = {".m3u": 0, ".cue": 1, ".gdi": 1, ".ccd": 1, ".mds": 1}
    return sorted(out, key=lambda p: (rank.get(games.ext(p), 2 if games.known(p) else 3)))


class Clash(net.FetchError):
    def __init__(self, names):
        net.FetchError.__init__(self, "%s is there already." % names[0])
        self.names = names
