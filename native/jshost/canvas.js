/*
 * <canvas>, as far as it can be had without pixels: what a page draws is kept as shapes and
 * sent to the painter as an SVG inside the element. Charts, diagrams, codes and signatures
 * come out right. Reading pixels back, blending modes and clipping to shapes do not work;
 * WebGL stays undefined.
 */
const { Math, Object, Array, String, Number, WeakMap, TypeError, Uint8ClampedArray, isNaN, isFinite, parseFloat, Promise } = globalThis;
const NAMES = 'aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff beige:f5f5dc bisque:ffe4c4 black:000000 blanchedalmond:ffebcd blue:0000ff blueviolet:8a2be2 brown:a52a2a burlywood:deb887 cadetblue:5f9ea0 chartreuse:7fff00 chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c cyan:00ffff darkblue:00008b darkcyan:008b8b darkgoldenrod:b8860b darkgray:a9a9a9 darkgreen:006400 darkgrey:a9a9a9 darkkhaki:bdb76b darkmagenta:8b008b darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000 darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f darkslategrey:2f4f4f darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493 deepskyblue:00bfff dimgray:696969 dimgrey:696969 dodgerblue:1e90ff firebrick:b22222 floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc ghostwhite:f8f8ff gold:ffd700 goldenrod:daa520 gray:808080 green:008000 greenyellow:adff2f grey:808080 honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0 khaki:f0e68c lavender:e6e6fa lavenderblush:fff0f5 lawngreen:7cfc00 lemonchiffon:fffacd lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff lightgoldenrodyellow:fafad2 lightgray:d3d3d3 lightgreen:90ee90 lightgrey:d3d3d3 lightpink:ffb6c1 lightsalmon:ffa07a lightseagreen:20b2aa lightskyblue:87cefa lightslategray:778899 lightslategrey:778899 lightsteelblue:b0c4de lightyellow:ffffe0 lime:00ff00 limegreen:32cd32 linen:faf0e6 magenta:ff00ff maroon:800000 mediumaquamarine:66cdaa mediumblue:0000cd mediumorchid:ba55d3 mediumpurple:9370db mediumseagreen:3cb371 mediumslateblue:7b68ee mediumspringgreen:00fa9a mediumturquoise:48d1cc mediumvioletred:c71585 midnightblue:191970 mintcream:f5fffa mistyrose:ffe4e1 moccasin:ffe4b5 navajowhite:ffdead navy:000080 oldlace:fdf5e6 olive:808000 olivedrab:6b8e23 orange:ffa500 orangered:ff4500 orchid:da70d6 palegoldenrod:eee8aa palegreen:98fb98 paleturquoise:afeeee palevioletred:db7093 papayawhip:ffefd5 peachpuff:ffdab9 peru:cd853f pink:ffc0cb plum:dda0dd powderblue:b0e0e6 purple:800080 red:ff0000 rosybrown:bc8f8f royalblue:4169e1 saddlebrown:8b4513 salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57 seashell:fff5ee sienna:a0522d silver:c0c0c0 skyblue:87ceeb slateblue:6a5acd slategray:708090 slategrey:708090 snow:fffafa springgreen:00ff7f steelblue:4682b4 tan:d2b48c teal:008080 thistle:d8bfd8 tomato:ff6347 turquoise:40e0d0 violet:ee82ee wheat:f5deb3 white:ffffff whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32';
let names;
const two = n => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, '0');
const known = new Map();
/** Any CSS colour as ['#rrggbb', opacity], or null. */
export function colour(s) {
  s = String(s).trim().toLowerCase();
  let c = known.get(s);
  if (c === undefined) { if (known.size > 500) known.clear(); known.set(s, c = read(s)); }
  return c;
}
function read(s) {
  if (s === 'transparent') return ['#000000', 0];
  let m = /^#([\da-f]{3,8})$/.exec(s);
  if (m) {
    let h = m[1];
    if (h.length < 5) h = h.replace(/./g, '$&$&');
    return h.length === 6 ? ['#' + h, 1] : h.length === 8 ? ['#' + h.slice(0, 6), Math.round(parseInt(h.slice(6), 16) / 2.55) / 100] : null;
  }
  m = /^(rgb|hsl)a?\(([^)]*)\)$/.exec(s);
  if (m) {
    const v = m[2].split(/[\s,/]+/).filter(Boolean), n = (x, full) => x.endsWith('%') ? parseFloat(x) / 100 * full : parseFloat(x);
    if (v.length < 3 || v.some(x => isNaN(parseFloat(x)))) return null;
    const a = v.length > 3 ? Math.max(0, Math.min(1, n(v[3], 1))) : 1;
    if (m[1] === 'rgb') return ['#' + two(n(v[0], 255)) + two(n(v[1], 255)) + two(n(v[2], 255)), a];
    const h = ((parseFloat(v[0]) * (/turn$/.test(v[0]) ? 360 : /rad$/.test(v[0]) ? 180 / Math.PI : 1)) % 360 + 360) % 360, S = parseFloat(v[1]) / 100, l = parseFloat(v[2]) / 100;
    const f = k => { k = (k + h / 30) % 12; return 255 * (l - S * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))); };
    return ['#' + two(f(0)) + two(f(8)) + two(f(4)), a];
  }
  names ||= new Map(NAMES.split(' ').map(x => x.split(':')));
  return names.has(s) ? ['#' + names.get(s), 1] : null;
}
const n2 = x => Math.round(x * 100) / 100;
const safe = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// ---- paths: their points are turned at once, as the standard wants it
const ONE = [1, 0, 0, 1, 0, 0];
const times = (m, n) => [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
const scale = m => Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2]));
class Path {
  d = []; box = [1e9, 1e9, -1e9, -1e9]; at = null; from = null;
  put(m, letter, ...p) {
    let s = letter;
    for (let i = 0; i < p.length; i += 2) {
      const x = m[0] * p[i] + m[2] * p[i + 1] + m[4], y = m[1] * p[i] + m[3] * p[i + 1] + m[5], b = this.box;
      if (!isFinite(x) || !isFinite(y)) return;
      if (x < b[0]) b[0] = x; if (y < b[1]) b[1] = y; if (x > b[2]) b[2] = x; if (y > b[3]) b[3] = y;
      s += (i ? ' ' : '') + n2(x) + ' ' + n2(y);
    }
    if (this.d.length < 40000) this.d.push(s);
    if (p.length) { this.at = p.slice(-2); if (letter === 'M') this.from = this.at; }
  }
  start(m, x, y) { if (!this.at) this.put(m, 'M', x, y); }
  close() { if (this.at) { this.d.push('Z'); this.at = this.from; } }
  rect(m, x, y, w, h) { if (!m[1] && !m[2]) { const X = n2(m[0] * x + m[4]), Y = n2(m[3] * y + m[5]), W = n2(m[0] * (x + w) + m[4]), H = n2(m[3] * (y + h) + m[5]), b = this.box; if (!isFinite(X + Y + W + H)) return;
      this.d.push(`M${X} ${Y}H${W}V${H}H${X}Z`); this.box = [Math.min(b[0], X, W), Math.min(b[1], Y, H), Math.max(b[2], X, W), Math.max(b[3], Y, H)]; }
    else { this.put(m, 'M', x, y); this.put(m, 'L', x + w, y, x + w, y + h, x, y + h); this.d.push('Z'); }
    this.at = this.from = [x, y]; }
  round(m, x, y, w, h, r) {
    if (w < 0) { x += w; w = -w; } if (h < 0) { y += h; h = -h; }
    r = (Array.isArray(r) ? r : [r ?? 0]).map(v => typeof v === 'object' && v ? v.x || 0 : +v || 0);
    const [a, b = a, c = a, e = b] = r, k = Math.min(1, w / (a + b || 1), w / (c + e || 1), h / (a + e || 1), h / (b + c || 1)), q = 0.4477, [A, B, C, D] = [a * k, b * k, c * k, e * k];
    this.put(m, 'M', x + A, y); this.put(m, 'L', x + w - B, y); this.put(m, 'C', x + w - B * q, y, x + w, y + B * q, x + w, y + B);
    this.put(m, 'L', x + w, y + h - C); this.put(m, 'C', x + w, y + h - C * q, x + w - C * q, y + h, x + w - C, y + h);
    this.put(m, 'L', x + D, y + h); this.put(m, 'C', x + D * q, y + h, x, y + h - D * q, x, y + h - D);
    this.put(m, 'L', x, y + A); this.put(m, 'C', x, y + A * q, x + A * q, y, x + A, y); this.close(); this.at = this.from = [x, y];
  }
  arc(m, x, y, rx, ry, turn, a, b, back) {
    const all = Math.PI * 2; let sweep = b - a;
    if (!isFinite(sweep) || !(rx >= 0) || !(ry >= 0)) return;
    if (back ? sweep <= -all : sweep >= all) sweep = back ? -all : all; else { sweep %= all; if (back ? sweep > 0 : sweep < 0) sweep += back ? -all : all; }
    const t = times(m, times([Math.cos(turn), Math.sin(turn), -Math.sin(turn), Math.cos(turn), x, y], [rx, 0, 0, ry, 0, 0])), parts = Math.max(1, Math.ceil(Math.abs(sweep) / 1.5708 - 1e-6)), step = sweep / parts, k = 4 / 3 * Math.tan(step / 4);
    const had = this.at; this.put(t, had ? 'L' : 'M', Math.cos(a), Math.sin(a)); if (!had) this.from = null;
    for (let i = 0, u = a; i < parts; i++, u += step) { const c = Math.cos(u), s = Math.sin(u), C = Math.cos(u + step), S = Math.sin(u + step); this.put(t, 'C', c - k * s, s + k * c, C + k * S, S - k * C, C, S); }
    // The last point again, in the page's own measure.
    const c = Math.cos(turn), s = Math.sin(turn), end = v => [x + rx * Math.cos(v) * c - ry * Math.sin(v) * s, y + rx * Math.cos(v) * s + ry * Math.sin(v) * c];
    this.at = end(a + sweep); if (!this.from) this.from = end(a);
  }
  corner(m, x1, y1, x2, y2, r) {
    this.start(m, x1, y1);
    const [x0, y0] = this.at, ax = x0 - x1, ay = y0 - y1, bx = x2 - x1, by = y2 - y1, la = Math.hypot(ax, ay), lb = Math.hypot(bx, by), cross = ax * by - ay * bx;
    if (!la || !lb || !r || Math.abs(cross) < 1e-9) { this.put(m, 'L', x1, y1); return; }
    const half = Math.acos(Math.max(-1, Math.min(1, (ax * bx + ay * by) / la / lb))) / 2, len = r / Math.tan(half), k = 4 / 3 * Math.tan((Math.PI - 2 * half) / 4) * r / len;
    const px = x1 + ax / la * len, py = y1 + ay / la * len, qx = x1 + bx / lb * len, qy = y1 + by / lb * len;
    this.put(m, 'L', px, py); this.put(m, 'C', px + (x1 - px) * k, py + (y1 - py) * k, qx + (x1 - qx) * k, qy + (y1 - qy) * k, qx, qy);
  }
}
const shape = { moveTo: (p, m, x, y) => p.put(m, 'M', +x, +y), lineTo: (p, m, x, y) => { p.start(m, +x, +y); p.put(m, 'L', +x, +y); },
  bezierCurveTo: (p, m, a, b, c, d, x, y) => { p.start(m, +a, +b); p.put(m, 'C', +a, +b, +c, +d, +x, +y); }, quadraticCurveTo: (p, m, a, b, x, y) => { p.start(m, +a, +b); p.put(m, 'Q', +a, +b, +x, +y); },
  closePath: p => p.close(), rect: (p, m, x, y, w, h) => p.rect(m, +x, +y, +w, +h), roundRect: (p, m, x, y, w, h, r) => p.round(m, +x, +y, +w, +h, r),
  arc: (p, m, x, y, r, a, b, back) => p.arc(m, +x, +y, +r, +r, 0, +a, +b, !!back), ellipse: (p, m, x, y, rx, ry, turn, a, b, back) => p.arc(m, +x, +y, +rx, +ry, +turn, +a, +b, !!back), arcTo: (p, m, a, b, c, d, r) => p.corner(m, +a, +b, +c, +d, +r) };
