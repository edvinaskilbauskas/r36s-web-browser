/*
 * More that pages expect: databases (kept in memory, gone with the page), packed streams,
 * matrices, and the names of events and classes that libraries check for.
 */
import { TransformStream } from './modern.js';
const { Math, Object, Array, Map, Set, Promise, String, Number, Date, Uint8Array, TypeError, Symbol, Error, structuredClone } = globalThis;

// ------------------------------------------------------------------ databases
const problem = (name, text) => { const E = globalThis.DOMException, e = E ? new E(text || name, name) : new Error(text || name); if (e.name !== name) try { Object.defineProperty(e, 'name', { value: name }); } catch {} return e; };
const rank = k => typeof k === 'number' ? 1 : k instanceof Date ? 2 : typeof k === 'string' ? 3 : k instanceof ArrayBuffer || ArrayBuffer.isView(k) ? 4 : Array.isArray(k) ? 5 : 0;
const valid = k => { const r = rank(k); return r && !(r === 1 && k !== k) && !(r === 2 && isNaN(+k)) && (r !== 5 || k.every(valid)); };
const need = k => { if (!valid(k)) throw problem('DataError', 'This is not a valid key'); return k; };
export function compare(a, b) {
  const x = rank(a), y = rank(b);
  if (x !== y) return x < y ? -1 : 1;
  if (x === 5) { for (let i = 0; i < Math.min(a.length, b.length); i++) { const c = compare(a[i], b[i]); if (c) return c; } return Math.sign(a.length - b.length); }
  if (x === 4) { const p = new Uint8Array(a.buffer || a), q = new Uint8Array(b.buffer || b); for (let i = 0; i < Math.min(p.length, q.length); i++) if (p[i] !== q[i]) return p[i] < q[i] ? -1 : 1; return Math.sign(p.length - q.length); }
  if (x === 2) { a = +a; b = +b; }
  return a < b ? -1 : a > b ? 1 : 0;
}
const at = (v, path) => Array.isArray(path) ? path.map(p => at(v, p)) : path === '' ? v : String(path).split('.').reduce((o, k) => o == null ? undefined : o[k], v);
/** Rows in the order of their keys: [key, value] or, in an index, [key, key of the row, value]. */
const place = (rows, key, after) => { let lo = 0, hi = rows.length; while (lo < hi) { const mid = lo + hi >> 1, c = compare(rows[mid][0], key); if (c < 0 || after && !c) lo = mid + 1; else hi = mid; } return lo; };

