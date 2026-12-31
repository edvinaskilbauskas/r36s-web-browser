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


# What current sites expect from a browser; it writes down what is missing.
MODERN = r"""<p id=o></p><form id=f><label for=a>x</label><input id=a required><input id=e type=email value=bad><select id=s><option>1</select></form><iframe id=fr></iframe><script>
(async()=>{const r=[];const t=(n,v)=>{if(!v)r.push(n)};
const rs=new ReadableStream({start(c){c.enqueue('a');c.enqueue('b');c.close()}});let s='';for await(const x of rs)s+=x;t('iter',s==='ab');
let n=0;const p=new ReadableStream({pull(c){n<3?c.enqueue(n++):c.close()}}).pipeThrough(new TransformStream({transform(v,c){c.enqueue(v*2)},flush(c){c.enqueue('end')}}));let q=[];for await(const x of p)q.push(x);t('pipe',q.join()==='0,2,4,end');
const [x,y]=new ReadableStream({start(c){c.enqueue(1);c.enqueue(2);c.close()}}).tee();const all=async z=>{const o=[];for await(const v of z)o.push(v);return o.join()};t('tee',(await all(x))==='1,2'&&(await all(y))==='1,2');
const res=new Response('héllo');const rd=res.body.pipeThrough(new TextDecoderStream()).getReader();t('body',(await rd.read()).value==='héllo');t('body end',(await rd.read()).done);
t('stream response',await new Response(new ReadableStream({start(c){c.enqueue(new TextEncoder().encode('{"a":1}'));c.close()}})).json().then(v=>v.a===1));
let err;try{await new ReadableStream({start(c){c.error(new Error('no'))}}).getReader().read()}catch(e){err=e.message}t('error',err==='no');
const b=new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode('abc')));t('sha',[...b].map(v=>v.toString(16).padStart(2,'0')).join('')==='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
const mm=[['(min-width:600px) and (max-width:700px)',1],['(min-width:700px)',0],['(width >= 600px)',1],['(400px <= width < 641px)',1],['print',0],['not print',1],['screen and (min-width:100px)',1],['not all and (min-width:100px)',0],['(prefers-color-scheme: dark)',0],['(prefers-color-scheme: light)',1],['(min-width:9999px), (min-width:1px)',1],['(min-width:9999px) or (hover:none)',1],['not (min-width:9999px)',1],['(min-width:40em)',1],['((min-width:1px) and (max-width:2px)) or (pointer:coarse)',1],['(hover)',0],['(orientation:landscape)',1]];for(const [m,w] of mm)t(m,matchMedia(m).matches===!!w);
t('required',!a.checkValidity()&&a.validity.valueMissing&&!a.validity.valid);a.value='1';t('ok',a.checkValidity());t('email',e.validity.typeMismatch);t('labels',a.labels.length===1);e.setCustomValidity('x');t('custom',e.validationMessage==='x');t('form valid',f.checkValidity!==undefined&&typeof f.checkValidity()==='boolean');
const o=document.createElement('option');o.textContent='2';s1=document.getElementById('s');s1.add(o);t('select add',s1.children.length===2);
t('frame',fr.contentWindow&&fr.contentDocument.body&&fr.contentWindow.Array===Array&&fr.contentWindow.parent===window);t('div no frame',document.body.contentWindow===undefined);t('instanceof',navigator instanceof Navigator&&localStorage instanceof Storage&&!({} instanceof Navigator));
t('rect',new DOMRect(1,2,3,4).right===4);let l=[];await Promise.all([navigator.locks.request('k',async()=>{l.push(1);await new Promise(r=>setTimeout(r,20));l.push(2)}),navigator.locks.request('k',()=>{l.push(3)})]);t('locks',l.join()==='1,2,3');
const vt=document.startViewTransition(()=>{document.title='vt'});await vt.finished;t('view transition',document.title==='vt');t('post',await scheduler.postTask(()=>5)===5);
document.getElementById('o').textContent='failed: ['+r.join(' | ')+']'})().catch(e=>{document.getElementById('o').textContent='threw '+e+e.stack})</script>"""

