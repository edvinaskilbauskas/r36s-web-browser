#!/usr/bin/env python3
"""The page "Free games": its list, installing with one press, and files that are not what was promised."""
import hashlib
import http.server
import os
import re
import shutil
import sys
import tempfile
import threading
import time

TMP = os.path.realpath(tempfile.mkdtemp())
ROMS = TMP + "/roms"
os.environ.update(SDL_VIDEODRIVER="dummy", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data.json")
for name in ("gb", "gbc", "gba", "ports"):
    os.makedirs(ROMS + "/" + name)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser
import downloads
import games
import homebrew
import net

FAILS = []
SLOW = float(os.environ.get("SLOW", 1))
BODY = b"a game" * 5000


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)), flush=True)
    if not ok:
        FAILS.append(name)


class Server(http.server.BaseHTTPRequestHandler):
    asked = []
    gate = threading.Event()

    def log_message(self, *args):
        pass

    def do_GET(self):
        Server.asked.append(self.path)
        if self.path == "/slow":
            Server.gate.wait(30)
        self.send_response(200)
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)


def the_list():
    all_, pictures = homebrew.GAMES, homebrew.covers()
    check("names and files are there once", len({g.name for g in all_}) == len({(g.source, g.file) for g in all_}) == len(all_) > 40)
    check("every game says who made it, under which license, and where", all(g.title and g.author and g.kind and g.words and g.license and g.website.startswith("https://") for g in all_))
    check("each comes from a fixed state, with its sum", all(re.match(r"https://raw\.githubusercontent\.com/[\w-]+/[\w-]+/[0-9a-f]{40}/entries/[^ ]+$", g.url) and re.match(r"[0-9a-f]{64}$", g.sum) and g.size > 0 for g in all_))
    check("each has a picture, and no picture is left over", {g.name for g in all_} == set(pictures) and all(p.startswith(b"\x89PNG") for p in pictures.values()))
    check("the names suit the card", all(net.safe_name(g.file) == g.file and g.file.isascii() for g in all_), [g.file for g in all_ if net.safe_name(g.file) != g.file])
    check("each goes to a folder of its console", all(games.recognize(g.file)[0] in {"gb": ("gb", "gbc"), "gba": ("gba",), "nes": ("nes",)}[g.source] for g in all_))


def until(app, what):
    end = time.time() + 15 * SLOW
    while not what() and time.time() < end:
        app.collect()
        time.sleep(0.02)
    return what()


def installing(base):
    by = {ext: next(g for g in homebrew.GAMES if g.file.endswith(ext)) for ext in (".gb", ".gbc", ".gba", ".nes")}
    for g in by.values():
        g.url, g.size, g.sum = base + "/" + g.name, len(BODY), hashlib.sha256(BODY).hexdigest()
    app = browser.Browser(True)
    app.questions, app.answers, app.said = [], [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((n for n, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu, app.message = menu, lambda title, text: app.said.append((title, text))
    app.go("about:home")
    urls = lambda: [getattr(t[0], "url", "") or "" for t in app.layout.targets]
    check("the start page leads there", until(app, lambda: "about:homebrew" in urls()), urls())
    app.go("about:homebrew")
    listed = lambda: [u for u in urls() if u.startswith("about:homebrew?")] == ["about:homebrew?" + g.name for g in homebrew.GAMES]
    check("the page lists all of them", until(app, listed), urls()[:8])

    app.go("about:homebrew?" + by[".gbc"].name)
    path = ROMS + "/gbc/" + by[".gbc"].file
    check("one press puts a game into its folder, without a question", os.path.exists(path) and not app.questions and not app.said, (app.questions, app.said))
    check("a short note says so", by[".gbc"].file in app.toast[0] and "gbc" in app.toast[0], app.toast)
    check("the page stays, and shows it", app.view.url == "about:homebrew" and app.own_page("about:homebrew") and app.homebrew_html().count("On this card") == 1 and not app.history[1:])
    check("the game list will be read again", app.new_games and path in app.data["downloads"])

    asked = len(Server.asked)
    app.go("about:homebrew?" + by[".gbc"].name)
    check("a game that is there is not loaded again", len(Server.asked) == asked and "gbc" in app.questions[-1][2], app.questions)
    app.answers = ["Move", "Delete", "Delete"]
    app.go("about:homebrew?" + by[".gbc"].name)
    check("it can be deleted from there", not os.path.exists(path) and "On this card" not in app.homebrew_html())

    by[".gba"].sum = "0" * 64
    app.go("about:homebrew?" + by[".gba"].name)
    check("another file than promised is thrown away", os.listdir(ROMS + "/gba") == [] and "not the file" in str(app.said), app.said)

    app.answers = []
    app.questions.clear()
    app.said.clear()
    app.go("about:homebrew?" + by[".nes"].name)
    check("without a folder for its console, it asks for one", app.questions and "folder" in app.questions[0][0] and not app.downloads.all, app.questions)

    g = by[".gb"]
    g.url = base + "/slow"
    app.watch_download = lambda job: False          # the reader went on browsing
    app.go("about:homebrew?" + g.name)
    count = len(app.downloads.all)
    app.go("about:homebrew?" + g.name)
    check("a second press does not load it twice", count == len(app.downloads.all) == 1 and "On its way" in app.homebrew_html())
    Server.gate.set()
    check("it arrives in the background", until(app, lambda: os.path.exists(ROMS + "/gb/" + g.file) and not app.downloads.all))

    app.answers = ["Open its website"]
    went = []
    app.go, go = lambda url, **more: went.append(url), app.go
    app.about_game(g.name)
    check("X says what it is, and opens its website", went == [g.website] and g.license in app.questions[-1][2])
    app.go = go
    app.go("about:homebrew?nonsense")
    check("an unknown name does nothing", app.view.url == "about:homebrew")

    kept = downloads.Downloads(TMP + "/again.json")
    res = net.Result("file", base + "/x", source=base + "/x", data=None, referer="", name="x.gb", size=3, sum="1" * 64)
    job = downloads.Download(1, res, ROMS + "/gb/x.gb", lambda: 0)
    kept.all.append(job)
    kept.save()
    again = downloads.Downloads(TMP + "/again.json")
    again.start = lambda: None
    check("the sum is still known after a restart", again.restore() == 1 and again.all[0].res.sum == "1" * 64)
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
