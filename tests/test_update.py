#!/usr/bin/env python3
"""Online updates, against a made-up GitHub and a made-up memory card.

Starts the real app on an invisible screen. Needs SDL2. Run: python3 tests/test_update.py
"""

import hashlib
import http.server
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TMP = tempfile.mkdtemp(prefix="browser-update-")
CARD = os.path.join(TMP, "card")
APP = os.path.join(CARD, "ports", "webbrowser")
SLOW = float(os.environ.get("SLOW", "1"))
FAILS = []
FILES = {}
RELEASE = {}


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = (json.dumps(RELEASE).encode() if RELEASE else None) if self.path == "/" else FILES.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")


httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d/" % httpd.server_address[1]
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=CARD, BROWSER_UPDATE_API=BASE)
os.environ.pop("BROWSER_DATA", None)


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def raises(kind, func, *args):
    try:
        func(*args)
    except kind:
        return True
    return False


def read(*path):
    with open(os.path.join(CARD, *path), encoding="utf-8") as fh:
        return fh.read().strip()


def version():
    return read("ports", "webbrowser", "VERSION")


def publish(number, extra=(), damage=False, small=False):
    """A release made from this source code, with some files changed."""
    files = {}
    for folder, _, names in os.walk(os.path.join(ROOT, "app")):
        for name in names:
            path = os.path.join(folder, name)
            inside = os.path.relpath(path, os.path.join(ROOT, "app"))
            if not inside.startswith((".", "data.json", "log.txt", "compiled.bin", "tube/")) and name != "EddieKBrowser.sh" \
                    and not (small and os.path.getsize(path) > 250000 and name != "browser.py"):
                with open(path, "rb") as fh:
                    files["ports/webbrowser/" + inside] = fh.read()
    files["ports/webbrowser/VERSION"] = number.encode()
    files["ports/webbrowser/new.txt"] = b"new in " + number.encode()
    files["ports/Web Browser.sh"] = files["tools/Web Browser.sh"] = b"#!/bin/bash\n# webbrowser " + number.encode()
    files.update(extra)
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", zipfile.ZIP_STORED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    FILES["/a.zip"] = blob.getvalue()
    FILES["/a.sum"] = hashlib.sha256(blob.getvalue()).hexdigest().encode() + b"  r36s-web-browser.zip\n"
    if damage:
        FILES["/a.zip"] = blob.getvalue()[:-1] + b"x"
    RELEASE.clear()
    RELEASE.update(tag_name="v" + number, body="- **Faster** pages\n", assets=[
        {"name": "r36s-web-browser.zip", "browser_download_url": BASE + "a.zip", "size": len(blob.getvalue())},
        {"name": "r36s-web-browser.zip.sha256", "browser_download_url": BASE + "a.sum"}])
    return files


def start(until, seconds=20):
    """Start the installed app like the launcher does, until something happens or it ends."""
    log = open(os.path.join(TMP, "log"), "w+")
    app = subprocess.Popen([sys.executable, "-B", os.path.join(APP, "start.py" if os.path.exists(os.path.join(APP, "start.py")) else "browser.py")], stdout=log, stderr=log)
    end = time.time() + seconds * SLOW
    while time.time() < end and app.poll() is None and not until():
        time.sleep(0.05)
    code = app.poll()
    if code is None:
        app.kill()
        app.wait()
    log.seek(0)
    return code, log.read()


