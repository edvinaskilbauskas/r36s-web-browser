/*
 * Newer browser features that pages expect: streams, geometry and media classes, form
 * validation, frames without an address, media queries. Only what is missing gets added,
 * and only what works here. WebAssembly, service workers and the like stay undefined, so
 * that pages take their own way around them.
 */
const { Promise, Symbol, Object, Map, Set, Math, TypeError, Uint8Array, Array, String, Number } = globalThis;

// ------------------------------------------------------------------ streams
const settle = () => { let ok, no; const p = new Promise((a, b) => { ok = a; no = b; }); p.catch(() => {}); return { p, ok, no }; };

export class ReadableStream {
  #queue = []; #waiting = []; #state = 'open'; #why; #source; #pulling = false; #closed = settle(); #ready; #limit;
  locked = false;
  constructor(source = {}, strategy = {}) {
    this.#source = source; this.#limit = strategy.highWaterMark ?? 1;
    const self = this;
    this.controller = {
      get desiredSize() { return self.#state === 'open' ? self.#limit - self.#queue.length : 0; },
      enqueue(value) {
        if (self.#state !== 'open') throw new TypeError('the stream is closed');
        if (self.#waiting.length) self.#waiting.shift().ok({ done: false, value }); else self.#queue.push(value);
      },
      close() { if (self.#state !== 'open') return; self.#state = 'closing'; self.#finish(); },
      error(e) { if (self.#state === 'closed') return; self.#state = 'error'; self.#why = e; self.#queue = []; for (const w of self.#waiting.splice(0)) w.no(e); self.#closed.no(e); },
    };
    if (source.type === 'bytes') this.controller.byobRequest = null;
    try { this.#ready = Promise.resolve(source.start && source.start(this.controller)); } catch (e) { this.controller.error(e); throw e; }
    this.#ready.then(() => this.#pull(), e => this.controller.error(e));
  }
  #finish() {
    if (this.#state !== 'closing' || this.#queue.length) return;
    this.#state = 'closed';
    for (const w of this.#waiting.splice(0)) w.ok({ done: true, value: undefined });
    this.#closed.ok();
  }
  #pull() {
    if (this.#pulling || this.#state !== 'open' || !this.#source.pull || !(this.#waiting.length || this.#queue.length < this.#limit)) return;
    this.#pulling = true;
    const before = this.#queue.length + this.#waiting.length;
    this.#ready.then(() => this.#source.pull(this.controller)).then(() => {
      this.#pulling = false;
      if (this.#waiting.length || this.#queue.length + this.#waiting.length !== before) this.#pull();
    }, e => { this.#pulling = false; this.controller.error(e); });
  }
  #read() {
    if (this.#queue.length) { const value = this.#queue.shift(); this.#finish(); this.#pull(); return Promise.resolve({ done: false, value }); }
    if (this.#state === 'error') return Promise.reject(this.#why);
    if (this.#state === 'closed') return Promise.resolve({ done: true, value: undefined });
    const w = settle(); this.#waiting.push(w); this.#pull(); return w.p;
  }
  getReader() {
    if (this.locked) throw new TypeError('the stream is in use');
    this.locked = true;
    let held = true;
    const gone = () => Promise.reject(new TypeError('the reader was released'));
    return { closed: this.#closed.p, read: () => held ? this.#read() : gone(), cancel: why => held ? this.#cancel(why) : gone(),
      releaseLock: () => { if (held) { held = false; this.locked = false; } } };
  }
  #cancel(why) {
    if (this.#state === 'closed' || this.#state === 'error') return Promise.resolve();
    this.#queue = []; this.#state = 'closing'; this.#finish();
    return Promise.resolve(this.#source.cancel && this.#source.cancel(why)).then(() => {});
  }
  cancel(why) { return this.locked ? Promise.reject(new TypeError('the stream is in use')) : this.#cancel(why); }
  tee() {
    const reader = this.getReader(), sides = [], off = [false, false];
    const pull = () => reader.read().then(({ done, value }) => { sides.forEach((c, i) => { if (!off[i]) done ? c.close() : c.enqueue(value); }); },
      e => { for (const c of sides) c.error(e); });
    let busy = null;
    const once = () => busy || (busy = pull().then(() => { busy = null; }));
    return [0, 1].map(i => new ReadableStream({ start(c) { sides[i] = c; }, pull: once, cancel() { off[i] = true; if (off[0] && off[1]) return reader.cancel(); } }));
  }
  async pipeTo(target, o = {}) {
    const reader = this.getReader(), writer = target.getWriter();
    try {
      for (;;) {
        if (o.signal && o.signal.aborted) throw o.signal.reason;
        const { done, value } = await reader.read();
        if (done) break;
        await writer.ready; await writer.write(value);
      }
      if (!o.preventClose) await writer.close();
    } catch (e) {
      if (!o.preventAbort) writer.abort(e).catch(() => {});
      if (!o.preventCancel) reader.cancel(e).catch(() => {});
      throw e;
    } finally { reader.releaseLock(); writer.releaseLock(); }
  }
  pipeThrough(pair, o) { this.pipeTo(pair.writable, o).catch(() => {}); return pair.readable; }
  async *values({ preventCancel } = {}) {
    const reader = this.getReader(); let over = false;
    try { for (;;) { const { done, value } = await reader.read(); if (done) { over = true; return; } yield value; } }
    finally { if (!over && !preventCancel) await reader.cancel(); reader.releaseLock(); }
  }
  [Symbol.asyncIterator](o) { return this.values(o); }
  static from(list) {
    const it = list[Symbol.asyncIterator] ? list[Symbol.asyncIterator]() : list[Symbol.iterator]();
    return new ReadableStream({ async pull(c) { const { done, value } = await it.next(); done ? c.close() : c.enqueue(await value); }, cancel: () => it.return && it.return() });
  }
}

export class WritableStream {
  #sink; #last; #why; #state = 'open'; #closed = settle();
  locked = false;
  constructor(sink = {}) {
    this.#sink = sink;
    this.controller = { signal: undefined, error: e => this.#fail(e) };
    this.#last = Promise.resolve(sink.start && sink.start(this.controller));
    this.#last.catch(e => this.#fail(e));
  }
  #fail(e) { if (this.#state === 'open') { this.#state = 'error'; this.#why = e; this.#closed.no(e); } }
  #then(f) {
    if (this.#state !== 'open') return Promise.reject(this.#why || new TypeError('the stream is closed'));
    const p = this.#last.then(() => { if (this.#state === 'error') throw this.#why; return f(); });
    this.#last = p.catch(e => this.#fail(e));
    return p;
  }
  getWriter() {
    if (this.locked) throw new TypeError('the stream is in use');
    this.locked = true;
    const self = this;
    return { closed: this.#closed.p, get ready() { return self.#last.then(() => {}); }, desiredSize: 1,
      write: v => this.#then(() => this.#sink.write && this.#sink.write(v, this.controller)).then(() => {}),
      close: () => this.close(), abort: e => this.abort(e), releaseLock: () => { this.locked = false; } };
  }
  close() { const p = this.#then(() => this.#sink.close && this.#sink.close(this.controller)); return p.then(() => { this.#state = 'closed'; this.#closed.ok(); }); }
  abort(e) { if (this.#state !== 'open') return Promise.resolve(); this.#fail(e); return Promise.resolve(this.#sink.abort && this.#sink.abort(e)).then(() => {}); }
}

export class TransformStream {
  constructor(t = {}) {
    let out;
    this.readable = new ReadableStream({ start(c) { out = c; } });
    const c = { enqueue: v => out.enqueue(v), error: e => out.error(e), terminate: () => out.close(), get desiredSize() { return out.desiredSize; } };
    const told = f => async v => { try { return await f(v); } catch (e) { out.error(e); throw e; } };       // whoever reads hears of it too
    this.writable = new WritableStream({
      start: () => t.start && t.start(c),
      write: told(v => t.transform ? t.transform(v, c) : c.enqueue(v)),
      close: told(async () => { if (t.flush) await t.flush(c); out.close(); }),
      abort: e => out.error(e),
    });
  }
}

/** Everything in a stream, as one string or Uint8Array. */
export async function drain(stream) {
  const parts = []; let size = 0;
  for await (const p of stream) { const b = typeof p === 'string' ? new TextEncoder().encode(p) : p.buffer ? new Uint8Array(p.buffer, p.byteOffset, p.byteLength) : new Uint8Array(p); parts.push(b); size += b.length; }
  const all = new Uint8Array(size); let at = 0;
  for (const p of parts) { all.set(p, at); at += p.length; }
  return all;
}

// ------------------------------------------------------------------ media queries
const PX = { px: 1, em: 16, rem: 16, '': 1, dppx: 1, x: 1, dpi: 1 / 96 };
const FIXED = { 'prefers-color-scheme': 'light', 'prefers-reduced-motion': 'reduce', 'prefers-reduced-transparency': 'no-preference', 'prefers-contrast': 'no-preference',
  'forced-colors': 'none', hover: 'none', 'any-hover': 'none', pointer: 'coarse', 'any-pointer': 'coarse', 'display-mode': 'browser', scripting: 'enabled', update: 'fast', 'color-gamut': 'srgb' };
export const preferDark = on => { FIXED['prefers-color-scheme'] = on ? 'dark' : 'light'; };
export function mediaMatches(query, width, height) {
  const have = { width, height, 'device-width': width, 'device-height': height, resolution: 1, '-webkit-device-pixel-ratio': 1, 'aspect-ratio': width / height, color: 8, monochrome: 0 };
  const number = s => { const m = /^(-?[\d.]+)\s*(?:\/\s*([\d.]+)|([a-z]*))$/.exec(s.trim()); return m ? m[2] ? m[1] / m[2] : m[1] * (PX[m[3]] ?? NaN) : have[s.trim()] ?? NaN; };
  const compare = (a, op, b) => op === '<' ? a < b : op === '<=' ? a <= b : op === '>' ? a > b : op === '>=' ? a >= b : Math.abs(a - b) < 0.01;
  const feature = s => {
    let m = /^([\w-]+)\s*:\s*(.+)$/.exec(s);
    if (m) {
      const [, name, value] = m, edge = /^(-webkit-)?(min|max)-(.+)$/.exec(name);
      if (edge) { const n = have[(edge[1] || '') + edge[3]]; return n !== undefined && (edge[2] === 'min' ? n >= number(value) : n <= number(value)); }
      if (name === 'orientation') return value === (height >= width ? 'portrait' : 'landscape');
      return name in FIXED ? FIXED[name] === value : name in have && compare(have[name], '=', number(value));
    }
    if (/^[\w-]+$/.test(s)) return s in FIXED ? !/^(none|no-preference)$/.test(FIXED[s]) : !!have[s];
    const parts = s.split(/\s*([<>]=?|=)\s*/);
    if (parts.length < 3) return false;
    for (let i = 0; i + 2 < parts.length; i += 2) if (!compare(number(parts[i]), parts[i + 1], number(parts[i + 2]))) return false;
    return true;
  };
  // (…) with and, or, not in any depth
  const condition = s => {
    s = s.trim();
    const terms = [], words = []; let depth = 0, from = 0;
    for (let i = 0; i < s.length; i++) {
      if (s[i] === '(' && !depth++) { words.push(s.slice(from, i).trim()); from = i + 1; }
      else if (s[i] === ')' && !--depth) { terms.push(s.slice(from, i)); from = i + 1; }
      if (depth < 0) return false;
    }
    if (depth || !terms.length) return s === '' || s === 'all' || s === 'screen';
    const values = terms.map(t => t.includes('(') ? condition(t) : feature(t.trim()));
    let first = words[0].replace(/^only\s+/, ''), no = false;
    if (/^not\b/.test(first)) { no = true; first = first.slice(3).trim(); }
    let yes = values[0];
    for (let i = 1; i < values.length; i++) {
      const v = /\bnot$/.test(words[i]) ? !values[i] : values[i];
      yes = /^or\b/.test(words[i]) ? yes || v : yes && v;
    }
    first = first.replace(/\s*\band$/, '');
    if (first && first !== 'all' && first !== 'screen') yes = false;
    return no ? !yes : yes;
  };
  const split = []; let depth = 0, from = 0;
  query = String(query).toLowerCase();
  for (let i = 0; i <= query.length; i++) { if (query[i] === '(') depth++; else if (query[i] === ')') depth--; else if (i === query.length || query[i] === ',' && !depth) { split.push(query.slice(from, i).trim()); from = i + 1; } }
  return split.some(q => /^not\s+(all|screen|print)$/.test(q) ? /print/.test(q) : condition(q));
}

// ------------------------------------------------------------------ SHA-256, for crypto.subtle.digest
export function sha256(bytes) {
  const K = [], H = []; let n = 2;
  const frac = x => (x - Math.floor(x)) * 4294967296 | 0;
  while (K.length < 64) { let prime = true; for (let i = 2; i * i <= n; i++) if (n % i === 0) { prime = false; break; } if (prime) { if (H.length < 8) H.push(frac(Math.sqrt(n))); K.push(frac(Math.cbrt(n))); } n++; }
  const size = bytes.length, data = new Uint8Array((size + 72) >> 6 << 6), w = new Int32Array(64);
  data.set(bytes); data[size] = 128;
  for (let i = 0, bits = size * 8; i < 8; i++) { data[data.length - 1 - i] = bits % 256; bits = Math.floor(bits / 256); }
  const r = (x, k) => x >>> k | x << 32 - k;
  for (let at = 0; at < data.length; at += 64) {
    for (let i = 0; i < 64; i++) w[i] = i < 16 ? data[at + i * 4] << 24 | data[at + i * 4 + 1] << 16 | data[at + i * 4 + 2] << 8 | data[at + i * 4 + 3]
      : w[i - 16] + (r(w[i - 15], 7) ^ r(w[i - 15], 18) ^ w[i - 15] >>> 3) + w[i - 7] + (r(w[i - 2], 17) ^ r(w[i - 2], 19) ^ w[i - 2] >>> 10) | 0;
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 64; i++) {
      const x = h + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + (e & f ^ ~e & g) + K[i] + w[i] | 0, y = (r(a, 2) ^ r(a, 13) ^ r(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
      h = g; g = f; f = e; e = d + x | 0; d = c; c = b; b = a; a = x + y | 0;
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { H[i] = H[i] + v | 0; });
  }
  const out = new Uint8Array(32);
  H.forEach((v, i) => { for (let k = 0; k < 4; k++) out[i * 4 + k] = v >>> 24 - k * 8; });
  return out.buffer;
}

// ------------------------------------------------------------------ putting it in place
export function addModern(G, window, document, { parseHTML, declared, later, width, height, files, windowOf }) {
  const add = (name, value) => { if (G[name] === undefined) Object.defineProperty(G, name, { configurable: true, writable: true, value }); };
  const E = window.Element.prototype;
  const onto = (o, name, d) => { if (o && !(name in o)) try { Object.defineProperty(o, name, { configurable: true, ...d }); } catch {} };
  const get = (o, name, f) => onto(o, name, { get: f, set() {} });
  const method = (o, name, value) => onto(o, name, { writable: true, value });
  // linkedom has one class for most elements: what belongs to some tags has to ask.
  const forTags = (tags, name, d) => {
    for (const p of new Set(tags.map(t => Object.getPrototypeOf(document.createElement(t))))) {
      let from = p, old;
      while (from && !(old = Object.getOwnPropertyDescriptor(from, name))) from = Object.getPrototypeOf(from);
      const mine = el => el && tags.includes(el.localName);
      try {
        Object.defineProperty(p, name, { configurable: true,
          get() { return mine(this) ? d.get ? d.get.call(this) : d.value : old ? old.get ? old.get.call(this) : old.value : undefined; },
          set(v) { if (mine(this)) { if (d.set) d.set.call(this, v); } else if (old && old.set) old.set.call(this, v); else Object.defineProperty(this, name, { value: v, writable: true, configurable: true }); } });
      } catch {}
    }
  };

  add('ReadableStream', ReadableStream); add('WritableStream', WritableStream); add('TransformStream', TransformStream);
  add('CountQueuingStrategy', class CountQueuingStrategy { constructor(o) { this.highWaterMark = o.highWaterMark; } size() { return 1; } });
  add('ByteLengthQueuingStrategy', class ByteLengthQueuingStrategy { constructor(o) { this.highWaterMark = o.highWaterMark; } size(c) { return c.byteLength; } });
  // Bytes of a letter may be spread over two pieces.
  add('TextDecoderStream', class TextDecoderStream extends TransformStream { constructor() {
    let rest = new Uint8Array(0);
    super({
      transform(piece, c) {
        const b = piece.buffer ? new Uint8Array(piece.buffer, piece.byteOffset, piece.byteLength) : new Uint8Array(piece), all = new Uint8Array(rest.length + b.length);
        all.set(rest); all.set(b, rest.length);
        let cut = all.length;
        for (let i = 1; i <= 3 && i <= all.length; i++) { const x = all[all.length - i]; if (x >= 0xc0) { if (i < (x >= 0xf0 ? 4 : x >= 0xe0 ? 3 : 2)) cut -= i; break; } if (x < 0x80) break; }
        rest = all.slice(cut);
        if (cut) c.enqueue(new TextDecoder().decode(all.slice(0, cut)));
      },
      flush(c) { if (rest.length) c.enqueue(new TextDecoder().decode(rest)); } });
    this.encoding = 'utf-8'; } });
  add('TextEncoderStream', class TextEncoderStream extends TransformStream { constructor() { super({ transform(s, c) { c.enqueue(new TextEncoder().encode(s)); } }); this.encoding = 'utf-8'; } });

  class DOMRectReadOnly {
    constructor(x = 0, y = 0, w = 0, h = 0) { this.x = x; this.y = y; this.width = w; this.height = h; }
    get left() { return Math.min(this.x, this.x + this.width); } get right() { return Math.max(this.x, this.x + this.width); }
    get top() { return Math.min(this.y, this.y + this.height); } get bottom() { return Math.max(this.y, this.y + this.height); }
    static fromRect(r = {}) { return new this(r.x, r.y, r.width, r.height); }
    toJSON() { const { x, y, width, height, left, right, top, bottom } = this; return { x, y, width, height, left, right, top, bottom }; }
  }
  add('DOMRectReadOnly', DOMRectReadOnly); add('DOMRect', class DOMRect extends DOMRectReadOnly {});
  add('DOMPoint', class DOMPoint { constructor(x = 0, y = 0, z = 0, w = 1) { this.x = x; this.y = y; this.z = z; this.w = w; } });
  add('SVGAnimatedString', class SVGAnimatedString { get baseVal() { return ''; } get animVal() { return ''; } });
  add('IntersectionObserverEntry', class IntersectionObserverEntry { get isIntersecting() { return true; } get intersectionRatio() { return 1; } get target() { return null; } get boundingClientRect() { return new DOMRectReadOnly(); } });
  add('ResizeObserverEntry', class ResizeObserverEntry { get contentRect() { return new DOMRectReadOnly(); } get contentBoxSize() { return []; } get borderBoxSize() { return []; } });
  add('XMLSerializer', class XMLSerializer { serializeToString(n) { return n.outerHTML ?? (n.documentElement ? n.documentElement.outerHTML : n.textContent); } });

  // Names that pages look up, or check things against with instanceof.
  const named = (name, thing) => { if (G[name] !== undefined) return; const C = { [name]: class { constructor() { throw new TypeError('Illegal constructor'); } } }[name];
    const kind = thing && Object.getPrototypeOf(thing);
    if (kind && kind !== Object.prototype) C.prototype.__proto__ = kind;
    Object.defineProperty(C, Symbol.hasInstance, { value: x => x != null && (x === thing || !!kind && kind !== Object.prototype && kind.isPrototypeOf(x)) });
    add(name, C); };
  named('Navigator', G.navigator); named('Screen', G.screen); named('History', G.history); named('Location', G.location); named('Performance', G.performance);
  named('Storage', G.localStorage); named('Crypto', G.crypto); named('CustomElementRegistry', G.customElements);
  named('CSSStyleDeclaration', document.createElement('i').style);
  if (document.createRange) named('Range', document.createRange());
  if (document.createTreeWalker) named('TreeWalker', document.createTreeWalker(document));

  add('reportError', e => { later(() => { throw e; }); });
  add('scheduler', { postTask: (f, o = {}) => new Promise((ok, no) => { later(() => { if (o.signal && o.signal.aborted) return no(o.signal.reason); try { ok(f()); } catch (e) { no(e); } }, o.delay || 0); }), yield: () => new Promise(ok => { later(ok, 0); }) });
  add('visualViewport', { width, height, scale: 1, offsetLeft: 0, offsetTop: 0, pageLeft: 0, pageTop: 0, addEventListener() {}, removeEventListener() {} });

  const nav = G.navigator, no = name => () => Promise.reject(new G.DOMException('Not available here', name));
  const hold = new Map();
  get(nav, 'connection', () => ({ effectiveType: '3g', type: 'wifi', saveData: false, downlink: 5, rtt: 100, addEventListener() {}, removeEventListener() {} }));
  get(nav, 'userActivation', () => ({ hasBeenActive: true, isActive: false }));
  get(nav, 'storage', () => ({ estimate: () => Promise.resolve({ usage: 0, quota: 2e6 }), persisted: () => Promise.resolve(false), persist: () => Promise.resolve(false), getDirectory: no('SecurityError') }));
  get(nav, 'geolocation', () => ({ getCurrentPosition(ok, fail) { if (fail) later(() => fail({ code: 1, message: 'denied', PERMISSION_DENIED: 1 }), 0); }, watchPosition(ok, fail) { this.getCurrentPosition(ok, fail); return 1; }, clearWatch() {} }));
  get(nav, 'locks', () => ({ request(name, o, f = o) {      // one after another
    const turn = (hold.get(name) || Promise.resolve()).then(() => f({ name, mode: 'exclusive' })); hold.set(name, turn.catch(() => {})); return turn; }, query: () => Promise.resolve({ held: [], pending: [] }) }));
  if (G.crypto && !G.crypto.subtle) try { Object.defineProperty(G.crypto, 'subtle', { configurable: true, value: {
    digest: (how, data) => /^sha-256$/i.test(how.name || how) ? Promise.resolve(sha256(data.buffer ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength) : new Uint8Array(data))) : no('NotSupportedError')() } }); } catch {}

  // ---- document and elements
  get(document, 'contentType', () => 'text/html'); get(document, 'lastModified', () => ''); get(document, 'designMode', () => 'off');
  get(document, 'timeline', () => ({ currentTime: G.performance.now() }));
  method(document, 'getAnimations', () => []); method(document, 'exitFullscreen', no('TypeError'));
  method(document, 'elementsFromPoint', () => document.body ? [document.body, document.documentElement] : []);
  method(document, 'startViewTransition', f => {
    const done = Promise.resolve().then(typeof f === 'function' ? f : f && f.update);
    return { updateCallbackDone: done, ready: done.then(() => {}), finished: done.then(() => {}), skipTransition() {} };
  });
  method(E, 'getHTML', function () { return this.innerHTML; });
  method(E, 'setHTMLUnsafe', function (s) { this.innerHTML = s; declared(this); });
  method(E, 'moveBefore', function (n, before) { this.insertBefore(n, before); });
  onto(E, 'outerText', { get() { return this.innerText ?? this.textContent; }, set(s) { this.replaceWith(document.createTextNode(String(s))); } });
  for (const [name, attribute] of [['inert', 'inert'], ['autofocus', 'autofocus']]) onto(E, name, { get() { return this.hasAttribute(attribute); }, set(v) { this.toggleAttribute(attribute, !!v); } });
  onto(E, 'popover', { get() { return this.getAttribute('popover'); }, set(v) { v == null ? this.removeAttribute('popover') : this.setAttribute('popover', v); } });
  onto(E, 'part', { get() { return { contains: p => (this.getAttribute('part') || '').split(/\s+/).includes(p), add: (...p) => this.setAttribute('part', [this.getAttribute('part') || '', ...p].join(' ').trim()), remove() {} }; } });

  // ---- forms
  const state = el => {
    const type = (el.getAttribute('type') || '').toLowerCase(), v = el.value ?? '', off = el.disabled || type === 'hidden' || type === 'submit' || type === 'button';
    const n = k => { const a = el.getAttribute(k); return a === null || a === '' || isNaN(a) ? null : +a; }, pattern = el.getAttribute('pattern');
    let fits = true;
    if (pattern) try { fits = new G.RegExp(`^(?:${pattern})$`, 'u').test(v); } catch {}
    const s = {
      valueMissing: el.hasAttribute('required') && (type === 'checkbox' ? !el.checked : type === 'radio' ? !el.checked && !document.querySelector(`input[type=radio][name="${el.name}"]:checked`) : v === ''),
      typeMismatch: v !== '' && (type === 'email' ? !/^[^\s@]+@[^\s@]+$/.test(v) : type === 'url' ? !/^[a-z][\w+.-]*:\S+$/i.test(v) : false),
      patternMismatch: v !== '' && !fits, tooLong: false,
      tooShort: v !== '' && n('minlength') !== null && v.length < n('minlength'),
      rangeUnderflow: type === 'number' && v !== '' && n('min') !== null && +v < n('min'), rangeOverflow: type === 'number' && v !== '' && n('max') !== null && +v > n('max'),
      stepMismatch: false, badInput: type === 'number' && v !== '' && isNaN(v), customError: !!said.get(el) };
    if (off) for (const k in s) s[k] = false;
    s.valid = !Object.values(s).includes(true);
    return s;
  };
  const said = new WeakMap();
  const check = el => state(el).valid || (el.dispatchEvent(new window.Event('invalid', { cancelable: true })), false);
  const fields = ['input', 'select', 'textarea', 'button'], put = (k, d) => forTags(fields, k, d);
  put('validity', { get() { return state(this); } });
  put('willValidate', { get() { return !this.disabled; } });
  put('validationMessage', { get() { const s = state(this); return said.get(this) || (s.valid ? '' : s.valueMissing ? 'Please fill out this field.' : 'Please check this value.'); } });
  put('setCustomValidity', { value(s) { said.set(this, String(s)); } });
  put('checkValidity', { value() { return check(this); } });
  put('reportValidity', { value() { return check(this); } });
  put('labels', { get() { const out = this.id ? [...document.querySelectorAll('label')].filter(l => l.getAttribute('for') === this.id) : [], around = this.closest('label'); if (around && !out.includes(around)) out.push(around); return out; } });
  forTags(['input'], 'valueAsNumber', { get() { return this.value === '' ? NaN : +this.value; }, set(v) { this.value = isNaN(v) ? '' : String(v); } });
  const { isFile, filesOf, choose, activate } = files;
  forTags(['input'], 'files', { get() { return isFile(this) ? filesOf(this) : null; }, set(v) { if (isFile(this) && v) choose(this, [...v]); } });
  forTags(['input'], 'showPicker', { value() { if (isFile(this)) activate(this); } });
  forTags(['select'], 'add', { value(option, before) { this.insertBefore(option, typeof before === 'number' ? this.options[before] || null : before || null); } });

  // ---- frames: they are not shown, but pages use empty ones as a scratch pad
  const frames = new WeakMap();
  const inside = el => {
    if (!el.isConnected) return null;
    const live = windowOf(el);
    if (live) return { view: live, doc: null };
    if (!frames.has(el)) {
      const src = el.getAttribute('src') || '', own = !src || src.startsWith('about:') || src.startsWith('javascript:');
      const doc = own ? parseHTML(el.getAttribute('srcdoc') || '<!DOCTYPE html><html><head></head><body></body></html>').document : null;
      const view = own ? Object.create(G) : {};
      const set = (k, value) => Object.defineProperty(view, k, { configurable: true, writable: true, value });
      set('parent', G); set('top', G); set('postMessage', () => {}); set('closed', false); set('focus', () => {}); set('length', 0);
      for (const k of ['window', 'self', 'frames']) set(k, view);
      if (own) {
        // Going somewhere is what the frame does, not the page.
        const go = u => { frames.delete(el); el.setAttribute('src', new URL(String(u), document.baseURI).href); };
        const where = { href: 'about:blank', origin: 'null', protocol: 'about:', host: '', hostname: '', port: '', pathname: 'blank', search: '', hash: '', assign: go, replace: go, reload: () => {}, toString() { return this.href; } };
        Object.defineProperty(where, 'href', { get: () => 'about:blank', set: go });
        Object.defineProperty(view, 'location', { configurable: true, get: () => where, set: go });
        set('history', { length: 1, state: null, pushState() {}, replaceState() {}, back() {}, forward() {}, go() {} });
        set('document', doc); set('frameElement', el); set('addEventListener', () => {}); set('removeEventListener', () => {});
        for (const [k, value] of [['open', () => doc], ['close', () => {}], ['write', (...s) => { doc.body.innerHTML += s.join(''); }], ['defaultView', view]]) try { Object.defineProperty(doc, k, { configurable: true, value }); } catch {}
      }
      frames.set(el, { view, doc });
    }
    return frames.get(el);
  };
  forTags(['iframe'], 'contentWindow', { get() { const f = inside(this); return f && f.view; } });
  forTags(['iframe'], 'contentDocument', { get() { const f = inside(this); return f && f.doc; } });
}
