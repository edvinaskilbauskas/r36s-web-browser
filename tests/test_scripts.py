#!/usr/bin/env python3
"""JavaScript engine tests: page features, and what pages must not be able to do.

No screen needed, only localhost is contacted. Run: python3 tests/test_scripts.py
"""

import http.server
import os
import sys
import threading
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import engine  # noqa: E402
import net  # noqa: E402
from page import Field, Link  # noqa: E402

FAILS = []
SEEN = []           # (port, method, path, cookie)
SLOW = float(os.environ.get("SLOW", "1"))       # e.g. 5 under emulation


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        SEEN.append((self.server.server_address[1], self.command, self.path, self.headers.get("Cookie") or ""))
        ctype, extra, out = "text/plain", [], b"data:" + body
        if self.path == "/open":
            extra = [("Access-Control-Allow-Origin", "*")]
        elif self.path == "/lib.js":
            ctype, out = "text/javascript", b"window.lib = 'loaded'"
        elif self.path == "/mod.js":
            ctype, out = "text/javascript", b"export const answer = 42"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(out)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(out)
    do_GET = do_POST = do_PUT = do_OPTIONS = answer


def serve():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % httpd.server_address[1]


class Tab:
    """The part of browser.py that talks to an Engine, without a screen."""

    def __init__(self, url, html):
        self.eng, self.page, self.other = engine.Engine(url, html), None, []
        self.wait(lambda: not self.eng.loading)
        self.settle()

    def pump(self):
        while not self.eng.events.empty():
            kind, m = self.eng.events.get()
            if kind == "dom":
                self.page = m
            else:
                self.other.append((kind, m))

    def wait(self, ready, limit=12):
        end = time.time() + limit * SLOW
        while time.time() < end and not ready():
            time.sleep(0.02)
            self.pump()

    def settle(self, seconds=0.5):
        time.sleep(seconds * SLOW)
        self.pump()

    def text(self):
        return " ".join(i[1] for i in self.page.items if i[0] == "word") if self.page else ""

    def act(self, kind, find, **more):
        nodes = [i[2].link for i in self.page.items if i[0] == "word" and i[2].link] + \
                [i[1] for i in self.page.items if i[0] == "field"]
        node = next(n for n in nodes if find(n))
        seq = self.eng.user(dict(more, t=kind, node=node.jsid))
        self.wait(lambda: self.eng.finished >= seq)
        self.settle(0.3)


