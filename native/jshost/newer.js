/*
 * What newer sites build on: popovers and buttons that open them, one open <details> of a group, marks and
 * measures, animations that end where they should, encryption, CSS.supports() with an honest answer.
 */
import { pseudos } from 'css-pseudos';
import { NEXT } from 'linkedom-symbols';
const { Promise, Object, Array, Map, WeakMap, Set, Math, String, Number, Uint8Array, Uint32Array, ArrayBuffer, BigInt, Symbol, TypeError, isNaN, Proxy, Reflect } = globalThis;

// ------------------------------------------------------------------ encryption
const rol = (x, n) => x << n | x >>> 32 - n;
/** The message with its end mark and length, in blocks. */
function padded(bytes, block) {
  const tail = block / 8, size = bytes.length, data = new Uint8Array(Math.ceil((size + 1 + tail) / block) * block);
  data.set(bytes); data[size] = 128;
  for (let i = 0, bits = size * 8; i < 7; i++) { data[data.length - 1 - i] = bits % 256; bits = Math.floor(bits / 256); }
  return data;
}
export function sha1(bytes) {
  const data = padded(bytes, 64), H = [0x67452301, 0xefcdab89 | 0, 0x98badcfe | 0, 0x10325476, 0xc3d2e1f0 | 0], w = new Array(80);
  for (let at = 0; at < data.length; at += 64) {
    for (let i = 0; i < 80; i++) w[i] = i < 16 ? data[at + i * 4] << 24 | data[at + i * 4 + 1] << 16 | data[at + i * 4 + 2] << 8 | data[at + i * 4 + 3] : rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
    let [a, b, c, d, e] = H;
    for (let i = 0; i < 80; i++) {
      const f = i < 20 ? (b & c | ~b & d) + 0x5a827999 : i < 40 ? (b ^ c ^ d) + 0x6ed9eba1 : i < 60 ? (b & c | b & d | c & d) + 0x8f1bbcdc : (b ^ c ^ d) + 0xca62c1d6;
      const t = rol(a, 5) + f + e + w[i] | 0; e = d; d = c; c = rol(b, 30); b = a; a = t;
    }
    [a, b, c, d, e].forEach((v, i) => { H[i] = H[i] + v | 0; });
  }
  return joined(H, 20);
}
const joined = (words, size) => { const out = new Uint8Array(size); for (let i = 0; i < size; i++) out[i] = words[i >> 2] >>> 24 - (i & 3) * 8; return out; };
let K512;
const wide = x => BigInt.asUintN(64, x);
/** The first 64 bits behind the point of a root of a small prime. */
function rootBits(p, cube) {
  const n = BigInt(p) << (cube ? 192n : 128n); let lo = 0n, hi = 1n << 70n;
  while (lo < hi) { const mid = lo + hi + 1n >> 1n; if ((cube ? mid * mid * mid : mid * mid) <= n) lo = mid; else hi = mid - 1n; }
  return wide(lo);
}
function primes(n) { const out = []; for (let i = 2; out.length < n; i++) if (out.every(p => i % p)) out.push(i); return out; }
export function sha512(bytes, short) {
  K512 ||= primes(80).map(p => rootBits(p, true));
  const H = primes(16).slice(short ? 8 : 0, short ? 16 : 8).map(p => rootBits(p, false)), data = padded(bytes, 128), w = new Array(80);
  const r = (x, n) => wide(x >> n | x << 64n - n);
  for (let at = 0; at < data.length; at += 128) {
    for (let i = 0; i < 80; i++) {
      if (i < 16) { let v = 0n; for (let k = 0; k < 8; k++) v = v << 8n | BigInt(data[at + i * 8 + k]); w[i] = v; }
      else w[i] = wide(w[i - 16] + (r(w[i - 15], 1n) ^ r(w[i - 15], 8n) ^ w[i - 15] >> 7n) + w[i - 7] + (r(w[i - 2], 19n) ^ r(w[i - 2], 61n) ^ w[i - 2] >> 6n));
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 80; i++) {
      const x = h + (r(e, 14n) ^ r(e, 18n) ^ r(e, 41n)) + (e & f ^ wide(~e) & g) + K512[i] + w[i], y = (r(a, 28n) ^ r(a, 34n) ^ r(a, 39n)) + (a & b ^ a & c ^ b & c);
      h = g; g = f; f = e; e = wide(d + x); d = c; c = b; b = a; a = wide(x + y);
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { H[i] = wide(H[i] + v); });
  }
  const out = new Uint8Array(64);
  H.forEach((v, i) => { for (let k = 7; k >= 0; k--) { out[i * 8 + k] = Number(v & 255n); v >>= 8n; } });
  return out.slice(0, short ? 48 : 64);
}

const SBOX = new Uint8Array(256), UNBOX = new Uint8Array(256);
const twice = x => x << 1 ^ (x >> 7) * 0x11b;
const times = (a, b) => { let p = 0; for (; b; b >>= 1, a = twice(a)) if (b & 1) p ^= a; return p; };
function aesKey(key) {
  if (!SBOX[0]) for (let p = 1, q = 1, first = true; first || p !== 1; first = false) {
    p ^= twice(p) & 255; q ^= q << 1; q ^= q << 2; q ^= q << 4; q &= 255; if (q & 128) q ^= 9;
    const x = q ^ (q << 1 | q >> 7) ^ (q << 2 | q >> 6) ^ (q << 3 | q >> 5) ^ (q << 4 | q >> 4); SBOX[p] = x & 255 ^ 0x63; SBOX[0] = 0x63;
  }
  if (!UNBOX[0x63 ^ 1]) SBOX.forEach((v, i) => { UNBOX[v] = i; });
  const n = key.length, rounds = n / 4 + 6, w = new Uint8Array(16 * (rounds + 1)); w.set(key);
  for (let i = n, rcon = 1; i < w.length; i += 4) {
    let t = [w[i - 4], w[i - 3], w[i - 2], w[i - 1]];
    if (i % n === 0) { t = [SBOX[t[1]] ^ rcon, SBOX[t[2]], SBOX[t[3]], SBOX[t[0]]]; rcon = twice(rcon); } else if (n > 24 && i % n === 16) t = t.map(x => SBOX[x]);
    for (let k = 0; k < 4; k++) w[i + k] = w[i + k - n] ^ t[k];
  }
  return w;
}
function aesBlock(w, input) {
  let s = input.slice(0, 16); const t = new Uint8Array(16), last = w.length / 16 - 1;
  for (let i = 0; i < 16; i++) s[i] ^= w[i];
  for (let r = 1; r <= last; r++) {
    for (let i = 0; i < 16; i++) t[i] = SBOX[s[(i + (i & 3) * 4) & 15]];
    for (let c = 0; c < 16; c += 4) {
      const [a, b, d, e] = [t[c], t[c + 1], t[c + 2], t[c + 3]], x = a ^ b ^ d ^ e, end = r === last;
      s[c] = (end ? a : a ^ x ^ twice(a ^ b)) ^ w[r * 16 + c]; s[c + 1] = (end ? b : b ^ x ^ twice(b ^ d)) ^ w[r * 16 + c + 1];
      s[c + 2] = (end ? d : d ^ x ^ twice(d ^ e)) ^ w[r * 16 + c + 2]; s[c + 3] = (end ? e : e ^ x ^ twice(e ^ a)) ^ w[r * 16 + c + 3];
    }
  }
  return s;
}
function aesBack(w, input) {
  const s = input.slice(0, 16), t = new Uint8Array(16);
  for (let r = w.length / 16 - 1; r >= 0; r--) {
    for (let i = 0; i < 16; i++) s[i] ^= w[r * 16 + i];
    if (!r) break;
    if (r < w.length / 16 - 1) for (let c = 0; c < 16; c += 4) { const v = [s[c], s[c + 1], s[c + 2], s[c + 3]]; for (let k = 0; k < 4; k++) s[c + k] = times(v[k], 14) ^ times(v[k + 1 & 3], 11) ^ times(v[k + 2 & 3], 13) ^ times(v[k + 3 & 3], 9); }
    for (let i = 0; i < 16; i++) t[(i + (i & 3) * 4) & 15] = UNBOX[s[i]];
    s.set(t);
  }
  return s;
}
/** Counts up in the last bytes of the block and mixes: what CTR and GCM do, there and back alike. */
function counted(w, start, data, bytes) {
  const out = new Uint8Array(data.length), c = start.slice();
  for (let at = 0; at < data.length; at += 16) {
    const pad = aesBlock(w, c); for (let i = 0; i < 16 && at + i < data.length; i++) out[at + i] = data[at + i] ^ pad[i];
    for (let i = 15; i >= 16 - bytes && !(c[i] = c[i] + 1 & 255); i--);
  }
  return out;
}
function ghash(h, parts) {
  let y = [0, 0, 0, 0]; const H = [0, 4, 8, 12].map(i => h[i] << 24 | h[i + 1] << 16 | h[i + 2] << 8 | h[i + 3]);
  for (const p of parts) for (let at = 0; at < p.length; at += 16) {
    for (let i = 0; i < 16; i++) y[i >> 2] ^= (p[at + i] || 0) << 24 - (i & 3) * 8;
    const z = [0, 0, 0, 0], v = H.slice();
    for (let i = 0; i < 128; i++) { if (y[i >> 5] << (i & 31) & 0x80000000) for (let k = 0; k < 4; k++) z[k] ^= v[k]; const odd = v[3] & 1; for (let k = 3; k; k--) v[k] = v[k] >>> 1 | v[k - 1] << 31; v[0] = v[0] >>> 1 ^ (odd ? 0xe1000000 : 0); }
    y = z;
  }
  return joined(y, 16);
}
const sizes = (a, b) => { const o = new Uint8Array(16); for (const [n, at] of [[a, 7], [b, 15]]) for (let i = 0, bits = n * 8; i < 6; i++) { o[at - i] = bits % 256; bits = Math.floor(bits / 256); } return o; };
function gcm(w, iv, data, extra, tagSize, back) {
  const h = aesBlock(w, new Uint8Array(16)); let j = new Uint8Array(16);
  if (iv.length === 12) { j.set(iv); j[15] = 1; } else j = ghash(h, [iv, sizes(0, iv.length)]);
  const text = back ? data.subarray(0, data.length - tagSize) : data, next = j.slice(); for (let i = 15; i > 11 && !(next[i] = next[i] + 1 & 255); i--);
  const out = counted(w, next, text, 4), coded = back ? text : out, tag = ghash(h, [extra, coded, sizes(extra.length, coded.length)]), mask = aesBlock(w, j);
  for (let i = 0; i < 16; i++) tag[i] ^= mask[i];
  if (back) { let off = data.length < tagSize ? 1 : 0; for (let i = 0; i < tagSize; i++) off |= tag[i] ^ data[text.length + i]; return off ? null : out; }
  const all = new Uint8Array(out.length + tagSize); all.set(out); all.set(tag.subarray(0, tagSize), out.length); return all;
}
function cbc(w, iv, data, back) {
  if (back) {
    if (!data.length || data.length % 16) return null;
    const out = new Uint8Array(data.length);
    for (let at = 0; at < data.length; at += 16) { const b = aesBack(w, data.slice(at, at + 16)); for (let i = 0; i < 16; i++) out[at + i] = b[i] ^ (at ? data[at - 16 + i] : iv[i]); }
    const pad = out[out.length - 1]; return pad < 1 || pad > 16 || out.subarray(-pad).some(x => x !== pad) ? null : out.slice(0, -pad);
  }
  const pad = 16 - data.length % 16, all = new Uint8Array(data.length + pad).fill(pad); all.set(data); let last = iv;
  for (let at = 0; at < all.length; at += 16) { for (let i = 0; i < 16; i++) all[at + i] ^= last[i]; last = aesBlock(w, all.slice(at, at + 16)); all.set(last, at); }
  return all;
}