export class Path2D {
  constructor(from) { this._ = []; if (from instanceof Path2D) this._.push(...from._); else if (typeof from === 'string') this._.push(['svg', from]); }
  addPath(p, t) { this._.push(['path', p, t ? [t.a ?? 1, t.b ?? 0, t.c ?? 0, t.d ?? 1, t.e ?? 0, t.f ?? 0] : ONE]); }
}
for (const k in shape) Object.defineProperty(Path2D.prototype, k, { configurable: true, writable: true, value(...a) { this._.push([k, ...a]); } });
/** "M1 2l3-4..." into a path. */
function follow(p, m, d) {
  let x = 0, y = 0, sx = 0, sy = 0, cx = 0, cy = 0, last = '';
  for (const [, letter, rest] of String(d).matchAll(/([a-z])([^a-z]*(?:e-?\d[^a-z]*)*)/gi)) {
    const up = letter.toUpperCase(), rel = letter !== up, n = [];
    const digits = /-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/gi;
    if (up === 'A') { for (const a of rest.matchAll(/(-?[\d.]+(?:e[-+]?\d+)?)[\s,]*(-?[\d.]+(?:e[-+]?\d+)?)[\s,]*(-?[\d.]+)[\s,]+([01])[\s,]*([01])[\s,]*(-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)[\s,]*(-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)/gi)) n.push(...a.slice(1).map(Number)); }
    else for (const v of rest.match(digits) || []) n.push(+v);
    if (up === 'Z') { p.close(); x = sx; y = sy; last = 'Z'; continue; }
    const take = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7 }[up];
    if (!take) return;
    for (let i = 0; i + take <= n.length; i += take) {
      const a = n.slice(i, i + take), ox = rel ? x : 0, oy = rel ? y : 0;
      if (up === 'H') { x = a[0] + ox; p.put(m, 'L', x, y); }
      else if (up === 'V') { y = a[0] + oy; p.put(m, 'L', x, y); }
      else if (up === 'A') { const nx = a[5] + ox, ny = a[6] + oy; bend(p, m, x, y, a[0], a[1], a[2] * Math.PI / 180, a[3], a[4], nx, ny); x = nx; y = ny; }
      else {
        for (let k = 0; k < a.length; k += 2) { a[k] += ox; a[k + 1] += oy; }
        if (up === 'S') { const c = /[CS]/.test(last); a.unshift(c ? 2 * x - cx : x, c ? 2 * y - cy : y); }
        if (up === 'T') { const c = /[QT]/.test(last); a.unshift(c ? 2 * x - cx : x, c ? 2 * y - cy : y); }
        p.put(m, up === 'M' ? i ? 'L' : 'M' : up === 'S' ? 'C' : up === 'T' ? 'Q' : up, ...a);
        [x, y] = a.slice(-2); if (a.length > 2) [cx, cy] = a.slice(-4); if (up === 'M' && !i) { sx = x; sy = y; }
      }
      last = up;
    }
  }
}
function bend(p, m, x1, y1, rx, ry, turn, large, sweep, x2, y2) {
  rx = Math.abs(rx); ry = Math.abs(ry);
  if (!rx || !ry) return p.put(m, 'L', x2, y2);
  const c = Math.cos(turn), s = Math.sin(turn), dx = (x1 - x2) / 2, dy = (y1 - y2) / 2, X = c * dx + s * dy, Y = c * dy - s * dx, over = X * X / rx / rx + Y * Y / ry / ry;
  if (over > 1) { rx *= Math.sqrt(over); ry *= Math.sqrt(over); }
  const q = rx * rx * Y * Y + ry * ry * X * X, k = (large === sweep ? -1 : 1) * Math.sqrt(Math.max(0, (rx * rx * ry * ry - q) / (q || 1))), u = k * rx * Y / ry, v = -k * ry * X / rx;
  const a = Math.atan2((Y - v) / ry, (X - u) / rx), b = Math.atan2((-Y - v) / ry, (-X - u) / rx);
  p.arc(m, c * u - s * v + (x1 + x2) / 2, s * u + c * v + (y1 + y2) / 2, rx, ry, turn, a, b, !sweep);
}
const trace = (p, m, path) => { for (const [k, ...a] of path._) if (k === 'svg') follow(p, m, a[0]); else if (k === 'path') trace(p, times(m, a[1]), a[0]); else shape[k](p, m, ...a); };