class Emitter {
  #l = new Map();
  addEventListener(t, f, o) { if (f) (this.#l.get(t) || this.#l.set(t, []).get(t)).push([f, !!(o && o.once)]); }
  removeEventListener(t, f) { this.#l.set(t, (this.#l.get(t) || []).filter(x => x[0] !== f)); }
  dispatchEvent(e) { this._tell(e); return !e.defaultPrevented; }
  _tell(e) {
    const call = f => { try { typeof f === 'function' ? f.call(this, e) : f.handleEvent(e); } catch (x) { globalThis.console.error(x); } };
    if (this['on' + e.type]) call(this['on' + e.type]);
    for (const [f, once] of [...this.#l.get(e.type) || []]) { if (once) this.removeEventListener(e.type, f); call(f); }
  }
}
const event = (type, target, more) => ({ type, target, currentTarget: target, bubbles: false, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }, stopImmediatePropagation() { this.stopped = true; }, ...more });

class IDBRequest extends Emitter { result = undefined; error = null; source = null; transaction = null; readyState = 'pending'; onsuccess = null; onerror = null; }
class IDBOpenDBRequest extends IDBRequest { onupgradeneeded = null; onblocked = null; }
class IDBKeyRange {
  constructor(lower, upper, lowerOpen, upperOpen) { Object.assign(this, { lower, upper, lowerOpen: !!lowerOpen, upperOpen: !!upperOpen }); }
  static only(k) { need(k); return new IDBKeyRange(k, k); } static lowerBound(k, open) { return new IDBKeyRange(need(k), undefined, open, true); } static upperBound(k, open) { return new IDBKeyRange(undefined, need(k), true, open); }
  static bound(a, b, x, y) { if (compare(need(a), need(b)) > 0) throw problem('DataError'); return new IDBKeyRange(a, b, x, y); }
  includes(k) { const a = this.lower === undefined ? 1 : compare(k, this.lower), b = this.upper === undefined ? -1 : compare(k, this.upper); return (a > 0 || !a && !this.lowerOpen) && (b < 0 || !b && !this.upperOpen); }
}
const span = q => q === undefined || q === null ? new IDBKeyRange(undefined, undefined, true, true) : q instanceof IDBKeyRange ? q : IDBKeyRange.only(q);
/** From where to where the rows of a range go. */
const part = (rows, q) => { const r = span(q); return [r.lower === undefined ? 0 : place(rows, r.lower, r.lowerOpen), r.upper === undefined ? rows.length : place(rows, r.upper, !r.upperOpen)]; };
const list = names => Object.assign(Object.create({ contains(n) { return Array.prototype.includes.call(this, n); }, item(i) { return this[i] ?? null; }, [Symbol.iterator]: Array.prototype[Symbol.iterator] }), { length: names.length }, [...names].sort());

let turn;       // calls something soon, set below
class IDBTransaction extends Emitter {
  oncomplete = null; onerror = null; onabort = null; error = null; #todo = []; #state = 'active'; #undo = new Map(); #running = false;
  constructor(db, names, mode) { super(); this.db = db; this.mode = mode; this.objectStoreNames = list(names); this.durability = 'default'; this._done = new Promise(ok => { this._over = ok; }); }
  objectStore(name) { if (!this.objectStoreNames.contains(name) && this.mode !== 'versionchange') throw problem('NotFoundError'); const s = this.db._stores.get(name); if (!s) throw problem('NotFoundError', 'No store named ' + name); if (this.#state === 'over') throw problem('InvalidStateError'); return new IDBObjectStore(s, this); }
  _keep(store) { if (!this.#undo.has(store)) this.#undo.set(store, [[...store.rows], store.next, new Map([...store.indexes].map(([k, i]) => [i, [...i.rows]]))]); }
  _ask(source, work, request = new IDBRequest()) {
    if (this.#state === 'over') throw problem('TransactionInactiveError', 'The transaction is finished');
    request.source = source; request.transaction = this; request.readyState = 'pending';
    this.#todo.push([request, work]); this._go(); return request;
  }
  /** Waits for those before it that write to the same stores. */
  _go() { if (!this.#running) { this.#running = true; this._wait.then(() => turn(() => this.#run())); } }
  _wait = Promise.resolve();
  #run() {
    if (this.#state === 'over') return;
    for (const [request, work] of this.#todo.splice(0)) {
      let e;
      try { request.result = work(); request.error = null; e = event('success', request); } catch (x) { request.result = undefined; request.error = x; e = event('error', request, { bubbles: true, cancelable: true }); }
      request.readyState = 'done'; request._tell(e);
      if (e.type === 'error') { if (!e.stopped) { this._tell(e); this.db._tell(e); } if (!e.defaultPrevented) { this.error = request.error; this.abort(); } }
      if (this.#state === 'over') return;
    }
    turn(() => { if (this.#todo.length) this.#run(); else this.#finish('complete'); });
  }
  #finish(type) { if (this.#state === 'over') return; this.#state = 'over'; this._over(); this._tell(event(type, this)); if (type === 'abort') this.db._tell(event(type, this)); }
  commit() {}
  abort() {
    if (this.#state === 'over') throw problem('InvalidStateError');
    for (const [s, [rows, next, indexes]] of this.#undo) { s.rows = rows; s.next = next; for (const [i, r] of indexes) i.rows = r; }
    const left = this.#todo.splice(0); this.#state = 'over'; this._over(); this._failed = true;
    turn(() => { for (const [r] of left) { r.error = problem('AbortError'); r.readyState = 'done'; r._tell(event('error', r)); } this._tell(event('abort', this)); });
  }
}
const many = (rows, q, most, pick) => { const [a, b] = part(rows, q); return rows.slice(a, most ? Math.min(b, a + most) : b).map(pick); };
const copy = v => { try { return structuredClone(v); } catch { throw problem('DataCloneError', 'This cannot be stored'); } };
class Source {     // what stores and indexes have in common
  constructor(s, tx) { Object.defineProperty(this, '_', { value: s }); Object.defineProperty(this, '_t', { value: tx }); }
  get name() { return this._.name; } get keyPath() { return this._.path; }
}
const reading = {
  get(q) { if (!(q instanceof IDBKeyRange)) need(q); return this._t._ask(this, () => { const [a, b] = part(this._.rows, q); return a < b ? copy(this._.rows[a].at(-1)) : undefined; }); },
  getKey(q) { return this._t._ask(this, () => { const [a, b] = part(this._.rows, q); return a < b ? this._.rows[a].at(-2) : undefined; }); },
  getAll(q, n) { if (q && typeof q === 'object' && !(q instanceof IDBKeyRange) && 'query' in q) ({ query: q, count: n } = q); return this._t._ask(this, () => many(this._.rows, q, n, r => copy(r.at(-1)))); },
  getAllKeys(q, n) { return this._t._ask(this, () => many(this._.rows, q, n, r => r.at(-2))); },
  count(q) { return this._t._ask(this, () => { const [a, b] = part(this._.rows, q); return Math.max(0, b - a); }); },
  openCursor(q, way) { return cursor(this, q, way, IDBCursorWithValue); }, openKeyCursor(q, way) { return cursor(this, q, way, IDBCursor); },
};
class IDBObjectStore extends Source {
  get autoIncrement() { return this._.auto; } get indexNames() { return list([...this._.indexes.keys()]); } get transaction() { return this._t; }
  index(name) { const i = this._.indexes.get(name); if (!i) throw problem('NotFoundError', 'No index named ' + name); return new IDBIndex(i, this._t, this); }
  createIndex(name, path, o = {}) { if (this._.indexes.has(name)) throw problem('ConstraintError'); const i = { name, path, unique: !!o.unique, multi: !!o.multiEntry, rows: [] }; this._.indexes.set(name, i); for (const [k, v] of this._.rows) enter(i, k, v); return new IDBIndex(i, this._t, this); }
  deleteIndex(name) { this._.indexes.delete(name); }
  #write(value, key, fresh) {
    if (this._t.mode === 'readonly') throw problem('ReadOnlyError');
    const s = this._; value = copy(value);
    if (s.path !== null) { if (key !== undefined) throw problem('DataError'); key = at(value, s.path); }
    if (key === undefined ? !s.auto : !valid(key)) throw problem('DataError', 'This is not a valid key');
    return this._t._ask(this, () => {
      this._t._keep(s);
      if (key === undefined) { key = s.next++; if (s.path) { const p = String(s.path).split('.'), last = p.pop(); let o = value; for (const k of p) o = o[k] ??= {}; o[last] = key; } }
      else if (typeof key === 'number' && s.auto && key >= s.next) s.next = Math.floor(key) + 1;
      const i = place(s.rows, key), old = i < s.rows.length && !compare(s.rows[i][0], key);
      if (old && fresh) throw problem('ConstraintError', 'The key is taken');
      for (const x of s.indexes.values()) if (x.unique) for (const k of keysFor(x, value)) { const n = place(x.rows, k); if (n < x.rows.length && !compare(x.rows[n][0], k) && compare(x.rows[n][1], key)) throw problem('ConstraintError', 'The value is taken in ' + x.name); }
      if (old) { leave(s, key); s.rows[i] = [key, value]; } else s.rows.splice(i, 0, [key, value]);
      for (const x of s.indexes.values()) enter(x, key, value);
      return key;
    });
  }
  put(v, k) { return this.#write(v, k, false); } add(v, k) { return this.#write(v, k, true); }
  delete(q) { if (this._t.mode === 'readonly') throw problem('ReadOnlyError'); if (!(q instanceof IDBKeyRange)) need(q); return this._t._ask(this, () => { this._t._keep(this._); const [a, b] = part(this._.rows, q); if (b > a) for (const [k] of this._.rows.splice(a, b - a)) leave(this._, k); }); }
  clear() { if (this._t.mode === 'readonly') throw problem('ReadOnlyError'); return this._t._ask(this, () => { this._t._keep(this._); this._.rows = []; for (const i of this._.indexes.values()) i.rows = []; }); }
}
class IDBIndex extends Source { constructor(i, tx, store) { super(i, tx); Object.defineProperty(this, 'objectStore', { value: store }); } get unique() { return this._.unique; } get multiEntry() { return this._.multi; } }
for (const C of [IDBObjectStore, IDBIndex]) for (const k in reading) Object.defineProperty(C.prototype, k, { configurable: true, writable: true, value: reading[k] });
const keysFor = (i, v) => { const k = at(v, i.path); return i.multi && Array.isArray(k) ? k.filter(valid) : valid(k) ? [k] : []; };
const enter = (i, key, v) => { for (const k of keysFor(i, v)) { let n = place(i.rows, k); while (n < i.rows.length && !compare(i.rows[n][0], k) && compare(i.rows[n][1], key) < 0) n++; i.rows.splice(n, 0, [k, key, v]); } };
const leave = (s, key) => { for (const i of s.indexes.values()) i.rows = i.rows.filter(r => compare(r[1], key)); };

class IDBCursor {
  constructor(source, direction, request, rows) { Object.assign(this, { source, direction, request }); for (const [k, value] of Object.entries({ _rows: rows, _i: 0 })) Object.defineProperty(this, k, { value, writable: true }); this._here(); }
  _here() { const r = this._rows[this._i]; if (r) { this.key = r[0]; this.primaryKey = r.at(-2); if (this instanceof IDBCursorWithValue) this.value = copy(r.at(-1)); } }
  _move(test) { const tx = this._tx(); tx._ask(this.request.source, () => { do this._i++; while (this._i < this._rows.length && !test(this._rows[this._i])); this._here(); return this._i < this._rows.length ? this : null; }, this.request); }
  _tx() { return this.source._t; }
  continue(key) { const back = this.direction.startsWith('prev'); this._move(r => key === undefined || (back ? compare(r[0], key) <= 0 : compare(r[0], key) >= 0)); }
  continuePrimaryKey(key, own) { this._move(r => { const c = compare(r[0], key); return c > 0 || !c && compare(r.at(-2), own) >= 0; }); }
  advance(n) { if (!(n > 0)) throw new TypeError('A cursor goes on by one or more'); this._move(() => --n <= 0); }
  _store() { return this.source.objectStore || this.source; }
  update(v) { const s = this._store(); return s.put(v, s.keyPath === null ? this.primaryKey : undefined); }
  delete() { return this._store().delete(this.primaryKey); }
}
class IDBCursorWithValue extends IDBCursor {}
function cursor(source, q, way = 'next', C) {
  const request = new IDBRequest();
  return source._t._ask(source, () => {
    const [a, b] = part(source._.rows, q); let rows = source._.rows.slice(a, b);
    if (way.endsWith('unique')) rows = rows.filter((r, i) => !i || compare(rows[i - 1][0], r[0]));
    if (way.startsWith('prev')) rows.reverse();
    return rows.length ? new C(source, way, request, rows) : null;
  }, request);
}
class IDBDatabase extends Emitter {
  onversionchange = null; onclose = null; onabort = null; onerror = null;
  constructor(name, version, stores) { super(); this.name = name; this.version = version; Object.defineProperty(this, '_stores', { value: stores }); Object.defineProperty(this, '_up', { value: null, writable: true }); }
  get objectStoreNames() { return list([...this._stores.keys()]); }
  createObjectStore(name, o) { if (!this._up) throw problem('InvalidStateError'); if (this._stores.has(name)) throw problem('ConstraintError', 'There is a store named ' + name); const s = { name, path: o?.keyPath ?? null, auto: !!o?.autoIncrement, rows: [], next: 1, indexes: new Map() }; this._stores.set(name, s); return new IDBObjectStore(s, this._up); }
  deleteObjectStore(name) { if (!this._up) throw problem('InvalidStateError'); if (!this._stores.delete(name)) throw problem('NotFoundError'); }
  transaction(names, mode = 'readonly') {
    names = typeof names === 'string' ? [names] : [...names];
    if (this._closed) throw problem('InvalidStateError', 'The database is closed');
    for (const n of names) if (!this._stores.has(n)) throw problem('NotFoundError', 'No store named ' + n);
    const t = new IDBTransaction(this, names, mode), before = [];
    for (const n of names) { const s = this._stores.get(n); if (s.writer) before.push(s.writer); if (mode === 'readwrite') s.writer = t._done; }
    if (before.length) t._wait = Promise.all(before);
    turn(() => t._go());        // one that asks for nothing ends too
    return t;
  }
  close() { Object.defineProperty(this, '_closed', { value: true, configurable: true }); }
}
class IDBVersionChangeEvent {}
class IDBFactory {
  #all = new Map();
  open(name, version) {
    if (version !== undefined && !(version >= 1)) throw new TypeError('The version has to be 1 or more');
    const r = new IDBOpenDBRequest(); name = String(name);
    turn(() => {
      const had = this.#all.get(name) || { version: 0, stores: new Map() }, want = version ?? (had.version || 1);
      const end = (type, value, error) => { r.readyState = 'done'; r.result = value; r.error = error || null; r.transaction = null; r._tell(event(type, r)); };
      if (want < had.version) return end('error', undefined, problem('VersionError'));
      const db = new IDBDatabase(name, want, had.stores);
      if (want === had.version) return end('success', db);
      const old = had.version, before = new Map(had.stores), t = new IDBTransaction(db, [...had.stores.keys()], 'versionchange');
      had.version = want; this.#all.set(name, had); db._up = t; r.result = db; r.transaction = t; r.readyState = 'done';
      r._tell(event('upgradeneeded', r, { oldVersion: old, newVersion: want })); t._go();
      t._done.then(() => turn(() => { db._up = null; if (!t._failed) return end('success', db); had.version = old; had.stores.clear(); for (const [k, v] of before) had.stores.set(k, v); end('error', undefined, problem('AbortError')); }));
    });
    return r;
  }
  deleteDatabase(name) { const r = new IDBOpenDBRequest(); turn(() => { const old = this.#all.get(String(name)); this.#all.delete(String(name)); r.readyState = 'done'; r._tell(event('success', r, { oldVersion: old ? old.version : 0, newVersion: null })); }); return r; }
  databases() { return Promise.resolve([...this.#all].map(([name, d]) => ({ name, version: d.version }))); }
  cmp(a, b) { return compare(need(a), need(b)); }
}

// ------------------------------------------------------------------ packed streams
const BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258], MORE = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const FAR = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577], FARTHER = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15], LARGE = 32e6;
const tree = lengths => { const count = new Array(16).fill(0), at = [0, 0], symbols = []; for (const l of lengths) count[l]++; count[0] = 0; for (let i = 1; i < 15; i++) at[i + 1] = at[i] + count[i]; lengths.forEach((l, s) => { if (l) symbols[at[l]++] = s; }); return { count, symbols }; };
export function inflate(b, i = 0) {
  let out = new Uint8Array(Math.max(1024, b.length * 4)), n = 0, hold = 0, have = 0, fixed;
  const broken = () => new TypeError('The packed data is broken');
  const bits = k => { while (have < k) { if (i >= b.length) throw broken(); hold |= b[i++] << have; have += 8; } const v = hold & (1 << k) - 1; hold >>>= k; have -= k; return v; };
  const symbol = t => { let code = 0, first = 0, index = 0; for (let l = 1; l < 16; l++) { code |= bits(1); const c = t.count[l]; if (code - c < first) return t.symbols[index + code - first]; index += c; first = first + c << 1; code <<= 1; } throw broken(); };
  const room = k => { if (n + k > LARGE) throw new TypeError('Too much data'); if (n + k > out.length) { const more = new Uint8Array(Math.max(out.length * 2, n + k)); more.set(out); out = more; } };
  for (let last = 0; !last;) {
    last = bits(1); const kind = bits(2);
    if (kind === 0) { hold = have = 0; const l = b[i] | b[i + 1] << 8; i += 4; if (i + l > b.length) throw broken(); room(l); out.set(b.subarray(i, i + l), n); i += l; n += l; continue; }
    if (kind === 3) throw broken();
    let a, d;
    if (kind === 1) [a, d] = fixed ||= [tree([...Array(144).fill(8), ...Array(112).fill(9), ...Array(24).fill(7), ...Array(8).fill(8)]), tree(Array(30).fill(5))];
    else {
      const x = bits(5) + 257, y = bits(5) + 1, z = bits(4) + 4, l = Array(19).fill(0); for (let k = 0; k < z; k++) l[ORDER[k]] = bits(3);
      const t = tree(l), all = [];
      while (all.length < x + y) { const s = symbol(t); if (s < 16) all.push(s); else { const v = s === 16 ? all.at(-1) : 0; for (let k = s === 16 ? 3 + bits(2) : s === 17 ? 3 + bits(3) : 11 + bits(7); k--;) all.push(v); } }
      a = tree(all.slice(0, x)); d = tree(all.slice(x));
    }
    for (;;) {
      const s = symbol(a);
      if (s === 256) break;
      if (s < 256) { room(1); out[n++] = s; continue; }
      const len = BASE[s - 257] + bits(MORE[s - 257]), f = symbol(d), back = FAR[f] + bits(FARTHER[f]);
      if (!(back <= n)) throw broken();
      room(len); for (let k = 0; k < len; k++, n++) out[n] = out[n - back];
    }
  }
  return out.slice(0, n);
}
const gathered = finish => { const parts = []; let size = 0; return { transform(p) { const b = p.buffer ? new Uint8Array(p.buffer, p.byteOffset, p.byteLength) : new Uint8Array(p); if ((size += b.length) > LARGE) throw new TypeError('Too much data'); parts.push(b); }, flush(c) { const all = new Uint8Array(size); let n = 0; for (const p of parts) { all.set(p, n); n += p.length; } c.enqueue(finish(all)); } }; };
const kinds = f => { if (!/^(gzip|deflate|deflate-raw)$/.test(f)) throw new TypeError('Unsupported format: ' + f); return f; };
function begins(b) {         // after the head of a gzip file
  if (b[0] !== 0x1f || b[1] !== 0x8b) throw new TypeError('This is not gzip');
  let i = 10; const f = b[3];
  if (f & 4) i += 2 + (b[i] | b[i + 1] << 8);
  for (const bit of [8, 16]) if (f & bit) { while (i < b.length && b[i]) i++; i++; }
  return f & 2 ? i + 2 : i;
}
/** Packed as it is, not made smaller: right for whoever reads it, and quick. */
function store(b, format) {
  const blocks = Math.max(1, Math.ceil(b.length / 65535)), head = format === 'gzip' ? [0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 255] : format === 'deflate' ? [0x78, 1] : [], tail = [];
  if (format === 'gzip') { let c = -1; for (let i = 0; i < b.length; i++) { c ^= b[i]; for (let k = 0; k < 8; k++) c = c >>> 1 ^ (c & 1 ? 0xedb88320 : 0); } c = ~c; for (const v of [c, b.length]) tail.push(v & 255, v >>> 8 & 255, v >>> 16 & 255, v >>> 24 & 255); }
  if (format === 'deflate') { let x = 1, y = 0; for (let i = 0; i < b.length; i++) { x = (x + b[i]) % 65521; y = (y + x) % 65521; } tail.push(y >> 8, y & 255, x >> 8, x & 255); }
  const out = new Uint8Array(head.length + b.length + blocks * 5 + tail.length); out.set(head); let n = head.length;
  for (let k = 0; k < blocks; k++) { const p = b.subarray(k * 65535, (k + 1) * 65535), l = p.length; out.set([k === blocks - 1 ? 1 : 0, l & 255, l >> 8, ~l & 255, ~l >> 8 & 255], n); out.set(p, n + 5); n += l + 5; }
  out.set(tail, n); return out;
}

// ------------------------------------------------------------------ matrices
class DOMMatrixReadOnly {
  constructor(v) {
    let m = [1, 0, 0, 1, 0, 0];
    if (typeof v === 'string') { for (const [, f, a] of v.matchAll(/(\w+)\(([^)]*)\)/g)) { const n = a.split(/[\s,]+/).filter(Boolean).map(parseFloat); m = f === 'matrix' ? mul(m, n) : f === 'matrix3d' ? mul(m, [n[0], n[1], n[4], n[5], n[12], n[13]]) : /^translate/.test(f) ? mul(m, [1, 0, 0, 1, f === 'translateY' ? 0 : n[0], f === 'translateY' ? n[0] : f === 'translateX' ? 0 : n[1] || 0]) : /^scale/.test(f) ? mul(m, [f === 'scaleY' ? 1 : n[0], 0, 0, f === 'scaleX' ? 1 : n[1] ?? n[0], 0, 0]) : f === 'rotate' ? turned(m, n[0] * (/rad/.test(a) ? 180 / Math.PI : /turn/.test(a) ? 360 : 1)) : m; } }
    else if (v && v.length === 16) m = [v[0], v[1], v[4], v[5], v[12], v[13]]; else if (v && v.length === 6) m = [...v]; else if (v && typeof v === 'object') m = [v.a ?? v.m11 ?? 1, v.b ?? v.m12 ?? 0, v.c ?? v.m21 ?? 0, v.d ?? v.m22 ?? 1, v.e ?? v.m41 ?? 0, v.f ?? v.m42 ?? 0];
    [this.a, this.b, this.c, this.d, this.e, this.f] = m.map(Number);
  }
  get _m() { return [this.a, this.b, this.c, this.d, this.e, this.f]; } get is2D() { return true; } get isIdentity() { return this._m.join() === '1,0,0,1,0,0'; }
  multiply(o) { return new DOMMatrix(mul(this._m, new DOMMatrix(o)._m)); } translate(x = 0, y = 0) { return new DOMMatrix(mul(this._m, [1, 0, 0, 1, x, y])); }
  scale(x = 1, y = x) { return new DOMMatrix(mul(this._m, [x, 0, 0, y, 0, 0])); } rotate(a = 0) { return new DOMMatrix(turned(this._m, a)); } skewX(a) { return new DOMMatrix(mul(this._m, [1, 0, Math.tan(a * Math.PI / 180), 1, 0, 0])); } skewY(a) { return new DOMMatrix(mul(this._m, [1, Math.tan(a * Math.PI / 180), 0, 1, 0, 0])); }
  inverse() { const [a, b, c, d, e, f] = this._m, k = a * d - b * c; return new DOMMatrix([d / k, -b / k, -c / k, a / k, (c * f - d * e) / k, (b * e - a * f) / k]); }
  transformPoint(p = {}) { const { x = 0, y = 0 } = p; return new globalThis.DOMPoint(this.a * x + this.c * y + this.e, this.b * x + this.d * y + this.f); }
  toString() { return `matrix(${this._m.join(', ')})`; } toFloat64Array() { return new Float64Array([this.a, this.b, 0, 0, this.c, this.d, 0, 0, 0, 0, 1, 0, this.e, this.f, 0, 1]); } toFloat32Array() { return new Float32Array(this.toFloat64Array()); }
  static fromMatrix(m) { return new this(m); }
}
for (const [k, n] of Object.entries({ m11: 'a', m12: 'b', m21: 'c', m22: 'd', m41: 'e', m42: 'f' })) Object.defineProperty(DOMMatrixReadOnly.prototype, k, { configurable: true, get() { return this[n]; }, set(v) { this[n] = v; } });
for (const k of ['m13', 'm14', 'm23', 'm24', 'm31', 'm32', 'm34', 'm43']) Object.defineProperty(DOMMatrixReadOnly.prototype, k, { configurable: true, get: () => 0 });
for (const k of ['m33', 'm44']) Object.defineProperty(DOMMatrixReadOnly.prototype, k, { configurable: true, get: () => 1 });
class DOMMatrix extends DOMMatrixReadOnly { #to(m) { [this.a, this.b, this.c, this.d, this.e, this.f] = m._m; return this; }
  multiplySelf(o) { return this.#to(this.multiply(o)); } preMultiplySelf(o) { return this.#to(new DOMMatrix(o).multiply(this)); } translateSelf(...a) { return this.#to(this.translate(...a)); } scaleSelf(...a) { return this.#to(this.scale(...a)); } rotateSelf(a) { return this.#to(this.rotate(a)); } invertSelf() { return this.#to(this.inverse()); } setMatrixValue(s) { return this.#to(new DOMMatrix(s)); } }
function mul(m, n) { return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]; }
function turned(m, a) { a *= Math.PI / 180; return mul(m, [Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0]); }

// ------------------------------------------------------------------ putting it in place
export function addExtras(G, window, document, { later, absolute }) {
  turn = f => later(f, 0);
  const add = (name, value) => { if (G[name] === undefined) Object.defineProperty(G, name, { configurable: true, writable: true, value }); };
  const method = (o, name, value) => { if (o && !(name in o)) try { Object.defineProperty(o, name, { configurable: true, writable: true, value }); } catch {} };
  add('indexedDB', new IDBFactory());
  for (const [k, C] of Object.entries({ IDBFactory, IDBDatabase, IDBTransaction, IDBObjectStore, IDBIndex, IDBCursor, IDBCursorWithValue, IDBKeyRange, IDBRequest, IDBOpenDBRequest, IDBVersionChangeEvent, DOMMatrixReadOnly, DOMMatrix, WebKitCSSMatrix: DOMMatrix })) add(k, C);
  add('DecompressionStream', class DecompressionStream extends TransformStream { constructor(f) { kinds(f); super(gathered(b => inflate(b, f === 'gzip' ? begins(b) : f === 'deflate' ? 2 : 0))); } });
  add('CompressionStream', class CompressionStream extends TransformStream { constructor(f) { kinds(f); super(gathered(b => store(b, f))); } });

  method(G.AbortSignal, 'any', signals => { const s = new G.AbortSignal(); for (const x of signals) { if (x.aborted) { s._go(x.reason); break; } x.addEventListener('abort', () => s._go(x.reason)); } return s; });
  method(Map, 'groupBy', (all, f) => { const m = new Map(); let i = 0; for (const x of all) { const k = f(x, i++); if (m.has(k)) m.get(k).push(x); else m.set(k, [x]); } return m; });
  method(Object, 'groupBy', (all, f) => { const o = Object.create(null); let i = 0; for (const x of all) (o[f(x, i++)] ||= []).push(x); return o; });
  method(Promise, 'try', (f, ...a) => new Promise(ok => ok(f(...a))));
  method(G.CSS, 'registerProperty', () => {});
  for (const u of ['px', 'percent', 'em', 'rem', 'deg', 's', 'ms', 'vw', 'vh']) method(G.CSS, u, v => ({ value: v, unit: u, toString: () => v + (u === 'percent' ? '%' : u) }));

  // ---- events
  const E = window.Event;
  for (const [n, fields] of Object.entries({ ClipboardEvent: { clipboardData: null }, DragEvent: { dataTransfer: null }, CompositionEvent: { data: '' }, ToggleEvent: { oldState: '', newState: '' }, FormDataEvent: { formData: null }, PageTransitionEvent: { persisted: false }, BeforeUnloadEvent: { returnValue: '' }, MediaQueryListEvent: { matches: false, media: '' },
    AnimationPlaybackEvent: {}, SecurityPolicyViolationEvent: {}, DeviceOrientationEvent: {}, DeviceMotionEvent: {}, GamepadEvent: {}, TrackEvent: {}, CookieChangeEvent: {}, ContentVisibilityAutoStateChangeEvent: {}, NavigateEvent: {}, CommandEvent: { command: '', source: null } }))
    add(n, { [n]: class extends E { constructor(t, i) { super(t, i ?? {}); Object.assign(this, fields); for (const k in i) if (!(k in E.prototype)) try { this[k] = i[k]; } catch {} } } }[n]);
  add('DataTransfer', class DataTransfer { #d = new Map(); dropEffect = 'none'; effectAllowed = 'all'; files = []; items = []; get types() { return [...this.#d.keys()]; } setData(t, v) { this.#d.set(t, String(v)); } getData(t) { return this.#d.get(t) || ''; } clearData(t) { t ? this.#d.delete(t) : this.#d.clear(); } setDragImage() {} });

  // ---- names to check against: by tag, or by what a thing has
  const checks = (name, test, own = {}) => { const C = { [name]: class {} }[name]; for (const k in own) method(C.prototype, k, own[k]); if (G[name] === undefined) { Object.defineProperty(C, Symbol.hasInstance, { value: x => { try { return x != null && !!test(x); } catch { return false; } } }); add(name, C); } };
  const inSvg = 'http://www.w3.org/2000/svg';
  for (const t of ['svg', 'g', 'path', 'rect', 'circle', 'ellipse', 'line', 'polyline', 'polygon', 'text', 'image', 'use', 'defs', 'title', 'symbol']) checks(`SVG${t === 'svg' ? 'SVG' : t[0].toUpperCase() + t.slice(1)}Element`, x => x.nodeType === 1 && x.localName === t && x.namespaceURI === inSvg);
  checks('SVGGraphicsElement', x => x.nodeType === 1 && x.namespaceURI === inSvg); checks('SVGGeometryElement', x => x.nodeType === 1 && /^(path|rect|circle|ellipse|line|polyline|polygon)$/.test(x.localName));
  checks('MathMLElement', x => x.nodeType === 1 && x.closest('math')); checks('Selection', x => 'rangeCount' in x); checks('StaticRange', () => false); checks('AbstractRange', x => 'startContainer' in x);
  checks('CSSRule', x => 'cssText' in x && 'type' in x); checks('CSSStyleRule', x => x.type === 1); checks('CSSMediaRule', x => x.type === 4); checks('CSSKeyframesRule', x => x.type === 7); checks('CSSImportRule', x => x.type === 3); checks('CSSFontFaceRule', x => x.type === 5); checks('CSSRuleList', Array.isArray);
  checks('StyleSheet', x => 'cssRules' in x); checks('MediaQueryList', x => 'matches' in x && 'media' in x); checks('VisualViewport', x => x === G.visualViewport); checks('External', () => false); checks('FileList', () => false);
  checks('ElementInternals', x => typeof x.setFormValue === 'function'); checks('ViewTransition', x => 'updateCallbackDone' in x); checks('ValidityState', x => 'valueMissing' in x); checks('DOMTokenList', x => typeof x.toggle === 'function' && typeof x.replace === 'function');
  checks('Animation', x => 'playState' in x && typeof x.cancel === 'function', { play() {}, pause() {}, cancel() {}, finish() {}, commitStyles() {} }); checks('KeyframeEffect', x => typeof x.getKeyframes === 'function', { getKeyframes: () => [] }); checks('AnimationEffect', x => 'getTiming' in x);
  for (const n of ['CSSTransition', 'CSSAnimation', 'DocumentTimeline', 'ScrollTimeline', 'WebGLRenderingContext', 'WebGL2RenderingContext']) if (!/WebGL|Scroll/.test(n)) checks(n, () => false);

  // ---- measuring: there is no layout here, so nothing has a place
  const rect = () => new G.DOMRect(0, 0, 0, 0), R = G.Range && G.Range.prototype, range = document.createRange && Object.getPrototypeOf(document.createRange());
  for (const p of new Set([R, range])) { method(p, 'getBoundingClientRect', rect); method(p, 'getClientRects', () => []); }
  const S = window.SVGElement && window.SVGElement.prototype;
  method(S, 'getTotalLength', () => 100); method(S, 'getPointAtLength', () => new G.DOMPoint()); method(S, 'getBBox', () => new G.DOMRect(0, 0, 24, 24)); method(S, 'getScreenCTM', () => new DOMMatrix()); method(S, 'getCTM', () => new DOMMatrix()); method(S, 'createSVGPoint', () => new G.DOMPoint()); method(S, 'createSVGMatrix', () => new DOMMatrix());
  method(document, 'caretPositionFromPoint', () => null); method(document, 'hasFocus', () => true); method(document, 'execCommand', () => false); method(document, 'queryCommandSupported', () => false);

  // ---- dialogs and forms: also where feature checks look for them
  const names = { HTMLDialogElement: { show() { this.setAttribute('open', ''); }, showModal() { this.setAttribute('open', ''); }, close() { this.removeAttribute('open'); }, requestClose() { this.close(); } }, HTMLFormElement: { requestSubmit() {}, reset() {}, submit() {}, checkValidity: () => true, reportValidity: () => true }, HTMLMediaElement: { play: () => Promise.resolve(), pause() {}, load() {}, canPlayType: () => '' }, HTMLSlotElement: { assignedNodes: () => [], assignedElements: () => [], assign() {} } };
  for (const n in names) if (G[n] && G[n].prototype) for (const k in names[n]) method(G[n].prototype, k, names[n][k]);

  const nav = G.navigator;
  if (nav && !('mediaSession' in nav)) nav.mediaSession = { metadata: null, playbackState: 'none', setActionHandler() {}, setPositionState() {} };
  add('MediaMetadata', class MediaMetadata { constructor(o) { Object.assign(this, { title: '', artist: '', album: '', artwork: [] }, o); } });
  add('URLPattern', class URLPattern {        // paths with :names, * and (...)
    #parts; constructor(p, base) {
      if (typeof p === 'string') { const m = /^(?:([^:/?#]+):\/\/([^/?#]*))?([^?#]*)(?:\?([^#]*))?(?:#(.*))?$/.exec(p) || []; p = { protocol: m[1], hostname: m[2], pathname: m[3] || undefined, search: m[4], hash: m[5] }; if (base) { const u = new G.URL(base); p.protocol ??= u.protocol.slice(0, -1); p.hostname ??= u.hostname; } }
      this.#parts = {};
      for (const k of ['protocol', 'hostname', 'pathname', 'search', 'hash']) { this[k] = p[k] ?? '*'; const names = []; let n = 0;
        const source = this[k].replace(/\{([^}]*)\}([?*+]?)|(\/?):(\w+)(\([^)]*\))?([?*+]?)|(\*)|(\([^)]*\))|[.+?^$|[\]\\]/g, (all, group, times, slash, name, only, many, star, own) => {
          if (group !== undefined) return `(?:${group.replace(/[.+?^$|[\]\\]/g, '\\$&')})${times}`; if (star) { names.push(String(n++)); return '(.*)'; } if (own) { names.push(String(n++)); return own; }
          if (name) { names.push(name); const one = only ? only.slice(1, -1) : k === 'hostname' ? '[^.]+' : '[^/]+'; return many === '?' ? `(?:${slash}(${one}))?` : many ? `${many === '*' ? '(?:' : ''}${slash}(${one}(?:/${one})*)${many === '*' ? ')?' : ''}` : `${slash}(${one})`; } return '\\' + all; });
        this.#parts[k] = [new RegExp(`^${source}$`), names]; } }
    exec(u, base) { if (typeof u === 'string' || u instanceof G.URL) { try { u = new G.URL(String(u), base); } catch { return null; } u = { protocol: u.protocol.slice(0, -1), hostname: u.hostname, pathname: u.pathname, search: u.search.slice(1), hash: u.hash.slice(1) }; } const out = { inputs: [u] };
      for (const k in this.#parts) { const [r, names] = this.#parts[k], m = r.exec(u[k] ?? ''); if (!m) return null; out[k] = { input: u[k] ?? '', groups: Object.fromEntries(names.map((n, i) => [n, m[i + 1]])) }; } return out; }
    test(u, base) { return !!this.exec(u, base); } });
}