def main():
    here, there = serve(), serve()
    port = int(there.rsplit(":", 1)[1])
    net.set_page_cookie(here + "/", "seen=1")
    jar = net.COOKIES._cookies["127.0.0.1"]["/"]
    net.set_page_cookie(here + "/", "secret=2")
    jar["secret"]._rest["HttpOnly"] = None

    tab = Tab(here + "/", """<title>T</title><p id=out></p><button id=b type=button>press</button>
      <input id=i name=i><div id=d>tap here</div><p><a href=/next>next</a> <a href=#part>part</a></p><button id=l type=button>later</button><p id=out2></p>
      <script src=/lib.js></script><script>
      const say = (k, v) => { out.innerHTML += ` ${k}=${v};` };
      say('lib', window.lib); say('cookie', document.cookie.replace(/ /g, ''));
      say('escape', [typeof std, typeof os, typeof __host, typeof require, typeof process].join());
      b.addEventListener('click', () => { document.title = 'pressed'; say('pressed', 1) });
      l.addEventListener('click', () => setTimeout(async () => { for (let k = 0; k < 9; k++) await 0; say('late', 1) }, 100));
      addEventListener('popstate', () => { out2.textContent += ` route=${location.hash};` });
      d.onclick = () => say('tapped', 1);
      i.addEventListener('input', () => say('typed', i.value));
      const get = (k, u, o) => fetch(u, o).then(r => r.text()).then(t => say(k, t), () => say(k, 'blocked'));
      (async () => {
        await get('same', '/a', { method: 'POST', body: 'x' });
        await get('cross', 'THERE/closed'); await get('open', 'THERE/open');
        await get('creds', 'THERE/open', { credentials: 'include' });
        await get('put', 'THERE/open', { method: 'PUT' });
        await get('header', 'THERE/open', { headers: { 'X-Odd': '1' } });
        await get('file', 'file:///etc/passwd');
        say('import', (await import('/mod.js')).answer);
        await import('os').then(() => say('mod', 'os!'), () => say('mod', 'none'));
        say('end', 1);
      })();
      document.cookie = 'evil=1; domain=example.com'; localStorage.kept = 'yes';
      </script>""".replace("THERE", there))
    tab.wait(lambda: "end=1" in tab.text(), 15)
    text = tab.text()

    def has(name, want):
        check(name, want in text, text[-700:])
    has("external script", "lib=loaded;")
    has("cookies visible, HttpOnly ones hidden", "cookie=seen=1;")
    has("no system modules in reach", "escape=undefined,undefined,undefined,undefined,undefined;")
    has("fetch to its own site", "same=data:x;")
    has("other sites are unreadable", "cross=blocked;")
    has("unless they allow it", "open=data:;")
    has("never with your cookies unless they say so", "creds=blocked;")
    has("odd methods need permission", "put=blocked;")
    has("odd headers need permission", "header=blocked;")
    has("no local files", "file=blocked;")
    has("module import", "import=42;")
    has("no built-in modules", "mod=none;")
    check("PUT never reached the other site", not [s for s in SEEN if s[1] == "PUT"], SEEN)
    check("cross-site requests carry no cookies",
          not [s for s in SEEN if s[0] == port and s[2] == "/closed" and s[3]], SEEN)
    check("cannot set cookies for other sites", "example.com" not in str(net.COOKIES))

    tab.act("click", lambda n: isinstance(n, Field) and n.label() == "press")
    check("button click", "pressed=1;" in tab.text() and tab.page.title == "pressed", tab.text()[-200:])
    tab.act("click", lambda n: isinstance(n, Link) and not n.url)
    check("clickable text", "tapped=1;" in tab.text(), tab.text()[-200:])
    tab.act("input", lambda n: isinstance(n, Field) and n.name == "i", value="hello")
    check("typing", "typed=hello;" in tab.text(), tab.text()[-200:])
    tab.act("click", lambda n: isinstance(n, Field) and n.label() == "later")
    check("changes made by promises show without another press", "late=1;" in tab.text(), tab.text()[-200:])
    tab.act("click", lambda n: isinstance(n, Link) and n.url and n.url.endswith("#part"))
    check("#links reach the script", "route=#part;" in tab.text(), tab.text()[-200:])
    tab.eng.user({"t": "goback"})
    tab.settle()
    check("and going back does too", tab.text().rstrip().endswith("route=;"), tab.text()[-200:])
    tab.act("click", lambda n: isinstance(n, Link) and n.url and n.url.endswith("/next"))
    check("links still navigate", ("nav", here + "/next") in [(k, m.get("url")) for k, m in tab.other], tab.other)
    tab.eng.stop()

    again = Tab(here + "/two", "<p id=o></p><script>o.textContent = 'kept:' + localStorage.kept</script>")
    check("localStorage lasts while the browser runs", "kept:yes" in again.text(), again.text())
    again.eng.stop()
    other = Tab(there + "/", "<p id=o></p><script>o.textContent = 'kept:' + localStorage.kept</script>")
    check("and is separate per site", "kept:undefined" in other.text(), other.text())
    other.eng.stop()

    # What styling depends on, and elements that once broke the whole page.
    every = "".join("<%s></%s>" % (t, t) for t in (
        "canvas svg video audio iframe object embed template math map area picture source track dialog details summary "
        "progress meter output fieldset legend datalist optgroup option slot center font marquee ruby rt time data "
        "x-custom noscript frameset frame applet").split())
    look = Tab(there + "/", """<html class=dark><style>p{color:red}</style><link rel=stylesheet href=/a.css>
      <link rel=icon href=/i.png>%s<p id=o class=old data-x=1></p><svg viewBox="0 0 4 4"><path d="M0 0h4"/></svg><style id=s></style><script>
      s.sheet.insertRule('b{color:blue}', 0);
      try { Object.defineProperty(DOMTokenList.prototype, Symbol.iterator, { value: Array.prototype.values, configurable: true, writable: true }); } catch { DOMTokenList.prototype[Symbol.iterator] = Array.prototype.values; } o.textContent = 'alive'; const z = new CSSStyleSheet(); z.replaceSync('i{top:1px}');
      document.adoptedStyleSheets = [z];
      setTimeout(() => { o.className = 'one'; }, 100); setTimeout(() => { o.classList.add('two'); }, 800)</script>""" % every)
    check("a page with every kind of element", "alive" in look.text(), look.text())
    look.settle(2)
    out = look.page.html
    check("styles reach the renderer", all(t in out for t in (
        "p{color:red}", 'href="/a.css"', "b{color:blue}", "i{top:1px}", 'class="dark"', 'data-x="1"', 'd="M0 0h4"')), out)
    check("class changes too", 'class="one two"' in out, out)
    check("but not what is of no use to it", "i.png" not in out and "<script" not in out, out)
    look.eng.stop()

    # The rules hold even if a page took over the engine process completely.
    eng = other.eng
    eng.url, eng.origin = "https://site.test/", "https://site.test"
    for bad in ("http://192.168.1.1/", "https://router.local/", "https://localhost/", "http://[::1]/",
                "file:///etc/passwd", "http://plain.example.com/"):
        try:
            eng.check(bad)
            check("blocked: " + bad, False)
        except (net.FetchError, ValueError):
            check("blocked: " + bad, True)
    check("site matching", engine.same_site("https://a.example.com/", "https://example.com/")
          and not engine.same_site("https://a.co.uk/", "https://b.co.uk/")
          and not engine.same_site("https://notexample.com/", "https://example.com/"))

    stuck = engine.Engine(here + "/", "<script>for(;;);</script>")
    time.sleep(0.5)
    stuck.stop()
    stuck.proc.wait(5)
    check("a stuck page can be left at once", stuck.proc.poll() is not None)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