function subtle(G, sha256) {
  const secrets = new WeakMap(), fail = (name, text) => { throw new G.DOMException(text || name, name); };
  const bytes = d => d instanceof ArrayBuffer ? new Uint8Array(d) : ArrayBuffer.isView(d) ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength) : fail('TypeError', 'Not bytes');
  const nameOf = a => String(a && a.name || a).toUpperCase(), whole = b => b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
  const hash = (how, d) => ({ 'SHA-1': sha1, 'SHA-256': x => new Uint8Array(sha256(x)), 'SHA-384': x => sha512(x, true), 'SHA-512': x => sha512(x) }[nameOf(how)] || fail('NotSupportedError', 'Not available here'))(d);
  const hmac = (how, key, d) => {
    const block = /384|512/.test(nameOf(how)) ? 128 : 64, k = new Uint8Array(block); k.set(key.length > block ? hash(how, key) : key);
    const mix = (x, m) => { const o = new Uint8Array(block + m.length); for (let i = 0; i < block; i++) o[i] = k[i] ^ x; o.set(m, block); return hash(how, o); };
    return mix(0x5c, mix(0x36, d));
  };
  class CryptoKey { constructor(type, algorithm, extractable, usages) { Object.assign(this, { type, algorithm, extractable, usages }); } }
  G.CryptoKey ||= CryptoKey;
  const keep = (raw, how, extractable, usages) => {
    const name = nameOf(how), aes = /^AES-(GCM|CBC|CTR)$/.test(name);
    if (name !== 'HMAC' && !aes) fail('NotSupportedError', 'Not available here');
    if (aes && ![16, 24, 32].includes(raw.length)) fail('DataError', 'Not a key of that kind');
    const key = new CryptoKey('secret', aes ? { name, length: raw.length * 8 } : { name, length: raw.length * 8, hash: { name: nameOf(how.hash) } }, !!extractable, [...usages]);
    secrets.set(key, raw.slice()); return key;
  };
  const from64 = s => Uint8Array.from(G.atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)), to64 = b => G.btoa(Array.from(b, x => String.fromCharCode(x)).join('')).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const may = (key, use, how) => { if (!key.usages.includes(use) || nameOf(how) !== key.algorithm.name) fail('InvalidAccessError', 'This key is not for that'); return secrets.get(key); };
  const crypt = (how, key, d, back) => {
    const w = aesKey(may(key, back ? 'decrypt' : 'encrypt', how)), name = nameOf(how); d = bytes(d);
    const out = name === 'AES-GCM' ? gcm(w, bytes(how.iv), d, how.additionalData ? bytes(how.additionalData) : new Uint8Array(0), (how.tagLength || 128) / 8, back)
      : name === 'AES-CBC' ? cbc(w, bytes(how.iv), d, back) : counted(w, bytes(how.counter), d, Math.ceil(how.length / 8));
    return out ? whole(out) : fail('OperationError', 'It cannot be read with this key');
  };
  const later = f => (...a) => new Promise(ok => ok(f(...a)));
  return {
    digest: later((how, d) => whole(hash(how, bytes(d)))),
    importKey: later((format, d, how, extractable, usages) => keep(format === 'raw' ? bytes(d) : format === 'jwk' && d.kty === 'oct' ? from64(d.k) : fail('NotSupportedError', 'Not available here'), how, extractable, usages)),
    exportKey: later((format, key) => { if (!key.extractable) fail('InvalidAccessError', 'This key stays here'); const raw = secrets.get(key); return format === 'raw' ? whole(raw.slice()) : format === 'jwk' ? { kty: 'oct', k: to64(raw), ext: true, key_ops: key.usages } : fail('NotSupportedError'); }),
    generateKey: later((how, extractable, usages) => keep(G.crypto.getRandomValues(new Uint8Array(how.length ? how.length / 8 : /384|512/.test(nameOf(how.hash)) ? 128 : 64)), how, extractable, usages)),
    sign: later((how, key, d) => { const k = may(key, 'sign', how); return whole(hmac(key.algorithm.hash, k, bytes(d))); }),
    verify: later((how, key, mark, d) => { const own = hmac(key.algorithm.hash, may(key, 'verify', how), bytes(d)), given = bytes(mark); let off = own.length ^ given.length; own.forEach((x, i) => { off |= x ^ given[i]; }); return !off; }),
    encrypt: later((how, key, d) => crypt(how, key, d, false)), decrypt: later((how, key, d) => crypt(how, key, d, true)),
  };
}

// ------------------------------------------------------------------ what pagehost can draw, for CSS.supports()
const PROPERTIES = new Set(('all accent-color align-content align-items align-self animation animation-delay animation-direction animation-duration animation-fill-mode animation-iteration-count animation-name ' +
  'animation-play-state animation-timing-function appearance aspect-ratio backdrop-filter background block-size border bottom box-shadow box-sizing break-after break-before break-inside caption-side caret-color ' +
  'clear clip clip-path color color-scheme column-count column-gap columns column-width contain container container-name container-type content content-visibility counter-increment counter-reset cursor direction display ' +
  'empty-cells filter flex float font gap grid height hyphens inline-size inset isolation justify-content justify-items justify-self left letter-spacing line-height list-style margin mask max-block-size max-height max-inline-size ' +
  'max-width min-block-size min-height min-inline-size min-width mix-blend-mode object-fit object-position opacity order orphans outline overflow overflow-wrap overscroll-behavior padding place-content place-items place-self ' +
  'pointer-events position quotes resize right rotate row-gap scale scroll-behavior scroll-margin scroll-padding table-layout tab-size text-align text-decoration text-indent text-overflow text-shadow text-transform text-wrap top transform ' +
  'transform-origin transition translate unicode-bidi user-select vertical-align visibility white-space widows width will-change word-break word-spacing word-wrap z-index line-clamp text-fill-color box-orient background-clip').split(' '));