# The same for what 0.13.0 added.
NEWER = r"""<p id=o></p><p id=amp>a &amp; b&#39;s &gt; c<b>x</b>&lt;</p><pre id=pre>
one</pre><canvas id=cv width=100 height=50></canvas><style id=st>a{color:red}@media (min-width:9px){b{top:0}}</style><script>
(async()=>{const r=[];const t=(n,v)=>{if(!v)r.push(n)};const D=Date.UTC(2026,2,5,8,4,9);
t('one text',amp.childNodes.length===3&&amp.firstChild.data==="a & b's > c"&&pre.textContent==='one');
const day=(l,o,v)=>{const s=new Intl.DateTimeFormat(l,{timeZone:'UTC',...o}).format(D);t(l+' '+s,s===v)};
day('en-US',{dateStyle:'long',timeStyle:'short'},'March 5, 2026 at 8:04 AM');day('lt-LT',{dateStyle:'long'},'2026 m. kovo 5 d.');day('lt',{},'2026-03-05');day('de-DE',{weekday:'long',day:'numeric',month:'long',year:'numeric'},'Donnerstag, 5. März 2026');day('en-GB',{day:'numeric',month:'short',year:'numeric'},'5 Mar 2026');day('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'},'3:04 AM');day('en-US',{timeZone:'Asia/Kolkata',hour:'numeric',minute:'2-digit'},'1:34 PM');
t('summer time',new Date(Date.UTC(2026,6,1,12)).toLocaleTimeString('en-GB',{timeZone:'Europe/Vilnius'})==='15:00:00');
const num=(l,o,x,v)=>{const s=new Intl.NumberFormat(l,o).format(x).replace(/\s/g,' ');t(l+' '+s,s===v)};
num('lt',{style:'currency',currency:'EUR'},1234.5,'1 234,50 €');num('en-US',{style:'currency',currency:'USD'},-1234.5,'-$1,234.50');num('de',{},1234567.891,'1.234.567,891');num('en',{notation:'compact'},1234567,'1.2M');num('en',{maximumFractionDigits:2},1.005,'1.01');
t('parts',new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric'}).formatToParts(D).map(p=>p.type).join()==='month,literal,day');
t('sorting',['ž','a','z','č','c'].sort(new Intl.Collator('lt').compare).join('')==='acčzž');t('words',[...new Intl.Segmenter('en',{granularity:'word'}).segment("it's ok")].length===3);t('plural',new Intl.PluralRules('lt').select(21)==='one');
let bad=0;try{new Intl.DateTimeFormat('en',{timeZone:'nowhere'})}catch(e){bad=e instanceof RangeError}t('time zone refused',bad);
const P=q=>new Promise((a,b)=>{q.onsuccess=()=>a(q.result);q.onerror=()=>b(q.error)});const q=indexedDB.open('t',2);q.onupgradeneeded=()=>{const s=q.result.createObjectStore('n',{keyPath:'id',autoIncrement:true});s.createIndex('by','name');s.put({name:'z'})};const db=await P(q);
let tx=db.transaction('n','readwrite'),s=tx.objectStore('n');s.add({name:'b'});s.add({name:'a'});t('index',(await P(s.index('by').getAll())).map(v=>v.name+v.id).join()==='a3,b2,z1');
const seen=[];await new Promise(ok=>{db.transaction('n').objectStore('n').openCursor(IDBKeyRange.lowerBound(1,true),'prev').onsuccess=e=>{const c=e.target.result;if(!c)return ok();seen.push(c.key);c.continue()}});t('cursor '+seen,seen.join()==='3,2');
tx=db.transaction('n','readwrite');tx.objectStore('n').clear();tx.abort();t('taken back',await P(db.transaction('n').objectStore('n').count())===3);
let name;try{await P(db.transaction('n','readwrite').objectStore('n').add({id:1}))}catch(e){name=e.name}t('taken '+name,name==='ConstraintError');
const later=indexedDB.open('t',1);let older;try{await P(later)}catch(e){older=e.name}t('version',older==='VersionError');
const bytes=new Uint8Array([0,255,128,10]);t('blob',new Uint8Array(await new Blob([bytes,'é']).arrayBuffer()).join()==='0,255,128,10,195,169');
const pack=async f=>{const z=new Response(new Blob(['ąbc'.repeat(50)]).stream().pipeThrough(new CompressionStream(f)));return new Response(z.body.pipeThrough(new DecompressionStream(f))).text()};for(const f of ['gzip','deflate','deflate-raw'])t(f,await pack(f)==='ąbc'.repeat(50));
const real=Uint8Array.from(atob('H4sIAAAAAAAC/8tIzcnJV8gYJUfJUXKUHPQkAEVEn2iwBAAA'),c=>c.charCodeAt(0));t('gunzip',await new Response(new Blob([real]).stream().pipeThrough(new DecompressionStream('gzip'))).text()==='hello '.repeat(200));
let broken;try{await new Response(new Blob([real.slice(0,20)]).stream().pipeThrough(new DecompressionStream('gzip'))).text()}catch{broken=1}t('broken gzip',broken);
const sh=st.sheet;sh.insertRule('u{top:1px}',2);sh.deleteRule(0);t('rules',sh.cssRules.length===2&&sh.cssRules[0].type===4&&sh.cssRules[0].cssRules[0].selectorText==='b'&&sh.cssRules[1].style.top==='1px');
t('others',Map.groupBy([1,2,3],v=>v%2).size===2&&new DOMMatrix('translate(5px,6px) scale(2)').transformPoint({x:1,y:1}).x===7&&AbortSignal.any([AbortSignal.abort()]).aborted&&new URLPattern({pathname:'/a/:id'}).exec('https://x.lt/a/7').pathname.groups.id==='7'&&new URLPattern({pathname:'/a/:id'}).exec('https://x.lt/b')===null&&document.createElementNS('http://www.w3.org/2000/svg','svg') instanceof SVGSVGElement);
const x=cv.getContext('2d');x.fillStyle='red';t('color',x.fillStyle==='#ff0000');x.fillStyle='nonsense';t('no color',x.fillStyle==='#ff0000');x.fillRect(0,0,10,10);x.fillRect(20,0,10,10);x.save();x.translate(50,0);x.scale(2,2);x.fillStyle='rgb(0 0 255 / 50%)';x.beginPath();x.rect(0,0,5,5);x.fill();x.restore();x.fillText('<b>&',5,40);t('measure',x.measureText('mmm').width>x.measureText('iii').width);t('no 3d',cv.getContext('webgl')===null);
document.getElementById('o').textContent='failed: ['+r.join(' | ')+']'})().catch(e=>{document.getElementById('o').textContent='threw '+e+e.stack})</script>"""


