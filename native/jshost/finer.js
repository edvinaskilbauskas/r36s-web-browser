/*
 * The finer points of forms, tables, text and drawings that scripts rely on: what a form goes back to, rows and cells
 * by number, text with its line breaks, which element has the focus.
 */
import { NEXT, END } from 'linkedom-symbols';
const { Array, Object, Map, WeakMap, WeakSet, Set, Math, String, Number, Proxy, Reflect, Promise, Date, Symbol, parseInt, parseFloat, isNaN, Function } = globalThis;

// ------------------------------------------------------------------ text as it is read
const PRE = new Set(['pre', 'textarea', 'listing']), SKIP = new Set(['script', 'style', 'template', 'noscript', 'head', 'title', 'select', 'audio', 'video', 'canvas', 'svg', 'iframe', 'object']);
/** shownAs(element): its display, as far as it can be told. */
function innerText(root, shownAs) {
  let out = '', lines = 0, space = false;     // what has to come before the next word
  const word = s => { if (!s) return; if (lines) { if (out) out += '\n'.repeat(lines); lines = 0; } else if (space && out && !/\s$/.test(out)) out += ' '; space = false; out += s; };
  const walk = (n, pre) => {
    for (let c = n.firstChild; c; c = c.nextSibling) {
      if (c.nodeType === 3) {
        const s = c.data;
        if (pre) { word(s); continue; }
        const t = s.trim(); if (s && /^\s/.test(s)) space = true;
        word(t.replace(/\s+/g, ' ')); if (t && /\s$/.test(s)) space = true;
      } else if (c.nodeType === 1) {
        const name = c.localName;
        if (name === 'br') { const n = lines; lines = 0; if (n) { if (out) out += '\n'.repeat(n); } out += '\n'; space = false; continue; }
        if (SKIP.has(name) || c.hasAttribute('style') && /display\s*:\s*none/i.test(c.getAttribute('style'))) continue;
        const as = shownAs(c); if (as === 'none') continue;
        const gap = name === 'p' ? 2 : /^(block|list-item|table|flex|grid|table-row|table-row-group|table-header-group)$/.test(as) ? 1 : 0;
        if (gap) { lines = Math.max(lines, gap); space = false; }
        walk(c, pre || PRE.has(name));
        if (gap) { lines = Math.max(lines, gap); space = false; }
        else if (as === 'table-cell' && c.nextElementSibling) { out += '\t'; space = false; }
      }
    }
  };
  walk(root, PRE.has(root.localName));
  return out;
}

