/*
 * The page environment: a DOM (linkedom) plus the browser APIs sites expect.
 *
 * There is no layout engine. browser.py draws the page; this file runs the
 * page's scripts, and whenever they change the document it sends the new
 * content over. Anything about size or position is a plausible constant.
 */
import './prelude.js';
import 'core-js/actual/url';
import 'core-js/actual/url-search-params';
import 'core-js/actual/structured-clone';
import 'core-js/actual/atob';
import 'core-js/actual/btoa';
import { parseHTML } from 'linkedom';
import { MUTATION_OBSERVER, NEXT, VALUE } from 'linkedom-symbols';
import { WRITTEN, touch, speedUpStyles, speedUpParser, speedUpClasses, speedUpDom, escapeText, escapeAttribute, eachAttribute, eachChild } from './fast.js';
import { addCanvas, contextOf } from './canvas.js';
import { addExtras } from './extras.js';
import { ReadableStream, addModern, drain, mediaMatches, preferDark, sha256 } from './modern.js';
import { addEvents } from './events.js';
import { addFiner } from './finer.js';
import { addSlots, shownAt } from './slots.js';
import { EVENTS, addMedia } from './media.js';
import { addNewer, knownProperty, nameThings } from './newer.js';
import { addFrames } from './frames.js';
import { addQuietAudio } from './quiet.js';

const host = globalThis.__host;
host.symbols(NEXT, VALUE);
speedUpParser();
speedUpClasses(parseHTML('<i></i>').document);
delete globalThis.__host;

// Keep originals: pages overwrite globals.
const { JSON, Promise, Map, Set, WeakMap, WeakSet, Error, TypeError, Date, Array, Object,
        String, Math, Uint8Array, ArrayBuffer, Symbol, Proxy, Reflect, URL, URLSearchParams } = globalThis;
const G = globalThis;
const stringify = JSON.stringify, parse = JSON.parse;
const send = m => host.send(stringify(m));
const { recv, eval: evaluate, random, raw, unpack, keep, jobs } = host;
/** A message from the browser. Compiled code may have come right behind it. */
const receive = line => { const m = parse(line); if (m.raw) m.code = raw(); return m; };
const clock = Date.now.bind(Date);

let document, window = G, base = 'about:blank', docURL, cookies = '';
let dirty = false, lastSent = 0, loaded = false, started = 0, gesture = 0;
const log = (...a) => send({ t: 'log', m: a.map(x => {
  try { return x instanceof Error ? x + '\n' + (x.stack || '').slice(0, 300) : typeof x === 'object' ? stringify(x) : String(x); }
  catch { return '?'; } }).join(' ').slice(0, 500) });

// ------------------------------------------------------------------ network
let serial = 0;
const waiting = new Map();
const backlog = [];

function ask(message, done) {
  const id = ++serial;
  waiting.set(id, done);
  send({ ...message, id });
  return id;
}
/** Block until the answer arrives; everything else queues up behind it. */
function askSync(message, timeout = 30000) {
  let answer;
  const id = ask(message, a => { answer = a; });
  const end = clock() + timeout;
  while (!answer) {
    const left = end - clock();
    const line = left > 0 ? recv(left) : null;
    if (line === null) { waiting.delete(id); return { error: 'timeout' }; }
    const m = receive(line);
    if (m.id === id) { waiting.delete(id); answer = m; } else backlog.push(m);
  }
  return answer;
}

const TRACKERS = /(^|\.)(googletagmanager\.com|google-analytics\.com|googlesyndication\.com|googleadservices\.com|doubleclick\.net|adtrafficquality\.google|connect\.facebook\.net|hotjar\.com|clarity\.ms|scorecardresearch\.com|quantserve\.com|criteo\.(com|net)|taboola\.com|outbrain\.com|amazon-adsystem\.com|adnxs\.com|cloudflareinsights\.com|segment\.(com|io)|mixpanel\.com|newrelic\.com|nr-data\.net|sentry-cdn\.com|cookielaw\.org|onetrust\.com|consensu\.org|chartbeat\.com|parsely\.com|bat\.bing\.com|mc\.yandex\.ru|plausible\.io|matomo\.cloud|disqus\.com)$/;
let allowAds = false;
const blocked = url => { try { return !allowAds && TRACKERS.test(new URL(url).hostname); } catch { return true; } };

const absolute = (u, b = base) => { try { return new URL(String(u), b).href; } catch { return null; } };

