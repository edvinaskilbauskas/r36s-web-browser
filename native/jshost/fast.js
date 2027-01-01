/*
 * Faster ways through linkedom, for what pages do most: parsing markup, finding elements,
 * and turning the page back into markup. Results are the same; anything unusual is left
 * to linkedom's own code.
 *
 * linkedom keeps a document as one linked list: an element, its attributes, its content,
 * its end, and so on. Walking that directly beats asking every node through its getters.
 */
import { NEXT, END, VALUE, CLASS_LIST, MUTATION_OBSERVER } from 'linkedom-symbols';
import Tokenizer from 'html-tokenizer';
import { Parser } from 'htmlparser2';

const ELEMENT = 1, ATTRIBUTE = 2;

// ------------------------------------------------------------------ parsing
/** Jump to the next interesting character instead of looking at every one. */
export function speedUpParser() {
  const T = Tokenizer.prototype, { stateText, handleInAttributeValue, write } = T;
  const next = (self, char, from) => {
    // An '&' may be far away or nowhere: remember where, instead of searching again for each text.
    if (char === '&') {
      if (self.ampAt < from) {
        const at = self.buffer.indexOf('&', from);
        self.ampAt = at < 0 ? Infinity : at;
      }
      return self.ampAt;
    }
    const at = self.buffer.indexOf(char, from);
    return at < 0 ? self.buffer.length : at;
  };
  T.write = function (chunk) { this.ampAt = -1; return write.call(this, chunk); };
  // The loop in parse() adds one to the index afterwards.
  T.stateText = function (c) {
    if (c === 60 || c === 38) return stateText.call(this, c);
    const from = this.index - this.offset;
    this.index = this.offset + Math.min(next(this, '<', from), next(this, '&', from)) - 1;
  };
  T.handleInAttributeValue = function (c, quote) {
    if (c === quote || c === 38) return handleInAttributeValue.call(this, c, quote);
    const from = this.index - this.offset;
    this.index = this.offset + Math.min(next(this, quote === 34 ? '"' : "'", from), next(this, '&', from)) - 1;
  };
  // The main loop, with less to do for each character of a name.
  const STEPS = ['', 'stateText', 'stateBeforeTagName', 'stateInTagName', 'stateInSelfClosingTag', 'stateBeforeClosingTagName', 'stateInClosingTagName',
    'stateAfterClosingTagName', 'stateBeforeAttributeName', 'stateInAttributeName', 'stateAfterAttributeName', 'stateBeforeAttributeValue',
    'stateInAttributeValueDoubleQuotes', 'stateInAttributeValueSingleQuotes', 'stateInAttributeValueNoQuotes', 'stateBeforeDeclaration',
    'stateInDeclaration', 'stateInProcessingInstruction', 'stateBeforeComment', 'stateCDATASequence', 'stateInSpecialComment', 'stateInCommentLike',
    'stateBeforeSpecialS', 'stateBeforeSpecialT', 'stateSpecialStartSequence', 'stateInSpecialTag', 'stateInEntity'];
  T.parse = function () {
    const { buffer, offset } = this, size = buffer.length;
    while (this.running) {
      let i = this.index - offset;
      if (i >= size) break;
      let c = buffer.charCodeAt(i);
      const state = this.state;
      if (state === 3 || state === 9) {
        while (c !== 62 && c !== 32 && c !== 47 && (c !== 61 || state === 3) && c !== 10 && c !== 9 && c !== 13 && c !== 12 && ++i < size) c = buffer.charCodeAt(i);
        this.index = i + offset;
        if (i >= size) break;
      }
      this[STEPS[state]](c);
      this.index++;
    }
    this.cleanup();
  };
  T.fastForwardTo = function (c) {
    const at = this.buffer.indexOf(String.fromCharCode(c), this.index - this.offset + 1);
    this.index = this.offset + (at < 0 ? this.buffer.length - 1 : at);
    return at >= 0;
  };
  // "a &amp; b" comes in three pieces, but is one text: React compares them and starts over if they differ.
  const P = Parser.prototype, { ontext, ontextentity } = P;
  const hold = f => function (a, b) {
    const own = this.cbs; let text = '';
    this.cbs = { ontext(s) { text = s; } };
    f.call(this, a, b); this.cbs = own;
    this.held = this.held === undefined ? text : this.held + text;
  };
  P.ontext = hold(ontext); P.ontextentity = hold(ontextentity);
  for (const k of ['onopentagname', 'onclosetag', 'ondeclaration', 'onprocessinginstruction', 'oncomment', 'oncdata', 'onend']) {
    const f = P[k];
    P[k] = function (a, b, c) {
      if (this.held !== undefined) {
        let s = this.held; this.held = undefined;
        if (this.first && s[0] === '\n') s = s.slice(1);          // the one after <pre> does not count
        if (s) this.cbs.ontext(s);
      }
      this.first = k === 'onopentagname' && b - a < 9 && /^(pre|textarea)$/i.test(this.getSlice(a, b));
      return f.call(this, a, b, c);
    };
  }
}