const FAMILY = /^(background|border|flex|font|grid|inset|list-style|margin|mask|outline|overflow|padding|scroll-margin|scroll-padding|text-decoration|text-emphasis|transition|column-rule)-[a-z-]+$/;
const ODD = /\b(anchor|anchor-size|if|sibling-index|sibling-count|shape|paint|element|cross-fade)\(|\b(masonry|grid-lanes|squircle)\b/;
export const knownProperty = name => name.startsWith('--') || PROPERTIES.has(name.replace(/^-(webkit|moz)-/, '')) || FAMILY.test(name);
function property(name, value) {
  name = String(name).trim().toLowerCase(); value = String(value).trim();
  if (!value || /[;{}]/.test(value)) return false;
  if (name.startsWith('--')) return true;
  const plain = name.replace(/^-(webkit|moz)-/, '');
  if (plain === 'display' && !/^(none|block|inline|flow|flow-root|contents|list-item|(inline-)?(flex|grid|block|table)|table-[a-z-]+|(block|inline) [a-z-]+|-webkit-(inline-)?(box|flex)|inherit|initial|unset|revert|revert-layer|var\(.*)$/i.test(value)) return false;
  if (plain === 'position' && !/^(-webkit-)?(static|relative|absolute|fixed|sticky|inherit|initial|unset|revert|var\(.*)$/i.test(value)) return false;
  return (PROPERTIES.has(plain) || FAMILY.test(plain)) && !ODD.test(value);
}
/** "(a: b) and (not (c: d))", as in @supports. */
function condition(text, known) {
  text = text.trim(); const parts = []; let depth = 0, from = 0, word = '';
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '(') depth++; else if (text[i] === ')') depth--;
    const m = !depth && /^\s(and|or)\s/i.exec(text.slice(i, i + 5)); if (m) { parts.push(text.slice(from, i)); word = m[1].toLowerCase(); i += m[0].length - 2; from = i + 1; }
  }
  if (parts.length) { parts.push(text.slice(from)); return word === 'and' ? parts.every(p => condition(p, known)) : parts.some(p => condition(p, known)); }
  if (/^not[\s(]/i.test(text)) return !condition(text.slice(3), known);
  const f = /^([\w-]+)\((.*)\)$/s.exec(text); if (f) return f[1].toLowerCase() === 'selector' && known(f[2]);
  const inner = /^\((.*)\)$/s.exec(text); if (!inner) return false;
  const pair = /^\s*([\w-]+)\s*:(.*)$/s.exec(inner[1]); return pair ? property(pair[1], pair[2]) : condition(inner[1], known);
}

// ------------------------------------------------------------------ parts of the page: Range and Selection
const isText = n => n.nodeType === 3 || n.nodeType === 4 || n.nodeType === 8, indexOf = n => n.parentNode.childNodes.indexOf(n), sizeOf = n => isText(n) ? n.data.length : n.childNodes.length;
/** Which of the two places comes first: below, above or 0. */
function order(a, ao, b, bo) {
  if (a === b) return ao - bo;
  if (a.contains(b)) { while (b.parentNode !== a) b = b.parentNode; return ao <= indexOf(b) ? -1 : 1; }
  if (b.contains(a)) return -order(b, bo, a, ao);
  return a.compareDocumentPosition(b) & 4 ? -1 : 1;
}
function ranges(document, G, OldRange) {
  class Range {
    startContainer = document; startOffset = 0; endContainer = document; endOffset = 0;
    get collapsed() { return this.startContainer === this.endContainer && this.startOffset === this.endOffset; }
    get commonAncestorContainer() { let n = this.startContainer; while (n !== this.endContainer && !n.contains(this.endContainer)) n = n.parentNode; return n; }
    setStart(n, o) { this.startContainer = n; this.startOffset = o; if (!n.isConnected !== !this.endContainer.isConnected || order(n, o, this.endContainer, this.endOffset) > 0) this.collapse(true); }
    setEnd(n, o) { this.endContainer = n; this.endOffset = o; if (!n.isConnected !== !this.startContainer.isConnected || order(this.startContainer, this.startOffset, n, o) > 0) this.collapse(false); }
    setStartBefore(n) { this.setStart(n.parentNode, indexOf(n)); } setStartAfter(n) { this.setStart(n.parentNode, indexOf(n) + 1); }
    setEndBefore(n) { this.setEnd(n.parentNode, indexOf(n)); } setEndAfter(n) { this.setEnd(n.parentNode, indexOf(n) + 1); }
    #all(a, ao, b, bo) { this.startContainer = a; this.startOffset = ao; this.endContainer = b; this.endOffset = bo; }
    selectNode(n) { const i = indexOf(n); this.#all(n.parentNode, i, n.parentNode, i + 1); }
    selectNodeContents(n) { this.#all(n, 0, n, sizeOf(n)); }
    collapse(start) { if (start) this.#all(this.startContainer, this.startOffset, this.startContainer, this.startOffset); else this.#all(this.endContainer, this.endOffset, this.endContainer, this.endOffset); }
    cloneRange() { const r = new Range(); r.#all(this.startContainer, this.startOffset, this.endContainer, this.endOffset); return r; }
    detach() {}
    compareBoundaryPoints(how, r) { const mine = how === 0 || how === 3 ? 'start' : 'end', its = how < 2 ? 'start' : 'end'; return Math.sign(order(this[mine + 'Container'], this[mine + 'Offset'], r[its + 'Container'], r[its + 'Offset'])); }
    comparePoint(n, o) { return order(n, o, this.startContainer, this.startOffset) < 0 ? -1 : order(n, o, this.endContainer, this.endOffset) > 0 ? 1 : 0; }
    isPointInRange(n, o) { return this.comparePoint(n, o) === 0; }
    intersectsNode(n) { const p = n.parentNode; if (!p) return true; const i = indexOf(n); return order(p, i, this.endContainer, this.endOffset) < 0 && order(p, i + 1, this.startContainer, this.startOffset) > 0; }
    /** Copies what lies in it to a fragment, and takes it out of the page. */
    #take(copy, remove) {
      const { startContainer: a, startOffset: ao, endContainer: b, endOffset: bo } = this, out = document.createDocumentFragment();
      const piece = (n, from, to, into) => { if (copy) { const c = n.cloneNode(false); c.data = n.data.slice(from, to); into.appendChild(c); } if (remove) n.data = n.data.slice(0, from) + n.data.slice(to); };
      const walk = (n, into) => {
        if (isText(n)) return piece(n, n === a ? ao : 0, n === b ? bo : n.data.length, into);
        [...n.childNodes].forEach((c, i) => {
          const starts = n !== a && (c === a || c.contains(a)), ends = n !== b && (c === b || c.contains(b));
          if (n === a && i < ao || n === b && i >= bo || n !== a && !starts && n.contains(a) && order(n, i, a, ao) < 0 || n !== b && !ends && n.contains(b) && order(n, i, b, bo) > 0) return;
          if (starts || ends) { if (isText(c)) piece(c, c === a ? ao : 0, c === b ? bo : c.data.length, into); else { const shell = copy ? c.cloneNode(false) : null; if (copy) into.appendChild(shell); walk(c, shell); } }
          else if (remove) { if (copy) into.appendChild(c); else c.remove(); }
          else into.appendChild(c.cloneNode(true));
        });
      };
      if (this.collapsed) return out;
      const top = this.commonAncestorContainer; let at = [a, ao];
      if (remove && a !== top) { let c = a; while (c.parentNode !== top) c = c.parentNode; at = [top, indexOf(c) + 1]; }
      walk(top, out);
      if (remove) this.#all(...at, ...at);
      return out;
    }
    cloneContents() { return this.#take(true, false); } extractContents() { return this.#take(true, true); } deleteContents() { this.#take(false, true); }
    insertNode(node) {
      let { startContainer: n, startOffset: o } = this, before; const was = this.collapsed;
      if (isText(n)) { const rest = n.cloneNode(false); rest.data = n.data.slice(o); n.data = n.data.slice(0, o); before = n.nextSibling; n.parentNode.insertBefore(rest, before); if (this.endContainer === n) { this.endContainer = rest; this.endOffset = Math.max(0, this.endOffset - o); } before = rest; }
      else before = n.childNodes[o] || null;
      const last = node.nodeType === 11 ? node.lastChild : node, parent = before ? before.parentNode : n; if (!last) return;
      parent.insertBefore(node, before); if (was) { this.endContainer = parent; this.endOffset = indexOf(last) + 1; }
    }
    surroundContents(node) { const inside = this.extractContents(); node.replaceChildren(); this.insertNode(node); node.appendChild(inside); this.selectNode(node); }
    createContextualFragment(html) { return OldRange.prototype.createContextualFragment.call({ commonAncestorContainer: document, selectNode() {} }, html); }
    toString() { const read = n => n.nodeType === 8 ? '' : isText(n) ? n.data : Array.from(n.childNodes, read).join(''); return read(this.#take(true, false)); }
    getBoundingClientRect() { let n = this.commonAncestorContainer; while (n.nodeType !== 1) n = n.parentNode || document.documentElement; return n.getBoundingClientRect(); }
    getClientRects() { return [this.getBoundingClientRect()]; }
  }
  Object.assign(Range, { START_TO_START: 0, START_TO_END: 1, END_TO_END: 2, END_TO_START: 3 }); Object.assign(Range.prototype, { START_TO_START: 0, START_TO_END: 1, END_TO_END: 2, END_TO_START: 3 });
  let now = null;
  const selection = {
    get rangeCount() { return now ? 1 : 0; }, get isCollapsed() { return !now || now.collapsed; }, get type() { return !now ? 'None' : now.collapsed ? 'Caret' : 'Range'; },
    get anchorNode() { return now && now.startContainer; }, get anchorOffset() { return now ? now.startOffset : 0; }, get focusNode() { return now && now.endContainer; }, get focusOffset() { return now ? now.endOffset : 0; },
    getRangeAt(i) { if (i || !now) throw new G.DOMException('No such range', 'IndexSizeError'); return now; }, addRange(r) { now ||= r; }, removeRange(r) { if (r === now) now = null; }, removeAllRanges() { now = null; }, empty() { now = null; },
    collapse(n, o = 0) { now = n ? new Range() : null; if (n) { now.setStart(n, o); now.collapse(true); } }, setPosition(n, o) { this.collapse(n, o); }, collapseToStart() { now && now.collapse(true); }, collapseToEnd() { now && now.collapse(false); },
    selectAllChildren(n) { now = new Range(); now.selectNodeContents(n); }, extend(n, o = 0) { if (now) now.setEnd(n, o); }, setBaseAndExtent(a, ao, b, bo) { now = new Range(); if (order(a, ao, b, bo) > 0) [a, ao, b, bo] = [b, bo, a, ao]; now.setStart(a, ao); now.setEnd(b, bo); },
    containsNode(n) { return !!now && now.intersectsNode(n); }, deleteFromDocument() { now && now.deleteContents(); }, modify() {}, toString() { return now ? now.toString() : ''; },
  };
  return { Range, selection };
}

// ------------------------------------------------------------------ putting it in place
/** Returns { press(node), popover(node) } for clicks. */
/** What Svelte, lit and others take straight from the classes: Node's own getters and methods, and nodes made with "new". */
function addNodes(G, window, document, put) {
  const N = window.Node.prototype, own = Object.getOwnPropertyDescriptor, up = Object.getPrototypeOf;
  // linkedom has the real ones on the classes below, and for Node itself only some that say there is nothing.
  for (const name of ('isConnected nodeName parentElement previousSibling previousElementSibling nextSibling nextElementSibling childNodes firstChild lastChild nodeValue ' +
    'textContent normalize cloneNode contains insertBefore appendChild replaceChild removeChild').split(' ')) {
    const base = own(N, name), known = new Map();
    if (!base || !base.configurable) continue;
    const real = node => {
      if (node == null || typeof node !== 'object') throw new TypeError('Illegal invocation');
      const first = up(node);
      let d = known.get(first);
      if (!d) { for (let p = first; p && p !== N && !d; p = up(p)) d = own(p, name); known.set(first, d ||= base); }
      return d;
    };
    if (base.get) Object.defineProperty(N, name, { configurable: true, enumerable: true, get() { const d = real(this); return d.get ? d.get.call(this) : d.value; },
      set: name === 'textContent' || name === 'nodeValue' ? function (v) { const d = real(this); if (d.set) d.set.call(this, v); } : undefined });
    else put(N, name, { [name](...a) { return real(this).value.apply(this, a); } }[name]);
  }
  const make = (name, build) => {
    const old = window[name] || G[name];
    if (!old) return;
    const C = { [name]: function (...a) { if (!new.target) throw new TypeError(`Class constructor ${name} cannot be invoked without 'new'`); const n = build(...a); if (new.target !== C) Object.setPrototypeOf(n, new.target.prototype); return n; } }[name];
    Object.setPrototypeOf(C, up(old));
    C.prototype = old.prototype;
    put(old.prototype, 'constructor', C);
    put(G, name, C);
  };
  make('DocumentFragment', () => document.createDocumentFragment());
  make('Text', (t = '') => document.createTextNode(String(t)));
  make('Comment', (t = '') => document.createComment(String(t)));
  // Attributes that scripts look for as properties before they use them.
  const proto = n => window[n] && window[n].prototype, El = proto('HTMLElement');
  const reflect = (p, prop, kind, start) => {
    if (!p || prop in p) return;
    const attr = prop.toLowerCase();
    Object.defineProperty(p, prop, { configurable: true, enumerable: true,
      get() { return kind === 'flag' ? this.hasAttribute(attr) : kind === 'number' ? (this.hasAttribute(attr) ? parseInt(this.getAttribute(attr), 10) || 0 : start) : this.getAttribute(attr) ?? ''; },
      set(v) { if (kind === 'flag') this.toggleAttribute(attr, !!v); else this.setAttribute(attr, v); } });
  };
  reflect(El, 'inputMode');
  for (const p of ['HTMLInputElement', 'HTMLTextAreaElement', 'HTMLSelectElement'].map(proto)) {
    for (const k of ['autocomplete', 'placeholder', 'dirName']) reflect(p, k);
    for (const k of ['required', 'readOnly', 'multiple']) reflect(p, k, 'flag');
    for (const k of ['maxLength', 'minLength']) reflect(p, k, 'number', -1);
    if (!p || p === proto('HTMLSelectElement')) continue;
    for (const k of ['selectionStart', 'selectionEnd']) if (!(k in p)) Object.defineProperty(p, k, { configurable: true, get() { return String(this.value ?? '').length; }, set() {} });
    if (!('selectionDirection' in p)) Object.defineProperty(p, 'selectionDirection', { configurable: true, get: () => 'none', set() {} });
    if (!('setRangeText' in p)) put(p, 'setRangeText', function (t, from = this.value.length, to = from) { const v = String(this.value); this.value = v.slice(0, from) + t + v.slice(to); });
  }
  const input = proto('HTMLInputElement');
  for (const k of ['accept', 'pattern', 'min', 'max', 'step', 'alt']) reflect(input, k);
  reflect(input, 'size', 'number', 20);
  if (input && !('list' in input)) Object.defineProperty(input, 'list', { configurable: true, get() { const id = this.getAttribute('list'); return id ? document.getElementById(id) : null; } });
  const E = window.Element.prototype;
  if (!('hasPointerCapture' in E)) put(E, 'hasPointerCapture', () => false);
  if (!('assignedSlot' in N)) Object.defineProperty(N, 'assignedSlot', { configurable: true, get: () => null });
  if (!('getElementsByName' in document)) put(document, 'getElementsByName', name => document.querySelectorAll(`[name="${String(name).replace(/["\\]/g, '\\$&')}"]`));
  // The page's fonts come by its style sheets; one that a script adds counts as loaded.
  if (!G.FontFace) put(G, 'FontFace', class FontFace {
    constructor(family, source, o = {}) { Object.assign(this, { style: 'normal', weight: '400', stretch: 'normal', display: 'auto', unicodeRange: 'U+0-10FFFF' }, o); this.family = String(family); this.status = 'unloaded'; this.loaded = Promise.resolve(this); }
    load() { this.status = 'loaded'; return this.loaded; } });
  for (const [k, v] of Object.entries({ fullscreenElement: null, fullscreenEnabled: false, pictureInPictureElement: null, pictureInPictureEnabled: false, prerendering: false, wasDiscarded: false }))
    if (!(k in document)) put(document, k, v);
}

export function addNewer(G, window, document, { later, fire, sha256, changed }) {
  const E = window.Element.prototype, El = window.HTMLElement.prototype, N = window.Node.prototype;
  const put = (o, name, value) => { try { Object.defineProperty(o, name, { configurable: true, writable: true, value }); } catch {} };
  const add = (name, value) => { if (G[name] === undefined) put(G, name, value); };
  addNodes(G, window, document, put);
  const told = (node, was, now) => later(() => fire(node, 'toggle', { bubbles: false, cancelable: false, oldState: was, newState: now }, G.ToggleEvent), 0);

  if (G.crypto) put(G.crypto, 'subtle', subtle(G, sha256));

  // ---- names that scripts look for, though few make one of them
  const kind = (name, is, Base) => {
    if (G[name] !== undefined) return;
    const K = Base ? class extends Base {} : class { constructor() { throw new TypeError('Illegal constructor'); } };
    Object.defineProperty(K, 'name', { configurable: true, value: name });
    if (is) Object.defineProperty(K, Symbol.hasInstance, { configurable: true, value: is });
    put(G, name, K);
  };
  const lists = window.NodeList;
  kind('HTMLCollection', x => x instanceof lists); kind('Window', x => x === G); kind('XMLDocument', null, window.Document);
  kind('CDATASection', x => !!x && x.nodeType === 4, window.Text); kind('ProcessingInstruction', x => !!x && x.nodeType === 7, window.CharacterData);
  for (const n of ['NamedNodeMap', 'DOMStringMap', 'MessagePort', 'PerformanceEntry', 'StyleSheetList', 'TouchList', 'TimeRanges', 'MediaError']) kind(n);
  const isTag = (...tags) => x => !!x && x.nodeType === 1 && tags.includes(x.localName);
  kind('HTMLModElement', isTag('ins', 'del'), window.HTMLElement); kind('HTMLParamElement', isTag('param'), window.HTMLElement); kind('HTMLDListElement', isTag('dl'), window.HTMLElement);
  add('external', {}); add('clientInformation', G.navigator); add('crossOriginIsolated', false); add('originAgentCluster', false);
  for (const n of ['menubar', 'toolbar', 'locationbar', 'personalbar', 'scrollbars', 'statusbar']) add(n, { visible: true });
  if (!('webkitMatchesSelector' in E)) put(E, 'webkitMatchesSelector', function (s) { return this.matches(s); });
  if (!('lookupNamespaceURI' in N)) put(N, 'lookupNamespaceURI', function (prefix) { return prefix ? null : (this.nodeType === 9 ? this.documentElement : this).namespaceURI || null; });
  // Attributes with a property of another name: el.ariaLabel, el.role
  const mirror = (p, name, attribute) => { if (!(name in p)) Object.defineProperty(p, name, { configurable: true, get() { return this.getAttribute(attribute); }, set(v) { v === null || v === undefined ? this.removeAttribute(attribute) : this.setAttribute(attribute, String(v)); } }); };
  mirror(E, 'role', 'role');
  for (const n of 'ActiveDescendant Atomic AutoComplete Busy Checked ColCount ColIndex ColSpan Current Description Disabled Expanded HasPopup Hidden Invalid KeyShortcuts Label Level Live Modal MultiLine MultiSelectable Orientation Placeholder PosInSet Pressed ReadOnly Relevant Required RoleDescription RowCount RowIndex RowSpan Selected SetSize Sort ValueMax ValueMin ValueNow ValueText'.split(' '))
    mirror(E, 'aria' + n, 'aria-' + n.toLowerCase());
  if (!('enterKeyHint' in El)) Object.defineProperty(El, 'enterKeyHint', { configurable: true, get() { return this.getAttribute('enterkeyhint') || ''; }, set(v) { this.setAttribute('enterkeyhint', v); } });
  if (!('translate' in El)) Object.defineProperty(El, 'translate', { configurable: true, get() { const e = this.closest('[translate]'); return !e || e.getAttribute('translate') !== 'no'; }, set(v) { this.setAttribute('translate', v ? 'yes' : 'no'); } });

  // Compiled programs do not run here. Pages that bring one along for a part of theirs look for this name first and would stop
  // without it; those that know another way ask for instantiate(), which is missing for that reason.
  if (!('WebAssembly' in G)) {
    const W = {};
    for (const n of ['CompileError', 'LinkError', 'RuntimeError']) { put(W, n, class extends Error {}); Object.defineProperty(W[n], 'name', { value: n }); put(W[n].prototype, 'name', n); }
    for (const n of ['Module', 'Instance']) { put(W, n, class { constructor() { throw new W.CompileError('WebAssembly is not available'); } }); Object.defineProperty(W[n], 'name', { value: n }); }
    put(W, 'validate', () => false);
    Object.defineProperty(W, Symbol.toStringTag, { value: 'WebAssembly' });
    put(G, 'WebAssembly', W);
  }

  // What comes after <!DOCTYPE>: React goes on from there to empty a page before it draws it anew. Without it the page was there twice.
  const DT = window.DocumentType && window.DocumentType.prototype;
  if (DT) {
    const beside = (n, by) => { const all = n.ownerDocument ? [...n.ownerDocument.childNodes] : [], at = all.indexOf(n); return at < 0 ? null : all[at + by] || null; };
    Object.defineProperty(DT, 'nextSibling', { configurable: true, get() { return beside(this, 1); } });
    Object.defineProperty(DT, 'previousSibling', { configurable: true, get() { return beside(this, -1); } });
    Object.defineProperty(DT, 'nodeName', { configurable: true, get() { return this.name || 'html'; } });
  }

  // el.attributes is a list that changes along with the element: React takes the first one away until there is none.
  const ofElement = el => { const out = []; for (let a = el[NEXT]; a && a.nodeType === 2; a = a[NEXT]) out.push(a); return out; };
  const nth = (el, n) => { let a = el[NEXT]; while (a && a.nodeType === 2 && n--) a = a[NEXT]; return a && a.nodeType === 2 ? a : undefined; };
  const owners = new WeakMap(), maps = new WeakMap(), owner = l => owners.get(l);
  class NamedNodeMap {
    getNamedItem(name) { return owner(this).getAttributeNode(name) || null; }
    setNamedItem(a) { return owner(this).setAttributeNode(a) || null; }
    removeNamedItem(name) {
      const el = owner(this), a = el.getAttributeNode(name);
      if (!a) throw new G.DOMException('no such attribute', 'NotFoundError');
      el.removeAttribute(name); return a;
    }
    getNamedItemNS(_, name) { return this.getNamedItem(name); }
    setNamedItemNS(a) { return this.setNamedItem(a); }
    removeNamedItemNS(_, name) { return this.removeNamedItem(name); }
    item(n) { return nth(owner(this), n >>> 0) || null; }
    get length() { return ofElement(owner(this)).length; }
    [Symbol.iterator]() { return ofElement(owner(this))[Symbol.iterator](); }
  }
  Object.defineProperty(NamedNodeMap.prototype, Symbol.toStringTag, { configurable: true, value: 'NamedNodeMap' });
  const index = k => typeof k === 'string' && /^\d+$/.test(k);
  const live = {
    get(t, k) { return k === 'length' ? ofElement(owner(t)).length : index(k) ? nth(owner(t), +k) : k in t || typeof k !== 'string' ? Reflect.get(t, k, t) : owner(t).getAttributeNode(k) || undefined; },
    has(t, k) { return index(k) ? !!nth(owner(t), +k) : k in t || typeof k === 'string' && !!owner(t).getAttributeNode(k); },
    ownKeys(t) { return [...ofElement(owner(t)).map((_, n) => String(n)), ...Reflect.ownKeys(t)]; },
    getOwnPropertyDescriptor(t, k) { const a = index(k) && nth(owner(t), +k); return a ? { value: a, enumerable: true, configurable: true, writable: false } : Reflect.getOwnPropertyDescriptor(t, k); },
  };
  put(G, 'NamedNodeMap', NamedNodeMap);
  Object.defineProperty(E, 'attributes', { configurable: true, enumerable: true, get() {
    let l = maps.get(this);
    if (!l) { const t = new NamedNodeMap(); owners.set(t, this); l = new Proxy(t, live); owners.set(l, this); maps.set(this, l); }
    return l;
  } });
  put(E, 'getAttributeNames', function () { return ofElement(this).map(a => a.name); });
  for (const p of [E, window.ShadowRoot && window.ShadowRoot.prototype]) {     // null empties it, anything else becomes words
    let at = p, d; while (at && !(d = Object.getOwnPropertyDescriptor(at, 'innerHTML'))) at = Object.getPrototypeOf(at);
    if (d && d.set) Object.defineProperty(at, 'innerHTML', { ...d, configurable: true, set(v) { d.set.call(this, v === null ? '' : String(v)); } });
  }

  // ---- <template>: a copy has a copy of the content as well, also of what a script put there
  const T = window.HTMLTemplateElement && window.HTMLTemplateElement.prototype, own = T && Object.getOwnPropertyDescriptor(T, 'content');
  if (own && own.get) {
    let filled = false;
    const copy = E.cloneNode, F = window.DocumentFragment.prototype, copyAll = F.cloneNode;
    const seen = new WeakMap();       // what the content was made of: new HTML makes it anew
    Object.defineProperty(T, 'content', { configurable: true, get() {
      const first = this.firstChild, was = seen.get(this);
      if (!first) filled = true;
      if (first !== (was || null)) {
        const inside = own.get.call(this);
        if (was) { while (inside.firstChild) inside.firstChild.remove(); own.get.call(this); }
        seen.set(this, first);
      }
      return own.get.call(this);
    } });
    let at = T, html; while (at && !(html = Object.getOwnPropertyDescriptor(at, 'innerHTML'))) at = Object.getPrototypeOf(at);
    if (html) Object.defineProperty(T, 'innerHTML', { configurable: true, get() {
      if (this.hasChildNodes()) return html.get.call(this);
      const div = document.createElement('div'); div.appendChild(this.content.cloneNode(true)); return div.innerHTML;
    }, set(v) { html.set.call(this, v); if (!this.firstChild) { const inside = own.get.call(this); while (inside.firstChild) inside.firstChild.remove(); seen.delete(this); } } });
    const templates = (n, out) => { for (const c of n.childNodes) if (c.nodeType === 1) c.localName === 'template' ? out.push(c) : templates(c, out); return out; };
    const refill = (from, to) => { if (from.hasChildNodes()) return; const inside = own.get.call(from), into = own.get.call(to); if (inside.hasChildNodes() && !into.hasChildNodes()) into.appendChild(inside.cloneNode(true)); };
    const whole = plainly => function (deep) {
      const made = plainly.call(this, deep);
      if (!filled || !deep || !made) return made;
      if (this.localName === 'template') { refill(this, made); return made; }
      const from = templates(this, []);
      if (from.length) templates(made, []).forEach((t, i) => { if (from[i]) refill(from[i], t); });
      return made;
    };
    put(E, 'cloneNode', whole(copy)); put(F, 'cloneNode', whole(copyAll));
  }

  // ---- popovers
  const OPEN = 'data-popover-open', isOpen = n => n.hasAttribute(OPEN);
  const show = (n, v) => {
    if (!n.hasAttribute('popover')) throw new G.DOMException('Not a popover', 'NotSupportedError');
    if (isOpen(n)) return;
    if (!fire(n, 'beforetoggle', { bubbles: false, oldState: 'closed', newState: 'open' }, G.ToggleEvent)) return;
    if (!/^(manual|hint)$/i.test(n.getAttribute('popover'))) for (const other of document.querySelectorAll(`[${OPEN}]`)) if (!other.contains(n) && !(v && other.contains(v)) && !/^manual$/i.test(other.getAttribute('popover'))) hide(other);
    n.setAttribute(OPEN, ''); told(n, 'closed', 'open');
  };
  const hide = n => { if (!isOpen(n)) return; fire(n, 'beforetoggle', { bubbles: false, cancelable: false, oldState: 'open', newState: 'closed' }, G.ToggleEvent); n.removeAttribute(OPEN); told(n, 'open', 'closed'); };
  put(E, 'showPopover', function (o) { show(this, o && o.source); }); put(E, 'hidePopover', function () { hide(this); });
  put(E, 'togglePopover', function (o) { const want = typeof o === 'boolean' ? o : o && o.force !== undefined ? o.force : !isOpen(this); want ? show(this, o && o.source) : hide(this); return isOpen(this); });
  for (const [name, attribute] of [['popoverTargetElement', 'popovertarget'], ['commandForElement', 'commandfor']])
    Object.defineProperty(E, name, { configurable: true, get() { const id = this.getAttribute(attribute); return id ? document.getElementById(id) : null; }, set(v) { if (v) { v.id ||= 'p' + Math.random().toString(36).slice(2); this.setAttribute(attribute, v.id); } else this.removeAttribute(attribute); } });

  // :popover-open and the like are attributes here
  const plain = s => typeof s === 'string' && s.includes(':') ? s.replace(/:popover-open\b/g, `[${OPEN}]`).replace(/:modal\b/g, ':is(dialog)[open]').replace(/:open\b/g, '[open]').replace(/:defined\b/g, ':not(_)').replace(/:read-(only|write)\b/g, ':x-$1') : s;
  for (const p of new Set([E, window.Document && window.Document.prototype, window.DocumentFragment && window.DocumentFragment.prototype, Object.getPrototypeOf(document), document]))
    for (const k of ['matches', 'closest', 'querySelector', 'querySelectorAll']) { const old = p && p[k]; if (old && !(p === document && !Object.hasOwn(document, k))) put(p, k, { [k](s) { return old.call(this, plain(s)); } }[k]); }

  // ---- states that the selector library does not know, and would throw at
  const no = () => false, focus = e => e === document.activeElement && e !== document.body, valid = e => e.validity ? e.validity.valid : !e.querySelector || !/^(form|fieldset)$/.test(e.localName) || [...e.querySelectorAll('input,select,textarea')].every(valid);
  const checked = e => /^(input|select|textarea|button|output|form|fieldset)$/.test(e.localName) && !e.hasAttribute('disabled'), within = f => e => { if (f(e)) return true; for (const c of e.children || []) if (within(f)(c)) return true; return false; };
  const target = e => { const h = G.location.hash; if (h.length < 2) return false; let id = h.slice(1); try { id = decodeURIComponent(id); } catch {} return e.getAttribute('id') === id; };
  const ranged = e => e.localName === 'input' && (e.hasAttribute('min') || e.hasAttribute('max')), beyond = e => !!(e.validity && (e.validity.rangeUnderflow || e.validity.rangeOverflow));
  Object.assign(pseudos, { focus, 'focus-visible': focus, target, valid: e => checked(e) && valid(e), invalid: e => checked(e) && !valid(e), 'in-range': e => ranged(e) && !beyond(e), 'out-of-range': e => ranged(e) && beyond(e),
    'focus-within': e => { const a = document.activeElement; return !!a && a !== document.body && e.contains(a); }, 'target-within': e => within(target)(e),
    'placeholder-shown': e => /^(input|textarea)$/.test(e.localName) && !!e.getAttribute('placeholder') && !e.value, indeterminate: e => e.indeterminate === true || e.localName === 'progress' && !e.hasAttribute('value'),
    default: e => e.localName === 'option' ? e.hasAttribute('selected') : e.localName === 'input' && e.hasAttribute('checked'),
    'x-only': e => !(/^(input|textarea)$/.test(e.localName) ? !e.hasAttribute('readonly') && !e.hasAttribute('disabled') : e.isContentEditable), 'x-write': e => !pseudos['x-only'](e), paused: e => /^(audio|video)$/.test(e.localName),
    dir: (e, options, want) => { for (let n = e; n && n.nodeType === 1; n = n.parentNode) { const d = (n.getAttribute('dir') || '').toLowerCase(); if (d === 'ltr' || d === 'rtl') return d === want; } return want === 'ltr'; }, state: (e, options, name) => false });
  for (const k of ['fullscreen', 'autofill', 'playing', 'muted', 'buffering', 'seeking', 'stalled', 'volume-locked', 'host', 'user-valid', 'user-invalid', 'picture-in-picture', 'local-link', 'current', 'past', 'future', 'blank', '-webkit-autofill', '-moz-focusring', '-webkit-full-screen']) pseudos[k] ??= no;

  // ---- details, dialogs, and buttons that say what they open
  const details = (d, open) => {
    if (d.hasAttribute('open') === open) return;
    const name = d.getAttribute('name');
    if (open && name) for (const other of document.querySelectorAll('details[open]')) if (other !== d && other.getAttribute('name') === name) details(other, false);
    d.toggleAttribute('open', open); told(d, open ? 'closed' : 'open', open ? 'open' : 'closed');
  };
  const opens = Object.getOwnPropertyDescriptor(El, 'open');
  if (opens) Object.defineProperty(El, 'open', { configurable: true, get: opens.get, set(v) { if (this.localName === 'details') details(this, !!v); else opens.set.call(this, v); } });
  put(El, 'requestClose', function (v) { if (this.localName === 'dialog' && this.open && fire(this, 'cancel', { bubbles: false })) this.close(v); });
  const command = (button, target, what) => {
    if (!fire(target, 'command', { bubbles: false, command: what, source: button }, G.CommandEvent)) return;
    if (target.localName === 'dialog') { if (what === 'show-modal' && !target.open) target.showModal(); else if (what === 'close' && target.open) target.close(button.getAttribute('value') ?? undefined); else if (what === 'request-close') target.requestClose(button.getAttribute('value') ?? undefined); }
    if (target.hasAttribute('popover')) { if (what === 'toggle-popover') isOpen(target) ? hide(target) : show(target, button); else if (what === 'show-popover') show(target, button); else if (what === 'hide-popover') hide(target); }
  };

  // ---- ranges
  const { Range, selection } = ranges(document, G, window.Range || document.createRange().constructor);
  put(G, 'Range', Range); put(G, 'Selection', class Selection { static [Symbol.hasInstance](x) { return x === selection; } });
  put(document, 'createRange', () => new Range()); put(document, 'getSelection', () => selection); put(G, 'getSelection', () => selection);

  // ---- odds and ends
  put(G.HTMLScriptElement || {}, 'supports', t => /^(classic|module|importmap)$/.test(t));
  for (const [k, sign] of [['stepUp', 1], ['stepDown', -1]]) put(El, k, function (n = 1) { const step = +this.getAttribute('step') || 1, min = this.getAttribute('min'), max = this.getAttribute('max'); let v = (+this.value || 0) + sign * n * step; if (min) v = Math.max(+min, v); if (max) v = Math.min(+max, v); this.value = String(+v.toFixed(10)); });
  const Weak = G.WeakRef; let held = null;      // what a WeakRef was made of stays until the script is through
  if (Weak) { const hold = x => { if (!held) { held = []; later(() => { held = null; }, 0); } held.push(x); return x; };
    G.WeakRef = class WeakRef extends Weak { constructor(x) { super(x); hold(x); } deref() { const x = super.deref(); return x === undefined ? x : hold(x); } }; }
  const Parser = G.DOMParser; if (Parser) G.DOMParser = class DOMParser extends Parser {
    parseFromString(s, type) { s = String(s);
      const has = name => new RegExp(`<${name}[\\s>]`, 'i').test(s);
      if (type === 'text/html' && !has('html')) {
        const lead = /^\s*<!doctype[^>]*>/i.exec(s), rest = lead ? s.slice(lead[0].length) : s;
        s = '<!DOCTYPE html><html>' + (has('head') ? '' : '<head></head>') + (has('body') || has('head') ? rest : `<body>${rest}</body>`) + '</html>';
      }
      return super.parseFromString(s, type); } };
  add('Highlight', class Highlight extends Set { constructor(...r) { super(r); this.priority = 0; this.type = 'highlight'; } });
  const C = G.CSS;
  if (!('highlights' in C)) put(C, 'highlights', new Map());
  const selector = s => { try { document.createElement('i').matches(s); return true; } catch { return false; } };
  put(C, 'supports', (a, b) => { try { return b === undefined ? /^\s*[\w-]+\s*:/.test(a) ? condition(`(${a})`, selector) : condition(String(a), selector) : property(a, b); } catch { return false; } });
  put(C, 'escape', s => [...String(s)].map((c, i, all) => c === '\0' ? '\ufffd' : /[\x01-\x1f\x7f]/.test(c) || /\d/.test(c) && (!i || i === 1 && all[0] === '-') ? `\\${c.charCodeAt(0).toString(16)} ` : c === '-' && all.length === 1 || !/[\w\x80-\u{10ffff}-]/u.test(c) ? '\\' + c : c).join(''));

  add('cookieStore', (() => {
    const all = () => document.cookie.split('; ').filter(Boolean).map(c => { const i = c.indexOf('='); return { name: c.slice(0, i), value: c.slice(i + 1) }; }), nameOf = n => typeof n === 'object' ? n.name : n;
    return { get: async n => all().find(c => c.name === nameOf(n)) ?? null, getAll: async n => all().filter(c => n === undefined || c.name === nameOf(n)),
      set: async (n, v) => { const o = typeof n === 'object' ? n : { name: n, value: v }; document.cookie = `${o.name}=${o.value}; path=${o.path || '/'}` + (o.expires ? `; expires=${new G.Date(+o.expires).toUTCString()}` : '') + (o.sameSite ? `; samesite=${o.sameSite}` : '') + '; secure'; },
      delete: async n => { document.cookie = `${nameOf(n)}=; path=${n.path || '/'}; max-age=0`; }, addEventListener() {}, removeEventListener() {} };
  })());

  // ---- marks and measures
  const perf = G.performance, marks = [];
  const entry = (entryType, name, startTime, duration, detail = null) => ({ name, entryType, startTime, duration, detail, toJSON() { return { name, entryType, startTime, duration, detail }; } });
  const keep = e => { marks.push(e); if (marks.length > 1000) marks.shift(); return e; };
  const when = (x, other) => { if (x === undefined || x === null) return other; if (typeof x === 'number') return x; const m = marks.findLast(e => e.entryType === 'mark' && e.name === x), t = perf.timing; if (!m && t && typeof t[x] === 'number') return Math.max(0, t[x] - t.navigationStart); if (!m) throw new G.DOMException(`No mark ${x}`, 'SyntaxError'); return m.startTime; };
  const page = () => [{ ...entry('navigation', document.URL, 0, perf.now()), type: 'navigate', redirectCount: 0, domInteractive: 1, domContentLoadedEventStart: 1, domContentLoadedEventEnd: 1, domComplete: 1, loadEventStart: 1, loadEventEnd: 1, responseStart: 1, responseEnd: 1, requestStart: 0, fetchStart: 0, transferSize: 0 }];
  put(perf, 'mark', (name, o = {}) => keep(entry('mark', String(name), o.startTime ?? perf.now(), 0, o.detail ?? null)));
  put(perf, 'measure', (name, a, b) => {
    const o = a && typeof a === 'object' ? a : { start: a, end: b }; let end = when(o.end, o.duration !== undefined && o.start !== undefined ? when(o.start) + o.duration : perf.now());
    const start = o.start === undefined && o.duration !== undefined ? end - o.duration : when(o.start, 0); return keep(entry('measure', String(name), start, end - start, o.detail ?? null)); });
  put(perf, 'getEntriesByType', t => t === 'navigation' ? page() : marks.filter(e => e.entryType === t)); put(perf, 'getEntriesByName', (n, t) => marks.filter(e => e.name === n && (!t || e.entryType === t))); put(perf, 'getEntries', () => [...page(), ...marks]);
  for (const [k, t] of [['clearMarks', 'mark'], ['clearMeasures', 'measure']]) put(perf, k, n => { for (let i = marks.length; i--;) if (marks[i].entryType === t && (n === undefined || marks[i].name === n)) marks.splice(i, 1); });
  put(perf, 'toJSON', () => ({ timeOrigin: perf.timeOrigin }));

  // ---- animations: nothing moves, but it ends where it should, and says so
  const last = frames => { if (Array.isArray(frames)) return frames[frames.length - 1] || {}; const o = {}; for (const k in frames) o[k] = Array.isArray(frames[k]) ? frames[k][frames[k].length - 1] : frames[k]; return o; };
  const running = new WeakMap();
  class Moves {
    #on = new Map(); #ok; #no; #el; #end; #timer = 0; playState = 'idle'; currentTime = 0; startTime = 0; playbackRate = 1; pending = false; replaceState = 'active'; id = ''; onfinish = null; oncancel = null; onremove = null;
    constructor(el, frames, o) {
      this.#el = el; this.#end = frames ? last(frames) : {}; o = typeof o === 'number' ? { duration: o } : o || {}; this.id = o.id || '';
      const timing = { delay: 0, direction: 'normal', duration: 0, easing: 'linear', endDelay: 0, fill: 'auto', iterationStart: 0, iterations: 1, ...o };
      this.effect = { target: el, getKeyframes: () => Array.isArray(frames) ? frames : [last(frames || {})], setKeyframes() {}, getTiming: () => timing, getComputedTiming: () => ({ ...timing, endTime: (+timing.duration || 0) + timing.delay, progress: 1, activeDuration: +timing.duration || 0 }), updateTiming: x => { Object.assign(timing, x); } };
      this.#fresh(); this.play();
    }
    #fresh() { this.finished = new Promise((ok, no) => { this.#ok = ok; this.#no = no; }); this.finished.catch(() => {}); this.ready = Promise.resolve(this); }
    addEventListener(t, f, o) { (this.#on.get(t) || this.#on.set(t, []).get(t)).push([f, !!(o && o.once)]); }
    removeEventListener(t, f) { this.#on.set(t, (this.#on.get(t) || []).filter(x => x[0] !== f)); }
    #tell(type) { const e = { type, target: this, currentTarget: this, currentTime: this.currentTime, timelineTime: this.currentTime, preventDefault() {} }; const f = this['on' + type]; if (typeof f === 'function') f.call(this, e); for (const x of [...(this.#on.get(type) || [])]) { if (x[1]) this.removeEventListener(type, x[0]); typeof x[0] === 'function' ? x[0].call(this, e) : x[0].handleEvent(e); } }
    #write() { for (const k in this.#end) if (!/^(offset|easing|composite)$/.test(k)) { const name = k === 'cssFloat' ? 'float' : k.startsWith('--') ? k : k.replace(/[A-Z]/g, c => '-' + c.toLowerCase()); this.#el.style.setProperty(name, String(this.#end[k])); } changed(); }
    play() { if (this.playState === 'finished') this.#fresh(); this.playState = 'running'; const t = this.effect.getTiming(), my = ++this.#timer, all = ((+t.duration || 0) * (t.iterations === Infinity ? 1 : t.iterations) + t.delay) / (Math.abs(this.playbackRate) || 1); if (t.iterations !== Infinity) later(() => { if (my === this.#timer && this.playState === 'running') this.finish(); }, Math.min(all, 2000)); }
    pause() { this.playState = 'paused'; this.#timer++; } reverse() { this.playbackRate *= -1; this.play(); } updatePlaybackRate(r) { this.playbackRate = r; } persist() { this.replaceState = 'persisted'; }
    commitStyles() { this.#write(); }
    finish() { if (this.playState === 'finished') return; this.playState = 'finished'; this.#timer++; const t = this.effect.getTiming(); this.currentTime = (+t.duration || 0) + t.delay; if (/^(forwards|both)$/.test(t.fill) && this.playbackRate > 0) this.#write(); this.#ok(this); this.#tell('finish'); }
    cancel() { if (this.playState === 'idle') return; const was = this.playState; this.playState = 'idle'; this.#timer++; if (was !== 'finished') { this.#no(Object.assign(new G.DOMException('The animation was cancelled', 'AbortError'))); this.#fresh(); } this.#tell('cancel'); }
  }
  put(E, 'animate', function (frames, o) { const a = new Moves(this, frames, o); running.set(this, [...(running.get(this) || []).filter(x => x.playState === 'running'), a]); return a; });
  put(E, 'getAnimations', function () { return (running.get(this) || []).filter(x => x.playState === 'running' || x.playState === 'paused'); });

  return {
    /** What a click on it opens or closes, beyond links and forms. True: that was all. */
    press(node) {
      const button = node.closest('button,input');
      const forPopover = button && button.popoverTargetElement, target = button && button.commandForElement, what = button && button.getAttribute('command');
      for (const p of document.querySelectorAll(`[${OPEN}]`)) if (!p.contains(node) && p !== forPopover && p !== target && !/^manual$/i.test(p.getAttribute('popover'))) hide(p);      // beside it
      if (!button || button.hasAttribute('disabled')) return false;
      if (target && what) { command(button, target, what); return true; }
      if (forPopover && forPopover.hasAttribute('popover')) { const how = (button.getAttribute('popovertargetaction') || 'toggle').toLowerCase(); if (isOpen(forPopover) ? how !== 'show' : how !== 'hide') isOpen(forPopover) ? hide(forPopover) : show(forPopover, button); return button.getAttribute('type') === 'button' || !button.form; }
      return false;
    },
    details,
  };
}

// ------------------------------------------------------------------ what things call themselves
const INTERFACES = { a: 'Anchor', area: 'Area', audio: 'Audio', base: 'Base', blockquote: 'Quote', body: 'Body', br: 'BR', button: 'Button', canvas: 'Canvas', caption: 'TableCaption', col: 'TableCol', colgroup: 'TableCol', data: 'Data',
  datalist: 'DataList', del: 'Mod', details: 'Details', dialog: 'Dialog', div: 'Div', dl: 'DList', embed: 'Embed', fieldset: 'FieldSet', font: 'Font', form: 'Form', h1: 'Heading', h2: 'Heading', h3: 'Heading', h4: 'Heading', h5: 'Heading', h6: 'Heading',
  head: 'Head', hr: 'HR', html: 'Html', iframe: 'IFrame', img: 'Image', input: 'Input', ins: 'Mod', label: 'Label', legend: 'Legend', li: 'LI', link: 'Link', map: 'Map', menu: 'Menu', meta: 'Meta', meter: 'Meter', object: 'Object', ol: 'OList',
  optgroup: 'OptGroup', option: 'Option', output: 'Output', p: 'Paragraph', param: 'Param', picture: 'Picture', pre: 'Pre', progress: 'Progress', q: 'Quote', script: 'Script', select: 'Select', slot: 'Slot', source: 'Source', span: 'Span',
  style: 'Style', table: 'Table', tbody: 'TableSection', td: 'TableCell', template: 'Template', textarea: 'TextArea', tfoot: 'TableSection', th: 'TableCell', thead: 'TableSection', time: 'Time', title: 'Title', tr: 'TableRow', track: 'Track', ul: 'UList', video: 'Video' };
/** Object.prototype.toString tells libraries what they were given: a form, a file, a list, an element. */
export function nameThings(G, window, document) {
  const TAG = Symbol.toStringTag, own = Object.prototype.hasOwnProperty, language = /^(Object|Function|Array|Number|Boolean|String|Date|RegExp|Symbol|BigInt|Proxy|Reflect|Iterator|\w*Error|(Big)?(Ui|I)nt\d+(Clamped)?Array|Float\d+Array)$/;
  const tag = (o, d) => { try { if (o && !own.call(o, TAG)) Object.defineProperty(o, TAG, { configurable: true, ...d }); } catch {} };
  for (const name of Object.getOwnPropertyNames(G)) {
    if (!/^[A-Z]\w+$/.test(name) || language.test(name)) continue;
    let f; try { f = G[name]; } catch { continue; }
    if (typeof f === 'function' && f.prototype) tag(f.prototype, { value: name });
  }
  const E = window.Element.prototype, inHtml = 'http://www.w3.org/1999/xhtml';
  const interfaceOf = e => {
    const name = e.localName;
    if (!name) return 'Element';
    if (e.ownerSVGElement || name === 'svg') return name === 'svg' ? 'SVGSVGElement' : `SVG${name[0].toUpperCase()}${name.slice(1)}Element`;
    if (e.namespaceURI && e.namespaceURI !== inHtml) return 'Element';
    return own.call(INTERFACES, name) ? `HTML${INTERFACES[name]}Element` : 'HTMLElement';
  };
  const set = (name, value) => { if (G[name] === undefined) Object.defineProperty(G, name, { configurable: true, writable: true, value }); };
  const Svg = window.SVGElement || G.SVGElement;
  if (Svg) for (const name of ('SVG A Circle ClipPath Defs Desc Ellipse Filter ForeignObject G Image Line LinearGradient Marker Mask Path Pattern Polygon Polyline RadialGradient Rect Stop ' +
    'Style Switch Symbol Text TextPath Title TSpan Use View').split(' ').map(n => `SVG${n}Element`).concat('SVGGraphicsElement', 'SVGGeometryElement')) {
    if (G[name]) continue;
    const any = /Graph|Geom/.test(name), C = class extends Svg { static [Symbol.hasInstance](e) { return !!e && e.nodeType === 1 && (any ? !!e.ownerSVGElement || e.localName === 'svg' : interfaceOf(e).toLowerCase() === name.toLowerCase()); } };
    Object.defineProperty(C, 'name', { value: name }); set(name, C);
  }
  for (const name of ['FontFaceSet', 'MutationRecord', 'RadioNodeList', 'HTMLOptionsCollection', 'HTMLFormControlsCollection', 'PerformanceNavigationTiming', 'SubtleCrypto', 'ServiceWorker', 'ServiceWorkerContainer',
    'Clipboard', 'ClipboardItem', 'Permissions', 'PermissionStatus', 'StaticRange', 'ElementInternals', 'ProcessingInstruction', 'XPathResult', 'MathMLElement', 'WebGLRenderingContext', 'WebGL2RenderingContext', 'DOMQuad', 'StylePropertyMap', 'CSSSupportsRule', 'VTTCue'])
    set(name, { [name]: class { constructor() { throw new TypeError('Illegal constructor'); } } }[name]);
  for (const k of ['load', 'error', 'scroll', 'resize', 'message', 'popstate', 'hashchange', 'beforeunload', 'pagehide', 'pageshow', 'focus', 'blur', 'unhandledrejection', 'online', 'offline', 'storage']) if (!(`on${k}` in G)) G[`on${k}`] = null;
  for (const [k, v] of Object.entries({ screenLeft: 0, screenTop: 0, status: '' })) if (!(k in G)) G[k] = v;
  // The nearest one counts, and linkedom has a class for most elements.
  const seen = new Set();
  for (const name of Object.getOwnPropertyNames(G)) if (/^(HTML|SVG)\w*Element$|^Element$/.test(name) && G[name] && G[name].prototype && !seen.has(G[name].prototype)) {
    seen.add(G[name].prototype); delete G[name].prototype[TAG];
  }
  tag(E, { get() { return this.nodeType === 1 ? interfaceOf(this) : 'Element'; } });
  // A getter of linkedom's: classes that are given their list later on could not take it.
  const H = window.HTMLElement; if (H) try { Object.defineProperty(H, 'observedAttributes', { configurable: true, writable: true, value: [] }); } catch {}
  const List = G.NodeList;
  if (List) {
    Object.defineProperty(List.prototype, Symbol.isConcatSpreadable, { configurable: true, value: false });
    const native = Array.isArray, isArray = x => native(x) && !(x instanceof List);      // linkedom's lists are arrays, and scripts must not think so
    Object.defineProperty(isArray, 'name', { value: 'isArray' });
    Object.defineProperty(Array, 'isArray', { configurable: true, writable: true, enumerable: false, value: isArray });
  }
  tag(Object.getPrototypeOf(document), { value: 'HTMLDocument' });
  Object.defineProperty(G, TAG, { configurable: true, value: 'Window' });
  for (const [name, o] of [['Location', G.location], ['Navigator', G.navigator], ['History', G.history], ['Screen', G.screen], ['Performance', G.performance], ['Storage', G.localStorage], ['Storage', G.sessionStorage], ['Crypto', G.crypto]]) tag(o, { value: name });
}