class Headers {
  #m = new Map();
  constructor(init) {
    if (!init) return;
    const pairs = init instanceof Headers || Array.isArray(init) || typeof init[Symbol.iterator] === 'function' ? init : Object.entries(init);
    for (const [k, v] of pairs) this.append(k, v);
  }
  append(k, v) { k = String(k).toLowerCase(); this.#m.set(k, this.#m.has(k) ? this.#m.get(k) + ', ' + v : String(v)); }
  set(k, v) { this.#m.set(String(k).toLowerCase(), String(v)); }
  get(k) { return this.#m.get(String(k).toLowerCase()) ?? null; }
  has(k) { return this.#m.has(String(k).toLowerCase()); }
  getSetCookie() { return []; }
  delete(k) { this.#m.delete(String(k).toLowerCase()); }
  forEach(f, self) { for (const [k, v] of this.#m) f.call(self, v, k, this); }
  keys() { return this.#m.keys(); } values() { return this.#m.values(); }
  entries() { return this.#m.entries(); } [Symbol.iterator]() { return this.#m.entries(); }
}

const utf8 = {
  encode(s) {
    s = String(s); const out = [];
    for (const ch of s) {
      let c = ch.codePointAt(0);
      if (c >= 0xd800 && c < 0xe000) c = 0xfffd;
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | c >> 6, 0x80 | c & 63);
      else if (c < 0x10000) out.push(0xe0 | c >> 12, 0x80 | c >> 6 & 63, 0x80 | c & 63);
      else out.push(0xf0 | c >> 18, 0x80 | c >> 12 & 63, 0x80 | c >> 6 & 63, 0x80 | c & 63);
    }
    return new Uint8Array(out);
  },
  decode(data) {
    if (data == null) return '';
    const b = data instanceof ArrayBuffer ? new Uint8Array(data) : new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
    let s = '', i = b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf ? 3 : 0;
    while (i < b.length) {
      const c = b[i++];
      const n = c < 0x80 ? 0 : c >= 0xc2 && c < 0xe0 ? 1 : c >= 0xe0 && c < 0xf0 ? 2 : c >= 0xf0 && c < 0xf5 ? 3 : -1;
      if (!n) { s += String.fromCharCode(c); continue; }
      let v = c & (0x3f >> n), k = 0;
      while (n > 0 && k < n && (b[i] & 0xc0) === 0x80) { v = v << 6 | b[i++] & 63; k++; }
      s += n > 0 && k === n && v <= 0x10ffff ? String.fromCodePoint(v) : '\ufffd';
    }
    return s;
  },
};
class TextEncoder { get encoding() { return 'utf-8'; } encode(s = '') { return utf8.encode(s); } }
class TextDecoder { constructor(e = 'utf-8') { this.encoding = String(e).toLowerCase(); } decode(d) { return utf8.decode(d); } }

class Blob {
  #parts; #bytes; #text;
  constructor(parts = [], o = {}) {
    this.type = o.type || '';
    this.#parts = [...parts].map(p => typeof p === 'string' || p instanceof Blob ? p : p instanceof ArrayBuffer ? new Uint8Array(p.slice(0)) : ArrayBuffer.isView(p) ? new Uint8Array(p.buffer.slice(p.byteOffset, p.byteOffset + p.byteLength)) : String(p));
  }
  get _s() { return this.#text ??= this.#parts.every(p => typeof p === 'string') ? this.#parts.join('') : utf8.decode(this._bytes()); }
  _bytes() {
    if (this.#bytes) return this.#bytes;
    const all = this.#parts.map(p => typeof p === 'string' ? utf8.encode(p) : p instanceof Blob ? p._bytes() : p), out = new Uint8Array(all.reduce((n, b) => n + b.length, 0));
    let at = 0; for (const b of all) { out.set(b, at); at += b.length; }
    return this.#bytes = out;
  }
  /** What engine.py puts a request together from: text, { b: base64 } and { f: a file the reader chose, from, to }. */
  _wire() { return this.#parts.flatMap(p => typeof p === 'string' ? [p] : p instanceof Blob ? p._wire() : [{ b: btoa(binary(p)) }]); }
  get size() { return this._bytes().length; }
  text() { return Promise.resolve(this._s); }
  arrayBuffer() { return Promise.resolve(this._bytes().slice().buffer); } bytes() { return Promise.resolve(this._bytes().slice()); }
  stream() { return new ReadableStream({ start: c => { if (this.size) c.enqueue(this._bytes().slice()); c.close(); } }); }
  slice(a, b, type) { return new Blob([this._bytes().slice(a, b)], { type }); }
}
/** Addresses that need no network: blob: ones that the page made itself, and data: ones. */
const blobs = new Map(), leaving = new Map();   // leaving: taken back, but a script added just before may still need it
function blobURL(b) {
  if (!(b instanceof Blob)) return 'about:blank';
  const id = [8, 4, 4, 4, 12].map(n => Array.from({ length: n }, () => (random() & 15).toString(16)).join('')).join('-');
  const url = `blob:${docURL.origin}/${id}`;
  blobs.set(url, b);
  return url;
}
/** { type, body } of such an address, or null. */
function local(url, script) {
  const key = String(url).split('#')[0], b = blobs.get(key) || script && leaving.get(key);
  if (b) return { type: b.type, body: b._s };
  const m = /^data:([^,]*),([^#]*)/i.exec(url);
  if (!m) return null;
  try {
    const text = decodeURIComponent(m[2].replace(/%(?![0-9a-f]{2})/gi, '%25'));
    return { type: m[1].replace(/;\s*base64\s*$/i, '') || 'text/plain', body: /;\s*base64\s*$/i.test(m[1]) ? utf8.decode(Uint8Array.from(G.atob(text), c => c.charCodeAt(0))) : text };
  } catch { return null; }
}
/** The bytes behind such an address, as base64. */
function bytesOf(url) {
  const b = blobs.get(String(url).split('#')[0]);
  if (b) try { return btoa(binary(b._bytes())); } catch { return null; }
  const m = /^data:([^,]*),([^#]*)/i.exec(url);
  if (!m) return null;
  try { const text = decodeURIComponent(m[2].replace(/%(?![0-9a-f]{2})/gi, '%25')); return /;\s*base64\s*$/i.test(m[1]) ? btoa(G.atob(text)) : btoa(binary(utf8.encode(text))); } catch { return null; }
}
class File extends Blob { constructor(p, name, o = {}) { super(p, o); this.name = String(name); this.lastModified = o.lastModified ?? Date.now(); this.webkitRelativePath = ''; } }
/** A file from the card. Its contents only come along when it is small; engine.py has them in any case. */
class Chosen extends File {
  #f; #from; #to; #data;
  constructor(m, from = 0, to = m.size, type = m.type) { super([], m.name, { type, lastModified: m.time }); this.#f = m; this.#from = from; this.#to = to; }
  get size() { return this.#to - this.#from; }
  _wire() { return this.size ? [{ f: this.#f.token, from: this.#from, to: this.#to }] : []; }
  _bytes() {
    if (this.#f.data === undefined && this.size) throw Object.assign(new Error('The file is too large to be read here'), { name: 'NotReadableError' });
    if (typeof this.#f.data === 'string') this.#f.data = Uint8Array.from(G.atob(this.#f.data), c => c.charCodeAt(0));
    return this.#data ??= this.size ? this.#f.data.slice(this.#from, this.#to) : new Uint8Array(0);
  }
  get _s() { return utf8.decode(this._bytes()); }
  async text() { return this._s; } async arrayBuffer() { return this._bytes().slice().buffer; } async bytes() { return this._bytes().slice(); }
  slice(a = 0, b = this.size, type = '') {
    const at = n => Math.max(0, Math.min(this.size, n < 0 ? this.size + n : n)), from = at(a);
    return new Chosen(this.#f, this.#from + from, this.#from + Math.max(from, at(b)), type);
  }
}
/** What was chosen for an <input type=file>: a list that also has item(). */
const chosen = new WeakMap();
const isFile = n => n && n.localName === 'input' && /^file$/i.test(n.getAttribute('type') || '');
const fileList = list => Object.defineProperty([...list], 'item', { value(i) { return this[i] || null; } });
function choose(node, files) {
  chosen.set(node, fileList(files));
  touch(node); dirty = true;
  // As every browser has it: the name without its folder, and setting it can only take the files away.
  Object.defineProperty(node, 'value', { configurable: true, get: () => chosen.get(node).length ? 'C:\\fakepath\\' + chosen.get(node)[0].name : '', set: v => { if (!v) choose(node, []); } });
}
function filesOf(node) { if (!chosen.has(node)) chosen.set(node, fileList([])); return chosen.get(node); }
/** The file field that a label is for. */
function fileFor(label) { const f = label.getAttribute('for'), n = f ? document.getElementById(f) : label.querySelector('input'); return isFile(n) ? n : null; }

class FormData {
  #p = [];
  constructor(form, by) { if (form) this.#p = formEntries(form, by); }
  append(k, v, name) {
    if (v instanceof Blob && (name !== undefined || !(v instanceof File))) { const from = v; v = new File([from], name ?? 'blob', { type: from.type }); }
    this.#p.push([String(k), v instanceof Blob ? v : String(v)]);
  }
  set(k, v, name) { this.delete(k); this.append(k, v, name); }
  get(k) { const e = this.#p.find(p => p[0] === k); return e ? e[1] : null; }
  getAll(k) { return this.#p.filter(p => p[0] === k).map(p => p[1]); }
  has(k) { return this.#p.some(p => p[0] === k); }
  delete(k) { this.#p = this.#p.filter(p => p[0] !== k); }
  forEach(f) { for (const [k, v] of this.#p) f(v, k, this); }
  keys() { return this.#p.map(p => p[0]).values(); } values() { return this.#p.map(p => p[1]).values(); }
  entries() { return this.#p.values(); } [Symbol.iterator]() { return this.#p.values(); }
}

const inOne = parts => parts.every(p => typeof p === 'string') ? parts.join('') : parts;
function encodeBody(body, headers) {
  if (body == null) return null;
  let type = null;
  if (body instanceof URLSearchParams) { type = 'application/x-www-form-urlencoded;charset=UTF-8'; body = body.toString(); }
  else if (body instanceof FormData) {
    const mark = '----handheld' + random() + random();
    type = 'multipart/form-data; boundary=' + mark;
    const parts = [], named = s => String(s).replace(/\r?\n|\r/g, '%0D%0A').replace(/"/g, '%22');
    for (const [k, v] of body) {
      parts.push(`--${mark}\r\nContent-Disposition: form-data; name="${named(k)}"`);
      if (v instanceof Blob) parts.push(`; filename="${named(v.name)}"\r\nContent-Type: ${named(v.type || 'application/octet-stream')}\r\n\r\n`, ...v._wire(), '\r\n');
      else parts.push(`\r\n\r\n${v}\r\n`);
    }
    body = inOne([...parts, `--${mark}--\r\n`]);
  } else if (body instanceof Blob) { type = body.type; body = inOne(body._wire()); }
  else if (body.byteLength !== undefined) body = inOne(new Blob([body])._wire());
  else { type = 'text/plain;charset=UTF-8'; body = String(body); }
  if (type && !headers.has('content-type')) headers.set('content-type', type);
  return body;
}

const wire = (url, method, headers, body, credentials, binary) =>
  ({ t: 'fetch', url, method, headers: Object.fromEntries(headers), body, credentials, binary });

class Response {
  constructor(body = null, o = {}) {
    this.status = o.status ?? 200; this.statusText = o.statusText || '';
    this.headers = new Headers(o.headers); this.url = o.url || '';
    this.ok = this.status >= 200 && this.status < 300;
    this.type = 'basic'; this.redirected = !!o.redirected; this.bodyUsed = false; this._b = body;
  }
  #take() {
    if (this.bodyUsed) return Promise.reject(new TypeError('body already used'));
    this.bodyUsed = true;
    return this._b instanceof ReadableStream ? drain(this._b) : Promise.resolve(this._b);
  }
  get body() {
    if (this._b == null || this._b instanceof ReadableStream) return this._b;
    if (!this._stream) this._stream = new ReadableStream({ start: c => this.arrayBuffer().then(b => { if (b.byteLength) c.enqueue(new Uint8Array(b)); c.close(); }, e => c.error(e)) });
    return this._stream;
  }
  text() { return this.#take().then(b => b == null ? '' : typeof b === 'string' ? b : b instanceof Blob ? b._s : utf8.decode(b)); }
  bytes() { return this.arrayBuffer().then(b => new Uint8Array(b)); }
  json() { return this.text().then(parse); }
  blob() { return this.#take().then(b => new Blob(b == null ? [] : [b], { type: this.headers.get('content-type') || '' })); }
  arrayBuffer() { return this.#take().then(b => b == null ? new ArrayBuffer(0) : typeof b === 'string' ? utf8.encode(b).buffer : b instanceof Blob ? b.arrayBuffer() : b.buffer || b); }
  clone() { const r = new Response(this._b, this); r.url = this.url; return r; }
  static json(v, o) { return new Response(stringify(v), o); }
  static error() { return new Response(null, { status: 0 }); }
}
class Request {
  constructor(input, o = {}) {
    const from = input instanceof Request ? input : {};
    this.url = absolute(from.url || input); this.method = (o.method || from.method || 'GET').toUpperCase();
    this.headers = new Headers(o.headers || from.headers); this._body = o.body ?? from._body ?? null;
    this.credentials = o.credentials || from.credentials || 'same-origin'; this.signal = o.signal || from.signal || null; this.mode = o.mode || from.mode || 'cors'; this.cache = o.cache || 'default'; this.redirect = o.redirect || 'follow'; this.referrer = 'about:client'; this.integrity = o.integrity || ''; this.keepalive = !!o.keepalive;
  }
  clone() { return new Request(this); }
  text() { return Promise.resolve(this._body == null ? '' : String(this._body)); }
}

function fetch(input, options) {
  return new Promise((resolve, reject) => {
    const r = new Request(input, options);
    const fail = why => reject(new TypeError('Failed to fetch: ' + why));
    const here = local(r.url);
    if (here) return resolve(new Response(here.body, { url: r.url, headers: { 'content-type': here.type } }));
    if (!r.url || !/^https?:/.test(r.url) || blocked(r.url)) return fail(r.url || input);
    const stop = () => reject(r.signal.reason);
    if (r.signal) { if (r.signal.aborted) return stop(); r.signal.addEventListener('abort', stop); }
    const body = encodeBody(r._body, r.headers);
    ask(wire(r.url, r.method, r.headers, body, r.credentials), a => {
      if (a.error) return fail(a.error);
      const res = new Response(a.body, { status: a.status, headers: a.headers, url: a.url, redirected: a.url !== r.url });
      resolve(res);
    });
  });
}

// ------------------------------------------------------------------ timers
let timers = new Map(), timerId = 0;
function addTimer(f, ms, args, every) {
  ms = +ms || 0;
  // A tiny CPU on batteries: long-lived animation loops get slowed down.
  const calm = loaded && clock() - Math.max(started, gesture) > (working || embeds && embeds.any() ? 120000 : 10000);     // a check has work to do
  const least = calm ? 250 : every ? 30 : 0;
  timers.set(++timerId, { f, args, at: clock() + Math.max(ms, least), every: every ? Math.max(ms, 30) : 0 });
  return timerId;
}
const G_setTimeout = (f, ms, ...a) => addTimer(f, ms, a, false);
function guard(f, self, ...args) {
  try { return typeof f === 'function' ? f.apply(self, args) : f && f.handleEvent ? f.handleEvent(...args) : evaluate(String(f), 'timer', false); }
  catch (e) { problem(e); }
}
let inProblem = false;
function problem(e) {
  log(e);
  if (inProblem) return;
  inProblem = true;
  try { const ev = new window.ErrorEvent('error', { cancelable: true }); ev.error = e; ev.message = 'Uncaught ' + e; ev.filename = base; ev.lineno = ev.colno = 0; listeners.dispatch('error', ev); if (typeof G.onerror === 'function') G.onerror('Uncaught ' + e, base, 0, 0, e); } catch {}
  inProblem = false;
}

// ------------------------------------------------------------------ window events
/** { signal } ends a listener. False: it has already. */
function until(o, stop) {
  const signal = o && typeof o === 'object' && o.signal;
  if (!signal) return true;
  if (signal.aborted) return false;
  signal.addEventListener('abort', stop); return true;
}
/** What events.js says: add(target, type, f, options), remove(...), dispatch(target, event). */
let events = null;
const listeners = { dispatch: (type, ev) => events.dispatch(G, ev) };
/** Events that did not come from a script, for isTrusted. pretended: a script calls click(). */
const real = new WeakSet();
let pretended = false;
function byScript(f) { const before = pretended; pretended = true; try { f(); } finally { pretended = before; } }
function messageEvent(data, more) {
  const e = new G.MessageEvent('message', { data });
  for (const [k, value] of Object.entries({ origin: '', source: null, ports: [], lastEventId: '', ...more })) Object.defineProperty(e, k, { configurable: true, value });
  real.add(e);
  return e;
}
const KIND = { submit: 'SubmitEvent', input: 'InputEvent', keydown: 'KeyboardEvent', keyup: 'KeyboardEvent', keypress: 'KeyboardEvent', focus: 'FocusEvent', blur: 'FocusEvent', focusin: 'FocusEvent', focusout: 'FocusEvent' };
function fire(target, type, init = {}, Kind) {
  const ev = new (Kind || window[KIND[type]] || window.Event)(type, { bubbles: true, cancelable: true, composed: true, ...init });
  for (const k in init) if (!(k in ev)) try { ev[k] = init[k]; } catch {}
  if (!pretended) real.add(ev);
  return events.dispatch(target, ev);
}

// ------------------------------------------------------------------ navigation
function navigate(to, replace = false, out = false) {         // out: of the frame that this is
  const url = absolute(to);
  if (!url) return;
  if (url.startsWith('javascript:')) return void guard(decodeURIComponent(url.slice(11)));
  if (url.split('#')[0] === docURL.href.split('#')[0] && url.includes('#')) {
    const old = docURL.href;
    docURL.href = url;
    if (old !== url) { if (replace) states[at] = [null, url]; else { states.length = ++at; states.push([null, url]); } }
    send({ t: 'url', url, jump: true, push: old !== url && !replace });
    if (old !== url) G_setTimeout(() => {
      const p = new window.PopStateEvent('popstate'); listeners.dispatch('popstate', p);     // routers listen to either
      const e = new window.HashChangeEvent('hashchange', { oldURL: old, newURL: url }); listeners.dispatch('hashchange', e); }, 0);
    return;
  }
  send({ t: 'nav', url, replace, out, user: clock() - gesture < 3000 });
}
let above = [];
const location = {
  assign: u => navigate(u), replace: u => navigate(u, true), reload: () => navigate(docURL.href, true),
  toString: () => docURL.href, get origin() { return docURL.origin; }, get ancestorOrigins() { return above; },
};
for (const k of ['href', 'protocol', 'host', 'hostname', 'port', 'pathname', 'search', 'hash'])
  Object.defineProperty(location, k, { enumerable: true, get: () => docURL[k], set: v => { if (k === 'href') return navigate(v); const u = new URL(docURL.href); u[k] = v; navigate(u.href); } });

const states = [[null, null]]; let at = 0;
function pushState(state, url, replace) {
  const next = url == null ? docURL.href : absolute(url);
  if (!next || new URL(next).origin !== docURL.origin) throw new Error('SecurityError');
  if (replace) states[at] = [state, next]; else { states.length = ++at; states.push([state, next]); }
  docURL.href = next; base = document.querySelector('base[href]') ? base : next;
  send({ t: 'url', url: next, push: !replace });
}
const history = {
  get length() { return states.length; }, get state() { return states[at] ? states[at][0] : null; }, scrollRestoration: 'auto',
  pushState: (s, _, u) => pushState(s, u, false), replaceState: (s, _, u) => pushState(s, u, true),
  go(n) {
    if (at + n < 0 || !states[at + n]) { if (n < 0) send({ t: 'back', user: clock() - gesture < 3000 }); return; }
    at += n; docURL.href = states[at][1]; send({ t: 'url', url: docURL.href, jump: docURL.href.includes('#') });
    G_setTimeout(() => { const e = new window.PopStateEvent('popstate', { state: history.state }); listeners.dispatch('popstate', e); }, 0);
  },
  back() { this.go(-1); }, forward() { this.go(1); },
};

// ------------------------------------------------------------------ storage
function storage(kind, data) {
  const m = new Map(Object.entries(data || {}));
  let size = 0;
  const api = {
    getItem: k => m.has(String(k)) ? m.get(String(k)) : null,
    setItem(k, v) { k = String(k); v = String(v); size += k.length + v.length; if (size > 2e6) throw new Error('QuotaExceededError'); m.set(k, v); send({ t: 'store', kind, k, v }); },
    removeItem(k) { if (m.delete(String(k))) send({ t: 'store', kind, k: String(k), v: null }); },
    clear() { m.clear(); send({ t: 'store', kind, k: null, v: null }); },
    key: i => [...m.keys()][i] ?? null,
  };
  return new Proxy(api, {
    get: (t, k) => k === 'length' ? m.size : k in t ? t[k] : typeof k === 'string' && m.has(k) ? m.get(k) : undefined,
    set: (t, k, v) => (t.setItem(k, v), true), has: (t, k) => k in t || m.has(k),
    deleteProperty: (t, k) => (t.removeItem(k), true), ownKeys: () => [...m.keys()],
    getOwnPropertyDescriptor: (t, k) => m.has(k) ? { value: m.get(k), enumerable: true, configurable: true, writable: true } : undefined,
  });
}

// ------------------------------------------------------------------ scripts
const created = new WeakSet(), done = new WeakSet();
let budget = 8e6;               // characters of script per page
const isScript = n => n && n.nodeType === 1 && n.localName === 'script';
const runnable = s => { const t = (s.getAttribute('type') || '').trim().toLowerCase(); return t === '' || t === 'module' || /^(text|application)\/(x-)?(java|ecma)script$/.test(t); };

const HOWLER = 'usingWebAudio';         // a name that stays when it is made small; engine.py looks for it in files
/** What to run for the browser's answer: '' if it came compiled, or else the source, to be kept compiled. */
function sourceOf(a, message) {
  if (a.howler) quiet.avoid();
  if (a.code) {
    if (unpack(a.code)) return '';
    a = askSync({ ...message, plain: true });
    if (a.error) throw new TypeError(a.error);
  }
  keep(a.key || '');
  return a.body;
}
/** top: no other code of the page is under way. Then promises go on before the script counts as over, and Next.js needs it to be so. */
function execute(node, code, name, module, length = code.length, top = true) {
  if ((budget -= length) < 0) return log('script budget used up, skipping', name);
  const before = document_current;
  document_current = module ? null : node;
  try {
    const r = evaluate(code, name, module);
    if (module && r && r.then) r.then(null, problem);
  } catch (e) { problem(e); }
  if (top) jobs();
  document_current = top ? null : before;
}
let document_current = null, quiet = null;

function runScript(node, sync) {
  if (done.has(node) || !runnable(node)) return;
  const src = node.getAttribute('src'), module = node.getAttribute('type') === 'module';
  if (!src && !node.textContent) return;
  done.add(node);
  if (node.hasAttribute('nomodule')) return;
  if (!src) { if (node.textContent.includes(HOWLER)) quiet.avoid(); return execute(node, node.textContent, base, module, undefined, sync); }
  const url = absolute(src);
  const finish = a => {
    if (a.error || a.status >= 400) { log('script failed', url, a.error || a.status); fire(node, 'error', { bubbles: false }); return; }
    if ((a.size ?? a.body.length) <= budget) execute(node, sourceOf(a, message), url, module, a.size);
    else log('script budget used up, skipping', url);
    fire(node, 'load', { bubbles: false });
  };
  const here = local(url, true);
  if (here) {
    const run = () => { execute(node, here.body, url.slice(0, 80), module); fire(node, 'load', { bubbles: false }); };
    if (sync) run(); else { pending++; G_setTimeout(() => { pending--; run(); }, 0); }
    return;
  }
  if (!url || !/^https?:/.test(url) || blocked(url)) return void G_setTimeout(() => fire(node, 'error', { bubbles: false }), 0);
  const message = { t: 'script', url, module };
  if (sync) finish(askSync(message)); else { pending++; ask(message, a => { pending--; finish(a); }); }
}
let pending = 0, referrer = '', embeds = null;     // embeds: see frames.js

let imports = {};
host.resolve = (from, name) => {
  const mapped = imports[name] ?? (() => { const p = Object.keys(imports).filter(k => k.endsWith('/') && name.startsWith(k)).sort((a, b) => b.length - a.length)[0]; return p && imports[p] + name.slice(p.length); })();
  if (mapped) return absolute(mapped, base);
  if (/^(data|blob):/i.test(name)) return name;
  if (!/^([./]|https?:)/.test(name)) throw new TypeError('cannot resolve module ' + name);
  const url = absolute(name, /^https?:/.test(from) ? from : base);
  if (!url || !/^https?:/.test(url)) throw new TypeError('bad module address');
  return url;
};
host.source = url => {
  const own = local(url, true);
  if (own) return /json/i.test(own.type) ? `export default ${own.body}` : own.body;
  if (/^(data|blob):/i.test(url)) throw new TypeError('cannot load module');
  const message = { t: 'script', url, module: true }, a = askSync(message);
  if (a.error || a.status >= 400) throw new TypeError('cannot load module ' + url);
  if ((budget -= a.size ?? a.body.length) < 0) throw new Error('script budget used up');
  return sourceOf(a, message);
};

// ------------------------------------------------------------------ DOM additions
let nextId = 0, newer, finer, slots;
const ids = new WeakMap(), byId = new Map();
const clickable = new WeakSet();
function idOf(node) {
  let id = ids.get(node);
  if (!id) { ids.set(node, id = ++nextId); byId.set(id, new G_WeakRef(node)); }
  return id;
}
const G_WeakRef = G.WeakRef;

// ------------------------------------------------------------------ sizes and places
/* pagehost knows them, but it works on its own time. So the first question about an element gets
 * a guess and marks it; from the next layout on, its real place comes along. Observers wait for that.
 * Right after the reader pressed something, a script waits for the answer instead, see settle. */
const MOST_WATCHED = 500, MOST_LOOKED_AT = 200;
const watched = new Set(), places = new Map();      // ids; id -> [x, y, w, h] on the page with its borders, in CSS pixels, and the edges, see Edge
const lookedAt = new Set();                         // those of them whose looks count, too: text like "display:flex;" comes last then
const Edge = { border: 4, padding: 8, margin: 12 }, SIDES = ['Left', 'Top', 'Right', 'Bottom'];
const batches = new Map();                          // number of a sent page -> the watched ids in it
const view = { y: 0, w: 640, h: 422, page: 422, known: false };
const observers = new Set(), wishes = new Map();    // those with targets; id -> where to scroll once it is known
let batch = 0;
function watch(node, looks) {
  const id = idOf(node);
  if (watched.has(id) ? looks && !lookedAt.has(id) && lookedAt.size < MOST_LOOKED_AT : watched.size < MOST_WATCHED) { watched.add(id); if (looks) lookedAt.add(id); touch(node); dirty = true; }
  return id;
}
function place(node, looks) {
  return node && node.isConnected ? places.get(watch(node, looks)) || null : null;
}
/** The same, but while the reader waits for what a press does, a menu should open at its first try and in its
 *  right place, and a chart or a row of pictures gets its real width when the page loads: what was never measured, or was hidden and may have been shown just now, is asked for at once. */
let patience = 0, settled = 0;                      // ms and times left for this, after a press and while the page loads
function surely(node, looks) {
  let p = place(node, looks);
  const open = () => !p || looks && !looksOf(p) && p[2] + p[3] > 0 || dirty && !(p[2] + p[3]);
  if (!open() || !node || !node.isConnected || working || settled < 1 || patience < 50 || loaded && (!view.known || clock() - gesture > 3000)) return p;
  let n = 0;
  for (let b = node.parentNode && node.parentNode.firstElementChild; b && n < 40; b = b.nextElementSibling, n++) if (b !== node) watch(b, looks);      // likely to be asked about next
  if (!loaded) for (const c of [...document.getElementsByTagName('canvas')].slice(0, 20)) if (c.parentNode) { watch(c); watch(c.parentNode); }       // charts look for their room
  const began = clock();
  settled--; push(true);
  for (const want = batch; ;) {
    const left = patience - (clock() - began), line = left > 0 ? recv(left) : null;
    if (line === null) { settled = 0; break; }
    const m = receive(line);
    if (m.t !== 'boxes') { backlog.push(m); continue; }
    if (measured(m, true)) G_setTimeout(() => fire(G, 'resize', { bubbles: false }), 0);
    if (m.n >= want) { G_setTimeout(look, 0); break; }
  }
  patience -= clock() - began;
  return p = place(node, looks);
}
function looksOf(p) {
  const text = p && p[p.length - 1];
  if (typeof text !== 'string') return p && p.looks || null;
  p.pop();
  return p.looks = Object.assign(Object.create(null), Object.fromEntries(text.split(';').filter(Boolean).map(x => { const at = x.indexOf(':'); return [x.slice(0, at), x.slice(at + 1)]; })));
}
const round2 = v => `${Math.round(v * 100) / 100}px`;
/** One of the widths around an element, like paddingLeft or borderTopWidth; undefined if it is not one or not known. */
function edge(e, k) {
  const m = /^(border|padding|margin)(Left|Top|Right|Bottom)?(Width|Style)?$/.exec(k);
  if (!m || !e || e.nodeType !== 1 || m[3] && m[1] !== 'border' || m[1] === 'border' && !m[3] || isRoot(e)) return;
  const p = place(e), at = s => p[Edge[m[1]] + SIDES.indexOf(s)] || 0;
  if (!p || !(p[2] + p[3])) return;
  const say = s => m[3] === 'Style' ? at(s) ? 'solid' : 'none' : round2(at(s));
  if (m[2]) return say(m[2]);
  const [l, t, r, b] = SIDES.map(say);
  return l !== r ? `${t} ${r} ${b} ${l}` : t !== b ? `${t} ${r} ${b}` : t !== r ? `${t} ${r}` : t;
}
/** For getComputedStyle: the styles are pagehost's business, so this is what can be told from here. */
const INLINE = new Set('a abbr b bdi bdo br cite code data dfn em font i img input kbd label mark q s samp select small span strong sub sup svg textarea time u var button canvas video audio'.split(' '));
function shownAs(e) {
  if (!e || e.nodeType !== 1) return 'block';
  const name = e.localName;
  if (e.hasAttribute('hidden') || /^(head|script|style|template|title|meta|link|noscript)$/.test(name) || name === 'dialog' && !e.hasAttribute('open') || e.hasAttribute('popover') && !e.hasAttribute('data-popover-open')) return 'none';
  return INLINE.has(name) ? /^(button|input|select|textarea)$/.test(name) ? 'inline-block' : 'inline' : { li: 'list-item', table: 'table', tr: 'table-row', td: 'table-cell', th: 'table-cell', tbody: 'table-row-group', thead: 'table-header-group' }[name] || 'block';
}
/** A CSS variable: from the style attributes around it, or what the page's own <style> gives the whole page. */
function variable(e, name) {
  for (let n = e; n && n.nodeType === 1; n = n.parentNode) { const v = n.style && n.getAttribute('style') && n.style.getPropertyValue(name); if (v) return v; }
  let found = '', near = Infinity;
  const want = new RegExp(`(?:^|[;{\\s])${name.replace(/[^\w-]/g, '\\$&')}\\s*:\\s*([^;}]*)`, 'g');
  for (const s of document.querySelectorAll('style')) {
    const css = s.textContent; if (css.length > 300000 || !css.includes(name)) continue;
    for (const m of css.matchAll(/([^{};]+)\{([^{}]*)\}/g)) {
      if (!m[2].includes(name)) continue;
      const values = [...m[2].matchAll(want)]; if (!values.length) continue;
      let depth = 0;      // the nearest one it is set on counts, and there the last rule
      try { for (let n = e; n && n.nodeType === 1 && depth <= near; n = n.parentNode, depth++) if (n.matches(m[1].trim())) { near = depth; found = values[values.length - 1][1].trim(); break; } } catch {}
    }
  }
  return found;
}
// What a property is as long as nothing is known about it. Scripts take these apart without looking first.
const INITIAL = Object.assign(Object.create(null), {
  visibility: 'visible', opacity: '1', position: 'static', overflow: 'visible', overflowX: 'visible', overflowY: 'visible', boxSizing: 'content-box',
  color: 'rgb(0, 0, 0)', backgroundColor: 'rgba(0, 0, 0, 0)', backgroundImage: 'none', backgroundPosition: '0% 0%', backgroundSize: 'auto', backgroundRepeat: 'repeat',
  fontSize: '16px', fontWeight: '400', fontStyle: 'normal', fontFamily: 'sans-serif', lineHeight: 'normal', letterSpacing: 'normal', wordSpacing: '0px',
  textAlign: 'start', textTransform: 'none', textDecoration: 'none', textIndent: '0px', textOverflow: 'clip', whiteSpace: 'normal', wordBreak: 'normal', direction: 'ltr', writingMode: 'horizontal-tb',
  top: 'auto', right: 'auto', bottom: 'auto', left: 'auto', zIndex: 'auto', float: 'none', cssFloat: 'none', clear: 'none', minWidth: '0px', minHeight: '0px', maxWidth: 'none', maxHeight: 'none',
  transform: 'none', transformOrigin: '50% 50%', transition: 'all 0s ease 0s', transitionProperty: 'all', transitionDuration: '0s', transitionDelay: '0s', transitionTimingFunction: 'ease',
  animation: 'none', animationName: 'none', animationDuration: '0s', animationDelay: '0s', animationIterationCount: '1', animationPlayState: 'running', willChange: 'auto', perspective: 'none',
  filter: 'none', backdropFilter: 'none', boxShadow: 'none', textShadow: 'none', clip: 'auto', clipPath: 'none', outline: 'none', outlineWidth: '0px', outlineStyle: 'none', content: 'normal',
  cursor: 'auto', pointerEvents: 'auto', userSelect: 'auto', touchAction: 'auto', resize: 'none', appearance: 'none', colorScheme: 'normal', contain: 'none', isolation: 'auto', mixBlendMode: 'normal',
  flexDirection: 'row', flexWrap: 'nowrap', flexGrow: '0', flexShrink: '1', flexBasis: 'auto', order: '0', justifyContent: 'normal', alignItems: 'normal', alignSelf: 'auto', alignContent: 'normal',
  gap: 'normal', rowGap: 'normal', columnGap: 'normal', gridTemplateColumns: 'none', gridTemplateRows: 'none', columnCount: 'auto', columnWidth: 'auto', objectFit: 'fill', objectPosition: '50% 50%', verticalAlign: 'baseline',
  listStyleType: 'disc', listStylePosition: 'outside', listStyleImage: 'none', tableLayout: 'auto', borderCollapse: 'separate', borderSpacing: '0px', margin: '0px', padding: '0px', border: '0px none rgb(0, 0, 0)',
  borderWidth: '0px', borderStyle: 'none', borderColor: 'rgb(0, 0, 0)', borderRadius: '0px', scrollBehavior: 'auto', scrollSnapType: 'none', scrollMarginTop: '0px', scrollPaddingTop: 'auto', aspectRatio: 'auto', zoom: '1',
});
for (const side of ['Top', 'Right', 'Bottom', 'Left']) Object.assign(INITIAL, { ['margin' + side]: '0px', ['padding' + side]: '0px', [`border${side}Width`]: '0px', [`border${side}Style`]: 'none', [`border${side}Color`]: 'rgb(0, 0, 0)' });
for (const at of ['TopLeft', 'TopRight', 'BottomLeft', 'BottomRight']) INITIAL[`border${at}Radius`] = '0px';
const FROM_PARENT = new Set('color fontSize fontWeight fontStyle fontFamily lineHeight letterSpacing wordSpacing textAlign textTransform textIndent whiteSpace wordBreak direction writingMode visibility cursor pointerEvents listStyleType colorScheme'.split(' '));
const WEIGHTS = { B: '700', STRONG: '700', TH: '700', H1: '700', H2: '700', H3: '700', H4: '700', H5: '700', H6: '700' };
const LOOKS = new Set('position float visibility overflow overflowX overflowY textAlign whiteSpace textTransform boxSizing flexDirection fontSize lineHeight opacity zIndex color backgroundColor'.split(' '));
const around = (p, i, at) => (p[at + i] || 0) + (p[at + 2 + i] || 0);      // both sides of a box: i 0 is across, 1 is down
const inRgb = v => { const m = /^#([\da-f]{3}|[\da-f]{6})$/i.exec(v); if (!m) return v; const h = m[1].length === 3 ? m[1].replace(/./g, '$&$&') : m[1], n = parseInt(h, 16); return `rgb(${n >> 16}, ${n >> 8 & 255}, ${n & 255})`; };
function computedStyle(e) {
  const own = n => n && n.nodeType === 1 && n.hasAttribute('style') && n.style || null;
  const told = k => {         // a property in camelCase
    let v = own(e) && e.style[k];
    if (typeof v === 'string' && v && v !== 'inherit' && !(k === 'width' || k === 'height') ) return /color$/i.test(k) ? inRgb(v) : v;
    if (k === 'display') { const before = dirty, now = shownAs(e), p = now !== 'none' && e && e.nodeType === 1 && !isRoot(e) && surely(e, true), l = looksOf(p); return l && l.display && !(l.display === 'none' && dirty) ? l.display : !l && p && !before && !(p[2] + p[3]) && now === 'block' ? 'none' : now; }
    if (k === 'width' || k === 'height') {
      if (v && /^[\d.]+px$/.test(v)) return v;
      if (!e || e.nodeType !== 1 || !e.isConnected || shownAs(e) === 'none') return v || 'auto';
      const box = isRoot(e) ? [0, 0, view.w, view.page] : surely(e, true), i = k === 'width' ? 0 : 1, l = looksOf(box);
      return box ? round2(Math.max(0, box[2 + i] - (l && l.boxSizing === 'border-box' ? 0 : around(box, i, 4) + around(box, i, 8)))) : v || 'auto';
    }
    v = edge(e, k); if (v !== undefined) return v;
    if (LOOKS.has(k) && e && e.nodeType === 1 && !isRoot(e)) { const l = looksOf(place(e, true)); if (l && l[k] !== undefined) return l[k]; }
    if (FROM_PARENT.has(k)) for (let n = e; n && n.nodeType === 1; n = n.parentNode) {
      v = own(n) && n.style[k]; if (typeof v === 'string' && v && v !== 'inherit') return k === 'color' ? inRgb(v) : v;
      if (k === 'fontWeight' && WEIGHTS[n.nodeName]) return WEIGHTS[n.nodeName];
    }
    return INITIAL[k];
  };
  const ask = k => { k = String(k); return k.startsWith('--') ? own(e) && e.style.getPropertyValue(k) || variable(e, k) : told(k.replace(/^-(webkit|moz|ms)-/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase())) || own(e) && e.style.getPropertyValue(k) || ''; };
  const names = () => Object.keys(INITIAL).concat('display', 'width', 'height').map(k => k.replace(/[A-Z]/g, c => '-' + c.toLowerCase()));
  const base = { getPropertyValue: ask, getPropertyPriority: () => '', item: i => names()[i] || '', setProperty() {}, removeProperty: () => '', cssText: '', parentRule: null };
  return new Proxy(base, {
    get: (t, k) => typeof k !== 'string' ? k === Symbol.iterator ? () => names()[Symbol.iterator]() : t[k] : k in t ? t[k] : k === 'length' ? names().length : /^\d+$/.test(k) ? names()[k] : k.includes('-') ? ask(k) : told(k) ?? '',
    has: (t, k) => k in t || k in INITIAL || k === 'display' || k === 'width' || k === 'height', set: () => true,
  });
}
const isRoot = e => e === document.documentElement || e === document.body;
function rectOf(e, guess) {
  let [x, y, w, h] = isRoot(e) ? [0, 0, view.w, view.page] : surely(e) || [0, view.y, guess, 24];
  y -= view.y;
  return { x, y, left: x, top: y, right: x + w, bottom: y + h, width: w, height: h, toJSON() { return { x, y, left: x, top: y, right: x + w, bottom: y + h, width: w, height: h }; } };
}
function scrollPage(y, smooth) {                    // only where the reader has just done something
  y = Math.max(0, Math.min(+y || 0, view.page - view.h));
  if (clock() - gesture < 5000 && Math.abs(y - view.y) >= 1) send({ t: 'scroll', y });
}
const scrollArgs = (x, y) => x && typeof x === 'object' ? x.top : y;
/** True if the window has another size now. quiet: a script is at work, tell nobody yet. */
function measured(m, quiet) {
  const sent = batches.get(m.n);
  for (const n of batches.keys()) if (n <= m.n) batches.delete(n);
  const first = !view.known, wide = view.w !== m.w;
  Object.assign(view, { y: m.y, w: m.w, h: m.h, page: m.page, known: true });
  const got = new Set();
  for (const [id, ...p] of m.b) { places.set(id, p); got.add(id); }
  if (sent) for (const id of sent) if (!got.has(id)) places.set(id, [0, 0, 0, 0]);     // not displayed
  for (const [id, block] of wishes) if (places.has(id)) { wishes.delete(id); scrollTowards(places.get(id), block); }
  if (quiet) return wide && loaded && !first;
  if (wide && loaded && !first) fire(G, 'resize', { bubbles: false });
  look();
}
function scrollTowards([, y, , h], block) {
  scrollPage(block === 'center' ? y - (view.h - h) / 2 : block === 'end' ? y + h - view.h : block === 'nearest' ? (y < view.y ? y : y + h > view.y + view.h ? y + h - view.h : view.y) : y);
}
function look() { for (const o of [...observers]) o._look(); }
function scrolled(y) {
  if (y === view.y) return;
  view.y = y;
  fire(document, 'scroll', { cancelable: false });
  fire(document, 'scrollend', { cancelable: false });
  look();
}
class Observer {
  constructor(f) { if (typeof f !== 'function') throw new TypeError('callback expected'); this._f = f; this._seen = new Map(); }
  observe(e) {
    if (!e || this._seen.has(e)) return;
    this._seen.set(e, { last: null, times: 0, since: clock() }); observers.add(this); place(e);
    // Without a layout, as in the simple view, everything counts as visible once.
    G_setTimeout(() => this._look(), 0); G_setTimeout(() => this._look(true), 6000);
  }
  unobserve(e) { this._seen.delete(e); if (!this._seen.size) observers.delete(this); }
  disconnect() { this._seen.clear(); observers.delete(this); }
  takeRecords() { return []; }
  _look(late) {
    const out = [];
    for (const [e, s] of this._seen) {
      const p = isRoot(e) && view.known ? [0, 0, view.w, view.page] : place(e);
      if (!p && !(late && clock() - s.since > 5900 && s.last === null)) continue;
      const entry = s.times < 60 && this._entry(e, p, s);
      if (entry) { s.times++; out.push(entry); }
    }
    if (out.length) guard(this._f, this, out, this);
  }
}
const pixels = (v, all) => { const n = parseFloat(v) || 0; return /%$/.test(v) ? n * all / 100 : n; };
class IntersectionObserver extends Observer {
  constructor(f, o) {
    super(f); o = o || {};
    this.root = o.root || null; this.rootMargin = o.rootMargin || '0px 0px 0px 0px';
    const t = o.threshold; this.thresholds = (Array.isArray(t) ? [...t] : [t ?? 0]).map(Number).sort((a, b) => a - b);
    const m = this.rootMargin.trim().split(/\s+/); this._top = m[0]; this._bottom = m[2] ?? m[0];
  }
  _entry(e, p, s) {
    let ratio = 1, inside = true;
    if (p) {
      const [, y, w, h] = p, shown = w > 0 || h > 0 || y > 0;
      // One screen ahead, because this console needs a moment to load and paint what comes.
      const from = view.y - pixels(this._top, view.h), to = view.y + view.h * 2 + pixels(this._bottom, view.h);
      inside = shown && y <= to && y + h >= from;
      ratio = !inside ? 0 : h > 0 ? Math.max(0, Math.min(to, y + h) - Math.max(from, y)) / h : 1;
      if (inside && h > view.h) ratio = Math.max(ratio, Math.min(1, view.h / h) >= (this.thresholds[0] || 0) ? ratio : 1);
    }
    const step = inside ? this.thresholds.filter(t => ratio >= t).length + 1 : 0;
    if (s.last === step) return null;
    s.last = step;
    const r = rectOf(e, view.w), none = { ...r, width: 0, height: 0, top: 0, bottom: 0, left: 0, right: 0, x: 0, y: 0 };
    return { target: e, isIntersecting: inside && ratio >= (this.thresholds[0] || 0), intersectionRatio: ratio, time: G.performance.now(), boundingClientRect: r, intersectionRect: inside ? r : none,
      rootBounds: { x: 0, y: 0, left: 0, top: 0, right: view.w, bottom: view.h, width: view.w, height: view.h } };
  }
}
class ResizeObserver extends Observer {
  _entry(e, p, s) {
    const all = p || [0, 0, view.w, 24], inside = i => Math.max(0, all[2 + i] - around(all, i, 4) - around(all, i, 8)), w = inside(0), h = inside(1);
    if (s.last && Math.abs(s.last[0] - w) < 1 && Math.abs(s.last[1] - h) < 1) return null;
    s.last = [w, h];
    const size = (w, h) => [{ inlineSize: w, blockSize: h }], x = all[8] || 0, y = all[9] || 0;
    return { target: e, contentRect: { x, y, left: x, top: y, right: x + w, bottom: y + h, width: w, height: h }, borderBoxSize: size(all[2], all[3]), contentBoxSize: size(w, h), devicePixelContentBoxSize: size(w, h) };
  }
}

function formEntries(form, by) {
  const out = [];
  for (const e of form.querySelectorAll('input,select,textarea,button')) {
    const name = e.getAttribute('name'), type = (e.getAttribute('type') || '').toLowerCase();
    if (!name || e.hasAttribute('disabled')) continue;
    if ((type === 'checkbox' || type === 'radio') && !e.checked) continue;
    if ((e.localName === 'button' || ['submit', 'image', 'button', 'reset'].includes(type)) && e !== by) continue;
    if (type === 'file') { const all = filesOf(e); for (const f of all.length ? all : [new File([], '', { type: 'application/octet-stream' })]) out.push([name, f]); continue; }
    out.push([name, type === 'checkbox' || type === 'radio' ? e.getAttribute('value') ?? 'on' : e.value ?? '']);
  }
  return out;
}

function submitForm(form, by) {
  if (/^dialog$/i.test(by && by.getAttribute('formmethod') || form.getAttribute('method') || '')) {      // closes its dialog, sends nothing
    const box = form.closest('dialog');
    if (box && box.open) box.close(by ? by.getAttribute('value') || '' : '');
    return;
  }
  const action = absolute(by && by.getAttribute('formaction') || form.getAttribute('action') || docURL.href);
  const method = (by && by.getAttribute('formmethod') || form.getAttribute('method') || 'get').toUpperCase();
  if (!action || !/^https?:/.test(action)) return;
  const user = clock() - gesture < 5000;
  if (method === 'POST' && /^multipart\/form-data$/i.test(by && by.getAttribute('formenctype') || form.getAttribute('enctype') || '')) {
    const headers = new Headers(), post = encodeBody(new FormData(form, by), headers);
    send({ t: 'nav', url: action, post, type: headers.get('content-type'), user });
    return;
  }
  const body = new URLSearchParams(formEntries(form, by).map(([k, v]) => [k, v instanceof Blob ? v.name : v])).toString();
  if (method === 'POST') send({ t: 'nav', url: action, post: body, user });
  else { const u = new URL(action); u.search = body; send({ t: 'nav', url: u.href, user }); }
}

function patchDom(wide) {        // wide: the guess, until an element has been measured
  const proto = name => window[name] && window[name].prototype;
  const El = proto('HTMLElement'), E = proto('Element'), N = proto('Node'), ET = proto('EventTarget');
  const define = (p, name, d) => { if (p) try { Object.defineProperty(p, name, { configurable: true, ...d }); } catch {} };
  const method = (p, name, f) => define(p, name, { writable: true, value: f });
  for (const p of [E, proto('HTMLStyleElement'), proto('HTMLLinkElement')]) define(p, 'sheet', { get() { return this.localName === 'style' || this.localName === 'link' ? sheetOf(this) : undefined; } });
  method(E, 'getBoundingClientRect', function () { return rectOf(this, wide); });
  method(E, 'getClientRects', function () { const r = rectOf(this, wide); return r.width || r.height ? [r] : []; });
  const size = (n, guess) => function () { const p = isRoot(this) ? [0, 0, view.w, view.page] : surely(this); return p ? Math.round(p[n]) : guess; };
  // Without the borders.
  const inner = (n, guess, whole) => function () { if (isRoot(this)) return Math.round(n === 2 ? view.w : whole ? view.page : view.h); const p = surely(this); return p ? Math.round(p[n] - around(p, n - 2, 4)) : guess; };
  const border = i => function () { const p = !isRoot(this) && place(this); return p ? Math.round(p[4 + i] || 0) : 0; };
  for (const [k, f] of [['offsetWidth', size(2, wide)], ['offsetHeight', size(3, 24)], ['scrollWidth', inner(2, wide)], ['scrollHeight', inner(3, 422, true)],
    ['clientWidth', inner(2, wide)], ['clientHeight', inner(3, 422)], ['offsetTop', size(1, 0)], ['offsetLeft', size(0, 0)], ['clientTop', border(1)], ['clientLeft', border(0)]])
    define(E, k, { get: f });
  // Places are counted from the page, so the page is what everything is placed in.
  define(E, 'offsetParent', { get() { if (isRoot(this)) return null; const p = place(this); return p && !p[2] && !p[3] ? null : document.body; } });
  define(E, 'scrollTop', { get() { return this === document.documentElement ? view.y : 0; }, set(v) { if (isRoot(this)) scrollPage(v); } });
  define(E, 'scrollLeft', { get: () => 0, set() {} });
  method(E, 'scrollIntoView', function (o) {
    const p = place(this), block = o && typeof o === 'object' ? o.block : o === false ? 'end' : 'start';
    if (p) scrollTowards(p, block); else wishes.set(idOf(this), block);
  });
  for (const k of ['scrollTo', 'scroll']) method(E, k, function (x, y) { if (isRoot(this)) scrollPage(scrollArgs(x, y)); });
  method(E, 'scrollBy', function (x, y) { if (isRoot(this)) scrollPage(view.y + (+scrollArgs(x, y) || 0)); });
  for (const k of ['setPointerCapture', 'releasePointerCapture'])
    method(E, k, () => {});
  method(E, 'animate', () => ({ finished: Promise.resolve(), cancel() {}, play() {}, pause() {}, finish() {}, addEventListener() {}, set onfinish(f) { G_setTimeout(f, 0); } }));
  method(E, 'getAnimations', () => []);
  method(E, 'attachInternals', function () { const e = this; return { setFormValue() {}, setValidity() {}, checkValidity: () => true, reportValidity: () => true, states: new Set(), labels: [], get form() { return e.closest('form'); }, get shadowRoot() { return rootOf(e); } }; });
  method(E, 'checkVisibility', () => true);
  method(El, 'click', function () { byScript(() => activate(this)); });
  method(E, 'requestFullscreen', () => Promise.reject(new TypeError('no fullscreen')));

  // classList is a Set here. core-js, which very many sites carry, would give it
  // the iteration of an array, and every class name would be lost.
  const list = document.createElement('i').classList, L = Object.getPrototypeOf(list), S = Set.prototype;
  const each = S.forEach, tokens = l => { const out = []; each.call(l, t => out.push(t)); return out; };
  const fixed = (name, d) => Object.defineProperty(L, name, { configurable: false, ...d });
  fixed('value', { get() { return tokens(this).join(' '); }, set(v) { tokens(this).forEach(t => this.remove(t)); this.add(...String(v).split(/\s+/)); } });
  for (const [name, f] of Object.entries({ forEach(g, me) { tokens(this).forEach((t, i) => g.call(me, t, i, this)); }, values() { return tokens(this).values(); },
    keys() { return tokens(this).keys(); }, entries() { return tokens(this).entries(); }, item(i) { return tokens(this)[i] ?? null; }, toString() { return tokens(this).join(' '); } }))
    fixed(name, { get: () => f, set() {} });
  G.DOMTokenList = L.constructor;
  fixed(Symbol.iterator, { get: () => L.values, set() {} });

  // The same kind of list over "rel". Vite asks it whether modules can be
  // preloaded, and fetches every one of them by itself when they cannot.
  const RELS = new Set(['stylesheet', 'preload', 'modulepreload', 'prefetch', 'preconnect', 'dns-prefetch', 'icon', 'alternate', 'noopener', 'noreferrer', 'nofollow']);
  class RelList {
    #of;
    constructor(e) { this.#of = e; }
    get #all() { return [...new Set((this.#of.getAttribute('rel') || '').split(/\s+/).filter(Boolean))]; }
    #set(all) { this.#of.setAttribute('rel', all.join(' ')); }
    get length() { return this.#all.length; }
    get value() { return this.#of.getAttribute('rel') || ''; }
    set value(v) { this.#of.setAttribute('rel', v); }
    contains(t) { return this.#all.includes(String(t)); }
    add(...t) { this.#set([...new Set([...this.#all, ...t.map(String)])]); }
    remove(...t) { this.#set(this.#all.filter(x => !t.includes(x))); }
    toggle(t, force = !this.contains(t)) { force ? this.add(t) : this.remove(t); return !!force; }
    replace(a, b) { if (!this.contains(a)) return false; this.#set([...new Set(this.#all.map(x => x === a ? String(b) : x))]); return true; }
    supports(t) { return RELS.has(String(t).toLowerCase()); }
    item(i) { return this.#all[i] ?? null; }
    forEach(f, me) { this.#all.forEach((t, i) => f.call(me, t, i, this)); }
    [Symbol.iterator]() { return this.#all.values(); }
    toString() { return this.value; }
  }
  define(E, 'relList', { get() { return /^(a|area|link|form)$/.test(this.localName) ? new RelList(this) : undefined; }, set(v) { if (this.localName) this.setAttribute('rel', v); } });

  // linkedom builds most elements as plain HTMLElement, so form features go
  // there, guarded by tag name, and instanceof is taught to look at the tag.
  const PLAIN = { Area: 'area', Body: 'body', Details: 'details', Dialog: 'dialog', Div: 'div', FieldSet: 'fieldset', Form: 'form', Label: 'label', LI: 'li', OList: 'ol', UList: 'ul', Paragraph: 'p', Span: 'span', Table: 'table', TableCell: 'td,th', TableRow: 'tr', TableSection: 'tbody,thead,tfoot', Video: 'video', Audio: 'audio', Media: 'video,audio', Pre: 'pre', Progress: 'progress', Picture: 'picture', HR: 'hr', BR: 'br', Html: 'html', Head: 'head', Quote: 'blockquote,q', Unknown: '' };
  for (const [name, tags] of Object.entries(PLAIN)) {
    const list = tags.split(','), C = class extends window.HTMLElement { static [Symbol.hasInstance](e) { return !!e && e.nodeType === 1 && list.includes(e.localName); } };
    Object.defineProperty(C, 'name', { value: `HTML${name}Element` });
    G[`HTML${name}Element`] = C;
  }
  const only = tag => new Proxy({}, { defineProperty(_, name, d) {
    const old = Object.getOwnPropertyDescriptor(El, name), is = e => e.localName === tag;
    const fallback = self => old ? old.get ? old.get.call(self) : old.value : undefined;
    Object.defineProperty(El, name, { configurable: true,
      get() { return is(this) ? d.get ? d.get.call(this) : d.value : fallback(this); },
      set(v) { if (is(this) && d.set) d.set.call(this, v); else if (!is(this) && old && old.set) old.set.call(this, v); else Object.defineProperty(this, name, { value: v, writable: true, configurable: true }); } });
    return true; } });
  const form = only('form');
  define(only('label'), 'htmlFor', { get() { return this.getAttribute('for') || ''; }, set(v) { this.setAttribute('for', v); } });
  define(only('details'), 'open', { get() { return this.hasAttribute('open'); }, set(v) { this.toggleAttribute('open', !!v); } });
  const dialog = only('dialog');
  define(dialog, 'open', { get() { return this.hasAttribute('open'); }, set(v) { this.toggleAttribute('open', !!v); } });
  for (const k of ['show', 'showModal']) method(dialog, k, function () { this.setAttribute('open', ''); });
  method(dialog, 'close', function (v) { this.returnValue = v; this.removeAttribute('open'); fire(this, 'close', { bubbles: false }); });
  method(form, 'submit', function () { submitForm(this); });
  method(form, 'requestSubmit', function (by) { if (fire(this, 'submit', { submitter: by || null })) submitForm(this, by); });
  define(form, 'action', { get() { return absolute(this.getAttribute('action') || docURL.href); }, set(v) { this.setAttribute('action', v); } });
  define(form, 'method', { get() { return (this.getAttribute('method') || 'get').toLowerCase(); }, set(v) { this.setAttribute('method', v); } });
  for (const c of ['HTMLInputElement', 'HTMLSelectElement', 'HTMLTextAreaElement', 'HTMLButtonElement']) {
    define(proto(c), 'name', { get() { return this.getAttribute('name') || ''; }, set(v) { if (v == null) this.removeAttribute('name'); else this.setAttribute('name', v); } });
    const type = { HTMLInputElement: 'text', HTMLButtonElement: 'submit', HTMLSelectElement: 'select-one', HTMLTextAreaElement: 'textarea' }[c];
    define(proto(c), 'type', { get() { return (this.getAttribute('type') || type).toLowerCase(); }, set(v) { this.setAttribute('type', v); } });
    define(proto(c), 'form', { get() { const id = this.getAttribute('form'); return id ? document.getElementById(id) : this.closest('form'); } });
    method(proto(c), 'checkValidity', () => true); method(proto(c), 'reportValidity', () => true);
    method(proto(c), 'setCustomValidity', () => {}); method(proto(c), 'select', () => {});
    method(proto(c), 'setSelectionRange', () => {});
  }
  const fragment = proto('DocumentFragment');       // jQuery relies on this emptying it
  define(fragment, 'textContent', { get() { return [...this.childNodes].map(n => n.textContent).join(''); }, set(v) { for (const n of [...this.childNodes]) n.remove(); if (v) this.appendChild(document.createTextNode(v)); } });
  method(form, 'checkValidity', () => true); method(form, 'reportValidity', () => true);
  const input = proto('HTMLInputElement'), option = proto('HTMLOptionElement');
  define(input, 'value', { get() { return this.getAttribute('value') ?? (/^(checkbox|radio)$/i.test(this.getAttribute('type') || '') ? 'on' : ''); }, set(v) { this.setAttribute('value', v == null ? '' : v); } });
  define(option, 'value', { get() { return this.getAttribute('value') ?? this.textContent.trim(); }, set(v) { this.setAttribute('value', v); } });
  define(option, 'text', { get() { return this.textContent.trim(); }, set(v) { this.textContent = v; } });
  const area = proto('HTMLTextAreaElement');
  define(area, 'value', { get() { return this.textContent; }, set(v) { this.textContent = v == null ? '' : v; } });

  for (const name of ['HTMLAnchorElement', 'HTMLAreaElement', 'HTMLLinkElement']) {
    const p = proto(name);
    define(p, 'href', { get() { const h = this.getAttribute('href'); return h == null ? '' : absolute(h) ?? h; }, set(v) { this.setAttribute('href', v); } });
    for (const k of ['protocol', 'host', 'hostname', 'port', 'pathname', 'search', 'hash', 'origin'])
      define(p, k, { get() { try { return new URL(this.href)[k]; } catch { return ''; } }, set(v) { try { const u = new URL(this.href); u[k] = v; this.setAttribute('href', u.href); } catch {} } });
    method(p, 'toString', function () { return this.href; });
  }
  for (const name of ['HTMLImageElement', 'HTMLScriptElement', 'HTMLIFrameElement', 'HTMLSourceElement']) {
    define(proto(name), 'src', { get() { const s = this.getAttribute('src'); return s ? absolute(s) ?? s : ''; }, set(v) {
      this.setAttribute('src', v);
      if (name === 'HTMLImageElement') G_setTimeout(() => fire(this, 'load', { bubbles: false }), 0);
      else if (name === 'HTMLScriptElement' && created.has(this) && this.isConnected) runScript(this, false); } });
  }
  const image = proto('HTMLImageElement');
  define(image, 'complete', { get: () => true }); define(image, 'naturalWidth', { get: () => 64 }); define(image, 'naturalHeight', { get: () => 64 });
  method(image, 'decode', () => Promise.resolve());
  media = addMedia(G, { only, define, method, send, later: G_setTimeout, fire, absolute, clock, bytesOf, used: () => used > 0, changed: e => { if (e.hasAttribute('controls')) { touch(e); dirty = true; } } });
  for (const n of ['video', 'audio']) { const p = only(n); for (const k of ['textTracks', 'audioTracks', 'videoTracks']) { const none = { length: 0, addEventListener() {}, removeEventListener() {}, getTrackById: () => null, [Symbol.iterator]: () => [][Symbol.iterator]() }; define(p, k, { get: () => none }); } if (n === 'audio') continue; for (const k of ['buffered', 'played', 'seekable']) define(p, k, { get: () => ({ length: 0, start: () => 0, end: () => 0 }) }); method(p, 'play', () => Promise.reject(new Error('NotSupportedError'))); method(p, 'pause', () => {}); method(p, 'load', () => {}); method(p, 'canPlayType', t => /mpegurl|video\/(mp4|webm)/i.test(t) && !/av01|hvc1|hev1/i.test(t) ? 'maybe' : ''); }

  method(ET, 'dispatchEvent', function (ev) { return events.dispatch(this || G, ev); });
  for (const t of 'click dblclick mousedown mouseup mouseover mouseout mouseenter mouseleave mousemove pointerdown pointerup touchstart touchend keydown keyup keypress input change submit reset focus blur load error scroll wheel toggle beforetoggle command cancel close animationend transitionend readystatechange'.split(' ').concat(EVENTS))
    define(N, 'on' + t, { get() { return handlers.get(this)?.set.get(t) ?? null; }, set(f) { bindHandler(this, t).set.set(t, typeof f === 'function' ? f : null); if (t === 'click' && f) { clickable.add(this); if (this.nodeType === 1) touch(this); dirty = true; } } });

  // Elements that listen for clicks can be focused with the d-pad.
  method(ET, 'addEventListener', function (type, f, o) {
    if (f && type === 'click' && this.nodeType === 1 && !/^(html|body|main)$/.test(this.localName) && !clickable.has(this)) { clickable.add(this); touch(this); dirty = true; }
    if (type === 'slotchange') slots?.used();
    events.add(this || G, type, f, o);
  });
  method(ET, 'removeEventListener', function (type, f, o) { events.remove(this || G, type, f, o); });

  const D = document;
  const make = D.createElement, watch = D[MUTATION_OBSERVER];
  /** A script that a script puts into the page runs at once: the next line may need what it made. */
  const inserted = nodes => { for (const n of nodes) if (n.nodeType === 1 && n.isConnected) for (const s of isScript(n) ? [n] : n.querySelectorAll('script')) if (created.has(s) && !s.hasAttribute('src')) runScript(s, false); };
  D.createElement = function (name, o) { const e = make.call(D, String(name).toLowerCase(), o); if (isScript(e)) { created.add(e); watch.inserted = inserted; } return e; };
  const own = (k, d) => Object.defineProperty(D, k, { configurable: true, ...d });
  for (const [k, sel] of [['forms', 'form'], ['images', 'img'], ['links', 'a[href],area[href]'], ['scripts', 'script'], ['anchors', 'a[name]'], ['embeds', 'embed']])
    own(k, { get() { const l = [...D.querySelectorAll(sel)]; if (k === 'forms' && !naming) nameForms(l); for (const e of l) for (const n of [e.getAttribute('name'), e.id]) if (n && !(n in l)) l[n] = e; l.item = i => l[i] || null; l.namedItem = n => l[n] || null; return l; } });
  own('location', { get: () => location, set: v => navigate(v) });
  own('URL', { get: () => docURL.href }); own('documentURI', { get: () => docURL.href }); own('baseURI', { get: () => base });
  own('domain', { get: () => docURL.hostname, set() {} }); own('referrer', { value: referrer });
  own('cookie', { get: () => cookies, set(v) { v = String(v); send({ t: 'cookie', v });
    const pair = v.split(';')[0].trim(), k = pair.split('=')[0], gone = /max-age=(0|-)|expires=[^;]*19[67]0/i.test(v);
    cookies = [...cookies.split('; ').filter(c => c && c.split('=')[0] !== k), ...(gone ? [] : [pair])].join('; '); } });
  own('readyState', { get: () => ready }); own('visibilityState', { value: 'visible' }); own('hidden', { value: false });
  own('currentScript', { get: () => document_current }); own('activeElement', { get: () => active && active.isConnected ? active : D.body });
  own('defaultView', { value: G }); own('compatMode', { value: 'CSS1Compat' }); own('characterSet', { value: 'UTF-8' });
  own('scrollingElement', { get: () => D.documentElement }); own('fonts', { value: { ready: Promise.resolve(), load: () => Promise.resolve([]), addEventListener() {}, check: () => true, forEach() {} } });
  own('styleSheets', { get: () => { const l = [...D.querySelectorAll('style,link[rel~=stylesheet]')].map(sheetOf); l.item = i => l[i] || null; return l; } });
  // lit and others look for it on the classes, and share one sheet among all of their components if it is there.
  const sheetsOf = new WeakMap();
  for (const p of [Object.getPrototypeOf(D), proto('Document'), proto('ShadowRoot')]) define(p, 'adoptedStyleSheets', { get() { let l = sheetsOf.get(this); if (!l) sheetsOf.set(this, l = []); return l; }, set(v) { sheetsOf.set(this, [...v]); touch(this); dirty = true; } });
  own('implementation', { value: { createHTMLDocument: t => parseHTML(`<!doctype html><html><head><title>${t || ''}</title></head><body></body></html>`).document, hasFeature: () => true } });
  D.hasFocus = () => true; D.execCommand = () => false; D.open = () => D; D.close = () => {};
  D.elementFromPoint = () => null; D.adoptNode = D.adoptNode || (n => n); D.getSelection = G.getSelection;
  D.write = D.writeln = (...s) => {
    const html = s.join('');
    if (document_current && document_current.parentNode) {
      const box = D.createElement('div'); box.innerHTML = html;
      let ref = document_current;
      for (const n of [...box.childNodes]) { ref.after(n); ref = n; for (const x of isScript(n) ? [n] : n.querySelectorAll ? n.querySelectorAll('script') : []) runScript(x, true); }
    } else if (!loaded) D.body.insertAdjacentHTML('beforeend', html);
  };
}
let media = null;
let active = null, ready = 'loading';

// onclick="..." and element.onclick = f. One real listener per node and event
// type stands in for both, so ordering against other listeners stays right.
const handlers = new WeakMap();         // node -> { type: function or attribute text, bound }
function bindHandler(node, type) {
  let h = handlers.get(node);
  if (!h) handlers.set(node, h = { bound: new Set(), set: new Map(), code: new Map() });
  if (!h.bound.has(type)) {
    h.bound.add(type);
    node.addEventListener(type, function (ev) {
      let f = h.set.get(type);
      if (f === undefined) {
        const code = node.getAttribute && node.getAttribute('on' + type);
        if (!code) return;
        let c = h.code.get(type);
        if (!c || c.code !== code) {
          try { c = { code, f: new G.Function('event', code) }; } catch (e) { problem(e); c = { code, f: null }; }
          h.code.set(type, c);
        }
        f = c.f;
      }
      if (f && guard(f, node, ev) === false) ev.preventDefault();
    });
  }
  return h;
}

// ------------------------------------------------------------------ what the user does
let pressed = null;             // where the pointer is, in this window, if one was used
function clickEvent(node) {
  const p = pressed || !places.has(ids.get(node)) ? pressed : (([x, y, w, h]) => [x + w / 2, y - view.y + h / 2])(places.get(ids.get(node)));
  const [x, y] = p ? p.map(v => Math.round(v)) : [5, 5];
  const init = { button: 0, buttons: 0, detail: 1, clientX: x, clientY: y, x, y, pageX: x, pageY: Math.round(y + view.y), screenX: x, screenY: y, pointerType: 'mouse', view: G };
  const Mouse = window.MouseEvent;
  if (pretended) return fire(node, 'click', { ...init, detail: 0, clientX: 0, clientY: 0, pointerId: -1 }, window.PointerEvent);      // el.click() is only that
  for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) {
    const go = fire(node, t, t.startsWith('p') ? { ...init, pointerId: 1, isPrimary: true } : init, t.startsWith('p') ? window.PointerEvent : Mouse);
    if (t === 'mousedown' && go && !pretended) { let at = node; while (at && !finer.focusable(at)) at = at.parentNode; finer.move(at && at.nodeType === 1 ? at : null); }
  }
  return fire(node, 'click', { ...init, pointerId: 1 }, window.PointerEvent);
}
/** Click, then do what a browser would do next. True if browser.py should not. */
function activate(node) {
  const type = (node.getAttribute('type') || '').toLowerCase();
  const box = node.localName === 'input' && (type === 'checkbox' || type === 'radio');
  const before = box && node.checked;
  if (box) node.checked = type === 'radio' ? true : !before;
  if (node.localName === 'audio') { media.press(node); return; }
  if (!clickEvent(node)) { if (box) node.checked = before; return; }
  if (box) { fire(node, 'input'); fire(node, 'change'); return; }
  if (isFile(node)) {
    if (!node.hasAttribute('disabled') && clock() - gesture < 5000) send({ t: 'choose', node: idOf(node), multiple: node.hasAttribute('multiple'), accept: node.getAttribute('accept') || '' });
    return;
  }
  if (newer.press(node)) return;
  const button = node.closest('button,input');
  if (button && button.form && !button.hasAttribute('disabled') && (button.localName === 'button' ? !/^(button|reset)$/i.test(button.getAttribute('type') || '') : /^(submit|image)$/i.test(button.getAttribute('type') || ''))) {
    if (fire(button.form, 'submit', { submitter: button })) submitForm(button.form, button);
    return;
  }
  if (button && button.form && !button.hasAttribute('disabled') && button.type === 'reset') { button.form.reset(); return; }
  const a = node.closest('a[href]');
  if (a) {
    const href = a.getAttribute('href');
    if (/^\s*javascript:/i.test(href)) guard(decodeURIComponent(href.trim().slice(11)));
    else if (a.hasAttribute('download')) send({ t: 'nav', url: a.href, download: a.getAttribute('download'), user: clock() - gesture < 5000 });
    else navigate(href, false, /^_(blank|top|parent)$/i.test(a.getAttribute('target') || ''));
    return;
  }
  const details = node.closest('summary') && node.closest('details');
  if (details) newer.details(details, !details.hasAttribute('open'));
  const label = node.closest('label');
  if (label) { const f = label.htmlFor || label.getAttribute('for'); const c = f ? document.getElementById(f) : label.querySelector('input'); if (c && c !== node) activate(c); }
}

function userInput(node, value, enter) {
  finer.move(node, true);
  fire(node, 'focus', { bubbles: false }); fire(node, 'focusin');       // each time: the keyboard is the app's
  if (isFile(node)) return;
  if (node.localName === 'select' || value !== node.value) {
    // React watches the value property; go through the prototype's setter.
    const d = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node), 'value') || Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
    const tracker = node._valueTracker; if (tracker) tracker.setValue('\0');
    if (d && d.set) d.set.call(node, value); else node.value = value;
    fire(node, 'input', { data: value, inputType: 'insertText' }); fire(node, 'keyup', { key: value.slice(-1) });
    fire(node, 'change');
  }
  if (enter) {
    const key = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, charCode: 13 };
    const go = [fire(node, 'keydown', key), fire(node, 'keypress', key)].every(Boolean); fire(node, 'keyup', key);
    if (go && node.form && fire(node.form, 'submit', { submitter: null })) submitForm(node.form);
  }
}

// ------------------------------------------------------------------ sending the page
const DROP = new Set(['script', 'template', 'object', 'embed', 'audio', 'math', 'noscript', 'meta']);
const VOID = new Set(['br', 'hr', 'img', 'input', 'wbr', 'source', 'area', 'col', 'base', 'link']);
const LONG = new Set(['style', 'class', 'href', 'src', 'value', 'd', 'points', 'data-src', 'data-original', 'data-lazy_src', 'srcset']);
const NAMES = new Map(), ATTRIBUTES = new Map();     // is it fit for the page we send?
const goodName = k => { let v = NAMES.get(k); if (v === undefined) NAMES.set(k, v = !DROP.has(k) && /^[a-zA-Z][\w-]*$/.test(k)); return v; };
const goodAttribute = k => { let v = ATTRIBUTES.get(k); if (v === undefined) ATTRIBUTES.set(k, v = /^[a-zA-Z_][\w:.-]*$/.test(k) && !/^(on|data-t$|data-js|data-live$)/.test(k)); return v; };
const CONTROL = new Set(['a', 'button', 'input', 'select', 'textarea', 'summary']);

const binary = b => { let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode.apply(null, b.subarray(i, i + 8192)); return s; };
const rule = (text, sheet) => {
  const at = /^@([\w-]+)\s*([^{;]*)/.exec(text), cut = text.indexOf('{'), head = text.slice(0, cut < 0 ? text.length : cut).trim(), type = !at ? 1 : { import: 3, media: 4, 'font-face': 5, keyframes: 7, '-webkit-keyframes': 7, supports: 12 }[at[1]] || 0;
  const r = { cssText: text, type, parentStyleSheet: sheet, parentRule: null };
  if (type === 4 || type === 12) { r.conditionText = at[2].trim(); if (type === 4) r.media = { mediaText: r.conditionText, length: 1 }; let inner; Object.defineProperty(r, 'cssRules', { get: () => inner ||= rulesOf(text.slice(cut + 1, -1), sheet) }); }
  else if (type === 7) { r.name = at[2].trim(); r.cssRules = []; }
  else { r.selectorText = head; let style; Object.defineProperty(r, 'style', { get: () => { if (!style) { style = document.createElement('i').style; style.cssText = text.slice(cut + 1, -1); } return style; } }); }
  return r;
};
function rulesOf(t, sheet) {
  const out = []; t = t.replace(/\/\*[^]*?\*\//g, '');
  if (t.length < 200000) for (let i = 0, depth = 0, from = 0; i < t.length; i++) {
    const c = t[i];
    if (c === '"' || c === "'") { while (++i < t.length && t[i] !== c) if (t[i] === '\\') i++; }
    else if (c === '{') depth++;
    else if (c === '}' && --depth <= 0 || c === ';' && !depth) { out.push(rule(t.slice(from, i + 1).trim(), sheet)); from = i + 1; depth = 0; }
  }
  return out;
}
/** style.sheet and new CSSStyleSheet(): enough for libraries that write CSS from scripts. */
const sheets = new WeakMap();
class Sheet {
  #rules = []; #seen = ''; #text = ''; #added = new Set(); #cut = false;       // #cut: a rule of the text is gone
  disabled = false; ownerNode = null; type = 'text/css'; href = null;
  /** What the page wrote, a rule at a time; only looked at when asked for. */
  get cssRules() {
    const t = this.ownerNode && this.ownerNode.localName === 'style' ? this.ownerNode.textContent : this.#text;
    if (t !== this.#seen) { this.#seen = t; this.#cut = false; this.#rules = [...rulesOf(t, this), ...this.#rules.filter(r => this.#added.has(r))]; }
    return this.#rules;
  }
  get rules() { return this.cssRules; }
  insertRule(r, i = 0) { r = rule(String(r), this); this.#added.add(r); this.cssRules.splice(i, 0, r); dirty = true; return i; }
  addRule(sel, css, i = this.cssRules.length) { this.insertRule(`${sel}{${css}}`, i); return -1; }
  deleteRule(i) { const [r] = this.cssRules.splice(i, 1); if (r && !this.#added.delete(r)) this.#cut = true; dirty = true; } removeRule(i) { this.deleteRule(i); }
  replaceSync(t) { this.#text = String(t); this.#rules = []; this.#seen = ''; this.#added.clear(); this.#cut = false; dirty = true; } replace(t) { this.replaceSync(t); return Promise.resolve(this); }
  /** The styles in force; own is the text of the <style> element, if it has one. */
  css(own = this.#text) { return this.disabled ? '' : (this.#cut ? '' : own + '\n') + (this.#added.size || this.#cut ? this.#rules.filter(r => this.#cut || this.#added.has(r)).map(r => r.cssText).join('\n') : ''); }
}
const sheetOf = n => { let s = sheets.get(n); if (!s) { sheets.set(n, s = new Sheet()); s.ownerNode = n; touch(n); } return s; };

/** The styles of a web component hold inside it only: its element gets their numbers, and they are nested in a rule for those. */
const scopes = new Map();
const scoped = (css, id) => `:where([data-scope~="${id}"]){` + css.replace(/:host-context\(/g, '&:is(').replace(/:host\(/g, '&:is(').replace(/:host\b/g, '&')
  .replace(/([\w\])*]?)::slotted\(/g, (_, on) => (on || 'slot') + '>:is(') + '}';
function stylesIn(root) {
  const all = [...root.querySelectorAll('style')].map(n => {
    const css = (sheets.has(n) ? sheets.get(n).css(n.textContent) : n.textContent), media = n.getAttribute('media');
    return media ? `@media ${media}{${css}}` : css;
  });
  for (const x of root.adoptedStyleSheets || []) if (x.css) all.push(x.css());
  return all.filter(css => css.trim()).map(css => { if (!scopes.has(css)) scopes.set(css, scopes.size + 1); return [scopes.get(css), css]; });
}

// A canvas that never stops moving would keep the console busy: after some pictures it gets one now and then, until it is used again.
const paints = new WeakMap();
let used = 0;           // counts what the user did
function painted(el) {
  let p = paints.get(el);
  if (!p) paints.set(el, p = { waits: false, shown: 0, used });
  if (p.used !== used) { p.used = used; p.shown = 0; }
  if (p.waits || !el.isConnected) return;
  p.waits = true;
  if (p.shown++ < 12) dirty = true; else G_setTimeout(() => { dirty = true; }, 4000);
}

function serialize() {
  const out = [], seen = new Set(), written = new Set(), inOrder = []; let size = 0;
  let stored = 0;       // how much markup is kept inside the current element, at all levels
  let odd = 0;          // counts what does not only depend on the document: around that nothing is kept
  const style = (css, media) => { css = css.replace(/<\/style/gi, ''); size += css.length; out.push(`<style${media ? ` media="${escapeAttribute(media)}"` : ''}>`, css, '</style>'); };
  const walk = (node, depth) => {
    if (size > 4e6 || depth > 400) { odd++; return; }
    const type = node.nodeType, inside = c => walk(c, depth + 1);
    if (type === 3) { const s = escapeText(node.data ?? node.textContent); size += s.length; out.push(s); return; }
    if (type === 11) { eachChild(node, inside); return; }
    if (type !== 1) return;
    const name = node.localName;
    if (name === 'audio' && node.hasAttribute('controls')) { odd++; out.push(`<button type="button" data-jsid="${idOf(node)}">${escapeText(media.label(node))}</button>`); return; }
    if (!goodName(name)) return;
    const kept = node[WRITTEN];
    if (kept) { out.push(kept[0]); size += kept[0].length; stored += kept[2]; for (const id of kept[1]) { seen.add(id); inOrder.push(id); } return; }
    const from = out.length, before = size, already = odd, ids0 = inOrder.length, outside = stored;
    if (name === 'canvas' || name === 'slot' || rootOf(node) || name === 'video' && !node.hasAttribute('src') || name === 'style' && sheets.has(node)) odd++;
    if (name === 'style') { if (!(node.getRootNode && node.getRootNode().host)) style(sheets.has(node) ? sheets.get(node).css(node.textContent) : node.textContent, node.getAttribute('media')); return; }
    if (name === 'link' && !/\bstylesheet\b/i.test(node.getAttribute('rel') || '')) return;
    if (name === 'dialog' && !node.hasAttribute('open') || node.hasAttribute('popover') && !node.hasAttribute('data-popover-open')) return;
    // page.py makes a box of it, which opens what is in there.
    if (name === 'iframe' && !/^(?!about:|javascript:|data:|blob:)./.test((node.getAttribute('src') || node.getAttribute('data-src') || node.getAttribute('data-lazy-src') || '').trim())) return;
    const drawn = name === 'canvas' ? contextOf(node) : null, behind = drawn ? drawn._style() : '';
    if (name === 'canvas' && !behind && !(drawn && drawn._svg())) return;
    let s = '<' + name + (name === 'canvas' ? ' data-drawn' : name === 'html' ? ' data-made' : ''), gone = false, listens = false;
    eachAttribute(node, (k, v) => {
      if (k === 'style') { v = node.getAttribute(k) || ''; if (v && /display\s*:\s*none/i.test(v)) gone = true; }
      else if (k === 'onclick') listens = true;
      else if (k === 'role' && /^(button|link|tab|menuitem|checkbox|radio|switch|option|menuitemcheckbox|menuitemradio)$/.test(v)) listens = true;
      if (goodAttribute(k) && (v.length < 400 || LONG.has(k) && v.length < (v.startsWith('data:image') ? 400000 : 60000))) s += ` ${k}="${escapeAttribute(v)}"`;
    });
    if (gone) return;
    if (behind) { const own = node.getAttribute('style') || ''; s = s.replace(/ style="[^"]*"/, '') + ` style="${escapeAttribute((own ? own + ';' : '') + behind)}"`; }
    // page.py makes a link of it, which plays full screen.
    if (name === 'video' && !node.hasAttribute('src') && typeof node.src === 'string' && node.src) s += ` src="${escapeAttribute(node.src)}"`;
    const shadow = rootOf(node), own = shadow ? stylesIn(shadow) : [];
    if (own.length) s += ` data-scope="${own.map(x => x[0]).join(' ')}"`;
    const control = CONTROL.has(name);
    if (isFile(node) && chosen.has(node) && chosen.get(node).length) s += ` data-files="${escapeAttribute(chosen.get(node).map(f => f.name).join(', ').slice(0, 200))}"`;
    const live = name === 'iframe' && embeds && embeds.number(node);
    if (live) s += ` data-live="${live}"`;
    const id = watched.size && ids.get(node);
    if (id && watched.has(id)) { seen.add(id); inOrder.push(id); s += ` data-jsn="${id}${lookedAt.has(id) ? 's' : ''}"`; }
    // Containers that listen on behalf of what is inside them are not targets.
    if (control || name === 'label' && fileFor(node) || (listens || clickable.has(node)) &&
        !node.querySelector('a[href],button,input,select,textarea,[onclick]') && node.textContent.length < 300)
      s += ` data-jsid="${idOf(node)}"` + (control && name !== 'summary' ? '' : ' data-jsclick');
    out.push(s + '>'); size += s.length;
    if (VOID.has(name)) return;
    if (name === 'iframe') { out.push('</iframe>'); return; }
    if (name === 'canvas') { if (paints.has(node)) paints.get(node).waits = false; const svg = drawn ? drawn._svg() : ''; out.push(svg, '</canvas>'); size += svg.length; return; }
    for (const [n, css] of own) if (!written.has(n)) { written.add(n); style(scoped(css, n)); }
    if (name === 'details' && !node.hasAttribute('open')) { const sum = node.querySelector('summary'); if (sum) walk(sum, depth + 1); }
    else if (shadow) eachChild(shadow, inside);
    else if (name === 'slot' && node.getRootNode && node.getRootNode().host) {
      const kids = shownAt(node);
      for (const c of kids.length ? kids : node.childNodes) walk(c, depth + 1);
    } else eachChild(node, inside);
    out.push(`</${name}>`);
    if (odd === already && size - before > 60 && size - before < 12000 && stored - outside < 3 * (size - before)) {      // not the same text at every level
      const all = out.splice(from).join('');
      out.push(all); stored += all.length; node[WRITTEN] = [all, inOrder.slice(ids0), stored - outside];
    }
  };
  // Style sheets anywhere in the document count, wherever they are.
  const adopted = [...document.adoptedStyleSheets || []].map(x => x.css ? x.css() : '').join('\n');
  walk(document.documentElement, 0);
  if (adopted) style(adopted);
  for (const id of watched) if (!seen.has(id)) {
    const e = byId.get(id).deref();
    if (e && e.isConnected) places.set(id, [0, 0, 0, 0]); else { watched.delete(id); lookedAt.delete(id); places.delete(id); }
  }
  return ['<!DOCTYPE html>' + out.join(''), seen];
}
let lastHtml = null, lastTitle = null, cost = 0, reading = 0;     // ms it takes to write a page, and browser.py to read it
let away = false;               // another page is on the screen, and this one only goes on playing music
function push(force) {
  if (working || away) { dirty = false; return; }
  if (embeds) embeds.look();
  if (grown) nameForms();
  dirty = grown = false;
  const began = clock(), [html, seen] = serialize(), title = document.title;
  if (force || html !== lastHtml || title !== lastTitle) { batches.set(++batch, seen); send({ t: 'dom', n: batch, html: lastHtml = html, title: lastTitle = title, base }); }
  lastSent = clock(); cost = lastSent - began;
}

// ------------------------------------------------------------------ setting up the global object
function install(o) {
  // linkedom's classes become globals (HTMLElement, Event, CustomEvent, ...).
  const names = ['Event', 'EventTarget', 'CustomEvent', 'Node', 'Text', 'Comment', 'Element', 'HTMLElement', 'SVGElement', 'Document', 'DocumentFragment', 'ShadowRoot', 'NodeList', 'MutationObserver', 'DOMParser', 'NodeFilter', 'Range', 'TreeWalker', 'Attr', 'CharacterData', 'DocumentType', 'InputEvent', 'CSSStyleSheet', 'CSSStyleDeclaration', 'XMLSerializer', 'customElements',
    ...['', 'Anchor', 'Area', 'Audio', 'BR', 'Base', 'Body', 'Button', 'Canvas', 'Data', 'DataList', 'Details', 'Dialog', 'Div', 'Embed', 'FieldSet', 'Font', 'Form', 'Head', 'Heading', 'HR', 'Html', 'IFrame', 'Image', 'Input', 'LI', 'Label', 'Legend', 'Link', 'Map', 'Media', 'Menu', 'Meta', 'Meter', 'OL', 'Object', 'OptGroup', 'Option', 'Output', 'Paragraph', 'Picture', 'Pre', 'Progress', 'Quote', 'Script', 'Select', 'Slot', 'Source', 'Span', 'Style', 'TableCaption', 'TableCell', 'TableElement', 'TableRow', 'Table', 'Template', 'TextArea', 'Time', 'Title', 'Track', 'UList', 'Unknown', 'Video'].map(n => `HTML${n}Element`)];
  const src = parseHTML(o.html);
  document = src.document;
  complete(document);
  window = src.window;
  for (const n of names) { let v; try { v = window[n]; } catch {} if (v !== undefined) G[n] = v; }
  events = addEvents(G, document, { guard, until, rootOf, scrolled: () => view.y, ready: (n, type) => { if (n.nodeType === 1 && n.hasAttribute('on' + type)) bindHandler(n, type); } });
  Object.defineProperty(G.Event.prototype, 'isTrusted', { configurable: true, get() { return real.has(this); } });
  const inner = new Proxy({}, { get: (_, k) => G[k] });
  window = inner;

  Object.assign(G, { Headers, Request, Response, fetch, FormData, Blob, File, TextEncoder, TextDecoder });
  const define = (k, d) => Object.defineProperty(G, k, { configurable: true, enumerable: true, ...d });
  for (const k of ['window', 'self', 'top', 'parent', 'frames']) define(k, { get: () => G, set() {} });
  define('document', { get: () => document }); define('location', { get: () => location, set: v => navigate(v) });
  Object.assign(view, { w: o.width || 640, h: o.height || 422 });
  for (const k of ['scrollY', 'pageYOffset']) define(k, { get: () => view.y, set() {} });
  define('history', { value: history }); define('origin', { get: () => docURL.origin });
  define('localStorage', { value: storage('local', o.local) }); define('sessionStorage', { value: storage('session', o.session) });
  Object.assign(G, {
    name: '', closed: false, opener: null, length: 0, frameElement: null, isSecureContext: docURL.protocol === 'https:',
    innerWidth: o.width || 640, innerHeight: o.height || 422, outerWidth: 640, outerHeight: 480, devicePixelRatio: 1, screenX: 0, screenY: 0,
    scrollX: 0, pageXOffset: 0,
    screen: { width: 640, height: 480, availWidth: 640, availHeight: 480, colorDepth: 24, pixelDepth: 24, orientation: { type: 'landscape-primary', angle: 0, addEventListener() {} } },
    navigator: { userAgent: o.ua, appVersion: o.ua.replace(/^Mozilla\//, ''), appName: 'Netscape', appCodeName: 'Mozilla', product: 'Gecko', vendor: '', platform: 'Linux aarch64', language: 'en-US', languages: ['en-US', 'en'], onLine: true, cookieEnabled: true, hardwareConcurrency: 1, deviceMemory: 1, maxTouchPoints: 0, doNotTrack: '1', webdriver: false, plugins: [], mimeTypes: [], sendBeacon: () => true, javaEnabled: () => false, vibrate: () => false, permissions: { query: () => Promise.resolve({ state: 'denied', addEventListener() {} }) }, clipboard: { writeText: () => Promise.reject(new Error('NotAllowedError')) }, mediaDevices: undefined },
    addEventListener: (t, f, op) => events.add(G, t, f, op), removeEventListener: (t, f, op) => events.remove(G, t, f, op),
    dispatchEvent: e => events.dispatch(G, e),
    setTimeout: (f, ms, ...a) => addTimer(f, ms, a, false), setInterval: (f, ms, ...a) => addTimer(f, ms, a, true),
    clearTimeout: i => { timers.delete(+i); }, clearInterval: i => { timers.delete(+i); },
    setImmediate: (f, ...a) => addTimer(f, 0, a, false), clearImmediate: i => { timers.delete(+i); },
    requestAnimationFrame: f => addTimer(() => f(G.performance.now()), 33, [], false), cancelAnimationFrame: i => { timers.delete(+i); },
    requestIdleCallback: f => addTimer(() => f({ didTimeout: false, timeRemaining: () => 20 }), 1, [], false), cancelIdleCallback: i => { timers.delete(+i); },
    queueMicrotask: f => { Promise.resolve().then(() => guard(f)); },
    alert: m => { askSync({ t: 'dialog', kind: 'alert', text: String(m) }, 120000); },
    confirm: m => askSync({ t: 'dialog', kind: 'confirm', text: String(m) }, 120000).value === true,
    prompt: (m, d = '') => askSync({ t: 'dialog', kind: 'prompt', text: String(m), value: String(d) }, 300000).value ?? null,
    open: (u, name) => { if (u && clock() - gesture < 3000) navigate(u, false, name !== '_self'); return null; }, close() {}, print() {}, stop() {}, focus() {}, blur() {},
    scrollTo: (x, y) => scrollPage(scrollArgs(x, y)), scroll: (x, y) => scrollPage(scrollArgs(x, y)), scrollBy: (x, y) => scrollPage(view.y + (+scrollArgs(x, y) || 0)), moveTo() {}, resizeTo() {}, postMessage(d, to, move) {
      if (to && typeof to === 'object') { move = to.transfer; to = to.targetOrigin; }
      if (to && to !== '*' && to !== '/') { let there; try { there = new URL(to).origin; } catch { throw new G.DOMException('Not an origin: ' + to, 'SyntaxError'); } if (there !== docURL.origin) return; }
      G_setTimeout(() => listeners.dispatch('message', messageEvent(d, { origin: docURL.origin, source: G, ports: [...move || []].filter(p => p instanceof G.MessagePort) })), 0);
    },
    getSelection: () => ({ rangeCount: 0, isCollapsed: true, toString: () => '', removeAllRanges() {}, addRange() {}, getRangeAt: () => null }),
    getComputedStyle: computedStyle,
    matchMedia: q => ({ matches: mediaMatches(q, G.innerWidth, G.innerHeight), media: q, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => true, onchange: null }),
    crypto: { getRandomValues: a => { const b = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); for (let i = 0; i < b.length; i++) b[i] = random() & 255; return a; },
      randomUUID: () => { const h = () => (random() & 0xffff).toString(16).padStart(4, '0'); return `${h()}${h()}-${h()}-4${h().slice(1)}-a${h().slice(1)}-${h()}${h()}${h()}`; }, subtle: undefined },
    console: Object.fromEntries(['log', 'info', 'warn', 'error', 'debug', 'trace', 'assert', 'dir', 'table', 'group', 'groupCollapsed', 'groupEnd', 'time', 'timeEnd', 'timeLog', 'count', 'clear'].map(k => [k, /^(error|warn|log)$/.test(k) ? log : () => {}])),
    CSS: { supports: () => true, escape: s => String(s).replace(/[^\w-]/g, c => '\\' + c) },
    Image: function (w, h) { const e = document.createElement('img'); if (w) e.width = w; if (h) e.height = h; return e; },
    Option: function (t = '', v, _, s) { const e = document.createElement('option'); e.textContent = t; if (v !== undefined) e.setAttribute('value', v); if (s) e.setAttribute('selected', ''); return e; },
    Audio: function (src) { const e = document.createElement('audio'); e.setAttribute('preload', 'auto'); if (src !== undefined) e.src = src; return e; },
  });
  const perf = G.performance || {}; const zero = clock();
  G.performance = { now: () => perf.now ? perf.now() : clock() - zero, timeOrigin: zero, mark() {}, measure() {}, getEntriesByType: () => [], getEntriesByName: () => [], getEntries: () => [], clearMarks() {}, clearMeasures() {}, timing: Object.assign({ toJSON() { return { ...this }; } }, ...'navigationStart fetchStart domainLookupStart domainLookupEnd connectStart connectEnd secureConnectionStart requestStart responseStart responseEnd domLoading domInteractive domContentLoadedEventStart domContentLoadedEventEnd domComplete loadEventStart loadEventEnd unloadEventStart unloadEventEnd redirectStart redirectEnd'.split(' ').map((k, i) => ({ [k]: zero + (i > 7 && i < 17 ? 1 : 0) }))), navigation: { type: 0 } };

  G.AbortSignal = class AbortSignal { aborted = false; reason = undefined; onabort = null; #l = [];
    addEventListener(_, f) { this.#l.push(f); } removeEventListener(_, f) { this.#l = this.#l.filter(x => x !== f); }
    throwIfAborted() { if (this.aborted) throw this.reason; }
    _go(why) { if (this.aborted) return; this.aborted = true; const e = new Error('The operation was aborted.'); e.name = 'AbortError'; this.reason = why ?? e; if (this.onabort) guard(this.onabort, this, { type: 'abort', target: this }); for (const f of this.#l) guard(f, this, { type: 'abort', target: this }); }
    static timeout(ms) { const s = new G.AbortSignal(); G_setTimeout(() => s._go(), ms); return s; }
    static abort(r) { const s = new G.AbortSignal(); s._go(r); return s; } };
  G.AbortController = class AbortController { signal = new G.AbortSignal(); abort(r) { this.signal._go(r); } };

  G.IntersectionObserver = IntersectionObserver; G.ResizeObserver = ResizeObserver;
  const observer = () => class { observe() {} disconnect() {} takeRecords() { return []; } };
  G.PerformanceObserver = observer(null); G.PerformanceObserver.supportedEntryTypes = [];
  // Present, so that feature checks and top-level references do not blow up, but unusable.
  quiet = addQuietAudio(G, { later: G_setTimeout, clock });
  for (const n of ['OfflineAudioContext', 'Worker', 'SharedWorker', 'RTCPeerConnection', 'MediaRecorder', 'SpeechSynthesisUtterance', 'Notification', 'MediaSource'])
    if (!(n in G)) { G[n] = class { constructor() { const e = new Error(n + ' is not available'); e.name = 'NotSupportedError'; throw e; } }; Object.defineProperty(G[n], 'name', { value: n }); }
  G.NodeFilter = G.NodeFilter || { FILTER_ACCEPT: 1, FILTER_REJECT: 2, FILTER_SKIP: 3, SHOW_ALL: 0xffffffff, SHOW_ELEMENT: 1, SHOW_TEXT: 4, SHOW_COMMENT: 128 };
  G.HTMLDocument = G.HTMLDocument || G.Document;
  G.Notification.permission = 'denied'; G.Notification.requestPermission = () => Promise.resolve('denied'); G.MediaSource.isTypeSupported = () => false;
  for (const [n, C] of Object.entries({ WebSocket, EventSource })) G[n] = C;
  G.BroadcastChannel = class { postMessage() {} close() {} addEventListener() {} };
  G.DOMException = G.DOMException || class DOMException extends Error { constructor(m, n = 'Error') { super(m); this.name = n; } };
  G.FileReader = class FileReader { result = null; readyState = 0; #l = [];
    error = null; onerror = null;
    #read(p) { p.then(v => { this.result = v; this.readyState = 2; for (const t of ['load', 'loadend']) { const e = { type: t, target: this, currentTarget: this }; if (this['on' + t]) guard(this['on' + t], this, e); for (const [k, f] of this.#l) if (k === t) guard(f, this, e); } }, why => { this.error = why; this.readyState = 2; const e = { type: 'error', target: this, currentTarget: this }; if (this.onerror) guard(this.onerror, this, e); for (const [k, f] of this.#l) if (k === 'error') guard(f, this, e); }); }
    readAsText(b) { this.#read(b.text()); } readAsArrayBuffer(b) { this.#read(b.arrayBuffer()); } readAsBinaryString(b) { this.#read(b.bytes().then(binary)); } readAsDataURL(b) { this.#read(b.bytes().then(x => `data:${b.type || 'application/octet-stream'};base64,${btoa(binary(x))}`)); } abort() {}
    addEventListener(t, f) { this.#l.push([t, f]); } removeEventListener(t, f) { this.#l = this.#l.filter(x => x[1] !== f); } };
  G.URL.createObjectURL = blobURL; G.URL.revokeObjectURL = u => { u = String(u); if (blobs.has(u)) { leaving.set(u, blobs.get(u)); blobs.delete(u); G_setTimeout(() => leaving.delete(u), 1000); } };

  G.XMLHttpRequestEventTarget = class XMLHttpRequestEventTarget {}; G.XMLHttpRequestUpload = class XMLHttpRequestUpload extends G.XMLHttpRequestEventTarget {};
  G.XMLHttpRequest = class XMLHttpRequest {
    static UNSENT = 0; static OPENED = 1; static HEADERS_RECEIVED = 2; static LOADING = 3; static DONE = 4;
    readyState = 0; status = 0; statusText = ''; responseText = ''; response = ''; responseType = ''; responseURL = ''; timeout = 0; withCredentials = false;
    onload = null; onerror = null; onreadystatechange = null; onloadend = null; onabort = null; ontimeout = null; onprogress = null;
    #l = new Map(); #h = new Headers(); #r = new Headers(); #n = 0; upload = { addEventListener() {} };
    DONE = 4; OPENED = 1; HEADERS_RECEIVED = 2; LOADING = 3; UNSENT = 0;
    addEventListener(t, f) { (this.#l.get(t) || this.#l.set(t, []).get(t)).push(f); } removeEventListener(t, f) { this.#l.set(t, (this.#l.get(t) || []).filter(x => x !== f)); }
    #fire(t) { const e = { type: t, target: this, currentTarget: this, loaded: this.responseText.length, total: this.responseText.length, lengthComputable: false }; if (this['on' + t]) guard(this['on' + t], this, e); for (const f of this.#l.get(t) || []) guard(f, this, e); }
    #state(n) { this.readyState = n; this.#fire('readystatechange'); }
    open(m, u, async = true) { this.method = String(m).toUpperCase(); this.url = absolute(u); this.async = async !== false; this.#h = new Headers(); this.#state(1); }
    setRequestHeader(k, v) { this.#h.append(k, v); } getResponseHeader(k) { return this.#r.get(k); }
    getAllResponseHeaders() { return [...this.#r].map(([k, v]) => `${k}: ${v}\r\n`).join(''); } overrideMimeType() {}
    abort() { this.#n++; if (this.readyState > 0 && this.readyState < 4) { this.readyState = 0; this.#fire('abort'); this.#fire('loadend'); } }
    send(body = null) {
      const n = ++this.#n, finish = a => {
        if (n !== this.#n) return;
        if (a.error) { this.status = 0; this.#state(4); this.#fire('error'); this.#fire('loadend'); return; }
        this.status = a.status; this.responseURL = a.url; this.#r = new Headers(a.headers); this.#state(2); this.responseText = a.body; this.#state(3);
        try { this.response = this.responseType === 'json' ? parse(a.body) : this.responseType === 'arraybuffer' ? utf8.encode(a.body).buffer : this.responseType === 'blob' ? new Blob([a.body]) : this.responseType === 'document' ? new G.DOMParser().parseFromString(a.body, 'text/html') : a.body; } catch { this.response = null; }
        this.#state(4); this.#fire('load'); this.#fire('loadend');
      };
      const here = local(this.url, true);
      if (here) { const a = { status: 200, url: this.url, headers: { 'content-type': here.type }, body: here.body }; return this.async ? void G_setTimeout(() => finish(a), 0) : finish(a); }
      if (!this.url || !/^https?:/.test(this.url) || blocked(this.url)) return this.async ? void G_setTimeout(() => finish({ error: 'blocked' }), 0) : finish({ error: 'blocked' });
      const m = wire(this.url, this.method, this.#h, null, this.withCredentials ? 'include' : 'same-origin');
      m.body = encodeBody(body, this.#h); m.headers = Object.fromEntries(this.#h);
      if (this.async) ask(m, finish); else finish(askSync(m));
    }
  };
  patchDom(Math.min(640, o.width || 640));
  speedUpDom(window, document, host.scan);
  speedUpStyles(window, document, knownProperty);
  addModern(G, window, document, { files: { isFile, filesOf, choose, activate }, parseHTML, declared, later: G_setTimeout, width: G.innerWidth, height: G.innerHeight, windowOf: el => embeds && embeds.windowOf(el) });
  G.CSSStyleSheet = Sheet;
  addCanvas(G, { canvas: window.HTMLCanvasElement.prototype, define: (o, k, d) => Object.defineProperty(o, k, { configurable: true, ...d }), method: (o, k, value) => Object.defineProperty(o, k, { configurable: true, writable: true, value }), later: G_setTimeout, changed: painted });
  addExtras(G, window, document, { session: media.session, later: G_setTimeout, absolute });
  newer = addNewer(G, window, document, { later: G_setTimeout, fire, sha256, changed: () => { dirty = true; } });
  embeds = addFrames(G, document, { send, askSync, wanted: o.live ? new RegExp(o.live) : null, frame: o.frame || null, absolute, fire, dispatch: e => listeners.dispatch(e.type, e), later: G_setTimeout, guard, place, touch, log,
    origin: docURL.origin, message: messageEvent, local, processes: !!o.live, worker: !!o.worker });
  slots = addSlots(document, { rootOf, fire });
  finer = addFiner(G, window, document, { fire, shownAs, rootOf, later: G_setTimeout, guard, focus: { get: () => active && active.isConnected ? active : null, set: e => { active = e; } } });
  nameThings(G, window, document);
}

// ------------------------------------------------------------------ life of a page
let stages = [];
/** <template shadowrootmode>: components that come ready-made in the page's HTML. */
const readyMade = new WeakSet(), closed = new WeakMap();
const rootOf = node => node.shadowRoot || closed.get(node) || null;
function declared(root) {
  for (const t of root.querySelectorAll('template[shadowrootmode]')) {
    const host = t.parentNode, inside = t.content || t;
    t.remove();
    if (!host || host.nodeType !== 1 || host.shadowRoot) continue;
    const shadow = host.attachShadow({ mode: 'open' });
    shadow.append(...inside.childNodes); readyMade.add(host);
    declared(shadow);
  }
}
/** A worker has everything but the page. */
let working = false;
function beginWorker(w) {
  working = loaded = true;
  const gone = ['window', 'document', 'parent', 'top', 'frames', 'frameElement', 'localStorage', 'sessionStorage', 'history', 'screen', 'alert', 'confirm', 'prompt', 'open', 'getComputedStyle', 'matchMedia', 'getSelection', 'Image', 'Audio', 'Option', 'DOMParser', 'XMLSerializer', 'Element', 'Node', 'Text', 'Comment', 'Document', 'DocumentFragment', 'ShadowRoot', 'NodeList', 'MutationObserver', 'IntersectionObserver', 'ResizeObserver', 'Range', 'TreeWalker', 'NodeFilter', 'Attr', 'CharacterData', 'DocumentType', 'customElements', 'CustomElementRegistry', 'scrollTo', 'scrollBy', 'scroll', 'innerWidth', 'innerHeight', 'Window', 'visualViewport'];
  for (const k of [...gone, ...Object.getOwnPropertyNames(G).filter(k => /^(HTML|SVG|CSS\w*Rule|\d+$)/.test(k))]) try { delete G[k]; } catch {}
  G.name = w.name;
  for (const n of ['WorkerGlobalScope', 'DedicatedWorkerGlobalScope']) { const K = { [n]: class {} }[n]; Object.defineProperty(K, Symbol.hasInstance, { value: x => x === G }); Object.defineProperty(G, n, { configurable: true, writable: true, value: K }); }
  G.importScripts = (...urls) => {
    for (const u of urls) {
      const url = absolute(u), here = local(url, true);
      if (here) { evaluate(here.body, url.slice(0, 80), false); continue; }
      const message = { t: 'script', url }, a = askSync(message);
      if (a.error || a.status >= 400) throw new G.DOMException('Cannot load ' + url, 'NetworkError');
      evaluate(sourceOf(a, message), url, false);
    }
  };
  stages = [() => execute(null, w.code, base, w.module)];
}
function begin(o) {
  started = clock(); patience = 1500; settled = 2; allowAds = !!o.ads; preferDark(!!o.dark);
  docURL = new URL(o.url); base = o.url; states[0][1] = docURL.href; cookies = o.cookies;
  if (o.frame) { referrer = o.frame.referrer; above = o.frame.above; }
  install(o);
  if (o.worker) return beginWorker(o.worker);
  nameGlobals();
  const CHANGES = { loose: true, childList: true, subtree: true, attributes: true, characterData: true };
  const changes = new G.MutationObserver(records => {
    dirty = true;
    for (const r of records) if (r.type === 'attributes' && r.attributeName === 'src' && r.target.localName === 'audio') media.look(r.target);
    for (const r of records) for (const n of r.addedNodes || []) {
      grown = true;
      if (n.nodeType !== 1 && n.nodeType !== 11) continue;
      for (const s of isScript(n) ? [n] : n.querySelectorAll ? n.querySelectorAll('script') : []) if (created.has(s) && s.isConnected) runScript(s, false);
      if (n.nodeType === 1) for (const e of n.hasAttribute('id') ? [n, ...n.querySelectorAll('[id]')] : n.querySelectorAll('[id]')) { if (named > 2000) break; named++; nameOn(G, e.getAttribute('id'), id => document.getElementById(id)); }
      const sound = n.localName === 'source' ? n.parentNode : n;
      if (sound && sound.localName === 'audio') media.look(sound); else if (n.querySelectorAll) for (const a of n.querySelectorAll('audio')) media.look(a);
      if (n.localName === 'link' && loaded_link(n)) G_setTimeout(() => fire(n, 'load', { bubbles: false }), 0);
    }
    slots?.look(records);
  });
  const E = window.Element.prototype, attach = E.attachShadow;
  E.attachShadow = function (init) {        // a component may start over with what the HTML gave it
    if (!readyMade.delete(this)) {
      const root = attach.call(this, init);
      if (init && init.mode === 'closed') closed.set(this, root);
      changes.observe(root, CHANGES); embeds.root(root); touch(this); dirty = true;
      return root;
    }
    this.shadowRoot.replaceChildren(); return this.shadowRoot;
  };
  Object.defineProperty(window.HTMLTemplateElement.prototype, 'shadowRootMode', { configurable: true, get() { return this.getAttribute('shadowrootmode') || ''; } });
  declared(document);
  const b = document.querySelector('base[href]');
  if (b) base = absolute(b.getAttribute('href')) || base;
  changes.observe(document, CHANGES);
  for (const a of document.querySelectorAll('audio')) media.look(a);
  const all = [...document.querySelectorAll('script')], now = [], later = [];
  for (const s of all) {
    if (s.getAttribute('type') === 'importmap') { try { Object.assign(imports, parse(s.textContent).imports); } catch {} continue; }
    if (!runnable(s)) continue;
    (s.getAttribute('type') === 'module' || (s.hasAttribute('src') && (s.hasAttribute('defer') || s.hasAttribute('async'))) ? later : now).push(s);
  }
  // One script per turn of the loop, so promises and messages get their chance.
  stages = [...now.map(s => () => runScript(s, true)), () => { ready = 'interactive'; fire(document, 'readystatechange', { bubbles: false }); },
    ...later.map(s => () => runScript(s, true)),
    () => { fire(document, 'DOMContentLoaded'); },
    () => { ready = 'complete'; loaded = true; fire(document, 'readystatechange', { bubbles: false }); fire(G, 'load'); push(true); send({ t: 'loaded' }); }];
}
/** linkedom takes markup literally; browsers supply missing html/head/body. */
function complete(doc) {
  const top = [...doc.childNodes];
  let html = top.find(n => n.localName === 'html');
  const strays = top.filter(n => n !== html && n.nodeType !== 10);
  if (!html) { html = doc.createElement('html'); for (const n of strays) n.remove(); doc.appendChild(html); }
  const kids = html.childNodes.length ? [...html.childNodes] : strays;
  let head = kids.find(n => n.localName === 'head'), body = kids.find(n => n.localName === 'body');
  if (html.childNodes.length) for (const n of strays) { n.remove(); kids.push(n); }
  if (!head) { head = doc.createElement('head'); html.insertBefore(head, html.firstChild); }
  const found = body;
  if (!body) body = doc.createElement('body');
  let inHead = true;
  const lead = [];
  for (const n of kids) {
    if (n === head) continue;
    if (n === found) { inHead = false; continue; }
    const blank = n.nodeType === 8 || n.nodeType === 3 && !n.textContent.trim();
    if (inHead && (blank || /^(title|meta|link|style|script|base)$/.test(n.localName || ''))) { if (!blank) head.appendChild(n); continue; }
    if (inHead && found) lead.push(n); else { inHead = false; if (!blank || !found) body.appendChild(n); }
  }
  for (const n of lead.reverse()) body.insertBefore(n, body.firstChild);
  if (html.lastChild !== body) html.appendChild(body);
}
/** Old pages use elements as globals, by id: logo.src. */
function nameGlobals() {
  for (const e of document.querySelectorAll('[id]')) nameOn(G, e.getAttribute('id'), id => document.getElementById(id));
  nameForms();
  for (const e of document.querySelectorAll('img[name],iframe[name],embed[name],object[name]')) {
    const find = n => document.querySelector(e.localName + '[name="' + n + '"]');
    nameOn(document, e.getAttribute('name'), find); nameOn(G, e.getAttribute('name'), find);
  }
}
/** ... and forms and their fields by name: document.login.user.value. What is there already stays. */
let naming = false, grown = false, named = 0;
function nameForms(forms = document.querySelectorAll('form')) {
  naming = true;
  for (const f of forms) {
    for (const n of [f.getAttribute('name'), f.getAttribute('id')]) {
      const find = n => document.forms.namedItem(n);
      nameOn(document, n, find); nameOn(G, n, find);
    }
    for (const e of f.querySelectorAll('input,select,textarea,button'))
      for (const n of [e.getAttribute('name'), e.getAttribute('id')]) nameOn(f, n, n => fieldOf(f, n));
  }
  naming = false;
}
function fieldOf(form, name) {
  const all = [...form.elements].filter(e => e.getAttribute('name') === name || e.id === name);
  if (all.length < 2) return all[0];
  Object.defineProperty(all, 'value', { get: () => (all.find(e => e.checked) || { value: '' }).value,
    set: v => { for (const e of all) e.checked = e.value === String(v); } });
  return all;
}
function nameOn(where, name, find) {
  if (!name || !/^[A-Za-z_$][\w$]*$/.test(name) || name in where) return;
  Object.defineProperty(where, name, { configurable: true, get: () => find(name) || undefined,
    set: v => Object.defineProperty(where, name, { value: v, writable: true, configurable: true, enumerable: true }) });
}
const loaded_link = n => /stylesheet|preload/.test(n.getAttribute('rel') || '');

/** Promises that failed, and nobody has said yet that they care. */
const failed = new Map();
host.rejected = (promise, reason, handled) => { if (handled) failed.delete(promise); else if (failed.size < 100) failed.set(promise, reason); };
function tellFailed() {
  const all = [...failed]; failed.clear();
  for (const [promise, reason] of all) {
    const ev = new window.PromiseRejectionEvent('unhandledrejection', { cancelable: true, promise, reason });
    listeners.dispatch('unhandledrejection', ev);
    if (!ev.defaultPrevented) log('nobody caught:', reason);
  }
}
host.step = () => {
  if (!document) return 60000;
  if (failed.size) tellFailed();
  if (backlog.length) handle(backlog.shift());
  else if (stages.length) { const f = stages.shift(); guard(f); }
  const now = clock();
  for (const [id, t] of [...timers].sort((a, b) => a[1].at - b[1].at)) {
    if (t.at > now) break;
    if (!timers.has(id)) continue;
    if (t.every) t.at = now + t.every; else timers.delete(id);
    guard(t.f, G, ...t.args);
    jobs();
    if (clock() - now > 400) break;             // let messages in between
  }
  // Send changes at a pace the console can draw: never more than 1/5 of the time.
  const pause = Math.max(loaded ? 150 : 1200, cost * 5, reading * 4);
  if (dirty && !stages.length && clock() - lastSent >= pause) push();
  if (backlog.length || stages.length) return 0;
  let wait = 60000;
  for (const t of timers.values()) wait = Math.min(wait, t.at - clock());
  if (dirty) wait = Math.min(wait, lastSent + pause - clock());
  return Math.max(0, wait);
};

// ---------------------------------------------------------------- lines that stay open
// browser.py holds the connection; here is what the page sees of it.
const lines = new Map();
let lineId = 0;
class Line {
  static CONNECTING = 0; static OPEN = 1;
  CONNECTING = 0; OPEN = 1;
  readyState = 0; onopen = null; onmessage = null; onerror = null;
  #l = new Map();
  addEventListener(t, f, o) { if (f) (this.#l.get(t) || this.#l.set(t, []).get(t)).push([f, !!(o && o.once)]); }
  removeEventListener(t, f) { this.#l.set(t, (this.#l.get(t) || []).filter(x => x[0] !== f)); }
  dispatchEvent(e) {
    if (typeof this['on' + e.type] === 'function') guard(this['on' + e.type], this, e);
    for (const [f, once] of [...this.#l.get(e.type) || []]) { if (once) this.removeEventListener(e.type, f); guard(f, this, e); }
    return true;
  }
  _fire(type, more) { const e = new window[type === 'close' ? 'CloseEvent' : type === 'message' ? 'MessageEvent' : 'Event'](type); for (const [k, v] of Object.entries({ target: this, currentTarget: this, ...more })) Object.defineProperty(e, k, { value: v, configurable: true }); this.dispatchEvent(e); }
}
class WebSocket extends Line {
  static CLOSING = 2; static CLOSED = 3; CLOSING = 2; CLOSED = 3;
  onclose = null; protocol = ''; extensions = ''; bufferedAmount = 0; binaryType = 'blob';
  #n = ++lineId;
  constructor(url, protocols = []) {
    super();
    let u;
    try { u = new URL(url, base); } catch { throw new G.DOMException('Not an address: ' + url, 'SyntaxError'); }
    this.url = u.href.replace(/^http/, 'ws').replace(/#.*/, '');
    if (!/^wss?:/.test(this.url)) throw new G.DOMException('Not a WebSocket address: ' + url, 'SyntaxError');
    lines.set(this.#n, this);
    send({ t: 'line', do: 'open', kind: 'socket', n: this.#n, url: this.url, protocols: [].concat(protocols).map(String) });
  }
  send(d) {
    if (this.readyState === 0) throw new G.DOMException('Still connecting', 'InvalidStateError');
    if (this.readyState !== 1) return;
    const m = { t: 'line', do: 'send', n: this.#n };
    if (d instanceof Blob) m.data = d._s;
    else if (d && d.byteLength !== undefined) { const b = d.buffer ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength) : new Uint8Array(d); let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192)); m.bytes = G.btoa(s); }
    else m.data = String(d);
    send(m);
  }
  close(code, reason) {
    if (code !== undefined && code !== 1000 && !(code >= 3000 && code <= 4999)) throw new G.DOMException('Not a code to close with: ' + code, 'InvalidAccessError');
    if (this.readyState > 1) return;
    this.readyState = 2;
    send({ t: 'line', do: 'close', n: this.#n, code, reason });
  }
  _hear(m) {
    if (m.what === 'open') { if (this.readyState) return; this.readyState = 1; this.protocol = m.protocol || ''; this._fire('open'); }
    else if (m.what === 'message') {
      if (this.readyState !== 1) return;
      let data = m.data;
      if (m.bytes !== undefined) { const b = Uint8Array.from(G.atob(m.bytes), c => c.charCodeAt(0)); data = this.binaryType === 'arraybuffer' ? b.buffer : new Blob([b]); }
      this._fire('message', { data, origin: new URL(this.url).origin });
    } else if (m.what === 'error') this._fire('error');
    else if (m.what === 'close') { this.readyState = 3; lines.delete(this.#n); this._fire('close', { code: m.code, reason: m.reason || '', wasClean: m.code !== 1006 }); }
  }
}
class EventSource extends Line {
  static CLOSED = 2; CLOSED = 2;
  #n = ++lineId;
  constructor(url, o = {}) {
    super();
    this.url = absolute(url); this.withCredentials = !!o.withCredentials;
    lines.set(this.#n, this);
    send({ t: 'line', do: 'open', kind: 'events', n: this.#n, url: this.url, credentials: this.withCredentials });
  }
  close() { if (this.readyState === 2) return; this.readyState = 2; lines.delete(this.#n); send({ t: 'line', do: 'close', n: this.#n }); }
  _hear(m) {
    if (this.readyState === 2) return;
    if (m.what === 'open') { this.readyState = 1; this._fire('open'); }
    else if (m.what === 'message') this._fire(m.event || 'message', { data: m.data, lastEventId: m.id || '', origin: new URL(this.url).origin });
    else if (m.what === 'again') { this.readyState = 0; this._fire('error'); }
    else if (m.what === 'close') { this.readyState = 2; lines.delete(this.#n); this._fire('error'); }
  }
}

function handle(m) {
  if (m.cookies !== undefined) cookies = m.cookies;
  if (m.id && waiting.has(m.id)) { const f = waiting.get(m.id); waiting.delete(m.id); guard(f, null, m); return; }
  if (m.t === 'load') begin(m);
  else if (m.t === 'line') { const line = lines.get(m.n); if (line) line._hear(m); }
  else if (m.t === 'sound') media.hear(m);
  else if (m.t === 'media') guard(media.control, null, m.do);
  else if (m.t === 'away') { away = m.on; if (!away) { push(true); } }
  else if (m.t === 'frame') embeds.hear(m);
  else if (m.t === 'took') reading = m.ms;
  else if (m.t === 'boxes') measured(m);
  else if (m.t === 'scroll') scrolled(m.y);
  else if (m.t === 'goback') { used++; gesture = clock(); history.go(-1); }
  else if (m.t === 'files') {
    const ref = byId.get(m.node), node = ref && ref.deref();
    gesture = clock(); used++; patience = 700; settled = 6;
    if (isFile(node)) { choose(node, m.files.map(f => new Chosen(f))); guard(() => { fire(node, 'input'); fire(node, 'change'); }); }
    G_setTimeout(() => { push(true); send({ t: 'done', seq: m.seq }); }, 0);
  }
  else if (m.t === 'click' || m.t === 'input') {
    const ref = byId.get(m.node), node = ref && ref.deref();
    gesture = clock(); used++; patience = 700; settled = 6;
    if (node && node.isConnected) { if (m.t === 'click') { pressed = m.at || null; guard(activate, null, node); pressed = null; } else guard(userInput, null, node, m.value, m.enter); }
    // Promises first, then tell the browser we are through with this one.
    G_setTimeout(() => { push(true); send({ t: 'done', seq: m.seq }); }, 0);
  }
}
host.message = line => {
  // A failure here would otherwise take all of the page's scripts with it.
  try { handle(receive(line)); } catch (e) { log('internal error:', e); }
};
