#!/usr/bin/env python3
"""Sending files: from simple forms, from scripts in several ways, and what a page may not get at."""
import http.server
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time

TMP = os.path.realpath(tempfile.mkdtemp())
ROMS = TMP + "/roms"
os.environ.update(SDL_VIDEODRIVER="offscreen", BROWSER_ROMS=ROMS, BROWSER_DATA=TMP + "/data/data.json")
for name in ("roms/gba", "roms/downloads", "roms/images", "data"):
    os.makedirs(TMP + "/" + name)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import browser
import games
import net
from page import Page, form_request

FAILS, CAME = [], []
SLOW = float(os.environ.get("SLOW", 1))
SHOT = bytes(range(256)) * 40                       # nothing that would survive being taken for text
FORM = """<title>Form</title><form action="/take?x=1" method=post enctype="multipart/form-data"><input name=who value="J&ouml; &quot;x&quot;">
<input type=file name=shot accept="image/*"><input type=file name=none><input type=submit name=go value=Send></form>"""
SCRIPTED = """<title>Live</title><form action="/take" method=post enctype="multipart/form-data"><input name=who value=me><label id=l for=f>Pick it</label>
<input type=file id=f name=shot multiple style="display:none"><button name=b value=1>Send</button></form><p id=p>-</p><script>
const say = t => document.getElementById('p').textContent = t, f = document.getElementById('f');
f.addEventListener('change', async () => { const o = f.files[0], b = new Uint8Array(await o.arrayBuffer());
  const r = new FileReader(); r.onload = () => say('has ' + [f.files.length, f.files.item(0).name, o.size, o.type, b[255], b.length, f.value, r.result.slice(0, 22)].join('|') + ' end'); r.readAsDataURL(o); });
</script>"""
SENDING = """<title>Sending</title><button id=b>Go</button><p id=p>-</p><script>
const f = document.createElement('input'); f.type = 'file';
document.getElementById('b').onclick = () => f.click();
f.onchange = async () => { const o = f.files[0], d = new FormData(); d.append('a', 'text'); d.append('up', o, 'new name.png'); d.append('bin', new Blob([new Uint8Array([0, 255, 128])]));
  await fetch('/take?form', {method: 'POST', body: d}); await fetch('/take?raw', {method: 'PUT', body: o}); await fetch('/take?part', {method: 'POST', body: o.slice(250, 260)});
  await fetch('/take?bytes', {method: 'POST', body: new Uint8Array([1, 200, 0])});
  let big = 'read'; try { await o.arrayBuffer(); } catch (e) { big = e.name; }
  document.getElementById('p').textContent = 'sent ' + big + ' end'; };
</script>"""


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   " + str(detail)[:900]), flush=True)
    if not ok:
        FAILS.append(name)


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.answer({"/form": FORM, "/live": SCRIPTED, "/sending": SENDING}.get(self.path, "no"))

    def do_POST(self):
        CAME.append((self.path, self.headers.get("Content-Type"), self.rfile.read(int(self.headers["Content-Length"]))))
        self.answer("<title>Thanks</title>thanks")
    do_PUT = do_POST

    def answer(self, text):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(text.encode())


def parts(came):
    """{name: (file name, type, contents)} of a multipart body."""
    mark = came[1].split("boundary=")[1].encode()
    out = {}
    for piece in came[2].split(b"--" + mark)[1:-1]:
        head, _, body = piece[2:].partition(b"\r\n\r\n")
        name, file = re.search(rb'; name="([^"]*)"', head).group(1), re.search(rb'filename="([^"]*)"', head)
        kind = re.search(rb"Content-Type: (.*)", head)
        out.setdefault(name.decode(), []).append((file and file.group(1).decode(), kind and kind.group(1).strip().decode(), body[:-2]))
    return out


def settle(app, until=lambda: True, seconds=12):
    end, idle = time.time() + seconds * SLOW, 0
    while time.time() < end and idle < 8:
        app.events(5)
        app.collect()
        app.draw_page()
        p = app.painter
        idle = 0 if p and (p.sent or app.queued or not app.layout.ready) or app.engine and app.engine.loading or not until() else idle + 1
    return until()