// ------------------------------------------------------------------ attributes
/** Value of an attribute, or null. */
const read = (el, name) => {
  for (let a = el[NEXT]; a.nodeType === ATTRIBUTE; a = a[NEXT]) if (a.name === name) return a[VALUE];
  return null;
};
const blank = c => c === 32 || c === 10 || c === 9 || c === 13 || c === 12;
/** Is `word` one of the words in `list`? */
const among = (list, word) => {
  if (list === word) return true;
  for (let at = list.indexOf(word); at >= 0; at = list.indexOf(word, at + 1)) {
    const end = at + word.length;
    if ((at === 0 || blank(list.charCodeAt(at - 1))) && (end === list.length || blank(list.charCodeAt(end)))) return true;
  }
  return false;
};

// ------------------------------------------------------------------ selectors
const PART = /^(?:([a-zA-Z][\w-]*|\*)|#([a-zA-Z_][\w-]*)|\.([a-zA-Z_][\w-]*)|\[\s*([a-zA-Z_][\w-]*)\s*(?:([~^$*]?=)\s*(?:"([^"\\]*)"|'([^'\\]*)'|([a-zA-Z_][\w-]*))\s*)?\])/;
const LOOSE = new Set(['type', 'lang', 'dir', 'rel', 'media', 'method', 'checked', 'disabled', 'selected', 'readonly', 'multiple', 'align', 'charset', 'http-equiv', 'shape', 'target', 'scope', 'hreflang', 'accept', 'enctype', 'language', 'nowrap', 'noshade', 'compact', 'defer', 'declare', 'direction', 'face', 'frame', 'link', 'alink', 'vlink', 'axis', 'bgcolor', 'clear', 'codetype', 'color', 'noresize', 'nohref', 'rev', 'rules', 'scrolling', 'text', 'valign', 'valuetype', 'accept-charset']);
// Their names are written with capitals in the document.
const SVG = /^(fe[a-z]+|lineargradient|radialgradient|clippath|textpath|foreignobject|glyphref|altglyph\w*|animate(color|motion|transform))$/i;
const COMPILED = new Map();

/** [[{tag, tests: [[attribute, operator, value]], child}, ...rightmost first], ...] or null when unusual. */
function compile(source) {
  if (COMPILED.has(source)) return COMPILED.get(source);
  let groups = [], parts = [], now = null, child = false, s = source.trim();
  const add = () => { if (!now) { now = { tag: null, tests: [], child }; parts.unshift(now); child = false; } return now; };
  while (groups && s) {
    const m = PART.exec(s);
    if (m) {
      if (m[1] !== undefined) { if (now || SVG.test(m[1])) { groups = null; break; } add().tag = m[1] === '*' ? null : m[1].toLowerCase(); }
      else if (m[2] !== undefined) add().tests.push(['id', '=', m[2]]);
      else if (m[3] !== undefined) add().tests.push(['class', '~=', m[3]]);
      else {
        // HTML compares the values of some attributes without case: left to the thorough code.
        const name = m[4].toLowerCase(), value = m[6] ?? m[7] ?? m[8] ?? '';
        if (name === 'style' || m[5] && (LOOSE.has(name) || !value)) { groups = null; break; }
        add().tests.push([name, m[5] || '', value]);
      }
      s = s.slice(m[0].length);
      continue;
    }
    const gap = /^\s*([>,])\s*|^\s+/.exec(s);
    if (!gap || !now) { groups = null; break; }
    s = s.slice(gap[0].length);
    now = null;
    if (!s) { if (gap[1]) groups = null; break; }
    if (gap[1] === ',') { groups.push(parts); parts = []; } else child = gap[1] === '>';
  }
  if (groups) { if (parts.length && now) groups.push(parts); else groups = null; }
  if (COMPILED.size > 2000) COMPILED.clear();
  COMPILED.set(source, groups);
  return groups;
}
function passes(value, op, want) {
  if (value === null) return false;
  switch (op) {
    case '': return true;
    case '=': return value === want;
    case '~=': return among(value, want);
    case '^=': return value.startsWith(want);
    case '$=': return value.endsWith(want);
    default: return value.includes(want);
  }
}
function fits(el, part) {
  if (part.tag !== null && el.localName !== part.tag) return false;
  for (const [name, op, want] of part.tests) if (!passes(read(el, name), op, want)) return false;
  return true;
}
/** Do the ancestors of el satisfy parts[i], parts[i + 1], ...? */
function above(el, parts, i) {
  if (i >= parts.length) return true;
  // `child` belongs to the part on the right: how it hangs below this one.
  if (parts[i - 1].child) { const p = el.parentNode; return !!p && p.nodeType === ELEMENT && fits(p, parts[i]) && above(p, parts, i + 1); }
  for (let p = el.parentNode; p && p.nodeType === ELEMENT; p = p.parentNode) if (fits(p, parts[i]) && above(p, parts, i + 1)) return true;
  return false;
}
const matches = (el, groups) => {
  for (const parts of groups) if (fits(el, parts[0]) && above(el, parts, 1)) return true;
  return false;
};
let scan;       // see host.c
/** Calls found(element) for every match below root, in order, until it returns true. */
function search(root, groups, found) {
  const end = root[END];
  let n = root[NEXT];
  while (n.nodeType === ATTRIBUTE) n = n[NEXT];
  const parts = groups[0], single = groups.length === 1, test = single && parts[0].tests[0];
  if (test) {
    // Look for the attribute; elements without it never come up.
    const [name, op, want] = test, only = parts.length === 1 && parts[0].tests.length === 1 && parts[0].tag === null;
    while ((n = scan(n, end, name, op, want))) {
      if (n.nodeType === ELEMENT) {     // a template: its content is not part of the page
        if (matches(n, groups) && found(n)) return;
        n = n[END];
      } else {
        const el = n.ownerElement;
        if ((only || matches(el, groups)) && found(el)) return;
      }
      n = n[NEXT];
    }
    return;
  }
  const tag = single ? parts[0].tag : null, only = tag !== null && parts.length === 1;
  while ((n = scan(n, end, null, '', tag))) {
    const inside = n.localName === 'template';
    if ((only && !inside || matches(n, groups)) && found(n)) return;
    n = (inside ? n[END] : n)[NEXT];
  }
}

export function speedUpDom(window, document, hostScan) {
  scan = hostScan;
  /** What this does not know is for linkedom; what that does not know either is an error that scripts can tell by its name. */
  const closed = s => {
    const open = [];
    for (let i = 0; i < s.length; i++) {
      const c = s[i], last = open[open.length - 1];
      if (c === '\\') i++;
      else if (last === '"' || last === "'") { if (c === last) open.pop(); }
      else if (c === '"' || c === "'") open.push(c);
      else if (c === '[') open.push(']'); else if (c === '(') open.push(')');
      else if (c === last) open.pop();
    }
    return s + open.reverse().join('');
  };
  const strict = (find, node, selector) => {
    const bad = () => new window.DOMException(`'${selector}' is not a valid selector.`, 'SyntaxError');
    if (!String(selector).trim()) throw bad();
    try { return find.call(node, selector); } catch {
      const whole = closed(String(selector));         // what is left open at the end counts as closed: [class^="a"
      if (whole === selector) throw bad();
      try { return find.call(node, whole); } catch { throw bad(); }
    }
  };
  // What was found stays found until something changes. Our linkedom tells about each change, at once: see linkedom.patch.
  let changes = 0, foundAt = -1, moves = 0, renames = 0;         // all, elements that came or went, classes
  const found = new Map(), known = new Map(), watch = document[MUTATION_OBSERVER];
  watch.told = (node, kind, name) => { changes++; if (kind === 'childList') moves++; else if (name === 'class') renames++; touch(node); };
  const remembered = (map, key) => { if (foundAt !== changes) { foundAt = changes; found.clear(); } return map.get(key); };
  const inPage = el => { for (let p = el.parentNode; p; p = p.parentNode) if (p === document) return true; return false; };
  const element = document.createElement('i');
  const owner = (from, name) => { let p = from; while (p && !Object.prototype.hasOwnProperty.call(p, name)) p = Object.getPrototypeOf(p); return p; };
  const put = (from, name, make) => {
    const p = owner(from, name);
    if (!p) return;
    Object.defineProperty(p, name, { configurable: true, writable: true, enumerable: false, value: make(p[name]) });
  };
  const E = Object.getPrototypeOf(element), List = window.NodeList;
  const html = n => (n.ownerDocument || n) === document;      // XML documents have other rules
  const all = old => function (selector) {
    const groups = html(this) ? compile(String(selector)) : null;
    if (!groups) return strict(old, this, selector);
    const out = new List(), key = this === document ? '*' + selector : null, before = key && remembered(found, key);
    if (before) { for (const el of before) out.push(el); return out; }
    search(this, groups, el => { out.push(el); });
    if (key && out.length < 500 && found.size < 300) found.set(key, [...out]);
    return out;
  };
  const one = old => function (selector) {
    const groups = html(this) ? compile(String(selector)) : null;
    if (!groups) return strict(old, this, selector);
    const key = this === document ? '1' + selector : null, before = key ? remembered(found, key) : undefined;
    if (before !== undefined) return before;
    let out = null;
    search(this, groups, el => { out = el; return true; });
    if (key && found.size < 300) found.set(key, out);
    return out;
  };
  // These lists go along with the page: "while (list.length) list[0].remove()" has to come to an end.
  const Live = element.children.constructor;
  const live = (fill, byClass) => {
    const list = new Live(); let at = -1;
    const fresh = () => { const now = byClass ? moves + renames : moves; if (at !== now) { at = now; list.length = 0; fill(list); } return list; };
    const indexed = k => typeof k === 'string' && k.charCodeAt(0) < 58 && /^\d+$/.test(k);
    return new Proxy(list, {
      get(_, k) { fresh(); return k === 'length' || indexed(k) || k in list ? list[k] : typeof k === 'string' ? list.namedItem(k) ?? undefined : undefined; },
      has(_, k) { fresh(); return k in list; }, ownKeys() { return Reflect.ownKeys(fresh()); }, getOwnPropertyDescriptor(_, k) { return Reflect.getOwnPropertyDescriptor(fresh(), k); },
      set: () => true, deleteProperty: () => true,
    });
  };
  const seen = new Set();
  for (const from of [E, document, Object.getPrototypeOf(document.createDocumentFragment())]) {
    for (const [name, make] of [['querySelectorAll', all], ['querySelector', one],
      ['getElementsByClassName', old => function (names) {
        const words = String(names).split(/\s+/).filter(Boolean);
        if (!html(this) || !words.length) return old.call(this, names);
        const groups = [[{ tag: null, tests: words.map(w => ['class', '~=', w]), child: false }]];
        return live(out => search(this, groups, el => { out.push(el); }), true);
      }],
      ['getElementsByTagName', old => function (name) {
        name = String(name);
        if (!html(this) || !name) return old.call(this, name);
        if (SVG.test(name)) return live(out => { const want = name.toLowerCase(); search(this, [[{ tag: null, tests: [], child: false }]], el => { if (el.localName.toLowerCase() === want) out.push(el); }); });
        const groups = [[{ tag: name === '*' ? null : name.toLowerCase(), tests: [], child: false }]], all = this.nodeType === 1 && this.localName === 'template';
        return live(out => all ? out.push(...old.call(this, name)) : search(this, groups, el => { out.push(el); }));
      }],
      ['getElementById', old => function (id) {
        if (!html(this)) return old.call(this, id);
        id = String(id);
        if (this === document) {
          const el = known.get(id);
          if (el && read(el, 'id') === id && inPage(el)) return el;
          const key = '#' + id, before = remembered(found, key);
          if (before !== undefined) return before;
          const now = byId.call(this, id);
          if (now) { if (known.size > 500) known.clear(); known.set(id, now); } else if (found.size < 300) found.set(key, null);
          return now;
        }
        return byId.call(this, id);
      }]]) {
      const p = owner(from, name);
      if (!p || seen.has(p[name])) continue;
      put(from, name, make);
      seen.add(p[name]);
    }
  }
  function byId(id) {
    const end = this[END];
    for (let n = this[NEXT]; (n = scan(n, end, 'id', '=', id)); n = n[NEXT]) {
      if (n.nodeType === ELEMENT) {         // a template: not what is inside, though linkedom looks there too
        if (read(n, 'id') === id) return n;
        n = n[END];
      } else if (n.ownerElement !== this) return n.ownerElement;
    }
    return null;
  }
  put(E, 'matches', old => function (selector) {
    const groups = html(this) ? compile(String(selector)) : null;
    return groups ? matches(this, groups) : strict(old, this, selector);
  });
  put(E, 'closest', old => function (selector) {
    const groups = html(this) ? compile(String(selector)) : null;
    if (!groups) return strict(old, this, selector);
    for (let el = this; el && el.nodeType === ELEMENT; el = el.parentNode) if (matches(el, groups)) return el;
    return null;
  });
}
/** While parsing, linkedom builds, empties and refills a class list for every element. The attribute will do. */
export function speedUpClasses(document) {
  let p = Object.getPrototypeOf(document.createElement('i'));
  while (p && !Object.getOwnPropertyDescriptor(p, 'className')) p = Object.getPrototypeOf(p);
  const old = Object.getOwnPropertyDescriptor(p, 'className');
  Object.defineProperty(p, 'className', { ...old,
    get() { return this[CLASS_LIST] ? old.get.call(this) : read(this, 'class') ?? ''; },
    set(v) { if (this[CLASS_LIST] || read(this, 'class') !== v) old.set.call(this, v); } });
}

// ------------------------------------------------------------------ element.style
const kebab = k => k === 'cssFloat' ? 'float' : k.startsWith('--') ? k : (/^(webkit|moz|ms)[A-Z]/.test(k) ? '-' : '') + k.replace(/[A-Z]/g, c => '-' + c.toLowerCase());
const names = new Map(), nameOf = k => { let n = names.get(k); if (!n) names.set(k, n = kebab(k)); return n; };
const MARKED = /\s*!\s*important\s*$/i;
/** "a:b;c:url(d;e)" as a Map. */
function rulesIn(text) {
  const out = new Map(), odd = /["'(\\/]/.test(text);
  const add = s => { const i = s.indexOf(':'); if (i > 0) { let k = s.slice(0, i).trim(); const v = s.slice(i + 1).trim(); if (!k.startsWith('--')) k = k.toLowerCase(); if (k && v) { out.delete(k); out.set(k, v); } } };
  if (!odd) { for (const s of text.split(';')) add(s); return out; }
  text = text.replace(/\/\*[^]*?\*\//g, '');
  let from = 0, depth = 0;
  for (let i = 0; i <= text.length; i++) {
    const c = text[i];
    if (c === '"' || c === "'") { while (++i < text.length && text[i] !== c) if (text[i] === '\\') i++; }
    else if (c === '(') depth++; else if (c === ')') depth--;
    else if (c === undefined || c === ';' && depth <= 0) { add(text.slice(from, i)); from = i + 1; }
  }
  return out;
}
/** One side of "margin: 1px 2px" and the like. */
function sideOf(rules, k) {
  const m = /^(margin|padding|inset|border)?-?(top|right|bottom|left)(?:-(width|style|color))?$/.exec(k);
  if (!m || (m[1] === 'border') !== !!m[3]) return '';
  const v = rules.get(m[3] ? 'border-' + m[3] : m[1] || 'inset');
  if (!v) return '';
  const all = v.replace(MARKED, '').match(/[^\s(]+(?:\([^)]*\))?/g) || [], i = ['top', 'right', 'bottom', 'left'].indexOf(m[2]);
  return all[i] ?? (i === 3 ? all[1] : undefined) ?? all[0] ?? '';
}
/** What an element's style attribute says. A change goes to the attribute at once, so whoever watches that learns of it; linkedom's own does not tell. */
class CSSStyleDeclaration {
  #el; #text = ''; #rules = new Map();
  constructor(el) { this.#el = el; }
  #now() { const t = read(this.#el, 'style') ?? ''; if (t !== this.#text) { this.#rules = rulesIn(t); this.#text = t; } return this.#rules; }
  #write() { const t = Array.from(this.#rules, ([k, v]) => k + ':' + v).join(';'); if (t !== this.#text) { this.#text = t; this.#el.setAttribute('style', t); } }
  get cssText() { this.#now(); return this.#text; }
  set cssText(v) { v = String(v ?? ''); if (v !== (read(this.#el, 'style') ?? '')) this.#el.setAttribute('style', v); }
  get length() { return this.#now().size; }
  get parentRule() { return null; }
  item(i) { return [...this.#now().keys()][i] ?? ''; }
  get [Symbol.toStringTag]() { return 'CSSStyleDeclaration'; }
  getPropertyValue(k) { const v = (this.#now().get(k = String(k)) ?? this.#rules.get(k.toLowerCase()) ?? sideOf(this.#rules, k)).replace(MARKED, ''); return v.includes('.') && !k.startsWith('--') ? v.replace(/(^|[\s,(-])\.(?=\d)/g, '$10.') : v; }
  getPropertyPriority(k) { return MARKED.test(this.#now().get(String(k)) ?? '') ? 'important' : ''; }
  setProperty(k, v, mark) {
    const rules = this.#now(); k = String(k); v = v === null || v === undefined ? '' : String(v).trim(); if (!k.startsWith('--')) k = k.toLowerCase();
    if (v) rules.set(k, mark ? v + ' !important' : v); else if (!rules.delete(k)) return;
    this.#write();
  }
  removeProperty(k) { const old = this.getPropertyValue(k); this.setProperty(k, ''); return old; }
  [Symbol.iterator]() { return [...this.#now().keys()][Symbol.iterator](); }
}
const OWN = CSSStyleDeclaration.prototype;
/** known(name): can this property be drawn? */
export function speedUpStyles(window, document, known) {
  let p = Object.getPrototypeOf(document.createElement('i'));
  while (p && !Object.getOwnPropertyDescriptor(p, 'style')) p = Object.getPrototypeOf(p);
  const styles = new WeakMap(), real = new WeakMap();
  const handler = {
    get(proxy, k) {
      const s = proxy;
      if (typeof k === 'symbol') { const v = s[k]; return typeof v === 'function' ? v.bind(s) : v; }
      if (k in OWN) { const v = s[k]; if (typeof v !== 'function' || k === 'constructor') return v; let mine = real.get(s); if (!mine) real.set(s, mine = {}); return mine[k] ||= v.bind(s); }
      return /^\d+$/.test(k) ? s.item(+k) || undefined : s.getPropertyValue(nameOf(k));
    },
    set(s, k, v) { if (k === 'cssText') s.cssText = v; else if (typeof k === 'string' && !(k in OWN)) s.setProperty(nameOf(k), v); return true; },
    has(s, k) { return k in OWN || typeof k === 'string' && known(nameOf(k)); },
    deleteProperty() { return true; },
  };
  const make = el => { let s = styles.get(el); if (!s) styles.set(el, s = new Proxy(new CSSStyleDeclaration(el), handler)); return s; };
  Object.defineProperty(p, 'style', { configurable: true, enumerable: true, get() { return make(this); }, set(v) { make(this).cssText = v; } });
}

// ------------------------------------------------------------------ markup
/** What dom.js wrote for an element, kept on it until something in it changes: [markup, ids of the watched in it]. */
export const WRITTEN = Symbol('written');
export function touch(node) {
  for (let p = node; p; p = p.parentNode || p.host) if (p[WRITTEN]) p[WRITTEN] = null;
}
export const escapeText = s => {
  if (s.indexOf('&') >= 0) s = s.replaceAll('&', '&amp;');
  return s.indexOf('<') >= 0 ? s.replaceAll('<', '&lt;') : s;
};
export const escapeAttribute = s => {
  if (s.indexOf('&') >= 0) s = s.replaceAll('&', '&amp;');
  return s.indexOf('"') >= 0 ? s.replaceAll('"', '&quot;') : s;
};
/** Calls f(name, value) for each attribute. */
export function eachAttribute(el, f) {
  for (let a = el[NEXT]; a.nodeType === ATTRIBUTE; a = a[NEXT]) f(a.name, a.name === 'class' && el[CLASS_LIST] ? el[CLASS_LIST].value : a[VALUE]);
}
/** Calls f(node) for each child. */
export function eachChild(parent, f) {
  let n = parent[NEXT];
  const end = parent[END];
  while (n !== end && n.nodeType === ATTRIBUTE) n = n[NEXT];
  while (n && n !== end) {
    const after = (n.nodeType === ELEMENT ? n[END] : n)[NEXT];
    f(n);
    n = after;
  }
}
export { read as readAttribute };