def main():
    for name, data in publish("1.0.0").items():
        if name != "tools/Web Browser.sh":          # this user removed that one
            path = os.path.join(CARD, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
            if "host-" in name:
                os.chmod(path, 0o755)
    os.remove(os.path.join(APP, "new.txt"))
    os.makedirs(os.path.join(CARD, "tools"))
    settings = os.path.join(APP, "data.json")
    # Nothing looks for updates by itself here, except where it is meant to.
    with open(settings, "w") as fh:
        json.dump({"zoom": 22, "checked": int(time.time())}, fh)
    previous, waiting = os.path.join(APP, ".previous"), os.path.join(APP, ".update")

    sys.path.insert(0, APP)
    import update
    check("version order", update.newer("1.0.1") and update.newer("1.10.0") and not update.newer("1.0.0")
          and not update.newer("0.9.9") and not update.newer("junk") and not update.newer(""))

    def stage():
        update.stage(update.latest(), lambda got, total: None)

    publish("2.0.0", damage=True)
    check("damaged download is refused", raises(update.UpdateError, stage) and not os.path.exists(waiting))
    for name in ("ports/other/x", "ports/webbrowser/../../evil", "gb/x", "/etc/x", "ports/webbrowser/data.json"):
        publish("2.0.0", {name: b"x"})
        check("refuses to write " + name, raises(update.UpdateError, stage) and not os.path.exists(waiting))
    publish("2.0.0", {"ports/webbrowser/VERSION": b"3.0.0"})
    check("mislabelled release is refused", raises(update.UpdateError, stage))
    publish("2.0.0")
    RELEASE["assets"][0]["browser_download_url"] = "http://localhost:1/a.zip"
    check("other download places are refused", raises(update.UpdateError, update.latest))
    publish("2.0.0")
    RELEASE["assets"] = []
    check("release without files is refused", raises(update.UpdateError, update.latest))
    RELEASE.clear()
    try:
        update.latest()
        said = ""
    except update.UpdateError as exc:
        said = str(exc)
    check("no release yet is explained", "no published version" in said, said)
    check("nothing changed so far", version() == "1.0.0")

    publish("2.0.0")
    stage()
    check("staging leaves the running app alone", version() == "1.0.0" and not os.path.exists(os.path.join(APP, "new.txt")))
    # Until it has shown a page: stopped before that, it would count as not starting.
    code, log = start(lambda: version() == "2.0.0" and not os.path.exists(waiting) and not os.path.exists(previous)
                      and os.path.exists(os.path.join(CARD, "ports", "EddieKBrowser.sh")))      # it gets its new name right after
    check("update is put in place at the start", version() == "2.0.0" and os.path.exists(os.path.join(APP, "new.txt")), log)
    check("launcher is updated, a removed one stays away", "2.0.0" in read("ports", "Web Browser.sh")
          and "2.0.0" in read("ports", "EddieKBrowser.sh")
          and not os.listdir(os.path.join(CARD, "tools")))
    check("settings are kept", json.loads(read("ports", "webbrowser", "data.json"))["zoom"] == 22)
    check("helpers can still be started", all(os.access(os.path.join(APP, d, f), os.X_OK)
          for d in ("js", "render") for f in os.listdir(os.path.join(APP, d)) if "host-" in f))
    check("the old version is dropped once the new one runs", version() == "2.0.0" and not os.path.exists(previous))

    # Its new name: both launchers work until the console was restarted, then the old one goes.
    ports, really = os.path.join(CARD, "ports"), update._started
    names = lambda: sorted(n for n in os.listdir(ports) if n.endswith(".sh"))  # noqa: E731
    both = ["EddieKBrowser.sh", "Web Browser.sh"]
    os.environ["BROWSER_LAUNCHER"] = os.path.join(ports, both[0])
    check("the old launcher stays while the games menu lists it", not update.settle_name() and names() == both, names())
    update._started = lambda: "another"
    os.environ["BROWSER_LAUNCHER"] = os.path.join(ports, both[1])
    check("and while it is used", not update.settle_name() and names() == both, names())
    os.environ["BROWSER_LAUNCHER"] = os.path.join(ports, both[0])
    check("then only the new one is left", not update.settle_name() and names() == both[:1], names())
    update._started = really
    check("an update finds it", update._place("ports/Web Browser.sh") == os.path.join(ports, both[0])
          and update._place("tools/Web Browser.sh") is None)
    with open(os.path.join(ports, both[1]), "w") as fh:
        fh.write("someone else's\n")
    check("another program of that name is left alone", not update.settle_name() and names() == both)
    os.remove(os.path.join(ports, both[1]))
    del os.environ["BROWSER_LAUNCHER"]

    # A release that crashes: started once, then the next start goes back.
    crash = b"import update\nif __name__ == '__main__':\n    update.finish()\n1 / 0\n"
    publish("3.0.0", {"ports/webbrowser/browser.py": crash, "ports/webbrowser/only3.txt": b"3"})
    stage()
    code, log = start(lambda: False)
    check("a broken version fails", code == 1 and version() == "3.0.0" and "ZeroDivision" in log, (code, log))
    code, log = start(lambda: "restored" in open(os.path.join(TMP, "log")).read() and version() == "2.0.0", 8)
    check("then the previous one comes back", code is None and version() == "2.0.0", (code, log))
    check("without files of the broken one", not os.path.exists(os.path.join(APP, "only3.txt")))
    start(lambda: not os.path.exists(previous) and not os.path.exists(waiting))

    # Power cuts: stop after every single file operation, then start again.
    publish("4.0.0", small=True)
    real, real_sync, cuts = os.replace, os.fsync, 0
    os.fsync = lambda fd: None
    names = None
    while names is None or cuts < 2 * len(names) + 1:
        shutil.rmtree(previous, ignore_errors=True)
        shutil.rmtree(waiting, ignore_errors=True)
        if names is None:
            stage()
            names = json.loads(read("ports", "webbrowser", ".update", "ready.json"))
            shutil.copytree(APP, os.path.join(TMP, "staged"))
        else:
            shutil.rmtree(APP)
            shutil.copytree(os.path.join(TMP, "staged"), APP)
        left = [cuts]

        def cut(a, b):
            if left[0] == 0:
                raise KeyboardInterrupt
            left[0] -= 1
            real(a, b)
        os.replace = cut
        try:
            update._apply(names)
            check("power cut was simulated", False, cuts)
        except KeyboardInterrupt:
            pass
        os.replace = real
        update._apply(update._listing(waiting))
        with open(os.path.join(previous, "files", "ports", "webbrowser", "VERSION")) as fh:
            if version() != "4.0.0" or fh.read() != "2.0.0" or os.path.exists(waiting):
                check("survives a power cut", False, cuts)
                break
        cuts += 1
    else:
        check("survives a power cut at any of %d points" % cuts, True)
    os.fsync = real_sync
    shutil.rmtree(previous)

    # The same through the app's own menus.
    os.remove(settings)
    if os.path.exists(settings + ".bak"):
        os.remove(settings + ".bak")
    publish("5.0.0")
    importlib.invalidate_caches()
    import browser
    app = browser.Browser(True)
    app.go("about:home")
    app.look_for_update()
    end = time.time() + 10 * SLOW
    while not app.data["checked"] and time.time() < end:
        app.collect()
        time.sleep(0.02)
    links = [t[0].url for t in app.layout.targets if getattr(t[0], "url", None)]
    check("the start page offers the new version", "about:update" in app.home_html() and "5.0.0" in app.home_html(), links)

    asked, answers = [], []

    def menu(title, options, note="", start=0, signs=()):
        asked.append((title, options, note))
        return answers.pop(0) if answers else None
    app.menu = menu
    answers += [0, 1]                       # Look for a new version, Later
    app.go("about:update")
    check("Later changes nothing", asked[-1][0] == "Update to version 5.0.0?" and "Faster pages" in asked[-1][2]
          and not os.path.exists(waiting) and not app.restart, asked)
    answers += [1]
    app.go("about:update")
    check("looking by itself can be turned off", app.data["updates"] is False)
    good = FILES["/a.zip"]
    FILES["/a.zip"] = good[:-1] + b"x"
    answers += [0, 0, 0]
    app.go("about:update")
    check("a failed update is explained", asked[-1][0] == "Update failed" and "damaged" in asked[-1][2], asked[-1])
    FILES["/a.zip"] = good
    answers += [0, 0, 0]
    check("Update now ends in a restart", raises(browser.Quit, app.go, "about:update") and app.restart
          and os.path.exists(os.path.join(waiting, "ready.json")), asked[-1])
    app.stop_painter()
    start(lambda: version() == "5.0.0" and not os.path.exists(waiting))
    check("and in the new version", version() == "5.0.0")

    # What start.py keeps compiled, so that the next start is quicker.
    kept = os.path.join(APP, "compiled.bin")
    if os.path.exists(kept):
        os.remove(kept)
    code, log = start(lambda: os.path.exists(kept))
    check("the first start keeps itself compiled", code is None and os.path.exists(kept), log)
    look = [sys.executable, "-B", "-c", "import start, sys; p = start.load(start.sources()[1]); print(len(p or ())); "
            "sys.meta_path.insert(0, start.Finder(p or {})); import browser; print(browser.__file__, browser.APP_DIR)"]

    def loads():
        return subprocess.run(look, cwd=APP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode().split()
    whole, here = loads(), os.path.realpath(APP)
    check("the next one uses that", int(whole[0]) > 15 and whole[1:] == [os.path.join(here, "browser.py"), here], whole)
    with open(kept, "rb") as fh:
        good = fh.read()
    before = os.stat(kept).st_mtime_ns
    end = time.time() + 6
    code, log = start(lambda: time.time() > end)
    check("and compiles nothing again", code is None and os.stat(kept).st_mtime_ns == before and "Traceback" not in log, log)
    for what, data in (("cut short", good[:len(good) // 2]), ("full of zeros", b"\0" * len(good)), ("empty", b""),
                       ("changed", good[:9000] + bytes([good[9000] ^ 1]) + good[9001:])):
        with open(kept, "wb") as fh:
            fh.write(data)
        got = loads()
        check("a kept file that is %s is not used" % what, got[0] == "0" and got[1:] == whole[1:], got)
    with open(kept, "wb") as fh:
        fh.write(good)
    with open(os.path.join(APP, "net.py"), "a") as fh:
        fh.write("\n# changed\n")
    check("nor one of other sources", loads()[0] == "0")

    httpd.shutdown()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    try:
        result = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(result)