def main():
    for path, data in (("gba/Racer.png", SHOT), ("gba/Racer.gba", b"rom"), ("downloads/big.png", bytes(3000000)), ("images/cover.png", b"c"), ("gba/notes.txt", b"n")):
        with open(ROMS + "/" + path, "wb") as fh:
            fh.write(data)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_port
    check("pictures next to games are found, covers are not", games.newest_pictures([ROMS]) and {os.path.basename(p) for p in games.newest_pictures([ROMS])} == {"Racer.png", "big.png"})

    # without a browser
    plain = Page(base + "/x", '<form action="/a" method=post><input type=file name=f><input name=t value=v></form>')
    plain.targets[0].files = [ROMS + "/gba/Racer.gba"]
    check("a form that cannot send files sends the name", form_request(plain.targets[0].form) == (base + "/a", b"f=Racer.gba&t=v"), form_request(plain.targets[0].form))
    odd = net.multipart([('a"b\r\nX: y', "1\n2"), ("f", ('q"\n.png', "image/png", None))])
    check("names cannot break out of their line", b'name="a%22b%0D%0AX: y"\r\n\r\n1\r\n2\r\n' in odd and b'filename="q%22%0D%0A.png"' in odd, odd)

    app = browser.Browser(True)
    app.answers, app.questions = [], []

    def menu(title, options, note="", start=0, signs=()):
        app.questions.append((title, options, note))
        want = app.answers.pop(0) if app.answers else None
        return next((i for i, o in enumerate(options) if want and o.startswith(want)), None)
    app.menu = menu
    app.go("about:home")

    def press(find, *answers):
        app.questions, app.answers = [], list(answers)
        app.pointed, app.acted = 0, time.time()      # as a real press does
        app.view.focus = next(i for i, (t, _) in enumerate(app.layout.targets) if find(t))
        app.activate()

    for styled in (True, False):
        how = "" if styled else "simple: "
        app.data["styled"] = styled
        app.go(base + "/form")
        settle(app)
        CAME[:] = []
        press(lambda t: getattr(t, "name", "") == "shot", "Newest pictures", "Racer.png")
        shot = next(t for t in app.view.page.targets if getattr(t, "name", "") == "shot")
        check(how + "the site is named, and the file is in the field", "127.0.0.1" in app.questions[0][0] and shot.value == "Racer.png" and shot.label() == "Racer.png", app.questions)
        press(lambda t: getattr(t, "kind", "") == "submit")
        settle(app)
        got = parts(CAME[0]) if CAME else {}
        check(how + "a form sends it unharmed", got.get("shot") == [("Racer.png", "image/png", SHOT)] and got["who"] == [(None, None, 'J\u00f6 "x"'.encode())] and
              got["none"] == [("", "application/octet-stream", b"")] and got["go"][0][2] == b"Send", CAME)
        check(how + "and the answer is shown", app.view.page.title == "Thanks")
        app.go(app.view.url, app.view.data, replace=True)
        check(how + "a reload sends the same", len(CAME) == 2 and CAME[0] == CAME[1])
    app.data["styled"] = True

    app.go(base + "/form")
    settle(app)
    press(lambda t: getattr(t, "name", "") == "shot", "All folders", "gba/")
    check("only what the page asks for is listed", app.questions[-1][1] == ["Racer.png"] + ["Show other kinds of files too"] or
          any(q[1] == ["Racer.png", "Show other kinds of files too"] for q in app.questions), app.questions)
    check("B leaves everything as it was", next(t for t in app.view.page.targets if getattr(t, "name", "") == "shot").value == "")
    browser.net.MAX_UPLOAD, keep = 100, net.MAX_UPLOAD
    press(lambda t: getattr(t, "name", "") == "shot", "Newest pictures", "Racer.png", "OK")
    check("too large: says so", any(q[0] == "Too large" for q in app.questions), app.questions)
    browser.net.MAX_UPLOAD = keep
    with open(TMP + "/data/logins.json", "w") as fh:
        fh.write("{}")
    app.answers, app.questions = [], []
    app.file_in(TMP, "")
    check("the browser's own folder, with the logins, is not offered", app.questions[-1][1] == ["roms/"], app.questions)

    # with scripts
    app.go(base + "/live")
    settle(app)
    words = lambda: " ".join(str(i[1]) for i in app.view.page.items if i[0] == "word")
    CAME[:] = []
    label = lambda t: t.jsid and getattr(t, "kind", None) in (None,) and not getattr(t, "name", None)
    press(label, "Newest pictures", "Racer.png", "Add another", "All folders", "gba/", "notes.txt", "Done")
    settle(app, lambda: " end" in words())
    check("a label opens the choice, and the script can look into the file", "has 2|Racer.png|%d|image/png|255|%d|C:\\fakepath\\Racer.png|data:image/png;base64, end" % (len(SHOT), len(SHOT)) in words(), (words(), app.questions))
    press(lambda t: getattr(t, "kind", "") == "submit")
    settle(app, lambda: bool(CAME))
    got = parts(CAME[0]) if CAME else {}
    check("the page's form sends both", got.get("shot") == [("Racer.png", "image/png", SHOT), ("notes.txt", "text/plain", b"n")] and got["who"][0][2] == b"me", CAME or app.questions)
    app.go(base + "/sending")
    settle(app)
    CAME[:] = []
    press(lambda t: getattr(t, "kind", "") == "submit", "Newest pictures", "Racer.png")
    settle(app, lambda: " end" in words())
    got = {p.partition("?")[2]: (p, k, b) for p, k, b in CAME}
    form = parts(got["form"]) if "form" in got else {}
    check("fetch sends a form with it", form.get("up") == [("new name.png", "image/png", SHOT)] and form["bin"] == [("blob", "application/octet-stream", b"\0\xff\x80")] and
          form["a"][0][2] == b"text", CAME)
    check("and the file by itself, a part of it, and other bytes", got.get("raw", "...")[1:] == ("image/png", SHOT) and got["part"][2] == SHOT[250:260] and got["bytes"][2] == b"\1\xc8\0", got)
    app.go(base + "/sending")
    settle(app)
    CAME[:] = []
    press(lambda t: getattr(t, "kind", "") == "submit", "Downloads", "big.png")
    settle(app, lambda: " end" in words())
    check("a large file is sent, though the script cannot read it", "sent NotReadableError" in words() and CAME and parts(CAME[0])["up"][0][2] == bytes(3000000), words())
    eng = app.engine
    for bad in ({"f": "0" * 32, "from": 0, "to": 2}, {"f": list(eng.files)[0], "from": -1, "to": 2}, {"f": list(eng.files)[0], "from": 0, "to": 9999999}):
        try:
            eng.body([bad])
            said = "nothing"
        except net.FetchError as exc:
            said = str(exc)
        check("a page cannot name files itself: %s" % json.dumps(bad)[-24:], "chosen" in said or "changed" in said, said)
    app.acted = time.time() - 60
    app.choosing = None
    eng.events.put(("choose", {"node": 1}))
    app.collect_engine()
    check("nor ask without a press", app.choosing is None)
    app.stop_engine()
    app.stop_painter()


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    sys.stdout.flush()
    os._exit(1 if FAILS else 0)