class Gradient {
  constructor(kind, at) { this.kind = kind; this.at = at; this.stops = []; }
  addColorStop(o, c) { o = +o; if (!(o >= 0 && o <= 1)) throw new RangeError('The offset is outside 0 to 1'); const v = colour(c); if (!v) throw new SyntaxError('Not a color: ' + c); this.stops.push([o, v]); }
}
export class CanvasGradient extends Gradient {}
export class CanvasPattern { setTransform() {} }
export class TextMetrics {}
export class ImageData {
  constructor(a, w, h) { if (typeof a === 'object') { this.data = a; this.width = w; this.height = h ?? a.length / 4 / w; } else { this.width = a; this.height = w; this.data = new Uint8ClampedArray(a * w * 4); } this.colorSpace = 'srgb'; }
}

// ---- how wide words are, about: a letter's part of its size
const NARROW = { i: .24, j: .24, l: .24, I: .28, '.': .28, ',': .28, ':': .28, ';': .28, "'": .2, '|': .26, '!': .3, ' ': .28, f: .28, t: .3, r: .35, '(': .33, ')': .33, '[': .28, ']': .28, '/': .3, '-': .33, m: .84, w: .72, M: .84, W: .94, '%': .89, '@': 1, s: .5, c: .5, k: .5, v: .5, x: .5, y: .5, z: .5, J: .5, L: .56, F: .61, T: .61, Z: .61 };
const wide = (s, f) => { if (f.mono) return s.length * .6 * f.size; let n = 0; for (const c of s) n += NARROW[c] ?? (c > '\u2e80' ? 1 : c >= 'A' && c <= 'Z' ? .69 : .556); return n * f.size * (f.bold ? 1.07 : 1); };

