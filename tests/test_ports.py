#!/usr/bin/env python3
"""Installing ports: finding them in packed files, where their files go, what they need, and deleting them."""
import io
import json
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import time
import zipfile

TMP = os.path.realpath(tempfile.mkdtemp())
ROMS, MASTER = TMP + "/roms", TMP + "/PortMaster"
os.environ.update(SDL_VIDEODRIVER="offscreen", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json", BROWSER_PORTMASTER=MASTER)
for name in ("gba", "ports", "downloads"):
    os.makedirs(ROMS + "/" + name)
os.makedirs(MASTER + "/libs")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import archive
import browser
import net
import ports

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))
SCRIPT = '#!/bin/bash\n# PORTMASTER: %s.zip, x.sh\nsource $controlfolder/control.txt\nGAMEDIR=/$directory/ports/%s\n'


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


def told(rtr=True, **attr):
    return json.dumps({"version": 4, "attr": dict(attr, rtr=rtr)})


def files(folder, **attr):
    return [("Fine Game.sh", SCRIPT % (folder, folder)), (folder + "/port.json", told(**attr)), (folder + "/run.aarch64", b"\x7fELF123"), (folder + "/conf/.hidden", "1")]


def zipped(name, items, around="", empty=()):
    path = ROMS + "/downloads/" + name
    with zipfile.ZipFile(path, "w") as zf:
        for folder in empty:
            zf.writestr(zipfile.ZipInfo(around + folder + "/"), "")
        for inner, data in items:
            zf.writestr(around + inner, data)
    return path


def tree(folder):
    return sorted(os.path.relpath(os.path.join(base, f), folder) for base, _, names in os.walk(folder) for f in names)


def caught(f, *args, **more):
    try:
        f(*args, **more)
    except net.FetchError as exc:
        return str(exc)
    return None


def finding():
    f = ports.find
    check("a port at the top", f(["Quake.sh", "quake/port.json", "quake/a/b"]) == ((), ["Quake.sh"], ["quake"]))
    check("a port in folders", f(["x-main/README.md", "x-main/roms/ports/Quake.sh", "x-main/roms/ports/quake/a"]) == (("x-main", "roms", "ports"), ["Quake.sh"], ["quake"]))
    check("scripts deeper in a port are its own", f(["A.sh", "a/tools/fix.sh", "a/tools/x/y"]) == ((), ["A.sh"], ["a"]))
    check("games are no ports", f(["Game.gba", "readme.txt"]) is None and f(["only.sh"]) is None and f([]) is None)
    check("what a Mac adds does not count", f(["__MACOSX/A.sh", "__MACOSX/a/b", "Game.gba"]) is None)
    names = ["App-1.0/run.sh", "App-1.0/lib/x.jar"]
    check("a program for a computer is not taken for one", not ports.certain(f(names), names, b"#!/bin/sh\njava -jar lib/x.jar") and ports.certain(f(names), names, b"source $controlfolder/x"))
    check("leaflets go into its folder, what is not of it stays out", ports.plan(["r/A.sh", "r/a/x", "r/README.md", "other/y", "r/images/a.png", "r/a/._x"]) ==
          [["A.sh"], ["a", "x"], ["a", "README.md"], None, None, None])
    check("but nothing twice", ports.plan(["A.sh", "a/README.md", "README.md"]) == [["A.sh"], ["a", "README.md"], None])
    check("no way out of the folder", ports.plan(["../../A.sh", "../../a/../../../b", "a/c:d"]) == [["A.sh"], ["a", "b"], ["a", "c_d"]], ports.plan(["../../A.sh", "../../a/../../../b", "a/c:d"]))
    check("this browser is not replaced", "Updates" in (caught(ports.plan, ["ports/EddieKBrowser.sh", "ports/webbrowser/browser.py"]) or ""))
    check("nor is PortMaster", "installer" in (caught(ports.plan, ["PortMaster.sh", "PortMaster/control.txt"]) or ""))


def settle(app, until, seconds=10):
    end = time.time() + seconds * SLOW
    while time.time() < end and not until():
        app.events(5)
        app.collect()
        app.acted = 0
        app.ask_unpack()
        app.draw_page()
    return until()