// ------------------------------------------------------------------ lengths of drawn lines
/** The points of a path: [[x, y], ...], null between parts that are not joined. */
function pointsOf(d) {
  const all = d.match(/[a-zA-Z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:e[-+]?\d+)?/gi) || [], out = [];
  let i = 0, x = 0, y = 0, sx = 0, sy = 0, cx = 0, cy = 0, was = '', c = '';
  const size = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 };
  while (i < all.length) {
    if (/[a-z]/i.test(all[i])) c = all[i++]; else if (!c || /z/i.test(c)) break;
    const C = c.toUpperCase(), rel = c !== C; if (!(C in size)) break;
    let p = all.slice(i, i + size[C]).map(Number); i += size[C];
    if (p.length < size[C] || p.some(isNaN)) break;
    if (rel && C !== 'A' && C !== 'H' && C !== 'V') p = p.map((v, k) => v + (k % 2 ? y : x));
    const line = (a, b) => { out.push([x = a, y = b]); };
    const curve = (a, b, e, f, g, h) => { const X = x, Y = y; for (let k = 1; k <= 20; k++) { const t = k / 20, u = 1 - t; line(u * u * u * X + 3 * u * u * t * a + 3 * u * t * t * e + t * t * t * g, u * u * u * Y + 3 * u * u * t * b + 3 * u * t * t * f + t * t * t * h); } };
    const bow = (a, b, g, h) => { const X = x, Y = y; cx = a; cy = b; curve(X + 2 / 3 * (a - X), Y + 2 / 3 * (b - Y), g + 2 / 3 * (a - g), h + 2 / 3 * (b - h), g, h); };
    if (C === 'M') { if (out.length) out.push(null); line(...p); sx = x; sy = y; c = rel ? 'l' : 'L'; }
    else if (C === 'L') line(...p); else if (C === 'H') line(p[0] + (rel ? x : 0), y); else if (C === 'V') line(x, p[0] + (rel ? y : 0));
    else if (C === 'C') { curve(...p); cx = p[2]; cy = p[3]; }
    else if (C === 'S') { const a = /[CS]/.test(was) ? 2 * x - cx : x, b = /[CS]/.test(was) ? 2 * y - cy : y; curve(a, b, ...p); cx = p[0]; cy = p[1]; }
    else if (C === 'Q') bow(...p); else if (C === 'T') bow(/[QT]/.test(was) ? 2 * x - cx : x, /[QT]/.test(was) ? 2 * y - cy : y, ...p);
    else if (C === 'A') {
      let [rx, ry, turn, large, sweep, ex, ey] = p; if (rel) { ex += x; ey += y; } rx = Math.abs(rx); ry = Math.abs(ry);
      if (!rx || !ry) line(ex, ey); else {
        const r = turn * Math.PI / 180, cos = Math.cos(r), sin = Math.sin(r), dx = (x - ex) / 2, dy = (y - ey) / 2, a = cos * dx + sin * dy, b = cos * dy - sin * dx;
        const big = Math.sqrt(Math.max(1, a * a / rx / rx + b * b / ry / ry)); rx *= big; ry *= big;
        const k = (large === sweep ? -1 : 1) * Math.sqrt(Math.max(0, (rx * rx * ry * ry - rx * rx * b * b - ry * ry * a * a) / (rx * rx * b * b + ry * ry * a * a || 1)));
        const u = k * rx * b / ry, v = -k * ry * a / rx, mx = cos * u - sin * v + (x + ex) / 2, my = sin * u + cos * v + (y + ey) / 2;
        const from = Math.atan2((b - v) / ry, (a - u) / rx); let by = Math.atan2((-b - v) / ry, (-a - u) / rx) - from;
        if (sweep && by < 0) by += 2 * Math.PI; if (!sweep && by > 0) by -= 2 * Math.PI;
        for (let n = 1; n <= 24; n++) { const t = from + by * n / 24, px = rx * Math.cos(t), py = ry * Math.sin(t); line(mx + cos * px - sin * py, my + sin * px + cos * py); }
      }
    } else if (C === 'Z') line(sx, sy);
    was = C;
  }
  return out;
}
function outline(el) {
  const n = k => parseFloat(el.getAttribute(k)) || 0;
  switch (el.localName) {
    case 'path': return pointsOf(el.getAttribute('d') || '');
    case 'line': return [[n('x1'), n('y1')], [n('x2'), n('y2')]];
    case 'rect': { const x = n('x'), y = n('y'), w = n('width'), h = n('height'); return [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]; }
    case 'circle': case 'ellipse': { const rx = n('r') || n('rx'), ry = n('r') || n('ry'); return Array.from({ length: 73 }, (_, i) => [n('cx') + rx * Math.cos(i * Math.PI / 36), n('cy') + ry * Math.sin(i * Math.PI / 36)]); }
    case 'polyline': case 'polygon': { const v = (el.getAttribute('points') || '').match(/[-+]?[\d.]+(?:e[-+]?\d+)?/gi) || [], out = []; for (let i = 0; i + 1 < v.length; i += 2) out.push([+v[i], +v[i + 1]]); if (el.localName === 'polygon' && out.length) out.push(out[0]); return out; }
    default: return null;
  }
}
/** How long the line is, or where one is after `far`. */
function along(points, far = Infinity) {
  let total = 0, last = points[0] || [0, 0];
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i]; if (!a || !b) continue;
    const step = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (total + step >= far) { const t = step ? (far - total) / step : 0; return { at: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t] }; }
    total += step; last = b;
  }
  return { total, at: last };
}