class Tab:
    """The part of browser.py that talks to an Engine, without a screen."""

    def __init__(self, url, html, dark=False):
        self.eng, self.page, self.other = engine.Engine(url, html, dark=dark), None, []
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

    made = Tab(here + "/", """<title>T</title><p id=out></p><dialog id=d open><form method=dialog onsubmit="say('asked', 1)"><button id=k value=yes>Go on</button></form></dialog>
      <script>
      const say = (k, v) => { out.innerHTML += ` ${k}=${v};` };
      const add = (src, k) => { const s = document.createElement('script'); s.onload = () => say(k, window[k]); s.onerror = () => say(k, 'error'); s.src = src; document.head.appendChild(s); return s; };
      const url = URL.createObjectURL(new Blob(['window.blob = "ran"'], { type: 'text/javascript' }));
      add(url, 'blob'); fetch(url).then(r => r.text()).then(t => { say('read', t.length); });
      URL.revokeObjectURL(url); fetch(url).catch(() => say('late', 'no')); setTimeout(() => add(url, 'gone'), 1200);
      add('data:text/javascript,window.data%20=%20"ran"', 'data'); add('data:text/javascript;base64,d2luZG93LmI2ND0icmFuIg==', 'b64');
      d.addEventListener('close', () => say('closed', d.returnValue + d.open));
      setTimeout(() => say('end', 1), 1500);
      </script>""")
    made.wait(lambda: "end=1" in made.text())
    check("scripts from blob: and data: addresses", all(t in made.text() for t in ("blob=ran;", "read=19;", "late=no;", "gone=error;", "data=ran;", "b64=ran;")),
          made.text())
    made.act("click", lambda n: isinstance(n, Field) and n.label() == "Go on")
    check("a dialog's form closes it, and sends nothing", "asked=1;" in made.text() and "closed=yesfalse;" in made.text()
          and not [k for k, _ in made.other if k == "nav"], (made.text(), made.other))
    made.eng.stop()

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

    rel = Tab(there + "/", """<link id=l rel="preload x"><p id=o></p><script>
      const r = l.relList, had = [r.length, r.contains('x'), r.supports('modulepreload'), r.supports('nonsense')];
      r.add('y', 'x'); r.remove('preload'); r.toggle('z'); r.replace('y', 'w');
      o.textContent = JSON.stringify([had, l.rel, [...r].length, o.relList === undefined]);</script>""")
    check("link roles as a list", '[[2,true,true,false],"x w z",3,true]' in rel.text(), rel.text())
    rel.eng.stop()

    # Quick ways to find elements against linkedom's own: ":empty" is something only that knows.
    pick = Tab(there + "/", """<p id=o></p><div id=box></div><script>
      let seed = 7; const r = n => (seed = (seed * 1103515245 + 12345) % 2147483648, (seed >> 8) % n), of = a => a[r(a.length)];
      const tags = ['div', 'span', 'a', 'ul', 'template', 'svg', 'p'], words = ['a', 'b', 'c', 'a-b', 'ab'];
      const grow = d => { let s = ''; for (let i = r(4) + 1; i--;) { const t = of(tags);
        s += `<${t}${r(2) ? ` class="${of(words)} ${of(words)}"` : ''}${r(4) ? '' : ` id=${of(words)}`}${r(3) ? '' : ` data-x="${of(words)}"`}${r(5) ? '' : ' title=""'}>${d ? grow(d - 1) : 'x'}</${t}>`; } return s; };
      const part = () => { let s = of(['', '', '*', ...tags]); for (let i = r(3); i--;) s += of(['.' + of(words), '#' + of(words), '[data-x]', `[data-x="${of(words)}"]`, `[data-x^=${of(words)}]`, `[data-x$='${of(words)}']`, `[class*="${of(words)}"]`, `[class~=${of(words)}]`, '[title]']); return s || '.a'; };
      const rule = () => { let s = part(); for (let i = r(3); i--;) s += of([' ', ' > ', '>', ', ']) + part(); return s; };
      const same = (x, y) => x.length === y.length && [...x].every((n, i) => n === y[i]), wrong = []; let hits = 0;
      for (let turn = 0; turn < 12; turn++) {
        box.innerHTML = grow(4);
        for (const n of [...box.querySelectorAll('span')].slice(0, 5)) r(2) ? n.classList.add(of(words)) : r(2) ? n.className = of(words) : n.remove();
        const loose = document.createElement('div'); loose.innerHTML = grow(2);
        for (const root of [document, box, loose, box.firstElementChild || box]) for (let i = 0; i < 12; i++) {
          const s = rule(), slow = s + ',zz:empty', all = root.querySelectorAll(s); hits += all.length;
          if (!same(all, root.querySelectorAll(slow)) || root.querySelector(s) !== root.querySelector(slow)) wrong.push('all ' + s);
          for (const n of [...root.querySelectorAll('*')].slice(0, 4)) if (n.matches(s) !== n.matches(slow) || n.closest(s) !== n.closest(slow)) wrong.push('one ' + s);
        }
        for (const w of words) if (document.getElementById(w) !== document.querySelector('#' + w + ',zz:empty') || !same(box.getElementsByClassName(w), box.querySelectorAll('.' + w + ',zz:empty'))) wrong.push('get ' + w);
      }
      o.textContent = `hits ${hits > 100} wrong ${wrong.length} ${wrong.slice(0, 5)}`;</script>""".replace("turn < 12", "turn < %d" % max(4, 12 // SLOW)))
    check("elements are found as before", "hits true wrong 0" in pick.text(), pick.text())
    pick.eng.stop()

    late = Tab(there + "/", MODERN)
    late.wait(lambda: "failed" in late.text() or "threw" in late.text())
    check("modern JavaScript", "failed: []" in late.text(), late.text())
    late.eng.stop()

    more = Tab(here + "/", NEWER)
    more.wait(lambda: "failed" in more.text() or "threw" in more.text())
    check("newer JavaScript", "failed: []" in more.text(), more.text()[:1500])
    check("a canvas becomes a drawing", '<canvas data-drawn id="cv" width="100" height="50"><svg ' in more.page.html
          and 'd="M0 0H10V10H0ZM20 0H30V10H20Z" fill="#ff0000"' in more.page.html
          and 'd="M50 0H60V10H50Z" fill="#0000ff" fill-opacity="0.5"' in more.page.html
          and ">&lt;b&gt;&amp;</text>" in more.page.html, more.page.html)
    more.eng.stop()
    busy = Tab(here + "/", """<canvas id=c width=50 height=50></canvas><script>const x = c.getContext('2d'); let n = 0;
        (function go() { x.clearRect(0, 0, 50, 50); x.fillRect(0, 0, 1 + n++ % 40, 9); requestAnimationFrame(go) })()</script>""")
    pages, last, gap, end = set(), time.time(), 0, time.time() + 25 * SLOW
    while time.time() < end and gap < 3:        # twelve pictures as fast as they come, then one every 4 seconds
        busy.pump()
        if busy.page.serial not in pages:
            pages.add(busy.page.serial)
            last = time.time()
        gap = time.time() - last
        time.sleep(0.02)
    busy.eng.stop()
    check("a canvas that never rests slows down", len(pages) >= 2 and gap >= 3, (len(pages), gap))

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

    likes = []
    for dark in (False, True):
        one = Tab(here + "/", "<p id=p></p><script>p.textContent = matchMedia('(prefers-color-scheme: dark)').matches</script>", dark)
        likes.append("true" if "true" in one.page.html else "false")
        one.eng.stop()
    check("scripts know whether dark colors are wanted", likes == ["false", "true"], likes)
    one = Tab(here + "/", """<x-a><p>light</p></x-a><x-a></x-a><script>customElements.define('x-a', class extends HTMLElement {
        constructor() { super(); const r = this.attachShadow({mode: 'open'}), s = new CSSStyleSheet();
          r.innerHTML = '<style>:host{color:red}:host([b]) a{color:blue}::slotted(p){margin:0}</style><slot></slot>';
          s.replaceSync('b{color:green}'); r.adoptedStyleSheets = [s]; } })</script>""")
    one.eng.stop()
    html = one.page.html
    check("styles of a component stay in it", html.count("<style>") == 2 and html.count('<x-a data-scope="1 2">') == 2 and
          ':where([data-scope~="1"]){&{color:red}&:is([b]) a{color:blue}slot>:is(p){margin:0}}' in html and
          ':where([data-scope~="2"]){b{color:green}' in html, html)
    one = Tab(here + "/", """<x-b><template shadowrootmode="open"><b>made</b><x-c><template shadowrootmode="open"><i>deep</i></template></x-c>
        <slot></slot></template><u>light</u></x-b><x-d><template shadowrootmode="open">old</template></x-d><p id=p></p><script>
        customElements.define('x-d', class extends HTMLElement { constructor() { super(); this.attachShadow({mode: 'open'}).innerHTML = 'new'; } });
        p.textContent = document.querySelector('x-b').shadowRoot.querySelector('b').textContent + document.querySelectorAll('template').length</script>""")
    one.eng.stop()
    check("components that come ready-made in the HTML", " ".join(one.text().split()) == "made deep light new made0", one.text())
    one = Tab(here + "/", """<form name=dl><input name=q value=7><input name=action value=1><input type=radio name=r value=1>
        <input type=radio name=r value=2 checked></form><img name=pic><p id=p></p><script>
        const r = [typeof document.dl.submit, document.dl.q.value, dl.q.value, document.dl.r.value, document.pic.tagName,
          typeof document.dl.action, document.dl.nothing];
        document.body.insertAdjacentHTML('beforeend', '<form name=late><input name=z value=3></form>');
        r.push(document.forms.late.z.value, document.late.z.value);
        p.textContent = r.join(' ');</script>""")
    one.eng.stop()
    check("forms and fields by their name", "function 7 7 2 IMG string  3 3" in one.page.html, one.text())
    stuck = engine.Engine(here + "/", "<script>for(;;);</script>")
    time.sleep(0.5)
    stuck.stop()
    stuck.proc.wait(5)
    check("a stuck page can be left at once", stuck.proc.poll() is not None)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
