#!/usr/bin/env python3
"""Parser, layout and download tests. No screen, no SDL, only localhost.

Run: python3 tests/test_core.py
"""

import hashlib
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import time
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import downloads  # noqa: E402
import history  # noqa: E402
import net  # noqa: E402
import phone  # noqa: E402
from page import Field, Layout, Link, Page, Style, fitting, form_request, resolve  # noqa: E402

SLOW = float(os.environ.get("SLOW", "1"))
FAILS = []
GAME = os.urandom(900000)


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class Server(http.server.BaseHTTPRequestHandler):
    hits = {}

    def log_message(self, *args):
        pass

    def send(self, body, ctype="application/octet-stream", code=200, declared=None, **headers):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(declared or len(body)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        n = Server.hits[path] = Server.hits.get(path, 0) + 1
        start = int((self.headers.get("Range") or "bytes=0-")[6:].split("-")[0])
        if path == "/game.gb":
            self.send(GAME)
        elif path in ("/drops.gb", "/norange.gb"):
            resumable = path == "/drops.gb"
            begin = start if resumable else 0
            extra = {"Content_Range": "bytes %d-%d/%d" % (begin, len(GAME) - 1, len(GAME))} if begin else {}
            body = GAME[begin:]
            cut = body[:300000] if n < 3 else body
            self.send(cut, code=206 if begin else 200, declared=len(body), **extra)
        elif path == "/named":
            self.send(b"x" * 10, Content_Disposition="attachment; filename=\"../../etc/My Game.gba\"")
        elif path == "/huge.iso":
            self.send(b"x", declared=10 ** 15)
        elif path == "/tofile":
            self.send(b"", code=302, Location="file:///etc/passwd")
        else:
            self.send(b"<title>404</title>nope", "text/html", 404)


def raises(kind, fn, *args):
    try:
        fn(*args)
    except kind:
        return True
    except Exception as exc:
        print("   got", type(exc), exc)
    return False


def ours():
    """The quick parser for what dom.js writes has to agree with HTMLParser."""
    def shown(source, quick):
        p = Page("https://a.test/b/", "", js=True)
        if not quick:
            p.feed_ours = lambda data: False
        p.feed(source)
        p.close()
        simple = [tuple(vars(x) if isinstance(x, (Field, Link)) else x.key() if isinstance(x, Style) else x for x in i) for i in p.items]
        return re.sub(" at 0x[0-9a-f]+", "", repr(simple)), p.styled_html(), p.title, p.base, len(p.targets)

    source = """<!DOCTYPE html><html lang="en"><head><title>A &amp;amp; B</title><base href="/c/"><style media="x">a > b{content:"<p>"}</style></head>
      <body><p class="a > b" id="x">1 &lt; 2 &amp; <a href="?a=1&amp;b=2" data-jsid="1">go &amp;lt; on</a><br>
      <IMG src="/p.png" alt="say &quot;hi&quot;" data-jsid="2"><img data-src="/late.png?a=1&amp;b=2" data-jsid="9"><img data-lazy_src="/l.png"></p><div hidden=""><b>no</b><div>no</div></div>
      <svg viewBox="0 0 1 1"><path d="M0"></path></svg><details><summary data-jsid="3" data-jsclick>more</summary></details>
      <form action="/s"><input name="q" value="" data-jsid="4"><input type="checkbox" checked="" data-jsid="5"><button data-jsid="6">Go</button>
      <select data-jsid="7"><option value="1">one</option><option selected="">two</option></select><textarea data-jsid="8">a
b</textarea></form>\u00a0\u2022 end</body></html>"""
    a, b = shown(source, False), shown(source, True)
    check("the quick parser agrees with the thorough one", a == b, [x for x in zip(a, b) if x[0] != x[1]])
    check("and was used", Page("https://a.test/", "", js=True).feed_ours(source))
    for odd in ("<p>1 < 2</p>", "<p a='1'>x", "<!-- <a> -->", "<style>a{}", "<p", "<a b=\"<c>"):
        check("not for %s" % odd, not Page("https://a.test/", "", js=True).feed_ours(odd))


def resuming():
    """Downloads that go on after the browser was closed, or the battery was empty."""
    data = bytes(range(256)) * 80000                # 20 MB
    state = dict(tag='"one"', limit=None, type="application/zip", asked=[], pause=0.0, range=True, code=0)

    class Files(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            at, same = int((self.headers.get("Range") or "bytes=0-")[6:].split("-")[0]), self.headers.get("If-Range") in (None, state["tag"])
            state["asked"].append((at, self.headers.get("If-Range"), self.command))
            if state["code"]:
                self.send_error(state["code"])
                return
            at = at if same and state["range"] else 0
            self.send_response(206 if at else 200)
            if at:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (at, len(data) - 1, len(data)))
            for k, v in (("Content-Type", state["type"]), ("ETag", state["tag"]), ("Content-Length", str(len(data) - at)), ("Content-Disposition", "attachment; filename=big.zip")):
                self.send_header(k, v)
            self.end_headers()
            try:
                for i in range(at, min(len(data), state["limit"] or len(data)), 1 << 18):
                    self.wfile.write(data[i:i + (1 << 18)])
                    time.sleep(state["pause"])
            except OSError:
                pass

        do_POST = do_GET
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/big" % server.server_port

    def until(test, seconds=20):
        end = time.time() + seconds * SLOW
        while time.time() < end and not test():
            time.sleep(0.01)
        return test()

    def begin(tmp, **more):
        """A download that is under way, 6 MB or more of it."""
        state.update(dict(tag='"one"', type="application/zip", pause=0.02, range=True, code=0, asked=[]), **more)
        jobs = downloads.Downloads(tmp + "/downloads.json")
        job = jobs.add(net.fetch(url, more.get("data")), tmp + "/big.zip")
        until(lambda: job.got > 6 << 20 or not job.active)
        return jobs, job

    def again(tmp):
        jobs = downloads.Downloads(tmp + "/downloads.json")
        count = jobs.restore()
        until(lambda: not jobs.active())
        return jobs, count
    whole = lambda tmp: os.path.exists(tmp + "/big.zip") and open(tmp + "/big.zip", "rb").read() == data
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        jobs, job = begin(tmp)
        jobs.stop()
        state.update(pause=0, asked=[])
        check("resume: a closed browser keeps what it has", not whole(tmp) and os.path.getsize(tmp + "/big.zip.part") == job.got > 0)
        jobs, count = again(tmp)
        check("resume: and gets only the rest", count == 1 and whole(tmp) and state["asked"] == [(job.got, '"one"', "GET")], (state["asked"], job.got))
        jobs.collect()
        check("resume: nothing is left over", sorted(os.listdir(tmp)) == ["big.zip"], os.listdir(tmp))
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        jobs, job = begin(tmp)                  # the battery is empty: the card holds what was noted, and rubbish after it
        jobs.save()
        with open(tmp + "/downloads.json") as fh:
            noted, safe = fh.read(), job.mark["got"]
        jobs.stop(keep=False)
        check("resume: thrown away if not wanted", os.listdir(tmp) == [], os.listdir(tmp))
        with open(tmp + "/downloads.json", "w") as fh:
            fh.write(noted)
        with open(tmp + "/big.zip.part", "wb") as fh:
            fh.write(data[:safe] + b"\0" * 3000000)
        state.update(pause=0, asked=[])
        again(tmp)
        check("resume: after a power cut, from what is safe", whole(tmp) and state["asked"][0][0] == safe > 0, (state["asked"], safe))
    for name, change in (("another file by now", dict(tag='"two"')), ("a server that only sends all of it", dict(range=False))):
        with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
            jobs, job = begin(tmp)
            jobs.stop()
            state.update(change, pause=0)
            again(tmp)
            check("resume: %s starts over" % name, whole(tmp))
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        jobs, job = begin(tmp)
        jobs.stop()
        state.update(type="text/html", range=False, pause=0)
        jobs, _ = again(tmp)
        check("resume: a page to sign in is not taken for the file", not whole(tmp) and "Open its page" in jobs.all[0].error and not os.path.exists(tmp + "/big.zip.part"), jobs.all[0].error)
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        jobs, job = begin(tmp)
        jobs.stop()
        state.update(code=503, pause=0)
        jobs, _ = again(tmp)
        jobs.collect()
        check("resume: kept while the server has trouble", jobs.all[0].kept and os.path.exists(tmp + "/big.zip.part") and os.path.exists(tmp + "/downloads.json"))
        check("resume: its name stays taken", jobs.writing(tmp + "/big.zip"))
        state["code"] = 0
        jobs.retry(jobs.all[0])
        until(lambda: not jobs.active())
        check("resume: and goes on when asked to", whole(tmp))
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        jobs, job = begin(tmp, data=b"id=1")
        jobs.stop()
        state.update(pause=0, asked=[])
        again(tmp)
        check("resume: a form is sent again", whole(tmp) and state["asked"][0][2] == "POST", state["asked"])
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        one = dict(url=url, at=url, data=None, referer="", name="x", size=5, path=tmp + "/x", mark={})
        for bad in ("{", "3", "[3]", json.dumps([dict(one, url="file:///etc/passwd"), dict(one, path=tmp + "/no/x"), dict(one, path=5), dict(one, mark=[1]), dict(one, data="%")])):
            with open(tmp + "/downloads.json", "w") as fh:
                fh.write(bad)
            if downloads.Downloads(tmp + "/downloads.json").restore():
                check("resume: a broken list does no harm", False, bad)
    server.shutdown()


def pictures():
    """Which of several sizes of a picture is taken."""
    several = "/a.png 100w, /b,c.png 480w , /d.png 2000w"
    for name, sizes, want in (("small", "44px", "/a.png"), ("by the screen", "(max-width: 600px) 100vw, 50vw", "/b,c.png"), ("whole", "", "/d.png"), ("odd", "calc(1px + 2vw)", "/d.png")):
        check("srcset: " + name, fitting(several, sizes) == want, fitting(several, sizes))
    check("srcset: only for sharper screens", fitting("/a.png 1x, /b.png 2x", "") is None)
    shown = Page("https://a.test/", '<img src="/big.png" srcset="/a.png 100w, /big.png 900w" sizes="50px">')
    check("srcset: in the page", shown.items[0][1] == "https://a.test/a.png" and 'src="/a.png"' in shown.styled_html(), shown.styled_html())
    field = Page("https://a.test/", "<form><input type=range min=2 max=x step=.5 value=3></form>").targets[0]
    check("slider: its ends", field.scale == (2.0, 100.0, 0.5), field.scale)


def frames():
    """What stands in for an <iframe>."""
    boxes = lambda html, **more: [(t.url, t.frame[0], t.frame[1], t.video) for t in Page("https://a.test/b/", html, **more).targets if isinstance(t, Link) and t.frame]
    source = """<p>a<iframe class='c "d' src="x?a=1&amp;b=2" width=300 title="A &quot;good&quot; page">no <b>frames</b> here</iframe>z <a href=/n>n</a>"""
    page = Page("https://a.test/b/", source)
    check("frame: a box with its title", boxes(source) == [("https://a.test/b/x?a=1&b=2", 'A "good" page', True, False)], boxes(source))
    out = page.styled_html()
    check("frame: in its place, with its styles", out.startswith("<p>a<x-frame class=\"c &quot;d\" width=\"300\" data-t=\"0\">") and out.endswith('</x-frame></iframe>z <a data-t="1" href=/n>n</a>')
          and "no <b>" not in out, out)
    check("frame: a link in the simple view", [(i[1], i[2].link and i[2].link.url) for i in page.items if i[0] == "word"][:3] ==
          [("a", None), ("A", "https://a.test/b/x?a=1&b=2"), ('"good"', "https://a.test/b/x?a=1&b=2")], page.items)
    ours = '<!DOCTYPE html><html><body><div><iframe src="/f" data-src="" id="i"></iframe></div>\n<a href="/n" data-jsid="3">n</a></body></html>'
    page = Page("https://a.test/", ours, js=True)
    check("frame: the same from scripts", '<div><x-frame id="i" data-t="0">' in page.styled_html() and '</x-frame></iframe></div>\n<a data-t="1"' in page.styled_html(), page.styled_html())
    none = ["<iframe></iframe>", "<iframe src=about:blank></iframe>", "<iframe src='javascript:x'></iframe>", "<iframe src='data:text/html,x'></iframe>", "<iframe src=x width=0></iframe>",
            "<iframe src=x style='border:0;height:1px'></iframe>", "<iframe src=x style='display: none'></iframe>", "<iframe src=x hidden></iframe>", "<iframe src=x>", "<!-- <iframe src=x></iframe> -->",
            "<iframe src=https://www.googletagmanager.com/ns.html?id=1></iframe>", "<iframe src=https://www.google.com/recaptcha/api2/anchor></iframe>",
            "<script>'<iframe src=x></iframe>'</script>", "<p title='<iframe src=x></iframe>'>x</p>", "<template><iframe src=x></iframe></template>"]
    wrong = [h for h in none if boxes(h) or "x-frame" in Page("https://a.test/", h).styled_html()]
    check("frame: none for hidden ones, advertising or quoted text", not wrong, wrong)
    known = [boxes("<iframe src='https://%s'></iframe>" % u) for u in ("www.youtube-nocookie.com/embed/aqz-KE-bpKQ", "www.google.com/maps/embed?pb=1", "notyoutube.com/embed/x", "a.test/v.mp4")]
    check("frame: known players and maps", [(b[0][1:]) for b in known] == [("YouTube video", True, False), ("Map", False, False), ("Embedded page", True, False), ("Video", True, True)], known)
    check("frame: a lazy one", boxes("<iframe src=about:blank data-src=/late></iframe>")[0][0] == "https://a.test/late")
    odd = Page("https://a.test/", """<iframe src='x' title='"><script>' style='"><script>' class="'>"></iframe>""").styled_html()
    check("frame: nothing breaks out of it", "<script" not in odd, odd)


def main():
    page = Page("https://site.test/dir/", """<title> A &amp; B </title><script>if (a<b) "<p>no"</script>
      <h1>Head</h1><div style="display:none">hidden<div>deep</div></div><svg/><p>one <b>two</b>three
      <a href="x y.gb" download>get</a><a href="javascript:bad()">js</a><a href="about:home">sys</a>
      <ul><li>item</ul><pre>a  b\nc</pre>
      <form action=/go><input name=q value=1><input type=hidden name=h value=2><input type=hidden name=no value=3 disabled>
      <select name=s><option value=a>A<option value=b selected>B</select>
      <input type=checkbox name=c><button name=go value=yes>Find</button></form>""")
    words = [i[1] for i in page.items if i[0] == "word"]
    check("title", page.title == "A & B", page.title)
    check("scripts and hidden parts skipped", "deep" not in words and "no" not in " ".join(words), words)
    check("pre keeps spaces", "a  b" in words, words)
    links = {i[2].link.url for i in page.items if i[0] == "word" and i[2].link}
    check("only web links followed", links == {"https://site.test/dir/x%20y.gb"}, links)
    fields = [i[1] for i in page.items if i[0] == "field"]
    button = [f for f in fields if f.kind == "submit"][0]
    check("button label", button.label() == "Find", button.label())
    check("form request", form_request(button.form, button) ==
          ("https://site.test/go?q=1&h=2&s=b&go=yes", None), form_request(button.form, button))
    check("search redirect unwrapped", resolve("https://html.duckduckgo.com/html/",
          "//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.test%2Fb&rut=1") == "https://a.test/b")
    for broken in ("</ul></ul></b><li>x", "<a href='http://[bad'>x</a>", "<table><tr><td>", "<p" * 50):
        Page("https://a.test/", broken)

    pictures()
    frames()
    resuming()

    def measure(text, size, bold):
        return len(text) * 8, 16
    long = Page("https://a.test/", "<p>%s <a href=/z>%s</a><input name=q>" % ("word " * 400, "w" * 500))
    layout = Layout(long, 640, measure, lambda url: None)
    boxes = [b for line in layout.lines for b in line[2]]
    check("nothing wider than the screen", all(b.x + b.w <= 640 for b in boxes))
    check("no text lost in wrapping", sum(b.data.count("w") for b in boxes if b.kind == "text") == 900)
    check("fields can be reached", any(isinstance(t[0], Field) for t in layout.targets))

    check("safe names", net.safe_name("../../a:b?.gb") == "a_b_.gb" and net.safe_name("..") == "download"
          and len(net.safe_name("\u00e9" * 400 + ".gba").encode()) <= 200)

    http.server.ThreadingHTTPServer.daemon_threads = True
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]

    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        def grab(path, cancelled=lambda: False):
            dest = os.path.join(tmp, path.strip("/"))
            net.download(net.fetch(base + path), dest, lambda g, t: None, cancelled)
            with open(dest, "rb") as fh:
                return fh.read()
        check("plain download", grab("/game.gb") == GAME)
        # fetch() itself is hit 1, so the first download attempt is cut, then resumed
        check("resumes after a dropped connection", grab("/drops.gb") == GAME)
        check("restarts when the server cannot resume", grab("/norange.gb") == GAME)
        named = net.fetch(base + "/named")
        check("server-supplied name is sanitised", named.name == "My Game.gba", named.name)
        check("refuses files bigger than the card", raises(net.FetchError, grab, "/huge.iso"))
        check("cancel", raises(net.Cancelled, grab, "/game.gb", lambda: True))
        check("redirect to local files blocked", raises(Exception, net.fetch, base + "/tofile"))
        check("file:// blocked", raises(net.FetchError, net.fetch, "file:///etc/passwd"))
        check("error page is shown", net.fetch(base + "/nope").kind == "html")
        left = [f for f in os.listdir(tmp) if ".part" in f]
        check("no partial files left", not left, left)
    ours()
    with tempfile.TemporaryDirectory(prefix="browser-test-") as tmp:
        path = os.path.join(tmp, "history.json")
        past = history.History(path)
        past.visit("https://en.wikipedia.org/wiki/Game_Boy", "Game Boy - Wikipedia")
        past.visit("https://gbdev.io/", "gbdev")
        past.visit("about:home", "Start page")
        past.note("https://gbdev.io/", "gbdev", 0.5)
        past.visit("https://en.wikipedia.org/wiki/Game_Boy", "Game Boy - Wikipedia")
        past.search("game  boy color")
        past.search("Game Boy Color")
        past.search("tetris")
        past.save()
        past = history.History(path)
        check("history: newest first, once each", [v["title"] for v in past.visits] == ["Game Boy - Wikipedia", "gbdev"],
              past.visits)
        check("history: place in the page", past.find("https://gbdev.io/")["place"] == 0.5)
        check("history: searches", past.searches == ["tetris", "Game Boy Color"], past.searches)
        offers = [o[2] for o in past.suggest("ga")]
        check("suggestions", offers == ["Game Boy Color", "https://en.wikipedia.org/wiki/Game_Boy", "https://gamefaqs.gamespot.com/"], offers)
        grid = phone.code("http://192.168.178.123:54321/abcdefghijkl")
        rows = ["".join("#" if d else "." for d in row) for row in grid]
        # Checked with a reader when it was written; any change would have to be again.
        check("the code to scan", len(rows) == 29 and all(len(r) == 29 for r in rows) and
              hashlib.sha256("".join(rows).encode()).hexdigest()[:16] == "5abdb07dacb9a194", hashlib.sha256("".join(rows).encode()).hexdigest()[:16])
        check("well-known addresses", [o[2] for o in past.suggest("wikip")] == ["https://en.wikipedia.org/wiki/Game_Boy", "https://wikipedia.org/"]
              and past.suggest("delf") == [("delfi.lt", "website", "https://delfi.lt/")] and not past.suggest("delf", pages=False), past.suggest("wikip"))
        check("ends of addresses", past.endings()[:3] == [".com", ".org", ".io"] or past.endings()[:3] == [".com", ".io", ".org"], past.endings())
        check("no pages in a site's own search", [o[2] for o in past.suggest("g", pages=False)] == ["Game Boy Color"])
        check("nothing typed: latest searches", [o[2] for o in past.suggest("")] == ["tetris", "Game Boy Color"])
        check("site names", [history.site("https://%s/" % h) for h in ("en.wikipedia.org", "itch.io", "www.bbc.co.uk")]
              == ["wikipedia", "itch", "bbc"])
        for bad in ("", "[]", '{"visits": [{"url": 5}], "searches": []}', '{"visits": 3, "searches": 1}'):
            with open(path, "w") as fh:
                fh.write(bad)
            history.History(path).suggest("a")
        check("a damaged history file is no problem", True)
        past.on = False
        past.visit("https://example.org/", "x")
        past.search("secret")
        check("history off", len(past.visits) == 2 and "secret" not in past.searches)
    httpd.shutdown()
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
