#!/usr/bin/env python3
"""The page "Apps and ports": its list, its links, and installing one after one question."""
import hashlib
import http.server
import io
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile

TMP = os.path.realpath(tempfile.mkdtemp())
ROMS, MASTER = TMP + "/roms", TMP + "/PortMaster"
PORTS = ROMS + "/ports"
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json", BROWSER_PORTMASTER=MASTER)
for name in ("gba", "ports"):
    os.makedirs(ROMS + "/" + name)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import apps
import browser
import net

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


def packed(app):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(app.script, "#!/bin/bash\n# PORTMASTER: x\nGAMEDIR=/$directory/ports/%s\n" % app.name)
        zf.writestr(app.name + "/port.json", '{"attr": {"rtr": true, "inst": "Ready to run."}}')
        zf.writestr(app.name + "/run", b"\x7fELF")
    return out.getvalue()


class Server(http.server.BaseHTTPRequestHandler):
    files, asked = {}, []
    gate = threading.Event()

    def log_message(self, *args):
        pass

    def do_GET(self):
        Server.asked.append(self.path)
        if self.path.startswith("/slow"):
            Server.gate.wait(30)
        body = Server.files[self.path]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def the_list():
    all_ = apps.APPS
    check("names, files and scripts are there once", len({a.name for a in all_}) == len({a.script for a in all_}) == len({a.sum for a in all_}) == len(all_) > 15)
    check("each has a kind, a title and a few words", all(a.kind in dict(apps.KINDS) and a.title and 10 < len(a.words) < 100 for a in all_), [a.name for a in all_ if len(a.words) >= 100])
    check("each comes from a fixed version, with its sum", all(re.match(r"https://github\.com/PortsMaster/PortMaster-New/releases/download/\d{4}-\d\d-\d\d_\d{4}/[\w.]+\.zip$", a.url)
                                                              and re.match(r"[0-9a-f]{64}$", a.sum) and a.size > 0 for a in all_))
    check("the names suit the card", all(net.safe_name(n) == n and n.isascii() for a in all_ for n in (a.file, a.script)))
    check("the other places are encrypted websites", len(apps.PLACES) > 3 and all(t and w and u.startswith("https://") for t, u, w in apps.PLACES))


def until(app, what):
    end = time.time() + 15 * SLOW
    while not what() and time.time() < end:
        app.events(5)
        app.collect()
        app.acted = 0
        app.ask_unpack()
        time.sleep(0.02)
    return what()


def installing(base):
    one, two, bad = apps.find("koreader"), apps.find("2048"), apps.find("openttd")
    for a, where in ((one, "/now/"), (two, "/slow/"), (bad, "/now/")):
        body = packed(a)
        a.url, a.size, a.sum = base + where + a.file, len(body), hashlib.sha256(body).hexdigest()
        Server.files[where + a.file] = body
    bad.sum = "0" * 64
    app = browser.Browser(True)
    app.questions, app.answers, app.said = [], [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((n for n, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu, app.message = menu, lambda title, text: app.said.append((title, text))
    app.go("about:home")
    urls = lambda: [getattr(t[0], "url", "") or "" for t in app.layout.targets]
    check("the start page leads there", until(app, lambda: "about:apps" in urls()), urls())
    app.go("about:apps")
    check("the page lists all of them", until(app, lambda: [u for u in urls() if u.startswith("about:apps?")] == ["about:apps?" + a.name for a in apps.APPS]), urls()[:8])
    check("and links to the other places", {p[1] for p in apps.PLACES} <= set(urls()), urls()[-8:])

    app.go("about:apps#places")
    check("the buttons at the top lead to the sections", "about:apps#places" in urls() and until(app, lambda: app.view.scroll > 500), app.view.scroll)

    app.go("about:apps?" + one.name)
    check("A says what it is, and loads nothing yet", one.words in app.questions[-1][2] and app.questions[-1][1][0] == "Install" and not Server.asked, app.questions)
    check("says that PortMaster is missing", "not on this console" in app.questions[-1][2])
    os.makedirs(MASTER + "/libs")
    app.questions.clear()
    app.answers = ["Install"]
    app.go("about:apps?" + one.name)
    check("installs it after that one question", os.path.exists(PORTS + "/" + one.script) and os.path.exists(PORTS + "/koreader/run") and len(app.questions) == 1, (app.questions, app.said))
    check("PortMaster is there now", "not on this console" not in app.questions[0][2])
    check("the packed file is gone", not os.path.exists(ROMS + "/downloads/" + one.file))
    check("the page stays, and shows it", app.view.url == "about:apps" and app.apps_html().count("On this card") == 1 and app.new_games)
    asked = len(Server.asked)
    app.go("about:apps?" + one.name)
    check("one that is there is not loaded again", len(Server.asked) == asked and "Ports menu" in app.questions[-1][2] and "Install" not in app.questions[-1][1], app.questions[-1])
    app.answers = ["Install it again", "Replace"]
    app.go("about:apps?" + one.name)
    check("unless that is wanted", len(Server.asked) == asked + 1 and any(q[0] == "Already there" for q in app.questions), app.questions)

    app.answers, app.said = ["Install"], []
    app.go("about:apps?" + bad.name)
    check("another file than promised is thrown away", "not the file" in str(app.said) and not os.path.exists(PORTS + "/" + bad.script) and not os.path.exists(ROMS + "/downloads/" + bad.file), app.said)
    for job in list(app.downloads.all):
        app.downloads.forget(job)

    real = app.watch_download
    app.watch_download = lambda job: False          # the reader went on browsing
    app.answers, app.questions = ["Install"], []
    app.go("about:apps?" + two.name)
    check("on its way", "On its way" in app.apps_html() and not os.path.exists(PORTS + "/" + two.script))
    app.go("about:apps?" + two.name)
    check("a second press does not load it twice", len(app.downloads.all) == 1 and app.questions[-1][1] == ["Read more about it"], app.questions[-1])
    count = len(app.questions)
    Server.gate.set()
    check("it arrives in the background, without another question", until(app, lambda: os.path.exists(PORTS + "/" + two.script) and not app.unpackings) and len(app.questions) == count, app.questions[count:])
    app.watch_download = real

    path = ROMS + "/downloads/" + two.file
    with open(path, "wb") as fh:
        fh.write(packed(two) + b"x")
    check("a file that only has the name of one is still asked about", apps.ours(path) is None)
    os.remove(path)
    app.answers, went = ["Read more"], []
    app.go, go = lambda url, **more: went.append(url), app.go
    app.about_app(one.name)
    check("there is a page to read more", went == [one.website])
    app.go = go
    app.stop_painter()


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        the_list()
        installing("http://127.0.0.1:%d" % server.server_port)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    sys.stdout.flush()
    os._exit(1 if FAILS else 0)
