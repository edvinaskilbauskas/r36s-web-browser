#!/usr/bin/env python3
"""The page for the phone: files that come, also over a bad connection, and saved games that go and come back.

Run: python3 tests/test_phone.py
"""

import http.client
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import urllib.parse
import zipfile

TMP = tempfile.mkdtemp(prefix="browser-phone-")
ROMS = os.path.join(TMP, "roms")
for d in ("gb", "gba", "nes", "psx", "psp", "nds", "arcade", "ports", "bios/dc"):
    os.makedirs(os.path.join(ROMS, d))
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=os.path.join(TMP, "data.json"))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import browser  # noqa: E402
import net  # noqa: E402
import phone  # noqa: E402
import saves  # noqa: E402
import test_games  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS = []


def check(name, ok, got=""):
    print("%-62s %s" % (name, "ok" if ok else "FAILED  %r" % (got,)))
    if not ok:
        FAILS.append(name)


def write(rel, data=b"x"):
    path = os.path.join(ROMS, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def read(rel):
    try:
        with open(os.path.join(ROMS, *rel.split("/")), "rb") as fh:
            return fh.read()
    except OSError:
        return None


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in files:
            zf.writestr(name, data)
    return out.getvalue()


class Phone:
    """What the page in the phone does."""

    def __init__(self, box):
        self.box, self.count = box, 0
        self.word = urllib.parse.urlsplit(box.url).path

    def ask(self, what, method="GET", body=None, **headers):
        conn = http.client.HTTPConnection(self.box.host, timeout=10)
        try:
            conn.request(method, self.word + what, body, headers)
            resp = conn.getresponse()
            self.headers = resp.headers
            return resp.status, resp.read()
        finally:
            conn.close()

    def json(self, *args, **more):
        return json.loads(self.ask(*args, **more)[1].decode("utf-8"))

    def piece(self, key, name, size, at, data, left=0):
        return self.json("/file?" + urllib.parse.urlencode({"id": key, "name": name, "size": size, "at": at, "left": left}), method="POST", body=data)

    def send(self, name, data, left=0):
        self.count += 1
        return self.piece("f%d" % self.count, name, len(data), 0, data, left)


def transfer():
    inbox = os.path.join(ROMS, "downloads")
    write("downloads/.phone-7.part")
    box = phone.Mailbox("127.0.0.1", inbox, [ROMS])
    me = Phone(box)
    try:
        check("leftovers of a power cut go", os.listdir(inbox) == [])
        status, page = me.ask("")
        policy = me.headers["Content-Security-Policy"]
        nonce = policy.split("'nonce-")[1].split("'")[0]
        check("the page, and only its own script", status == 200 and box.seen and b'<script nonce="%s">' % nonce.encode() in page
              and "script-src 'nonce-" in policy and b"NONCE" not in page and b"BASE/" not in page, policy)
        check("nothing without the word", [Phone.ask(me, w)[0] for w in ("x", "x/state")] == [404, 404] and me.ask("/state", Host="evil.test")[0] == 404
              and me.ask("/nothing")[0] == 404)
        said = me.send("../../Ev\u0105l:game.gb", b"GB" * 1000)
        check("a file comes, under a safe name", said == {"got": 2000, "state": "here"} and read("downloads/Ev\u0105l_game.gb") == b"GB" * 1000, (said, os.listdir(inbox)))
        me.send("Ev\u0105l:game.gb", b"other")
        check("nothing is replaced", read("downloads/Ev\u0105l_game (2).gb") == b"other" and len(read("downloads/Ev\u0105l_game.gb")) == 2000)
        check("an empty file", me.send("empty.txt", b"")["state"] == "here" and read("downloads/empty.txt") == b"")

        data = os.urandom(700000)
        said = me.piece("big", "big.gba", len(data), 0, data[:300000], 3)
        check("in pieces", said == {"got": 300000, "state": "coming"} and not os.path.exists(inbox + "/big.gba") and box.coming() and not box.calm(), said)
        # The connection breaks in the middle of a piece...
        path = me.word + "/file?id=big&name=big.gba&size=700000&at=300000"
        lost = socket.create_connection(("127.0.0.1", box.server.server_address[1]))
        lost.sendall(("POST %s HTTP/1.1\r\nHost: %s\r\nContent-Length: 400000\r\n\r\n" % (path, box.host)).encode() + data[300000:400000])
        until = time.time() + 10 * SLOW
        while me.json("/state")["rows"][-1]["got"] < 400000 and time.time() < until:
            time.sleep(0.02)
        check("what came before a break counts", me.json("/state")["rows"][-1]["got"] == 400000)
        said = me.piece("big", "big.gba", len(data), 300000, data[300000:])
        check("the phone hears where to go on", said["got"] == 400000 and said["state"] == "coming", said)
        said = me.piece("big", "big.gba", len(data), 400000, data[400000:])     # while the old one still hangs
        try:
            lost.sendall(b"Z" * 300000)
        except OSError:
            pass
        lost.close()
        time.sleep(0.1)
        check("and goes on there", said == {"got": 700000, "state": "here"} and read("downloads/big.gba") == data, said)
        check("all is here", box.calm() and not [n for n in os.listdir(inbox) if n.startswith(".")], os.listdir(inbox))

        me.piece("no", "no.gb", 1000, 0, b"1" * 500)
        me.ask("/drop?id=no", method="POST")
        check("cancelled", box.rows[-1].state == "bad" and not [n for n in os.listdir(inbox) if n.startswith(".")] and me.piece("no", "no.gb", 1000, 500, b"1" * 500)["state"] == "bad")
        real, phone.shutil.disk_usage = shutil.disk_usage, lambda path: shutil._ntuple_diskusage(10, 10, net.KEEP_FREE + 100)
        try:
            check("a full card is said before it is full", "Not enough free space" in me.send("large.gb", b"1" * 200000)["error"] and me.send("small.gb", b"1" * 99)["state"] == "here")
        finally:
            shutil.disk_usage = real
        check("nonsense is refused", all("error" in me.piece(*a) for a in (("a/b", "x", 1, 0, b"1"), ("ok", "x", 1, 0, b"12"), ("ok", "x", -5, 0, b""), ("ok", "x", 5, 6, b""))))
        me.piece("half", "half.gb", 1000, 0, b"1" * 500)
    finally:
        box.close()
    check("closing takes away what is not complete", not [n for n in os.listdir(inbox) if n.startswith(".")])
    shutil.rmtree(inbox)


def saved():
    for rel in ("gb/Tetris.gb", "gba/Quest.gba", "gba/hacks/Quest 2.gba", "nes/Mario.nes", "nds/Pets.nds", "psx/Disc.chd", "ports/game/file.sav", "gb/Tetris.cht", "psp/Race.iso"):
        write(rel)
    kept = {"gb/Tetris.srm": b"tetris", "gb/Tetris.state1": b"state", "gb/Tetris.state.auto.png": b"png", "gba/hacks/Quest 2.srm": b"two", "nds/backup/Pets.dsv": b"pets",
            "psx/Disc_1.mcd": b"card", "psx/savestates/SLUS-1_0.sav": b"ps", "psp/ppsspp/PSP/SAVEDATA/ULUS1DATA/DATA.BIN": b"race", "psp/ppsspp/PSP/SAVEDATA/ULUS1DATA/PARAM.SFO": b"sfo",
            "bios/dc/vmu_save_A1.bin": b"vmu"}
    for rel, data in kept.items():
        write(rel, data)
    write("psp/ppsspp/PSP/SYSTEM/ppsspp.ini")
    write("bios/gba_bios.bin")
    write("gb/shot.png", b"\x89PNG")
    box = phone.Mailbox("127.0.0.1", os.path.join(ROMS, "downloads"), [ROMS])
    me = Phone(box)
    try:
        listed = me.json("/saves")
        check("all saves are found, and nothing else", sorted(f[0] for f in saves.find([ROMS])) == sorted(kept) and listed["files"] == len(kept), [f[0] for f in saves.find([ROMS])])
        check("listed by game", [g["key"] for g in listed["games"]] == ["dreamcast/Memory cards", "gb/Tetris", "gba/Quest 2", "nds/Pets", "psp/ULUS1DATA", "psx/Disc_1", "psx/SLUS-1_0"]
              and listed["games"][1]["words"].startswith("gb: save and 2 states"), listed["games"])
        everything = me.ask("/saves.zip")[1]
        with zipfile.ZipFile(io.BytesIO(everything)) as zf:
            check("a zip with all of them", zf.testzip() is None and {n: zf.read(n) for n in zf.namelist()} == kept and ".zip" in me.headers["Content-Disposition"])
        one = me.ask("/saves.zip?game=" + urllib.parse.quote("gb/Tetris"))[1]
        check("or of one game", len(zipfile.ZipFile(io.BytesIO(one)).namelist()) == 3 and me.ask("/saves.zip?game=gb/No")[0] == 404)
        shots = me.json("/pictures")
        n = next(p["n"] for p in shots if p["name"] == "shot.png")
        check("screenshots", me.ask("/picture?n=%d" % n) == (200, b"\x89PNG") and me.headers["Content-Type"] == "image/png" and [me.ask("/picture?n=" + w)[0] for w in ("99", "-1", "x")] == [404] * 3)
        check("nothing else can be fetched", me.ask("/older?name=../../gb/Tetris.gb")[0] == 404)
    finally:
        box.close()

    # Back again
    back = write("downloads/back.zip", everything)
    items = saves.look(back, [ROMS])
    check("nothing to do if all is the same", items and not any(i.replaces() for i in items) and saves.put_back(back, items, [ROMS]) == (0, None))
    write("gb/Tetris.srm", b"newer")
    os.remove(ROMS + "/nds/backup/Pets.dsv")
    shutil.rmtree(ROMS + "/psp/ppsspp/PSP/SAVEDATA")
    items = saves.look(back, [ROMS])
    count, old = saves.put_back(back, items, [ROMS])
    check("they go back to where they were", count == 4 and all(read(rel) == data for rel, data in kept.items()), count)
    check("and the replaced one is kept", old and zipfile.ZipFile(old).read("gb/Tetris.srm") == b"newer" and saves.older([ROMS]) == [old], old)
    broken = bytearray(everything)
    broken[broken.index(b"gba/hacks/Quest 2.srm") + 43] ^= 0xFF
    damaged = write("downloads/damaged.zip", bytes(broken))
    write("gb/Tetris.srm", b"newest")
    write("gba/hacks/Quest 2.srm", b"mine")
    try:
        saves.put_back(damaged, saves.look(damaged, [ROMS]), [ROMS])
        said = None
    except net.FetchError as exc:
        said = exc
    check("a damaged zip changes nothing", said and read("gb/Tetris.srm") == b"newest" and read("gba/hacks/Quest 2.srm") == b"mine"
          and not [n for b, _, names in os.walk(ROMS) for n in names if n.endswith(".tmp")], said)

    def target(name, data=b"s"):
        items = saves.look(write("downloads/" + name, data), [ROMS])
        return items and [i.target and os.path.relpath(i.target, ROMS) for i in items]
    check("a single one finds its game", target("quest.srm") == ["gba/quest.srm"] and target("Nobody.srm") == [None] and target("Pets.dsv") == ["nds/backup/Pets.dsv"])
    check("one from another emulator gets the right ending", target("Mario.sav") == ["nes/Mario.srm"] and target("Race.sav") == ["psp/Race.sav"], target("Mario.sav"))
    check("a folder around everything", target("mac.zip", zipped([("My saves/gb/Tetris.srm", b"1"), ("__MACOSX/gb/._Tetris.srm", b"1")])) == ["gb/Tetris.srm"])
    bad = [[("gb/Tetris.srm", b"1"), (n, b"1")] for n in ("ports/webbrowser/browser.py", "ports/x/a.sav", "../x.srm", "gb/../../x.srm", "/gb/a.srm", "gb/new.gb", "bios/gba_bios.bin", "gb\\..\\a.srm",
                                                         "psp/ppsspp/PSP/SAVEDATA/x/run.sh", "psp/ppsspp/PSP/SYSTEM/ppsspp.ini", "gb/.hidden.srm")]
    check("only saves are ever put back", [target("bad.zip", zipped(b)) for b in bad] == [None] * len(bad), [target("bad.zip", zipped(b)) for b in bad])
    shutil.rmtree(ROMS + "/downloads")


def console():
    """The whole way, with the browser on an invisible screen."""
    app = browser.Browser(True)
    app.data["placing"], app.data["pointer"], app.toast = True, False, ("", 0)
    app.go("about:home")
    own, real_box, real_menu, asked = phone.own_address, phone.Mailbox, app.menu, []
    phone.own_address = lambda: "127.0.0.1"

    def run(files, answers=(), text=None):
        """Send these, and close once all of them are seen to. Returns what the phone is told about each."""
        boxes, answers, until = [], list(answers), time.time() + 20 * SLOW
        del asked[:]

        def mailbox(*args):
            boxes.append(real_box(*args))
            me = Phone(boxes[0])
            for n, (name, data) in enumerate(files):
                me.send(name, data, len(files) - n - 1)
            if text:
                me.ask("", "POST", urllib.parse.urlencode({"text": text}))
            return boxes[0]

        def menu(title, options, note="", start=0, signs=()):
            asked.append((title, options, note))
            return answers.pop(0) if answers else None
        poll = app.events

        def events(wait=30):
            if boxes and all(r.state in ("good", "bad") for r in boxes[0].rows) and not app.working or time.time() > until:
                return ["b"]
            return poll(5)
        phone.Mailbox, app.menu, app.events = mailbox, menu, events
        try:
            app.from_phone()
        finally:
            phone.Mailbox, app.menu = real_box, real_menu
            del app.events
        return [(r.state, r.words) for r in boxes[0].rows]

    try:
        out = run([("New.gb", b"GB" * 99), ("photo.jpg", b"jpg")])
        check("a game goes into its folder", out == [("good", "In gb"), ("good", "In downloads")] and read("gb/New.gb") == b"GB" * 99 and not asked and app.new_games, (out, asked))
        check("the list of downloads knows", app.data["downloads"] == [ROMS + "/gb/New.gb", ROMS + "/downloads/photo.jpg"], app.data["downloads"])
        disc = test_games.disc(b"PLAYSTATION")
        out = run([("Race.srm", b"save"), ("Fight.bin", disc), ("Fight.cue", b'FILE "Fight.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'), ("Fight.srm", b"punch")])
        check("a disc, its .cue and its save belong together", sorted(n for n in os.listdir(ROMS + "/psx") if n.startswith("Fight")) == ["Fight.bin", "Fight.cue", "Fight.srm"]
              and out[1][0] == out[2][0] == out[3][0] == "good" and not asked, (out, asked, os.listdir(ROMS + "/psx")))
        out = run([("Pack.zip", zipped([("Hero.gba", test_games.GBA)])), ("Hero.sav", b"level 9")])
        check("a zip is unpacked, and its save follows", out == [("good", "Unpacked in gba"), ("good", "Put back as Hero.srm in gba")] and read("gba/Hero.srm") == b"level 9"
              and read("gba/Hero.gba") == test_games.GBA and not os.path.exists(ROMS + "/downloads/Pack.zip"), out)
        out = run([("Hero.sav", b"level 1")], [1])
        check("an older save is not replaced without a question", "changed" in out[0][1] and read("gba/Hero.srm") == b"level 9" and "Hero.srm is on the card" in asked[0][2], (out, asked))
        out = run([("Hero.sav", b"level 1")], [0])
        check("but with one", out[0][0] == "good" and not os.path.exists(ROMS + "/downloads/Hero.sav") and read("gba/Hero.srm") == b"level 1" and len(saves.older([ROMS])) == 2, out)
        out = run([("New.gb", b"another")], [0, 0])
        check("a game that is there already is asked about", asked and read("gb/New.gb") == b"GB" * 99 and out[0][0] == "good", (out, asked))
        app.data["placing"] = False
        out = run([("Third.gb", b"3")], [0])
        check("asks each time if that is wanted", out == [("good", "In gb")] and asked[0][0] == "Third.gb", (out, asked))
        opened = []
        app.open_text = opened.append
        run([], text="example.org")
        check("an address opens", opened == ["example.org"], opened)
    finally:
        phone.own_address = own


if __name__ == "__main__":
    try:
        transfer()
        saved()
        console()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    sys.exit(1 if FAILS else 0)