const START = { fillStyle: '#000000', strokeStyle: '#000000', lineWidth: 1, lineCap: 'butt', lineJoin: 'miter', miterLimit: 10, lineDashOffset: 0, globalAlpha: 1, globalCompositeOperation: 'source-over', font: '10px sans-serif', textAlign: 'start', textBaseline: 'alphabetic',
  direction: 'inherit', filter: 'none', shadowColor: 'rgba(0, 0, 0, 0)', shadowBlur: 0, shadowOffsetX: 0, shadowOffsetY: 0, imageSmoothingEnabled: true, imageSmoothingQuality: 'low', letterSpacing: '0px', wordSpacing: '0px', fontKerning: 'auto', fontStretch: 'normal', fontVariantCaps: 'normal', textRendering: 'auto' };
const NUMBERS = new Set(['lineWidth', 'miterLimit', 'lineDashOffset', 'globalAlpha', 'shadowBlur', 'shadowOffsetX', 'shadowOffsetY']);
const CHOICES = { lineCap: /^(butt|round|square)$/, lineJoin: /^(miter|round|bevel)$/, textAlign: /^(start|end|left|right|center)$/, textBaseline: /^(alphabetic|top|hanging|middle|ideographic|bottom)$/ };
const MOST = 6000, LARGEST = 600000;          // shapes, and letters of SVG, in one picture
let gradients = 0;

