/*
 * Embedded pages that run scripts of their own. Each is a process like this one, with its own origin; live.py starts it
 * and carries the messages. All that a page and its frames have of each other is what cross-origin windows have in any
 * browser: postMessage, ports, names and the order of frames. live.py says who sent something, never the sender.
 */
const { Object, Array, Map, Set, WeakMap, Error, Date, RegExp, Proxy, Symbol, String, Uint8Array, ArrayBuffer, isFinite, BigInt, Number } = globalThis;
const NEVER = () => {};

export function addFrames(G, document, { send, askSync, wanted, frame, absolute, fire, later, guard, dispatch, place, touch, log, origin, message, local, processes, worker }) {
  const refuse = (name, text) => new G.DOMException(text, name);

  // ---------------------------------------------------------------- what a message holds, as text
  const views = Object.fromEntries(['Int8Array', 'Uint8Array', 'Uint8ClampedArray', 'Int16Array', 'Uint16Array', 'Int32Array', 'Uint32Array', 'Float32Array', 'Float64Array', 'BigInt64Array', 'BigUint64Array', 'DataView'].map(n => [n, G[n]]));
  const { btoa, atob } = G;
  const text = b => { let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(s); };
  const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  function pack(value, moved) {
    const seen = new Map();
    const go = v => {
      if (v === null || typeof v === 'string' || typeof v === 'boolean') return v;
      if (v === undefined) return ['u'];
      if (typeof v === 'number') return isFinite(v) && !Object.is(v, -0) ? v : ['n', Object.is(v, -0) ? '-0' : String(v)];
      if (typeof v === 'bigint') return ['i', String(v)];
      if (typeof v !== 'object' || v === G || 'nodeType' in v) throw refuse('DataCloneError', 'This cannot be sent to another window');
      if (seen.has(v)) return ['r', seen.get(v)];
      seen.set(v, seen.size);
      if (v instanceof MessagePort) { if (!moved.includes(v)) throw refuse('DataCloneError', 'A port has to be handed over'); return ['p', moved.indexOf(v)]; }
      if (Array.isArray(v)) return ['a', Array.from(v, go)];
      if (v instanceof Date) return ['d', +v];
      if (v instanceof RegExp) return ['x', v.source, v.flags];
      if (v instanceof Map) return ['m', [...v].map(([k, w]) => [go(k), go(w)])];
      if (v instanceof Set) return ['s', [...v].map(go)];
      if (v instanceof ArrayBuffer) return ['b', text(new Uint8Array(v))];
      for (const n in views) if (v instanceof views[n]) return ['v', n, text(new Uint8Array(v.buffer, v.byteOffset, v.byteLength))];
      if (v instanceof Error) return ['e', String(v.name), String(v.message)];
      return ['o', Object.keys(v).map(k => [k, go(v[k])])];
    };
    return go(value);
  }
  function unpack(value, ports) {
    const seen = [], keep = v => { seen.push(v); return v; };
    const go = v => {
      if (!Array.isArray(v)) return v;
      const [kind, a, b] = v;
      if (kind === 'u') return undefined;
      if (kind === 'n') return +a;
      if (kind === 'i') return BigInt(a);
      if (kind === 'r') return seen[a];
      if (kind === 'p') return keep(ports[a]);
      if (kind === 'a') { const out = keep([]); for (const x of a) out.push(go(x)); return out; }
      if (kind === 'd') return keep(new Date(a));
      if (kind === 'x') return keep(new RegExp(a, b));
      if (kind === 'm') { const out = keep(new Map()); for (const [k, w] of a) out.set(go(k), go(w)); return out; }
      if (kind === 's') { const out = keep(new Set()); for (const x of a) out.add(go(x)); return out; }
      if (kind === 'b') return keep(bytes(a).buffer);
      if (kind === 'v') return keep(new views[a](bytes(b).buffer));
      if (kind === 'e') { const out = keep(new Error(b)); out.name = a; return out; }
      const out = keep({});
      for (const [k, w] of a) Object.defineProperty(out, k, { value: go(w), enumerable: true, configurable: true, writable: true });
      return out;
    };
    return go(value);
  }

  // ---------------------------------------------------------------- ports
  const far = new Map();              // name of a line to another process -> the port at this end
  class MessagePort {
    #on = null; #l = []; #open = false; #queue = []; _other = null; _line = null;
    get onmessage() { return this.#on; }
    set onmessage(f) { this.#on = f; this.start(); }
    onmessageerror = null;
    addEventListener(t, f) { if (t === 'message' && f && !this.#l.includes(f)) this.#l.push(f); }
    removeEventListener(t, f) { this.#l = this.#l.filter(x => x !== f); }
    dispatchEvent(e) { if (e.type === 'message') { if (this.#on) guard(this.#on, this, e); for (const f of [...this.#l]) guard(f, this, e); } return true; }
    start() { if (this.#open) return; this.#open = true; for (const e of this.#queue.splice(0)) later(() => this.dispatchEvent(e), 0); }
    close() { this.#l = []; this.#on = null; if (this._line) far.delete(this._line); this._line = this._other = null; }
    postMessage(data, move) {
      const moved = listed(move);
      if (this._line) { const m = pack(data, moved); send({ t: 'frame', do: 'port', line: this._line, data: m, ports: moved.map(leave) }); }
      else if (this._other) { const to = this._other; later(() => to._hear(data, moved), 0); }
    }
    _hear(data, ports) {
      const e = message(data, { ports, target: this, currentTarget: this });
      if (this.#open) this.dispatchEvent(e); else if (this.#queue.length < 1000) this.#queue.push(e);
    }
    _rest() { return this.#queue.splice(0); }
  }
  const listed = move => [...(Array.isArray(move) ? move : move && move.transfer || [])].filter(x => x instanceof MessagePort);
  /** This end goes to another process. The other end stays, and talks to it from now on. */
  function leave(port) {
    let line = port._line;
    if (line) far.delete(line);
    else {
      line = G.crypto.randomUUID();
      const other = port._other;
      if (other) { other._line = line; other._other = null; far.set(line, other); }
    }
    const rest = port._rest();
    if (rest.length) log('a port was handed over with', rest.length, 'messages unread');
    port._line = port._other = null;
    return line;
  }
  const arrive = line => { const p = new MessagePort(); p._line = line; far.set(line, p); return p; };
  G.MessagePort = MessagePort;
  G.MessageChannel = class MessageChannel { constructor() { const a = this.port1 = new MessagePort(), b = this.port2 = new MessagePort(); a._other = b; b._other = a; } };

  // ---------------------------------------------------------------- windows of other pages
  const windows = new Map();          // how live.py calls it -> window: 0 the one around this, -1 the top one, 3 a frame in here, 's3' one beside this
  function windowOf(to) {
    if (windows.has(to)) return windows.get(to);
    const known = {
      postMessage(data, target, move) {
        if (target && typeof target === 'object') { move = target.transfer; target = target.targetOrigin; }
        target = target === undefined || target === '/' ? origin : target === '*' ? '*' : (() => { try { return new G.URL(target).origin; } catch { throw refuse('SyntaxError', 'Not an origin: ' + target); } })();
        const moved = listed(move), m = pack(data, moved);
        send({ t: 'frame', do: 'post', to, data: m, origin: target, ports: moved.map(leave) });
      },
      closed: false, focus: NEVER, blur: NEVER, close: NEVER, length: 0,
    };
    const go = u => { const el = elementOf(to); if (el) el.setAttribute('src', absolute(u)); };
    const place = new Proxy({}, { get: (_, k) => k === 'replace' ? go : k === Symbol.toPrimitive ? undefined : closed(), set: (_, k, v) => { if (k !== 'href') closed(); go(v); return true; } });
    const closed = () => { throw refuse('SecurityError', 'Blocked a frame from accessing a cross-origin frame'); };
    const w = new Proxy(known, {
      get(_, k) {
        if (k in known) return known[k];
        if (k === 'window' || k === 'self' || k === 'frames') return w;
        if (k === 'location') return place;
        if (k === 'parent') return typeof to === 'string' ? G.parent : to > 0 ? G : to === -1 || frame.top ? w : windowOf(-1);
        if (k === 'top') return to > 0 ? G.top : frame.top && to === 0 ? w : windowOf(-1);
        if (k === 'opener') return null;
        if (typeof k === 'symbol' || k === 'then') return undefined;
        if (to === 0) { const found = askSync({ t: 'frame', do: 'find', name: k }, 5000).value; if (found !== undefined && found !== null) return found === 'me' ? G : windowOf(found); }
        return closed();
      },
      set(_, k, v) { if (k !== 'location') closed(); go(v); return true; },
      has: (_, k) => k in known, ownKeys: () => [], getOwnPropertyDescriptor: () => undefined, getPrototypeOf: () => null,
    });
    windows.set(to, w);
    return w;
  }

  // ---------------------------------------------------------------- workers: processes like frames, but without a page
  const workers = new Map();
  class Worker {
    #l = new Map(); #n; onmessage = null; onmessageerror = null; onerror = null;
    constructor(url, o = {}) {
      const at = absolute(url), here = local(at);
      if (!at || !here && new G.URL(at).origin !== origin) throw refuse('SecurityError', 'A worker has to come from the same site');
      if (workers.size >= 4) throw refuse('NotSupportedError', 'Too many workers');
      workers.set(this.#n = ++last, this);
      send({ t: 'frame', do: 'worker', n: this.#n, url: here ? '' : at, code: here ? here.body : null, name: String(o.name || ''), module: o.type === 'module' });
    }
    addEventListener(t, f, o) { if (f) (this.#l.get(t) || this.#l.set(t, []).get(t)).push([f, !!(o && o.once)]); }
    removeEventListener(t, f) { this.#l.set(t, (this.#l.get(t) || []).filter(x => x[0] !== f)); }
    dispatchEvent(e) {
      if (typeof this['on' + e.type] === 'function') guard(this['on' + e.type], this, e);
      for (const [f, once] of [...this.#l.get(e.type) || []]) { if (once) this.removeEventListener(e.type, f); guard(f, this, e); }
      return !e.defaultPrevented;
    }
    postMessage(data, move) { const moved = listed(move), m = pack(data, moved); if (workers.has(this.#n)) send({ t: 'frame', do: 'post', to: this.#n, data: m, origin: '*', ports: moved.map(leave) }); }
    terminate() { if (workers.delete(this.#n)) send({ t: 'frame', do: 'close', n: this.#n }); }
  }
  if (processes) G.Worker = Worker;
  if (worker) {
    G.postMessage = (data, move) => { const moved = listed(move), m = pack(data, moved); send({ t: 'frame', do: 'post', to: 0, data: m, origin: '*', ports: moved.map(leave) }); };
    G.close = () => send({ t: 'frame', do: 'end' });
  }

  // ---------------------------------------------------------------- the frames in this page
  const numbers = new WeakMap(), open = new Map(), roots = [document];      // number -> { el, url, w, h }
  let last = 0;
  const elementOf = n => open.has(n) ? open.get(n).el : null;
  const address = el => { const src = (el.getAttribute('src') || '').trim(), url = src && absolute(src); return url && wanted.test(url) ? url : null; };
  const px = (el, k, usual) => {
    const own = new RegExp('(?:^|[;\\s])' + k + '\\s*:\\s*(\\d+(?:\\.\\d+)?)px').exec(el.getAttribute('style') || ''), a = /^\s*(\d+)(px)?\s*$/.exec(el.getAttribute(k) || '');
    return own ? +own[1] : a ? +a[1] : usual;
  };
  const inside = (p, i) => p[2 + i] - (p[4 + i] || 0) - (p[6 + i] || 0) - (p[8 + i] || 0) - (p[10 + i] || 0);      // without borders and padding
  const size = el => { const p = place(el), real = p && p[2] > 0 && p[3] > 0; return [px(el, 'width', real ? inside(p, 0) : 300), px(el, 'height', real ? inside(p, 1) : 150)].map(v => Math.max(1, Math.round(v))); };
  function show(el) {
    if (!wanted || !el.isConnected) return 0;
    const url = address(el);
    if (!url) return 0;
    let n = numbers.get(el);
    if (!n) numbers.set(el, n = ++last);
    const known = open.get(n), [w, h] = size(el);
    if (!known || known.url !== url) {
      open.set(n, { el, url, w, h });
      send({ t: 'frame', do: 'open', n, url, name: el.getAttribute('name') || '', w, h });
      name(el); touch(el);
    } else if (known.w !== w || known.h !== h) { known.w = w; known.h = h; send({ t: 'frame', do: 'size', n, w, h }); }
    return n;
  }
  function name(el) {
    const n = el.getAttribute('name');
    if (n && /^[\w$-]+$/.test(n) && !(n in G)) Object.defineProperty(G, n, { configurable: true, get: () => el.isConnected ? el.contentWindow : undefined, set: value => Object.defineProperty(G, n, { value, writable: true, configurable: true, enumerable: true }) });
  }
  const inOrder = () => [...open.values()].filter(f => f.el.isConnected);
  for (let i = 0; i < 8; i++) Object.defineProperty(G, i, { configurable: true, get: () => { const f = inOrder()[i]; return f && f.el.contentWindow; } });
  Object.defineProperty(G, 'length', { configurable: true, get: () => inOrder().length, set: NEVER });

  if (frame) {
    G.name = frame.name;
    const up = windowOf(0), top = frame.top ? up : windowOf(-1);
    for (const [k, v] of [['parent', up], ['top', top]]) Object.defineProperty(G, k, { configurable: true, enumerable: true, get: () => v, set: NEVER });
    for (const k of ['scrollbars', 'toolbar']) G[k] ||= { visible: true };
  }
  return {
    windowOf: el => { const n = show(el); return n ? windowOf(n) : null; },
    any: () => !!frame || open.size > 0 || workers.size > 0,
    root(r) { roots.push(r); },
    number: el => open.has(numbers.get(el)) ? numbers.get(el) : 0,
    /** Frames that came, went or changed their address. */
    look() {
      if (!wanted) return;
      for (const r of roots) for (const el of r.querySelectorAll('iframe')) show(el);
      for (const [n, f] of open) if (!f.el.isConnected || !address(f.el)) { open.delete(n); send({ t: 'frame', do: 'close', n }); }
    },
    hear(m) {
      if (m.what === 'ended') { const w = workers.get(m.n); workers.delete(m.n); if (w && m.why) { const e = new G.Event('error', { cancelable: true }); e.message = m.why; w.dispatchEvent(e); } }
      else if (m.what === 'loaded') { const el = elementOf(m.n); if (el) fire(el, 'load', { bubbles: false }); }
      else if (m.what === 'size') { if (G.innerWidth === m.w && G.innerHeight === m.h) return; G.innerWidth = m.w; G.innerHeight = m.h; fire(G, 'resize', { bubbles: false }); }
      else if (m.what === 'port') { const p = far.get(m.line); if (p) { const ports = m.ports.map(arrive); p._hear(unpack(m.data, ports), ports); } }
      else if (m.what === 'message') {
        const ports = m.ports.map(arrive);
        const w = workers.get(m.from);
        if (w) w.dispatchEvent(message(unpack(m.data, ports), { ports, target: w, currentTarget: w }));
        else if (worker) dispatch(message(unpack(m.data, ports), { ports }));
        else dispatch(message(unpack(m.data, ports), { origin: m.origin, source: m.from === null ? null : windowOf(m.from), ports }));
      }
    },
  };
}