// ------------------------------------------------------------------ putting it in place
/** focus: { get, set } the focused element, or null. rootOf(element): the inside of a component. */
export function addFiner(G, window, document, { fire, shownAs, focus, rootOf, later, guard }) {
  const E = window.Element.prototype, El = window.HTMLElement.prototype, N = window.Node.prototype;
  const put = (o, name, value) => { try { Object.defineProperty(o, name, { configurable: true, writable: true, value }); } catch {} };
  const define = (o, name, d) => { try { Object.defineProperty(o, name, { configurable: true, enumerable: true, ...d }); } catch {} };
  const describe = (o, name) => { for (; o; o = Object.getPrototypeOf(o)) { const d = Object.getOwnPropertyDescriptor(o, name); if (d) return d; } };
  // linkedom has one class for most elements: what belongs to some tags has to ask.
  const on = (tags, name, d) => {
    for (const p of new Set(tags.map(t => Object.getPrototypeOf(document.createElement(t))))) {
      if (p !== El) { define(p, name, d); continue; }
      const old = describe(p, name), mine = e => e && tags.includes(e.localName);
      define(p, name, {
        get() { return mine(this) ? d.get ? d.get.call(this) : d.value : old ? old.get ? old.get.call(this) : old.value : undefined; },
        set(v) { if (mine(this)) { if (d.set) d.set.call(this, v); else if (!d.get) put(this, name, v); } else if (old && old.set) old.set.call(this, v); else Object.defineProperty(this, name, { value: v, writable: true, configurable: true, enumerable: true }); } });
    }
  };
  const does = (tags, name, value) => on(tags, name, { value });
  const number = (tags, name, start) => { const a = name.toLowerCase(); on(tags, name, { get() { const v = parseInt(this.getAttribute(a), 10); return v > 0 ? v : start; }, set(v) { this.setAttribute(a, v); } }); };
  const words = (tags, name, start = '') => { const a = name.toLowerCase(); on(tags, name, { get() { return this.getAttribute(a) ?? start; }, set(v) { this.setAttribute(a, v); } }); };
  const flag = (tags, name, a = name.toLowerCase()) => on(tags, name, { get() { return this.hasAttribute(a); }, set(v) { this.toggleAttribute(a, !!v); } });
  const Live = document.createElement('i').children.constructor, listOf = all => { const l = new Live(); for (const e of all) l.push(e); return l; };
  const oops = (text, name) => { throw new G.DOMException(text, name); };

  // ---- what fields say at first. What they say now is in their attributes, because the page is drawn from those.
  const first = new WeakMap();
  const keep = (e, k, v) => { let f = first.get(e); if (!f) first.set(e, f = {}); if (!(k in f)) f[k] = v; };
  const input = window.HTMLInputElement.prototype, area = window.HTMLTextAreaElement.prototype, option = window.HTMLOptionElement.prototype, select = window.HTMLSelectElement.prototype;
  const changes = (p, name, k, now) => { const d = Object.getOwnPropertyDescriptor(p, name); define(p, name, { get: d.get, set(v) { keep(this, k, now(this)); d.set.call(this, v); } }); };
  changes(input, 'value', 'value', e => e.getAttribute('value')); define(input, 'checked', { get() { return this.hasAttribute('checked'); }, set(v) {
    const name = this.getAttribute('name'), set = (e, v) => { keep(e, 'checked', e.hasAttribute('checked')); e.toggleAttribute('checked', v); };
    if (v && name && this.type === 'radio') for (const o of (this.form || this.getRootNode()).querySelectorAll('input[type=radio]')) if (o !== this && o.getAttribute('name') === name && o.hasAttribute('checked')) set(o, false);
    set(this, !!v); } }); changes(area, 'value', 'value', e => e.textContent);
  const start = (p, name, k, get, set) => define(p, name, { get() { const f = first.get(this); return f && k in f ? (k === 'value' ? f[k] ?? '' : f[k]) : get(this); }, set(v) { const f = first.get(this); if (f && k in f) f[k] = k === 'value' ? String(v) : !!v; else set(this, v); } });
  start(input, 'defaultValue', 'value', e => e.getAttribute('value') ?? '', (e, v) => e.setAttribute('value', v)); start(input, 'defaultChecked', 'checked', e => e.hasAttribute('checked'), (e, v) => e.toggleAttribute('checked', !!v));
  start(area, 'defaultValue', 'value', e => e.textContent, (e, v) => { e.textContent = v; });
  const TYPES = /^(button|checkbox|color|date|datetime-local|email|file|hidden|image|month|number|password|radio|range|reset|search|submit|tel|text|time|url|week)$/;
  define(input, 'type', { get() { const t = (this.getAttribute('type') || '').toLowerCase(); return TYPES.test(t) ? t : 'text'; }, set(v) { this.setAttribute('type', v); } });
  const says = Object.getOwnPropertyDescriptor(input, 'value');
  define(input, 'value', { get() {
    const v = says.get.call(this); if (v) return v; const t = this.getAttribute('type');
    if (t === 'color') return '#000000';
    if (t === 'range') { const min = +(this.getAttribute('min') || 0), max = +(this.getAttribute('max') || 100); return String(max < min ? min : min + (max - min) / 2); }
    return v; }, set: says.set });
  const DATES = { date: '', month: '-01', 'datetime-local': 'Z' };
  const when = e => { const t = e.type, v = e.value; if (!v) return NaN; if (t === 'time') return Date.parse('1970-01-01T' + v + 'Z'); return t in DATES ? Date.parse(v + DATES[t]) : NaN; };
  const asNumber = describe(input, 'valueAsNumber');
  define(input, 'valueAsNumber', { get() { return this.type in DATES || this.type === 'time' ? when(this) : asNumber.get.call(this); }, set(v) { if (this.type in DATES || this.type === 'time') this.valueAsDate = new Date(v); else asNumber.set.call(this, v); } });
  define(input, 'valueAsDate', { get() { const n = when(this); return isNaN(n) ? null : new Date(n); }, set(d) { const s = d && !isNaN(d) ? new Date(d).toISOString() : ''; this.value = { date: s.slice(0, 10), month: s.slice(0, 7), time: s.slice(11, 16), 'datetime-local': s.slice(0, 16) }[this.type] ?? ''; } });
  const unsure = new WeakSet(); define(input, 'indeterminate', { get() { return unsure.has(this); }, set(v) { v ? unsure.add(this) : unsure.delete(this); } });
  number(['textarea'], 'rows', 2); number(['textarea'], 'cols', 20); define(area, 'textLength', { get() { return this.value.length; } }); words(['textarea'], 'wrap');
  for (const k of ['value']) words(['button', 'data', 'param'], k);
  on(['li'], 'value', { get() { return parseInt(this.getAttribute('value'), 10) || 0; }, set(v) { this.setAttribute('value', v); } });
  for (const k of ['formAction', 'formMethod', 'formTarget', 'formEnctype']) words(['button', 'input'], k); flag(['button', 'input', 'select', 'textarea', 'fieldset', 'optgroup', 'option'], 'disabled'); flag(['button', 'input'], 'formNoValidate');
  on(['label'], 'control', { get() { const id = this.getAttribute('for'); return id ? document.getElementById(id) : this.querySelector('input:not([type=hidden]),select,textarea,button'); } });

  // ---- <select>
  const optionsOf = s => s.getElementsByTagName('option'), noOne = new WeakSet(), many = s => s.hasAttribute('multiple');
  const marked = e => e.hasAttribute('selected'), selectOf = o => o.closest('select');
  const mark = (o, v) => { keep(o, 'selected', marked(o)); if (marked(o) !== v) o.toggleAttribute('selected', v); };
  define(option, 'selected', { get() { const s = selectOf(this); return !s || many(s) ? marked(this) : optionsOf(s)[s.selectedIndex] === this; },
    set(v) { const s = selectOf(this); if (s) { noOne.delete(s); if (v && !many(s)) for (const o of optionsOf(s)) if (o !== this) mark(o, false); } mark(this, !!v); } });
  start(option, 'defaultSelected', 'selected', marked, (e, v) => e.toggleAttribute('selected', !!v));
  define(option, 'index', { get() { const s = selectOf(this); return s ? [...optionsOf(s)].indexOf(this) : 0; } });
  words(['option', 'optgroup', 'track'], 'label'); define(option, 'label', { get() { return this.getAttribute('label') || this.text; }, set(v) { this.setAttribute('label', v); } });
  define(select, 'selectedIndex', { get() {
    const l = [...optionsOf(this)]; if (many(this)) return l.findIndex(marked);
    const i = l.findLastIndex(marked); if (i >= 0) return i;
    return noOne.has(this) || +this.getAttribute('size') > 1 ? -1 : l.findIndex(o => !o.hasAttribute('disabled'));
  }, set(i) { const l = [...optionsOf(this)]; l.forEach((o, n) => mark(o, n === +i)); l[i] ? noOne.delete(this) : noOne.add(this); } });
  define(select, 'selectedOptions', { get() { const l = optionsOf(this); return many(this) ? listOf([...l].filter(marked)) : listOf([l[this.selectedIndex]].filter(Boolean)); } });
  define(select, 'value', { get() { const o = optionsOf(this)[this.selectedIndex]; return o ? o.value : ''; }, set(v) { this.selectedIndex = [...optionsOf(this)].findIndex(o => o.value === String(v)); } });
  define(select, 'type', { get() { return many(this) ? 'select-multiple' : 'select-one'; } });
  const cut = (s, n) => { const l = [...optionsOf(s)]; if (n > l.length && n < 10000) for (let i = l.length; i < n; i++) s.appendChild(document.createElement('option')); else for (const o of l.slice(n)) o.remove(); return true; };
  define(select, 'length', { get() { return optionsOf(this).length; }, set(n) { cut(this, +n); } });
  const before = (s, o, b) => { b = typeof b === 'number' ? optionsOf(s)[b] : b; (b ? b.parentNode : s).insertBefore(o, b || null); };
  put(select, 'add', function (o, b) { before(this, o, b); }); put(select, 'item', function (i) { return optionsOf(this)[i] || null; }); put(select, 'namedItem', function (n) { return optionsOf(this).namedItem(n); });
  put(select, 'remove', function (i) { if (!arguments.length) return E.remove.call(this); const o = optionsOf(this)[i]; if (o) o.remove(); });
  const choices = new WeakMap(), index = k => typeof k === 'string' && /^\d+$/.test(k);
  define(select, 'options', { get() {        // options[options.length] = new Option(...) and options.length = 0 change the list
    let l = choices.get(this);
    if (!l) {
      const s = this, all = optionsOf(s), own = { add: (o, b) => before(s, o, b), remove: i => s.remove(i), item: i => all[i] || null };
      choices.set(s, l = new Proxy(all, {
        get: (t, k) => k === 'selectedIndex' ? s.selectedIndex : Object.hasOwn(own, k) ? own[k] : t[k],
        set(t, k, v) { if (k === 'length') return cut(s, +v); if (k === 'selectedIndex') { s.selectedIndex = v; return true; } if (index(k)) { const old = t[k]; if (!v) old && old.remove(); else if (old) old.replaceWith(v); else { if (+k > t.length) cut(s, +k); s.appendChild(v); } } return true; } }));
    }
    return l;
  }, set() {} });

  for (let i = 0; i < 100; i++) define(select, i, { enumerable: false, get() { return optionsOf(this)[i]; }, set(v) { this.options[i] = v; } });       // select[0] = new Option(...)

  // ---- <form>
  const fields = f => { const id = f.getAttribute('id'), inside = [...f.querySelectorAll('input,select,textarea,button,fieldset,output')].filter(e => e.type !== 'image' && (!e.hasAttribute('form') || e.getAttribute('form') === id)); return id ? [...inside, ...document.querySelectorAll(`[form="${id.replace(/["\\]/g, '\\$&')}"]`)].filter((e, i, all) => all.indexOf(e) === i) : inside; };
  class RadioNodeList extends G.NodeList {
    get value() { const e = this.find(e => e.type === 'radio' && e.checked); return e ? e.value : ''; }
    set value(v) { const e = this.find(e => e.type === 'radio' && e.value === String(v)); if (e) e.checked = true; }
  }
  put(G, 'RadioNodeList', RadioNodeList);
  on(['form', 'fieldset'], 'elements', { get() {
    const list = listOf(this.localName === 'form' ? fields(this) : this.querySelectorAll('input,select,textarea,button')), named = new Map();
    for (const e of list) for (const n of new Set([e.getAttribute('name'), e.getAttribute('id')])) if (n) named.has(n) ? named.get(n).push(e) : named.set(n, [e]);
    const get = n => { const all = named.get(n); if (!all) return null; if (all.length < 2) return all[0]; const l = new RadioNodeList(); l.push(...all); return l; };
    for (const n of named.keys()) if (!(n in list)) Object.defineProperty(list, n, { configurable: true, value: get(n) });
    put(list, 'namedItem', get);
    return list;
  } });
  for (let i = 0; i < 30; i++) on(['form'], i, { get() { return fields(this)[i]; } });
  on(['form'], 'length', { get() { return fields(this).length; } });
  on(['form'], 'enctype', { get() { const v = (this.getAttribute('enctype') || '').toLowerCase(); return /^(multipart\/form-data|text\/plain)$/.test(v) ? v : 'application/x-www-form-urlencoded'; }, set(v) { this.setAttribute('enctype', v); } });
  on(['form'], 'encoding', { get() { return this.enctype; }, set(v) { this.enctype = v; } });
  words(['form', 'a', 'area', 'base'], 'target'); flag(['form'], 'noValidate'); words(['form', 'iframe', 'object', 'map', 'meta', 'a', 'fieldset', 'output'], 'name'); words(['form'], 'acceptCharset'); words(['form'], 'autocomplete', 'on');
  does(['form'], 'reset', function () {
    if (!fire(this, 'reset')) return;
    for (const e of fields(this)) {
      if (e.localName === 'select') { noOne.delete(e); for (const o of optionsOf(e)) { const f = first.get(o); if (f && 'selected' in f) { o.toggleAttribute('selected', f.selected); delete f.selected; } } continue; }
      const f = first.get(e); if (!f) continue;
      if ('value' in f) { if (e.localName === 'textarea') e.textContent = f.value; else if (f.value === null) e.removeAttribute('value'); else e.setAttribute('value', f.value); delete f.value; }
      if ('checked' in f) { e.toggleAttribute('checked', f.checked); delete f.checked; }
    }
  });
  const answers = new WeakMap(); on(['dialog'], 'returnValue', { get() { return answers.get(this) ?? ''; }, set(v) { answers.set(this, v === undefined ? '' : String(v)); } });

  // ---- tables
  const kids = (e, ...names) => { const out = []; for (const c of e.children) if (names.includes(c.localName)) out.push(c); return out; };
  const parts = ['tbody', 'thead', 'tfoot'];
  const rowsOf = t => t.localName === 'table' ? [...kids(t, 'thead').flatMap(s => kids(s, 'tr')), ...[...t.children].flatMap(c => c.localName === 'tr' ? [c] : c.localName === 'tbody' ? kids(c, 'tr') : []), ...kids(t, 'tfoot').flatMap(s => kids(s, 'tr'))] : kids(t, 'tr');
  on(['table', ...parts], 'rows', { get() { return listOf(rowsOf(this)); } });
  on(['tr'], 'cells', { get() { return listOf(kids(this, 'td', 'th')); } });
  on(['table'], 'tBodies', { get() { return listOf(kids(this, 'tbody')); } });
  for (const [name, tag] of [['tHead', 'thead'], ['tFoot', 'tfoot'], ['caption', 'caption']]) {
    on(['table'], name, { get() { return kids(this, tag)[0] || null; }, set(v) { const old = kids(this, tag)[0]; if (old) old.remove(); if (v) tag === 'tfoot' ? this.appendChild(v) : this.insertBefore(v, this.firstChild); } });
    const big = name[0].toUpperCase() + name.slice(1);
    does(['table'], 'create' + big, function () { let e = this[name]; if (!e) this[name] = e = document.createElement(tag); return e; }); does(['table'], 'delete' + big, function () { const e = this[name]; if (e) e.remove(); });
  }
  does(['table'], 'createTBody', function () { const b = document.createElement('tbody'), last = kids(this, 'tbody').pop(); this.insertBefore(b, last ? last.nextSibling : null); return b; });
  const insert = (all, i, make, end) => { if (i < -1 || i > all.length) oops('There is no such place', 'IndexSizeError'); const at = i === -1 ? undefined : all[i]; if (at) at.parentNode.insertBefore(make, at); else end().appendChild(make); return make; };
  does(['table', ...parts], 'insertRow', function (i = -1) { const all = rowsOf(this); return insert(all, i, document.createElement('tr'), () => this.localName !== 'table' ? this : all.length ? all[all.length - 1].parentNode : kids(this, 'tbody').pop() || this.createTBody()); });
  does(['tr'], 'insertCell', function (i = -1) { return insert(kids(this, 'td', 'th'), i, document.createElement('td'), () => this); });
  const drop = (all, i) => { const e = all[i === -1 ? all.length - 1 : i]; if (e) e.remove(); else if (i !== -1) oops('There is no such row or cell', 'IndexSizeError'); };
  does(['table', ...parts], 'deleteRow', function (i) { drop(rowsOf(this), i); }); does(['tr'], 'deleteCell', function (i) { drop(kids(this, 'td', 'th'), i); });
  on(['tr'], 'rowIndex', { get() { const t = this.closest('table'); return t ? rowsOf(t).indexOf(this) : -1; } });
  on(['tr'], 'sectionRowIndex', { get() { return this.parentNode ? kids(this.parentNode, 'tr').indexOf(this) : -1; } });
  on(['td', 'th'], 'cellIndex', { get() { return this.parentNode ? kids(this.parentNode, 'td', 'th').indexOf(this) : -1; } });
  number(['td', 'th'], 'colSpan', 1); number(['td', 'th'], 'rowSpan', 1); number(['col', 'colgroup'], 'span', 1); words(['th'], 'scope'); words(['td', 'th'], 'headers');

  // ---- text
  define(El, 'innerText', { get() { return this.isConnected ? innerText(this, shownAs) : this.textContent; }, set(v) {
    v = v === null ? '' : String(v);
    if (!/[\r\n]/.test(v)) { this.textContent = v; return; }
    this.replaceChildren(); v.split(/\r\n?|\n/).forEach((s, i) => { if (i) this.appendChild(document.createElement('br')); if (s) this.appendChild(document.createTextNode(s)); });
  } });

  // ---- what can have the focus, and who has it
  const focusable = e => e.nodeType === 1 && !e.hasAttribute('disabled') && (e.hasAttribute('tabindex') || /^(input|select|textarea|button|iframe|summary)$/.test(e.localName) && e.getAttribute('type') !== 'hidden' || /^(a|area)$/.test(e.localName) && e.hasAttribute('href') || e.isContentEditable === true || /^(audio|video)$/.test(e.localName) && e.hasAttribute('controls'));
  const move = (to, quiet) => {
    const from = focus.get(); if (from === to) return;
    focus.set(to);
    if (from && from.isConnected) { fire(from, 'blur', { bubbles: false, cancelable: false, relatedTarget: to }); fire(from, 'focusout', { cancelable: false, relatedTarget: to }); }
    if (to && !quiet && focus.get() === to) { fire(to, 'focus', { bubbles: false, cancelable: false, relatedTarget: from }); if (focus.get() === to) fire(to, 'focusin', { cancelable: false, relatedTarget: from }); }
  };
  for (const p of new Set([El, E])) { put(p, 'focus', function () { if (this.isConnected && focusable(this)) move(this); }); put(p, 'blur', function () { if (focus.get() === this) move(null); }); }
  define(E, 'tabIndex', { get() { const v = parseInt(this.getAttribute('tabindex'), 10); return isNaN(v) ? /^(input|select|textarea|button|iframe|a|area|summary)$/.test(this.localName) ? 0 : -1 : v; }, set(v) { this.setAttribute('tabindex', parseInt(v, 10) || 0); } });
  if (Object.hasOwn(El, 'tabIndex')) delete El.tabIndex;
  define(El, 'draggable', { get() { const v = this.getAttribute('draggable'); return v === 'true' || v !== 'false' && (this.localName === 'img' || this.localName === 'a' && this.hasAttribute('href')); }, set(v) { this.setAttribute('draggable', String(!!v)); } });
  define(El, 'contentEditable', { get() { const v = (this.getAttribute('contenteditable') ?? 'inherit').toLowerCase(); return v === '' ? 'true' : v; }, set(v) { v === 'inherit' ? this.removeAttribute('contenteditable') : this.setAttribute('contenteditable', String(v)); } });
  define(El, 'isContentEditable', { get() { const e = this.closest('[contenteditable]'); return !!e && e.getAttribute('contenteditable').toLowerCase() !== 'false'; } });
  define(El, 'spellcheck', { get() { return this.getAttribute('spellcheck') !== 'false'; }, set(v) { this.setAttribute('spellcheck', String(!!v)); } });

  // ---- pictures, scripts and links
  const image = window.HTMLImageElement.prototype;
  for (const k of ['loading', 'decoding', 'fetchPriority']) words(['img'], k, k === 'loading' ? 'eager' : 'auto'); words(['link', 'script'], 'fetchPriority', 'auto'); words(['img'], 'srcset'); words(['img'], 'sizes'); flag(['img'], 'isMap');
  on(['img'], 'crossOrigin', { get() { return this.getAttribute('crossorigin'); }, set(v) { v === null ? this.removeAttribute('crossorigin') : this.setAttribute('crossorigin', v); } });
  define(image, 'currentSrc', { get() { return this.src; } });
  for (const k of ['naturalWidth', 'naturalHeight']) { const d = describe(image, k); define(image, k, { get() { return this.getAttribute('src') || this.getAttribute('srcset') ? d.get.call(this) : 0; } }); }
  flag(['script'], 'noModule');
  for (const [name, value] of Object.entries({ x: 0, y: 1 })) define(image, name, { get() { const r = this.getBoundingClientRect(); return value ? r.y : r.x; } });

  // ---- a film that has not been asked for. The app plays them, but players do sums with these at once.
  const films = new WeakMap(), film = e => { let f = films.get(e); if (!f) films.set(e, f = { paused: true, ended: false, seeking: false, duration: NaN, currentTime: 0, volume: 1, muted: e.hasAttribute('muted'), playbackRate: 1, defaultPlaybackRate: 1, preservesPitch: true, readyState: 0, networkState: 0, videoWidth: 0, videoHeight: 0, error: null, srcObject: null, remote: undefined }); return f; };
  for (const k of ['paused', 'ended', 'seeking', 'duration', 'readyState', 'networkState', 'videoWidth', 'videoHeight', 'error']) on(['video'], k, { get() { return film(this)[k]; }, set() {} });
  for (const k of ['currentTime', 'volume', 'muted', 'playbackRate', 'defaultPlaybackRate', 'preservesPitch', 'srcObject']) on(['video'], k, { get() { return film(this)[k]; }, set(v) { film(this)[k] = v; if (k === 'volume' || k === 'muted') later(() => fire(this, 'volumechange', { bubbles: false, cancelable: false }), 0); } });
  on(['video'], 'currentSrc', { get() { return this.src || (s => s ? s.src : '')(this.querySelector('source[src]')); } });
  for (const k of ['controls', 'autoplay', 'loop', 'playsInline', 'disablePictureInPicture', 'disableRemotePlayback']) flag(['video'], k); flag(['video'], 'defaultMuted', 'muted'); words(['video'], 'preload', 'metadata'); words(['video'], 'poster');

  // ---- drawings
  const S = window.SVGElement && window.SVGElement.prototype, SVG = 'http://www.w3.org/2000/svg';
  if (S) {
    const measured = e => outline(e) || [];
    put(S, 'getTotalLength', function () { return along(measured(this)).total || 0; });
    put(S, 'getPointAtLength', function (n) { const [x, y] = along(measured(this), Math.max(0, +n || 0)).at; return new G.DOMPoint(x, y); });
    const box = e => { let all = outline(e); if (!all) { all = []; for (const c of e.children) { const b = box(c); if (b) all.push([b[0], b[1]], [b[2], b[3]]); } } all = all.filter(Boolean); if (!all.length) return null; const x = all.map(p => p[0]), y = all.map(p => p[1]); return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)]; };
    put(S, 'getBBox', function () { const b = box(this); if (b) return new G.DOMRect(b[0], b[1], b[2] - b[0], b[3] - b[1]); if (/text|tspan/.test(this.localName)) return new G.DOMRect(0, 0, this.textContent.length * 7, 16); return new G.DOMRect(0, 0, 24, 24); });
    put(S, 'createSVGRect', () => new G.DOMRect());
    define(S, 'viewBox', { get() { const v = (this.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number), r = v.length === 4 && !v.some(isNaN) ? new G.DOMRect(...v) : new G.DOMRect(); return { baseVal: r, animVal: r }; } });
    define(S, 'href', { get() { const e = this, r = { get baseVal() { return e.getAttribute('href') ?? e.getAttribute('xlink:href') ?? ''; }, set baseVal(v) { e.setAttribute('href', v); }, get animVal() { return r.baseVal; } }; return r; } });
    for (const k of ['width', 'height', 'x', 'y', 'cx', 'cy', 'r', 'rx', 'ry', 'x1', 'y1', 'x2', 'y2']) if (!(k in S)) define(S, k, { get() { const e = this, r = { get value() { return parseFloat(e.getAttribute(k)) || (/^(width|height)$/.test(k) && e.localName === 'svg' ? e.getBoundingClientRect()[k] : 0); }, set value(v) { e.setAttribute(k, v); }, get valueAsString() { return e.getAttribute(k) || ''; } }; return { baseVal: r, animVal: r }; } });
  }
  const writes = G.XMLSerializer && G.XMLSerializer.prototype, write = writes && writes.serializeToString;
  if (write) put(writes, 'serializeToString', function (n) { const s = write.call(this, n); return n.namespaceURI === SVG && !/^<[^>]*\sxmlns=/.test(s) ? s.replace(/^<[\w:-]+/, `$& xmlns="${SVG}"`) : s; });       // pictures are made of it, and need the name

  // ---- classes, components, and names
  const data = document.createElement('i').dataset; if (data) try { Object.defineProperty(Object.getPrototypeOf(data), Symbol.toStringTag, { configurable: true, value: 'DOMStringMap' }); } catch {}
  const make = document.createElement; put(document, 'createElement', function createElement(name, o) { name = String(name); if (!/^[a-zA-Z_:\x80-\uffff]/.test(name) || /[\s<>/]/.test(name)) oops(`'${name}' is not a valid name`, 'InvalidCharacterError'); return make.call(document, name, o); });
  const L = Object.getPrototypeOf(document.createElement('i').classList);
  for (let i = 0; i < 20; i++) define(L, i, { get() { return this.item(i) ?? undefined; } });
  define(N, 'assignedSlot', { get() { const root = this.parentNode && this.parentNode.nodeType === 1 && rootOf(this.parentNode); if (!root) return null; const name = this.getAttribute && this.getAttribute('slot') || ''; return [...root.querySelectorAll('slot')].find(s => (s.getAttribute('name') || '') === name) || null; } });
  for (const [k, v] of Object.entries({ DISCONNECTED: 1, PRECEDING: 2, FOLLOWING: 4, CONTAINS: 8, CONTAINED_BY: 16, IMPLEMENTATION_SPECIFIC: 32 })) for (const o of [G.Node, N]) put(o, 'DOCUMENT_POSITION_' + k, v);
  for (const k of ['style', 'offsetWidth', 'offsetHeight', 'offsetTop', 'offsetLeft', 'offsetParent']) { const d = describe(El, k); if (d && !Object.hasOwn(El, k)) define(El, k, d); }
  const cookie = Object.getOwnPropertyDescriptor(document, 'cookie'), D = window.Document && window.Document.prototype; if (D && cookie) define(D, 'cookie', cookie);
  const T = G.EventTarget; if (T) Object.defineProperty(T, Symbol.hasInstance, { configurable: true, value(x) { return x === G && this === T || Function.prototype[Symbol.hasInstance].call(this, x); } });
  for (const [k, v] of Object.entries({ charset: 'UTF-8', inputEncoding: 'UTF-8', xmlEncoding: null, xmlVersion: null })) put(document, k, v);
  define(document, 'dir', { get() { return document.documentElement.getAttribute('dir') || ''; }, set(v) { document.documentElement.setAttribute('dir', v); } });
  const type = document.doctype; if (type && type.name === undefined) put(type, 'name', 'html');
  const fonts = document.fonts; if (fonts) { const own = new Set(); Object.assign(fonts, { status: 'loaded', add(f) { own.add(f); return fonts; }, delete: f => own.delete(f), clear() { own.clear(); }, has: f => own.has(f), removeEventListener() {}, onloadingdone: null, forEach(f) { own.forEach(f); }, values: () => own.values(), entries: () => own.entries(), [Symbol.iterator]: () => own.values() }); define(fonts, 'size', { get: () => own.size }); }
  for (const [k, v] of Object.entries({ webkitURL: G.URL, webkitRequestAnimationFrame: G.requestAnimationFrame, webkitCancelAnimationFrame: G.cancelAnimationFrame, captureEvents() {}, releaseEvents() {}, find: () => false })) if (!(k in G)) put(G, k, v);

  // Windows of one address talk with each other over these; here it is one window, which may have several ends.
  const ends = new Set();
  put(G, 'BroadcastChannel', class BroadcastChannel extends G.EventTarget {
    onmessage = null; onmessageerror = null;
    constructor(name) { super(); this.name = String(name); ends.add(this); }
    postMessage(data) { if (!ends.has(this)) oops('The channel is closed', 'InvalidStateError'); data = G.structuredClone(data); for (const o of ends) if (o !== this && o.name === this.name) later(() => { if (!ends.has(o)) return; const e = new G.MessageEvent('message', { data, origin: G.origin }); o.dispatchEvent(e); if (o.onmessage) guard(o.onmessage, o, e); }, 0); }
    close() { ends.delete(this); }
  });
  return { move, focusable };
}
