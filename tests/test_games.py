#!/usr/bin/env python3
"""Tests for what happens to downloaded games: unpacking, finding the console, moving.

No screen and no network. The games are made up here.
"""

import base64
import gzip
import io
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.dont_write_bytecode = True
import archive  # noqa: E402
import games  # noqa: E402
import net  # noqa: E402

FAILS = []
GBA = b"homebrew gba" * 40
SEVEN = """N3q8ryccAASxHo5prAAAAAAAAAAiAAAAAAAAAEpIgULgAegAHl0ANBvJ8upohw8cJ+n4tzgPhCjwFkKU1LTNHy+RJjYAAAAAgTMHrg/QaX28nz9HQQWHhqNX
Ub9+CmDWA5JL3yI6UWQr+UnCfWac4nEfDNcZ/Erm+nO+x25FHC9CsMLYE/3K8mVKE7N1gJ5T3l973qdiwRFcndf4uzSA0G+T/UDw4ensGr6sO17CrWYzOO/SaLwPPnsr
U8NwV1BubudcNghZoMcnhVgAFwYmAQmAhgAHCwEAASMDAQEFXQAQAAAMgOoKASFFAqAAAA=="""
NAMES_LOCKED = """N3q8ryccAARLNmVr4AAAAAAAAAA+AAAAAAAAAMXri0v1dRIp1bnMwXkVE5+4gv5CZIQOgh/Twzbd0uC+ZBtJTo/WYQAPFwY1v836szZCzWS3gRBYVM38
hbU6bM5OHxA9DxAsHDlThS9hJdZM2SXQd7uwEe1zMTL2EFK5wrOZ2d2fWNHcklSDMjrc9rfufDbepyEH9RRJi5iIcRf8w8GMTStFERxZfK0CLyTzSeznWgvqmfRRzz/R
QwKsLmMqNQQ3eyihugTS3x9vPqc6ORoTaTSLWsGdL2rEn6FH6c3qSZeHjHCXdo2oJKY/RAnBHwpQMZnWL01hN3B6EvUwiqQf3xcGMAEJgLAABwsBAAIkBvEHARJTD+nr
qbsrl/81pvKxCMOROLIjAwEBBV0AEAAAAQAMgKWBCgoBTQsK0wAA"""
LOCKED = """N3q8ryccAARsRo4E1gAAAAAAAAAiAAAAAAAAANQaZViZf6T1c1XWURv8fIGQ8wj3O3u4NovhKbtPvZEoXKpTB0LR76Tn40/1nd5JRyj29nsAAIEzB64P0QDU
PKCKabDjxAD69FhUvhSS8Y8IDHnZ2WiOmeMW+odRp66+kxDpvcjpX5C2N0SWXlUX/aHB3GOGffrkya4lu7t+7HygrXDM83psBJRWVAEajhEUJIx4ct97N0PnmW/+hN87
fV6FkXEkOYeRLnNB/YJgWv3i/fhCrc8xSt6MjENg9uoBIzC0ayLbGH5e2qYfI3xEzF33iGtADFllfoAAFwYwAQmApgAHCwEAASMDAQEFXQAQAAAMgQoKAWv1IU0AAA=="""