export class CanvasRenderingContext2D {
  #s; #old = []; #path = new Path(); #ops = []; #size = 0; #images = []; #text = null; #changed; #font = null;
  constructor(canvas, changed) { Object.defineProperty(this, 'canvas', { value: canvas, enumerable: true }); this.#changed = changed; this.#s = { ...START, m: ONE, dash: [], clip: null }; }
  static {
    for (const k in START) Object.defineProperty(CanvasRenderingContext2D.prototype, k, { configurable: true, enumerable: true, get() { return this.#s[k]; }, set(v) {
      if (NUMBERS.has(k)) { v = +v; if (isFinite(v) && (v > 0 || v === 0 && k !== 'lineWidth' && k !== 'miterLimit' || /Offset/.test(k)) && !(k === 'globalAlpha' && v > 1)) this.#s[k] = v; return; }
      if (k === 'fillStyle' || k === 'strokeStyle') { if (v instanceof Gradient || v instanceof CanvasPattern) this.#s[k] = v; else { const c = colour(v); if (c) this.#s[k] = c[1] === 1 ? c[0] : `rgba(${parseInt(c[0].slice(1, 3), 16)}, ${parseInt(c[0].slice(3, 5), 16)}, ${parseInt(c[0].slice(5), 16)}, ${c[1]})`; } return; }
      if (k === 'font') { if (/\d(px|pt|r?em|%)/.test(v)) { this.#s.font = String(v); this.#font = null; } return; }
      if (CHOICES[k] && !CHOICES[k].test(v)) return;
      this.#s[k] = v; } });
    for (const k in shape) Object.defineProperty(CanvasRenderingContext2D.prototype, k, { configurable: true, writable: true, value(...a) { shape[k](this.#path, this.#s.m, ...a); } });
  }
  #w() { return this.canvas.width; } #h() { return this.canvas.height; }
  _reset() { this.#ops = []; this.#size = 0; this.#images = []; this.#text = null; this.#old = []; this.#path = new Path(); this.#font = null; this.#s = { ...START, m: ONE, dash: [], clip: null }; this.#changed(); }
  reset() { this._reset(); }
  save() { if (this.#old.length < 500) this.#old.push({ ...this.#s }); } restore() { if (this.#old.length) { this.#s = this.#old.pop(); this.#font = null; } }
  scale(x, y) { this.#s.m = times(this.#s.m, [+x, 0, 0, +y, 0, 0]); } translate(x, y) { this.#s.m = times(this.#s.m, [1, 0, 0, 1, +x, +y]); }
  rotate(a) { const c = Math.cos(a), s = Math.sin(a); this.#s.m = times(this.#s.m, [c, s, -s, c, 0, 0]); }
  transform(...m) { if (m.every(isFinite)) this.#s.m = times(this.#s.m, m.map(Number)); }
  setTransform(a = 1, b = 0, c = 0, d = 1, e = 0, f = 0) { if (typeof a === 'object') ({ a = 1, b = 0, c = 0, d = 1, e = 0, f = 0 } = a); if ([a, b, c, d, e, f].every(isFinite)) this.#s.m = [+a, +b, +c, +d, +e, +f]; }
  resetTransform() { this.#s.m = ONE; }
  getTransform() { return globalThis.DOMMatrix ? new globalThis.DOMMatrix(this.#s.m) : { a: this.#s.m[0], b: this.#s.m[1], c: this.#s.m[2], d: this.#s.m[3], e: this.#s.m[4], f: this.#s.m[5] }; }
  setLineDash(d) { d = Array.from(d, Number); if (d.every(x => x >= 0 && isFinite(x))) this.#s.dash = d.length % 2 ? [...d, ...d] : d; } getLineDash() { return [...this.#s.dash]; }
  createLinearGradient(...a) { return new CanvasGradient('linear', a.map(Number)); } createRadialGradient(...a) { return new CanvasGradient('radial', a.map(Number)); }
  createConicGradient(turn, x, y) { return new CanvasGradient('conic', [+turn, +x, +y]); } createPattern() { return new CanvasPattern(); }
  getContextAttributes() { return { alpha: true, colorSpace: 'srgb', desynchronized: false, willReadFrequently: false }; } isContextLost() { return false; }
  beginPath() { this.#path = new Path(); }

  #add(svg, box) {
    if (this.#s.clip) { const c = this.#s.clip; if (box[2] < c[0] || box[0] > c[2] || box[3] < c[1] || box[1] > c[3]) return; }
    if (box[2] < 0 || box[3] < 0 || box[0] > this.#w() || box[1] > this.#h() || !(box[2] >= box[0])) return;
    this.#ops.push([svg, box]); this.#size += svg.length; this.#text = null;
    while (this.#ops.length > MOST || this.#size > LARGEST) for (const [s] of this.#ops.splice(0, Math.max(1, this.#ops.length >> 2))) this.#size -= s.length;
    this.#changed();
  }
  /** What to put into fill="" or stroke="", and into <defs>. */
  #paint(which, name) {
    const v = this.#s[name], alpha = this.#s.globalAlpha;
    if (v instanceof CanvasPattern) return null;
    if (!(v instanceof Gradient)) { const [c, a] = colour(v); return a * alpha ? [` ${which}="${c}"${a * alpha < 1 ? ` ${which}-opacity="${n2(a * alpha)}"` : ''}`, ''] : null; }
    const stops = [...v.stops].sort((a, b) => a[0] - b[0]), m = this.#s.m, id = 'g' + ++gradients, at = (x, y) => [n2(m[0] * x + m[2] * y + m[4]), n2(m[1] * x + m[3] * y + m[5])];
    if (!stops.length) return null;
    if (v.kind === 'conic' || stops.length === 1) { const [c, a] = stops[0][1]; return [` ${which}="${c}" ${which}-opacity="${n2(a * alpha)}"`, '']; }
    let head, squeeze = o => o;
    if (v.kind === 'linear') { const [x1, y1] = at(v.at[0], v.at[1]), [x2, y2] = at(v.at[2], v.at[3]); head = `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">`; }
    else { const [x0, y0, r0, x1, y1, r1] = v.at, out = r1 >= r0, big = Math.max(r0, r1) || 1, small = Math.min(r0, r1), [cx, cy] = out ? at(x1, y1) : at(x0, y0), [fx, fy] = out ? at(x0, y0) : at(x1, y1);
      squeeze = o => (small + (big - small) * (out ? o : 1 - o)) / big; if (!out) stops.reverse(); head = `<radialGradient id="${id}" gradientUnits="userSpaceOnUse" cx="${cx}" cy="${cy}" fx="${fx}" fy="${fy}" r="${n2(big * scale(m))}">`; }
    return [` ${which}="url(#${id})"`, `<defs>${head}${stops.map(([o, [c, a]]) => `<stop offset="${Math.round(squeeze(o) * 1e4) / 1e4}" stop-color="${c}" stop-opacity="${n2(a * alpha)}"/>`).join('')}</${v.kind}Gradient></defs>`];
  }
  #erases() { return /^(destination-(out|in|atop)|source-in|source-out|copy)$/.test(this.#s.globalCompositeOperation); }
  #fill(path, rule) {
    if (!path.d.length || this.#s.globalCompositeOperation === 'destination-out') return;
    const p = this.#paint('fill', 'fillStyle');
    if (p) this.#add(`${p[1]}<path d="${path.d.join('')}"${p[0]}${rule === 'evenodd' ? ' fill-rule="evenodd"' : ''}/>`, path.box);
  }
  #stroke(path) {
    if (!path.d.length || this.#erases()) return;
    const p = this.#paint('stroke', 'strokeStyle'), s = this.#s, k = scale(s.m), w = s.lineWidth * k, b = path.box;
    if (p) this.#add(`${p[1]}<path d="${path.d.join('')}" fill="none"${p[0]} stroke-width="${n2(w)}"${s.lineCap !== 'butt' ? ` stroke-linecap="${s.lineCap}"` : ''}${s.lineJoin !== 'miter' ? ` stroke-linejoin="${s.lineJoin}"` : ` stroke-miterlimit="${s.miterLimit}"`}${s.dash.length && s.dash.some(Boolean) ? ` stroke-dasharray="${s.dash.map(x => n2(x * k)).join(' ')}"${s.lineDashOffset ? ` stroke-dashoffset="${n2(s.lineDashOffset * k)}"` : ''}` : ''}/>`, [b[0] - w, b[1] - w, b[2] + w, b[3] + w]);
  }
  #pick(a) { if (a instanceof Path2D) { const p = new Path(); trace(p, this.#s.m, a); return p; } return this.#path; }
  fill(a, b) { this.#fill(this.#pick(a), typeof a === 'string' ? a : b); }
  stroke(a) { this.#stroke(this.#pick(a)); }
  /** Only the box around it. */
  clip(a) { const b = this.#pick(a).box, c = this.#s.clip; if (b[2] >= b[0]) this.#s.clip = c ? [Math.max(b[0], c[0]), Math.max(b[1], c[1]), Math.min(b[2], c[2]), Math.min(b[3], c[3])] : [...b]; }
  #whole(b) { return b[0] <= .5 && b[1] <= .5 && b[2] >= this.#w() - .5 && b[3] >= this.#h() - .5; }
  #box(x, y, w, h) {
    const p = new Path(); p.rect(this.#s.m, +x, +y, +w, +h);
    const c = this.#s.clip, m = this.#s.m;
    if (c && (!m[1] && !m[2] || !m[0] && !m[3])) { const b = p.box, q = new Path(); const u = [Math.max(b[0], c[0]), Math.max(b[1], c[1]), Math.min(b[2], c[2]), Math.min(b[3], c[3])]; if (u[2] > u[0] && u[3] > u[1]) q.rect(ONE, u[0], u[1], u[2] - u[0], u[3] - u[1]); return q; }
    return p;
  }
  #wipe(b) {
    if (this.#whole(b)) { if (this.#ops.length || this.#images.length) { this.#ops = []; this.#images = []; this.#size = 0; this.#text = null; this.#changed(); } return; }
    const inside = o => o[0] >= b[0] - 1 && o[1] >= b[1] - 1 && o[2] <= b[2] + 1 && o[3] <= b[3] + 1, before = this.#ops.length + this.#images.length;
    this.#ops = this.#ops.filter(([s, o]) => !inside(o) || (this.#size -= s.length, false)); this.#images = this.#images.filter(i => !inside(i.box));
    if (this.#ops.length + this.#images.length !== before) { this.#text = null; this.#changed(); }
  }
  clearRect(x, y, w, h) { const p = this.#box(x, y, w, h); if (p.d.length) this.#wipe(p.box); }
  fillRect(x, y, w, h) {
    const p = this.#box(x, y, w, h), v = this.#s.fillStyle;
    if (!p.d.length) return;
    // What gets covered need not be kept.
    if (this.#s.globalCompositeOperation === 'destination-out' || this.#s.globalCompositeOperation === 'copy' || this.#whole(p.box) && this.#s.globalAlpha === 1 && typeof v === 'string' && v[0] === '#') this.#wipe(p.box);
    // Boxes of one colour in a row become one shape: codes and pixel art consist of thousands.
    const last = this.#ops.at(-1), key = this.#s.globalAlpha === 1 && typeof v === 'string' && v[0] === '#' && w > 0 && h > 0 && this.#s.m[0] > 0 && this.#s.m[3] > 0 && !this.#s.m[1] && !this.#s.m[2] ? v : null;
    if (key && last && last[2] === key && last[0].length < 60000) {
      const more = p.d.join('') + last[0].slice(last[3]), b = last[1], c = p.box;
      last[0] = last[0].slice(0, last[3]) + more; last[3] += p.d.join('').length; this.#size += p.d.join('').length; last[1] = [Math.min(b[0], c[0]), Math.min(b[1], c[1]), Math.max(b[2], c[2]), Math.max(b[3], c[3])]; this.#text = null; this.#changed(); return;
    }
    const count = this.#ops.length; this.#fill(p);
    if (key && this.#ops.length === count + 1) { const o = this.#ops.at(-1); o[2] = key; o[3] = 9 + p.d.join('').length; }        // 9: <path d="
  }
  strokeRect(x, y, w, h) { const p = new Path(); p.rect(this.#s.m, +x, +y, +w, +h); this.#stroke(p); }

  #letters() {
    if (this.#font) return this.#font;
    const f = this.#s.font, m = /([\d.]+)(px|pt|rem|em|%)/.exec(f) || [0, 10, 'px'], family = f.slice(f.indexOf(m[0]) + m[0].length).replace(/^\/\S+/, '').trim();
    return this.#font = { size: m[1] * { px: 1, pt: 4 / 3, rem: 16, em: 10, '%': .1 }[m[2]], bold: /\b(bold|bolder|[6-9]00)\b/.test(f), family, mono: /mono|courier|consol/i.test(family) };
  }
  measureText(s) {
    const f = this.#letters(), w = wide(String(s), f), a = this.#s.textAlign, left = a === 'center' ? w / 2 : a === 'right' || a === 'end' ? w : 0;
    return Object.assign(new TextMetrics(), { width: w, actualBoundingBoxLeft: left, actualBoundingBoxRight: w - left, actualBoundingBoxAscent: f.size * .74, actualBoundingBoxDescent: f.size * .2, fontBoundingBoxAscent: f.size * .93, fontBoundingBoxDescent: f.size * .24, emHeightAscent: f.size * .8, emHeightDescent: f.size * .2, alphabeticBaseline: 0, hangingBaseline: f.size * .74, ideographicBaseline: -f.size * .2 });
  }
  #write(s, x, y, most, name) {
    s = String(s).replace(/\s/g, ' '); x = +x; y = +y;
    const p = this.#paint('fill', name), f = this.#letters();
    if (!s.trim() || !p || !isFinite(x + y) || this.#erases()) return;
    let size = f.size, w = wide(s, f); if (most > 0 && w > most) { size *= most / w; w = +most; }
    const st = this.#s, m = st.m, b = st.textBaseline, a = st.textAlign, middle = a === 'center', end = a === 'right' || a === 'end';
    y += b === 'top' ? size * .85 : b === 'hanging' ? size * .74 : b === 'middle' ? size * .35 : b === 'bottom' || b === 'ideographic' ? -size * .2 : 0;
    const box = new Path(), l = x - (middle ? w / 2 : end ? w : 0); box.rect(m, l, y - size, w, size * 1.25);
    // A gradient would leave the letters out: its first colour then.
    const g = st[name], paint = g instanceof Gradient ? ` fill="${g.stops[0] ? g.stops[0][1][0] : '#000'}"` : p[0];
    this.#add(`<text x="${n2(x)}" y="${n2(y)}" font-size="${n2(size)}"${f.bold ? ' font-weight="700"' : ''} font-family="${safe(f.family)}"${middle ? ' text-anchor="middle"' : end ? ' text-anchor="end"' : ''}${m.every((v, i) => v === ONE[i]) ? '' : ` transform="matrix(${m.map(v => Math.round(v * 1e4) / 1e4).join(' ')})"`}${paint}>${safe(s)}</text>`, box.box);
  }
  fillText(s, x, y, most) { this.#write(s, x, y, most, 'fillStyle'); }
  strokeText(s, x, y, most) { this.#write(s, x, y, most, 'strokeStyle'); }

  drawImage(from, ...a) {
    if (!from || typeof from !== 'object') throw new TypeError('This cannot be drawn');
    const other = contexts.get(from), a9 = a.length > 5, [x, y, w, h] = a9 ? a.slice(4) : a, m = this.#s.m;
    if (other) {        // another canvas: its shapes, moved
      const W = from.width || 1, H = from.height || 1, [sx, sy, sw, sh] = a9 ? a : [0, 0, W, H], kx = (w ?? W) / sw, ky = (h ?? H) / sh, t = times(m, [kx, 0, 0, ky, x - sx * kx, y - sy * ky]), p = new Path();
      p.rect(m, +x, +y, +(w ?? W), +(h ?? H)); const inner = other.#inner();
      if (inner && inner.length < LARGEST / 4) this.#add(`<g transform="matrix(${t.map(v => Math.round(v * 1e4) / 1e4).join(' ')})">${inner}</g>`, p.box);
      return;
    }
    const src = from.src || from._src;
    if (!src || src.length > 20000 || m[1] || m[2] || m[0] <= 0 || m[3] <= 0) return;
    const X = m[0] * x + m[4], Y = m[3] * y + m[5], W = w === undefined ? 0 : m[0] * w, H = h === undefined ? 0 : m[3] * h, box = W && H ? [X, Y, X + W, Y + H] : [X, Y, this.#w(), this.#h()];
    this.#images = this.#images.filter(i => i.box.join() !== box.join()); this.#images.unshift({ src, X, Y, W, H, box });
    if (this.#images.length > 8) this.#images.pop();
    this.#text = null; this.#changed();
  }
  createImageData(w, h) { return typeof w === 'object' ? new ImageData(w.width, w.height) : new ImageData(Math.abs(w), Math.abs(h)); }
  getImageData(x, y, w, h) { return new ImageData(Math.max(1, Math.abs(w | 0)), Math.max(1, Math.abs(h | 0))); }
  /** Rows of one colour become boxes; good for codes and small pictures. */
  putImageData(im, x, y) {
    const { data, width, height } = im, runs = new Map(); let count = 0;
    if (width * height > 160000) return;
    for (let r = 0; r < height; r++) for (let c = 0; c < width;) {
      const i = (r * width + c) * 4, start = c, [R, g, b, a] = [data[i], data[i + 1], data[i + 2], data[i + 3]];
      while (++c < width) { const j = (r * width + c) * 4; if (data[j] !== R || data[j + 1] !== g || data[j + 2] !== b || data[j + 3] !== a) break; }
      if (!a) continue;
      if (++count > 8000) return;
      const key = '#' + two(R) + two(g) + two(b) + (a < 255 ? `" fill-opacity="${n2(a / 255)}` : '');
      if (!runs.has(key)) runs.set(key, []);
      runs.get(key).push(`M${x + start} ${y + r}h${c - start}v1h${start - c}z`);
    }
    const box = [x, y, x + width, y + height]; this.#wipe(box);
    for (const [k, d] of runs) this.#add(`<path fill="${k}" d="${d.join('')}"/>`, box);
  }
  isPointInPath(a, b, c) { const p = a instanceof Path2D ? (([a, b] = [b, c]), this.#pick(arguments[0])) : this.#path, o = p.box; return a >= o[0] && a <= o[2] && b >= o[1] && b <= o[3]; }
  isPointInStroke() { return false; } drawFocusIfNeeded() {}

  #inner() { let s = ''; for (const o of this.#ops) s += o[0]; return s; }
  /** The picture, or '' if nothing is on it. */
  _svg() {
    if (this.#text === null) this.#text = this.#ops.length ? `<svg xmlns="http://www.w3.org/2000/svg" width="${this.#w()}" height="${this.#h()}" viewBox="0 0 ${this.#w()} ${this.#h()}">${this.#inner()}</svg>` : '';
    return this.#text;
  }
  /** Pictures lie behind the shapes, as backgrounds of the element. */
  _style() {
    if (!this.#images.length) return '';
    const W = this.#w(), H = this.#h(), of = (a, all, size) => Math.abs(all - size) < .01 ? '0' : n2(a / (all - size) * 100) + '%', I = this.#images;
    return `background-image:${I.map(i => `url("${String(i.src).replace(/["\\\n]/g, encodeURIComponent)}")`).join()};background-repeat:no-repeat;background-size:${I.map(i => i.W && i.H ? `${n2(i.W / W * 100)}% ${n2(i.H / H * 100)}%` : 'auto').join()};background-position:${I.map(i => i.W && i.H ? of(i.X, W, i.W) + ' ' + of(i.Y, H, i.H) : `${n2(i.X)}px ${n2(i.Y)}px`).join()}`;
  }
}
const contexts = new WeakMap();
export const contextOf = el => contexts.get(el);
const picture = c => { const s = c && c._svg(); return s ? 'data:image/svg+xml,' + s.replace(/[%#"<>&\n\u0080-\uffff]+/g, encodeURIComponent) : 'data:,'; };

/** Gives <canvas> its methods. changed(el) is called for every stroke. */
export function addCanvas(G, { canvas, define, method, later, changed }) {
  for (const [k, C] of Object.entries({ Path2D, CanvasGradient, CanvasPattern, TextMetrics, ImageData, CanvasRenderingContext2D })) Object.defineProperty(G, k, { configurable: true, writable: true, value: C });
  const context = (el, kind, note) => {
    if (kind !== '2d') return null;
    let c = contexts.get(el);
    if (!c) contexts.set(el, c = new CanvasRenderingContext2D(el, note));
    return c;
  };
  const Shot = class ImageBitmap { close() {} };
  const shot = (from, w, h) => { const b = new Shot(); b.width = w || from.width || 1; b.height = h || from.height || 1; const c = contexts.get(from); if (c) contexts.set(b, c); else b._src = from.src; return b; };
  const blob = el => new G.Blob([contexts.has(el) ? contexts.get(el)._svg() : ''], { type: 'image/svg+xml' });
  for (const [k, usual] of [['width', 300], ['height', 150]]) define(canvas, k, { get() { const v = parseInt(this.getAttribute(k), 10); return v >= 0 ? v : usual; }, set(v) { this.setAttribute(k, String(Math.max(0, v | 0))); const c = contexts.get(this); if (c) c._reset(); } });
  method(canvas, 'getContext', function (kind) { return context(this, kind, () => changed(this)); });
  method(canvas, 'toDataURL', function () { return picture(contexts.get(this)); });
  method(canvas, 'toBlob', function (f) { later(() => f(blob(this)), 0); });
  method(canvas, 'transferControlToOffscreen', function () { return this; });
  G.OffscreenCanvas = class OffscreenCanvas {
    #w; #h; constructor(w, h) { this.#w = w | 0; this.#h = h | 0; }
    get width() { return this.#w; } set width(v) { this.#w = v | 0; contexts.get(this)?._reset(); } get height() { return this.#h; } set height(v) { this.#h = v | 0; contexts.get(this)?._reset(); }
    getContext(kind) { return context(this, kind, () => {}); } convertToBlob() { return Promise.resolve(blob(this)); } transferToImageBitmap() { return shot(this); } addEventListener() {} removeEventListener() {}
  };
  G.OffscreenCanvasRenderingContext2D = CanvasRenderingContext2D; G.ImageBitmap = Shot;
  G.createImageBitmap = async (from, ...a) => { const [w, h] = a.length > 3 ? a.slice(2) : []; if (from instanceof G.Blob) { const b = new Shot(); b.width = b.height = 64; b._src = G.URL.createObjectURL(from); return b; } return shot(from, w, h); };
}