def installing():
    there = ROMS + "/ports"
    app = browser.Browser(True)
    app.answers, app.questions = [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((i for i, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu = menu
    app.go("about:home")

    def settled(path, *answers):
        app.questions, app.answers = [], list(answers)
        app.data["downloads"].append(path)
        app.unpack_later(len(app.data["downloads"]) - 1)
        return app.questions

    path = zipped("fine.zip", files("finegame", runtime=["godot_9.squashfs"], inst="Put data.pak  in\nports/finegame/data."), "fine-main/", ["finegame/data"])
    asked = settled(path, "Install as a port")
    check("asks first, and says what a port is", asked[0][1][0] == "Install as a port" and "Fine Game" in asked[0][2] and "trust" in asked[0][2], asked[:1])
    check("the script and the folder are in ports", tree(there) == ["Fine Game.sh", "finegame/conf/.hidden", "finegame/port.json", "finegame/run.aarch64"], tree(there))
    check("and an empty folder too", os.path.isdir(there + "/finegame/data"))
    check("they can be started", all(os.stat(there + "/" + f).st_mode & stat.S_IXUSR for f in ("Fine Game.sh", "finegame/run.aarch64")))
    check("says what it needs", "godot_9" in asked[-1][2] and "Put data.pak in ports/finegame/data." in asked[-1][2], asked[-1])
    check("the packed file is gone, and the games menu will be told", not os.path.exists(path) and app.new_games and there + "/Fine Game.sh" in app.data["downloads"], app.data["downloads"])
    with open(MASTER + "/libs/godot_9.squashfs", "w"):
        pass
    check("a part that is there is not asked for", "godot" not in ports.needs(there + "/Fine Game.sh", there + "/finegame"))

    # once more, over what is there
    with open(there + "/finegame/save.dat", "w") as fh:
        fh.write("mine")
    path = zipped("fine2.zip", files("finegame"))
    asked = settled(path, "Install as a port")
    check("a second time it asks before it replaces", asked[1][0] == "Already there" and os.path.exists(path), asked)
    settled(path, "Install as a port", "Replace")
    check("saved games survive that", "finegame/save.dat" in tree(there) and not os.path.exists(path), tree(there))

    # files for it
    with zipfile.ZipFile(ROMS + "/downloads/data.zip", "w") as zf:
        zf.writestr("id1/pak0.pak", b"pak")
        zf.writestr("id1/config.cfg", b"x")
    settled(ROMS + "/downloads/data.zip", "Unpack in another", "Ports", "finegame/", "data/", "Here")
    check("other files can be unpacked into a port's folder, as they are", {"finegame/data/id1/pak0.pak", "finegame/data/id1/config.cfg"} <= set(tree(there)), tree(there))
    app.answers = ["Ports", "finegame/", None, "Here"]
    check("B goes one folder up", app.pick_folder("x.pak") == there)
    app.answers = ["Ports"]
    app.pick_folder("x")
    check("folders that are no ports are not offered", not any(o.startswith(("images", "webbrowser")) for o in app.questions[-1][1]), app.questions[-1])
    app.answers, app.questions = ["Save in"], []
    check("a script by itself is offered for ports", app.choose_dest("Download file?", "Tool.sh", "") == there, app.questions)

    # not certain
    path = zipped("App.zip", [("App/run.sh", "java"), ("App/lib/x.jar", "1")])
    asked = settled(path, "Something else", "Decide later")
    check("not certain: says so, and the usual choices remain", "may be" in asked[0][2] and len(asked) == 2 and os.path.exists(path), asked)
    os.remove(path)
    game = zipped("Game.zip", [("Game.gba", bytes(400))])
    asked = settled(game)
    check("a game is still a game", os.path.exists(ROMS + "/gba/Game.gba") or "port" not in str(asked[:1]), asked)

    # in the background, from a .tar.gz, never without a question
    path = ROMS + "/downloads/other.tar.gz"
    with tarfile.open(path, "w:gz") as tf:
        for name, data in (("Other.sh", SCRIPT % ("other", "other")), ("other/port.json", told(False, arch=["x86_64"])), ("other/x", "1")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data.encode()))
    app.questions, app.answers = [], []
    app.sort_downloads()
    check("sorting the downloads does not install ports by itself", os.path.exists(path) and not os.path.exists(there + "/Other.sh"), app.questions)
    app.questions, app.answers = [], ["Install as a port", "OK"]
    app.unasked.append(path)
    app.data["downloads"].append(path)
    done = settle(app, lambda: any(q[0] == "Installed" for q in app.questions))
    check("in the background: tells what is needed afterwards", done and "original game" in app.questions[-1][2] and "processor" in app.questions[-1][2] and
          os.path.exists(there + "/Other.sh"), app.questions)
    bad = zipped("evil.zip", [("EddieKBrowser.sh", "x"), ("webbrowser/browser.py", "x")])
    asked = settled(bad, "Install as a port")
    check("a file that would replace this browser is refused", "itself" in asked[-1][2] and os.path.exists(bad) and not os.path.exists(there + "/webbrowser"), asked)
    os.remove(bad)

    # the list, and deleting
    with open(there + "/Twin.sh", "w") as fh:
        fh.write(SCRIPT % ("other", "other"))
    with open(there + "/EddieKBrowser.sh", "w") as fh:
        fh.write("x")
    check("the list knows folders, and leaves this browser out", [(t, f and os.path.basename(f)) for t, _, f in ports.installed(there)] ==
          [("Fine Game", "finegame"), ("Other", "other"), ("Twin", "other")], ports.installed(there))
    app.questions, app.answers = [], ["Ports", "Other", "Delete", "Keep it"]
    app.browse_games()
    check("deleting asks first", os.path.exists(there + "/Other.sh") and "cannot be undone" in str(app.questions), app.questions)
    app.answers = ["Ports", "Other", "Delete", "Delete"]
    app.browse_games()
    check("a folder that another one uses stays", not os.path.exists(there + "/Other.sh") and os.path.exists(there + "/other/x"))
    app.answers = ["Ports", "Fine Game", "Delete", "Delete"]
    app.browse_games()
    check("otherwise it goes too, and nothing else", not os.path.exists(there + "/Fine Game.sh") and not os.path.exists(there + "/finegame") and
          sorted(os.listdir(there)) == ["EddieKBrowser.sh", "Twin.sh", "other"], os.listdir(there))
    for script in ("../../x", "..", "."):
        with open(there + "/Odd.sh", "w") as fh:
            fh.write("cd /roms/ports/%s\n" % script)
        check("a script that names %s owns no folder" % script, ports.belongings(there + "/Odd.sh", there) == [there + "/Odd.sh"], ports.belongings(there + "/Odd.sh", there))
    app.stop_painter()


if __name__ == "__main__":
    try:
        finding()
        installing()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    sys.stdout.flush()
    os._exit(1 if FAILS else 0)