# From libarchive's own tests
RAR = "UmFyIRoHAM+QcwAADQAAAAAAAACEUnQgkDIAFAAAABQAAAADQqLIvrd22j4UMAgApIEAAHRlc3QudHh0gAi3dto+t3baPnRlc3QgdGV4dCBkb2N1bWVudA0K"
RAR5 = """UmFyIRoHAQAzkrXlCgEFBgAFAQGAgAA4MAZjLAIDC50ABJ0ApIMCtEOglYAAAQ5oZWxsb3dvcmxkLnR4dAoDE34Oq1tW6Q4aaGVsbG8gbGliYXJjaGl2ZSB0ZXN0
IHN1aXRlIQodd1ZRAwUEAA=="""


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def says(action, *args):
    """What it complains about."""
    try:
        action(*args)
    except net.FetchError as exc:
        return str(exc)
    return ""


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def zipped(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files:
            zf.writestr(name, data)
    return path


def tree(folder):
    return sorted(os.path.relpath(os.path.join(base, f), folder) for base, _, files in os.walk(folder) for f in files)


def disc(system, raw=True, begin=b""):
    """The first sectors of a CD."""
    out = b""
    for n in range(17):
        body = (b"\1CD001\1\0" + system.ljust(32)) if n == 16 else begin if n == 0 else b""
        out += (b"\0" + b"\xff" * 10 + b"\0\0\2" + bytes([n]) + b"\2" + (bytes(8) if not begin else b"") if raw else b"") + body.ljust(2048, b"\0")
        if raw:
            out += bytes(2352 * (n + 1) - len(out))
    return out


def pbp(category):
    keys, value = b"CATEGORY\0\0\0\0", category.encode() + b"\0\0"
    sfo = b"\0PSF" + struct.pack("<IIII", 0x101, 36, 36 + len(keys), 1) + struct.pack("<HHIII", 0, 0x204, 3, 4, 0) + keys + value
    return b"\0PBP" + struct.pack("<II", 0x10000, 40) + bytes(28) + sfo


def recognizing(tmp):
    def first(name, head=b"", size=0):
        return (games.recognize(name, head, size) or [""])[0]
    for name, head, want in (
            ("a.bin", disc(b"PLAYSTATION"), "psx"), ("a.iso", disc(b"PLAYSTATION", False), "psx"), ("a.iso", disc(b"PSP GAME", False), "psp"),
            ("a.bin", disc(b"", True, b"SEGADISCSYSTEM"), "segacd"), ("a.bin", disc(b"", True, b"SEGA SEGASATURN "), "saturn"),
            ("track03.bin", disc(b"", True, b"SEGA SEGAKATANA "), "dreamcast"), ("EBOOT.PBP", pbp("ME"), "psx"), ("EBOOT.PBP", pbp("MG"), "psp"),
            ("a.bin", bytes(0x100) + b"SEGA MEGA DRIVE ", "megadrive"), ("a.bin", bytes(0x100) + b"SEGA 32X", "sega32x"),
            ("SCPH1001.BIN", b"", "bios"), ("gba_bios.bin", b"", "bios"), ("cart.p8.png", b"", "pico-8"), ("A.GBA", b"", "gba")):
        guess = games.recognize(name, head)
        check("%s is for %s" % (name, want), guess[0] == want and (games.sure(name, guess, head)), guess)
    check("a .bin that says nothing is not certain", not games.sure("a.bin", games.recognize("a.bin", bytes(5000), 9999999), bytes(5000)))
    check("nor a .chd of a CD", not games.sure("a.chd", games.recognize("a.chd", b"MComprHDCHT2"), b"MComprHDCHT2"))
    chd = b"MComprHD" + struct.pack(">II", 124, 5) + bytes(32) + struct.pack(">Q", 70000)
    path = write(tmp + "/x/gd.chd", chd.ljust(70000, b"\0") + b"CHGD")
    check("but one of a GD-ROM is", games.recognize(path, games.head(path)) == ["dreamcast"])
    check("a readme is not for the Mega Drive", not games.known("README.md") and games.known("Sonic.md"))
    for name in ("megadrive", "genesis", "gba"):
        os.makedirs(tmp + "/r/" + name)
    write(tmp + "/r/genesis/old.md")
    check("the folder that is in use comes first", games.folders(["megadrive", "genesis"], [tmp + "/r"], ".md") ==
          [tmp + "/r/genesis", tmp + "/r/megadrive"])


def unpacking(tmp):
    out = tmp + "/gba"
    os.makedirs(out)
    seven = write(tmp + "/ok.7z", base64.b64decode(SEVEN))
    check("7z: what is inside", archive.contents(seven) == [("Pok\u00e9mon Demo/Pok\u00e9mon Demo.gba", 480), ("Pok\u00e9mon Demo/readme.txt", 9)]
          or sorted(archive.contents(seven))[0][1] == 480, archive.contents(seven))
    done = archive.unpack(seven, out)
    check("7z: the game lands next to the others, without the leaflet", tree(out) == ["Pok\u00e9mon Demo.gba"] and read(done[0]) == GBA, tree(out))
    check("nothing is overwritten", isinstance(caught(archive.unpack, seven, out), archive.Clash))
    write(done[0], b"old")
    archive.unpack(seven, out, True)
    check("unless asked to", read(done[0]) == GBA and tree(out) == ["Pok\u00e9mon Demo.gba"])
    for name, data in (("names", NAMES_LOCKED), ("contents", LOCKED)):
        path = write(tmp + "/%s.7z" % name, base64.b64decode(data))
        check("7z with a password: " + name, "password" in says(archive.unpack, path, tmp + "/x"), says(archive.unpack, path, tmp + "/x"))
    raw = base64.b64decode(SEVEN)
    os.makedirs(tmp + "/x")
    for name, data in (("cut", raw[:150]), ("changed", raw[:60] + b"\xaa\xaa" + raw[62:]), ("empty", b""), ("nonsense", b"7z" * 500)):
        path = write(tmp + "/bad.7z", data)
        check("damaged 7z, %s: said, and nothing left behind" % name, says(archive.unpack, path, tmp + "/x") and tree(tmp + "/x") == [],
              tree(tmp + "/x"))
    for name, data, text in (("rar", RAR, b"test text document\r\n"), ("rar5", RAR5, b"hello libarchive test suite!\n")):
        inside = list(archive._walk(write(tmp + "/a.rar", base64.b64decode(data))))
        got = [b"".join(b) for _, _, b in archive._walk(tmp + "/a.rar")]
        check(name, len(inside) == 1 and got == [text], got)
    check("parts are explained", "parts" in says(archive.contents, write(tmp + "/a.part1.rar")) and "parts" in says(archive.contents, write(tmp + "/a.7z.001")))

    evil = zipped(tmp + "/evil.zip", [("../../evil.gb", b"1"), ("/etc/other.gb", b"2"), ("..\\..\\third.gb", b"3"), ("__MACOSX/._a.gb", b"4")])
    archive.unpack(evil, tmp + "/deep/er/gb") if os.makedirs(tmp + "/deep/er/gb") is None else None
    check("names cannot leave the folder", all(f.startswith("er/gb/") for f in tree(tmp + "/deep")) and len(tree(tmp + "/deep")) == 3
          and not os.path.exists(tmp + "/evil.gb"), tree(tmp + "/deep"))
    bomb = zipped(tmp + "/two.zip", [("a/one.gb", b"1"), ("b/one.gb", b"2")])
    os.makedirs(tmp + "/two")
    archive.unpack(bomb, tmp + "/two")
    check("games of the same name stay apart", tree(tmp + "/two") == ["two/a/one.gb", "two/b/one.gb"], tree(tmp + "/two"))
    os.makedirs(tmp + "/dc")
    archive.unpack(zipped(tmp + "/Racer.zip", [("disc.gdi", b"1"), ("track01.bin", b"2"), ("track02.raw", b"3")]), tmp + "/dc")
    check("tracks get a folder with the game's name", tree(tmp + "/dc") == ["Racer/disc.gdi", "Racer/track01.bin", "Racer/track02.raw"], tree(tmp + "/dc"))
    os.makedirs(tmp + "/one")
    archive.unpack(zipped(tmp + "/Great Game.zip", [("game.gba", GBA)]), tmp + "/one")
    check("game.gba gets the name of the zip", tree(tmp + "/one") == ["Great Game.gba"], tree(tmp + "/one"))

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("pack/a.nes", b"1"), ("pack/b.nes", b"22")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("pack/c.nes")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tf.addfile(link)
    os.makedirs(tmp + "/nes")
    archive.unpack(write(tmp + "/pack.tar.gz", buf.getvalue()), tmp + "/nes")
    check("tar.gz, without its links", tree(tmp + "/nes") == ["a.nes", "b.nes"], tree(tmp + "/nes"))
    os.makedirs(tmp + "/gz")
    archive.unpack(write(tmp + "/solo.gba.gz", gzip.compress(GBA)), tmp + "/gz")
    check("gz", tree(tmp + "/gz") == ["solo.gba"] and read(tmp + "/gz/solo.gba") == GBA, tree(tmp + "/gz"))
    check("damaged gz", "damaged" in says(archive.unpack, write(tmp + "/bad.gba.gz", gzip.compress(GBA)[:30]), tmp + "/gz"))
    keep, net.KEEP_FREE = net.KEEP_FREE, 1 << 60
    check("a full card is noticed before anything is written", "space" in says(archive.unpack, seven, tmp + "/two"))
    net.KEEP_FREE = keep
    check("cancel leaves nothing", isinstance(caught(archive.unpack, seven, tmp + "/two", False, lambda *a: None, lambda: True), net.Cancelled)
          and len(tree(tmp + "/two")) == 2)
    big = zipped(tmp + "/disc.zip", [("cover.jpg", b"1"), ("Game.cue", b'FILE "Game.bin" BINARY'), ("Game.bin", disc(b"PLAYSTATION"))])
    check("looks into a packed disc", games.recognize("Game.bin", archive.head(big, 2)) == ["psx"])

    check("no helper is left running", not subprocess.run(["pgrep", "-P", str(os.getpid()), "unpackhost"], stdout=subprocess.PIPE).stdout)


def caught(action, *args):
    try:
        action(*args)
    except Exception as exc:
        return exc


def moving(tmp):
    psx, other = tmp + "/roms/psx", tmp + "/roms/psp"
    os.makedirs(other)
    cue = write(psx + "/Game.cue", b'FILE "Game (Track 1).bin" BINARY\nFILE "Game (Track 2).bin" BINARY\n')
    for name in ("Game (Track 1).bin", "Game (Track 2).bin", "Game.srm", "Game.state1", "Game 2.srm", "Game 2.chd", "gamelist.xml"):
        write(psx + "/" + name)
    check("one entry for each game", games.listing(psx) == [("Game 2.chd", False), ("Game.cue", False)], games.listing(psx))
    new = games.move(cue, other)
    check("tracks and saved games move along", tree(other) == ["Game (Track 1).bin", "Game (Track 2).bin", "Game.cue", "Game.srm", "Game.state1"]
          and tree(psx) == ["Game 2.chd", "Game 2.srm", "gamelist.xml"], (tree(other), tree(psx)))
    write(psx + "/Game.srm")
    check("never over another file", "already" in says(games.move, new, psx) and len(tree(other)) == 5)
    write(other + "/All.m3u", b"Game.cue\n")
    new = games.rename(new, "Better: Name")
    check("a new name, also for saves and in playlists", tree(other) ==
          ["All.m3u", "Better_ Name.cue", "Better_ Name.srm", "Better_ Name.state1", "Game (Track 1).bin", "Game (Track 2).bin"]
          and read(other + "/All.m3u") == b"Better_ Name.cue\n", tree(other))
    write(other + "/Taken.cue")
    check("but not one that is taken", "already" in says(games.rename, new, "Taken"))
    games.remove(games.belongs(new))
    check("deleting takes what belongs to it, and no more", tree(other) == ["All.m3u", "Taken.cue"], tree(other))

    discs = tmp + "/discs"
    paths = [write(discs + "/Quest (Disc %d).chd" % n) for n in (2, 1)]
    made = games.finish(paths)
    check("a playlist for several discs", [os.path.basename(m) for m in made] == ["Quest.m3u"] and
          read(made[0]) == b"Quest (Disc 1).chd\nQuest (Disc 2).chd\n", tree(discs))
    third = write(discs + "/Quest (Disc 3).chd")
    games.finish([third])
    check("a later disc joins it", read(made[0]).count(b"\n") == 3)
    moved = games.move(made[0], other)
    check("the playlist moves with its discs", tree(discs) == [] and os.path.exists(moved) and len(tree(other)) == 6, tree(other))
    lone = write(discs + "/Solo.bin", disc(b"PLAYSTATION"))
    made = games.finish([lone])
    check("a .cue for a disc without one", [os.path.basename(m) for m in made] == ["Solo.cue"] and b"MODE2/2352" in read(made[0]) and
          games.named_in(made[0]) == [lone], made)
    check("only once", games.finish([lone]) == [] and games.finish([write(discs + "/cart.bin", b"abc")]) == [])


def main():
    for part in (recognizing, unpacking, moving):
        with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
            part(tmp)
    print("%d failed" % len(FAILS) if FAILS else "All passed")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    main()
