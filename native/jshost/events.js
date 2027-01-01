/*
 * Events as the DOM standard has them: first down from the window to the element (capture), then back up (bubbling),
 * through web components, with currentTarget, and with what each kind of event carries.
 */
const { Object, Map, WeakMap, Symbol, String, Number, TypeError, Math } = globalThis;

const S = Symbol('event');
const PHASES = { NONE: 0, CAPTURING_PHASE: 1, AT_TARGET: 2, BUBBLING_PHASE: 3 };
/** What the kinds of events have beyond Event: name, what it builds on, and the values before anything is set. */
const KEYS = { ctrlKey: false, shiftKey: false, altKey: false, metaKey: false };
const KINDS = [
  ['CustomEvent', 'Event', { detail: null }],
  ['UIEvent', 'Event', { view: null, detail: 0, which: 0, sourceCapabilities: null }],
  ['FocusEvent', 'UIEvent', { relatedTarget: null }],
  ['MouseEvent', 'UIEvent', { screenX: 0, screenY: 0, clientX: 0, clientY: 0, movementX: 0, movementY: 0, button: 0, buttons: 0, relatedTarget: null, ...KEYS }],
  ['PointerEvent', 'MouseEvent', { pointerId: 0, width: 1, height: 1, pressure: 0, tangentialPressure: 0, tiltX: 0, tiltY: 0, twist: 0, pointerType: '', isPrimary: false }],
  ['WheelEvent', 'MouseEvent', { deltaX: 0, deltaY: 0, deltaZ: 0, deltaMode: 0 }],
  ['DragEvent', 'MouseEvent', { dataTransfer: null }],
  ['KeyboardEvent', 'UIEvent', { key: '', code: '', location: 0, repeat: false, isComposing: false, charCode: 0, keyCode: 0, ...KEYS }],
  ['InputEvent', 'UIEvent', { data: null, inputType: '', isComposing: false, dataTransfer: null }],
  ['CompositionEvent', 'UIEvent', { data: '' }],
  ['TouchEvent', 'UIEvent', { touches: [], targetTouches: [], changedTouches: [], ...KEYS }],
  ['SubmitEvent', 'Event', { submitter: null }],
  ['ErrorEvent', 'Event', { message: '', filename: '', lineno: 0, colno: 0, error: null }],
  ['CloseEvent', 'Event', { code: 0, reason: '', wasClean: false }],
  ['PopStateEvent', 'Event', { state: null }],
  ['HashChangeEvent', 'Event', { oldURL: '', newURL: '' }],
  ['MessageEvent', 'Event', { data: null, origin: '', lastEventId: '', source: null, ports: [] }],
  ['ProgressEvent', 'Event', { lengthComputable: false, loaded: 0, total: 0 }],
  ['StorageEvent', 'Event', { key: null, oldValue: null, newValue: null, url: '', storageArea: null }],
  ['TransitionEvent', 'Event', { propertyName: '', elapsedTime: 0, pseudoElement: '' }],
  ['AnimationEvent', 'Event', { animationName: '', elapsedTime: 0, pseudoElement: '' }],
  ['PromiseRejectionEvent', 'Event', { promise: undefined, reason: undefined }],
];
const NAMES = { event: 'Event', events: 'Event', htmlevents: 'Event', svgevents: 'Event', uievents: 'UIEvent', mouseevents: 'MouseEvent', keyevents: 'KeyboardEvent' };

/** guard(f, self, ...): calls a script's function and reports what it throws. until: see dom.js. rootOf(element): its component's inside.
 *  ready(node, type): a node on the way of an event of this type. */
export function addEvents(G, document, { guard, until, rootOf, ready, scrolled }) {
  const put = (o, name, value) => Object.defineProperty(o, name, { configurable: true, writable: true, value });
  class Event {
    constructor(type, o) {
      if (!arguments.length) throw new TypeError("Failed to construct 'Event': 1 argument required, but only 0 present.");
      Object.defineProperty(this, S, { value: { type: String(type), bubbles: !!(o && o.bubbles), cancelable: !!(o && o.cancelable), composed: !!(o && o.composed),
        target: null, current: null, phase: 0, path: null, stop: 0, prevented: false, passive: false, time: G.performance.now() } });
    }
    get type() { return this[S].type; }
    get bubbles() { return this[S].bubbles; }
    get cancelable() { return this[S].cancelable; }
    get composed() { return this[S].composed; }
    get target() { return this[S].target; }
    get srcElement() { return this[S].target; }
    get currentTarget() { return this[S].current; }
    get eventPhase() { return this[S].phase; }
    get timeStamp() { return this[S].time; }
    get defaultPrevented() { return this[S].prevented; }
    get returnValue() { return !this[S].prevented; }
    set returnValue(v) { if (!v) this.preventDefault(); }
    get cancelBubble() { return this[S].stop > 0; }
    set cancelBubble(v) { if (v) this.stopPropagation(); }
    preventDefault() { const s = this[S]; if (s.cancelable && !s.passive) s.prevented = true; }
    stopPropagation() { this[S].stop ||= 1; }
    stopImmediatePropagation() { this[S].stop = 2; }
    composedPath() { const { path } = this[S]; return path ? path.map(x => x[0]) : []; }
    initEvent(type, bubbles = false, cancelable = false) { const s = this[S]; if (s.path) return; s.type = String(type); s.bubbles = !!bubbles; s.cancelable = !!cancelable; s.prevented = false; s.stop = 0; }
  }
  Object.assign(Event, PHASES); Object.assign(Event.prototype, PHASES);
  const made = { Event };
  for (const [name, base, fields] of KINDS) {
    const names = Object.keys(fields);
    const C = { [name]: class extends made[base] {
      constructor(type, o) {
        super(type, o);
        if (o) for (const k of names) if (o[k] !== undefined) put(this, k, o[k]);
      }
    } }[name];
    for (const k of names) Object.defineProperty(C.prototype, k, { configurable: true, enumerable: true, writable: true, value: fields[k] });
    put(G, name, made[name] = C);
  }
  put(G, 'Event', Event);
  // What follows from other fields. Setting one makes it the event's own.
  const from = (C, name, get) => Object.defineProperty(C.prototype, name, { configurable: true, enumerable: true, get, set(v) { Object.defineProperty(this, name, { configurable: true, enumerable: true, writable: true, value: v }); } });
  const { MouseEvent, KeyboardEvent, UIEvent, CustomEvent } = made;
  for (const [name, get] of Object.entries({ x() { return this.clientX; }, y() { return this.clientY; }, pageX() { return this.clientX; }, pageY() { return this.clientY + scrolled(); }, which() { return this.button + 1; },
    offsetX() { const t = this.target; return t && t.getBoundingClientRect ? Math.round(this.clientX - t.getBoundingClientRect().left) : this.clientX; },
    offsetY() { const t = this.target; return t && t.getBoundingClientRect ? Math.round(this.clientY - t.getBoundingClientRect().top) : this.clientY; } })) from(MouseEvent, name, get);
  from(KeyboardEvent, 'which', function () { return this.keyCode || this.charCode; });
  const held = function (k) { return !!this[{ Control: 'ctrlKey', Shift: 'shiftKey', Alt: 'altKey', Meta: 'metaKey' }[k]]; };
  put(MouseEvent.prototype, 'getModifierState', held); put(KeyboardEvent.prototype, 'getModifierState', held);
  Object.assign(KeyboardEvent, { DOM_KEY_LOCATION_STANDARD: 0, DOM_KEY_LOCATION_LEFT: 1, DOM_KEY_LOCATION_RIGHT: 2, DOM_KEY_LOCATION_NUMPAD: 3 });
  put(made.InputEvent.prototype, 'getTargetRanges', () => []);
  const start = (C, name, fields) => put(C.prototype, name, function (type, bubbles, cancelable, ...rest) { this.initEvent(type, bubbles, cancelable); fields.forEach((k, i) => { if (rest[i] !== undefined) put(this, k, rest[i]); }); });
  start(CustomEvent, 'initCustomEvent', ['detail']); start(UIEvent, 'initUIEvent', ['view', 'detail']);
  start(MouseEvent, 'initMouseEvent', ['view', 'detail', 'screenX', 'screenY', 'clientX', 'clientY', 'ctrlKey', 'altKey', 'shiftKey', 'metaKey', 'button', 'relatedTarget']);
  start(KeyboardEvent, 'initKeyboardEvent', ['view', 'key', 'location', 'ctrlKey', 'altKey', 'shiftKey', 'metaKey']);
  put(made.MessageEvent.prototype, 'initMessageEvent', function (type, b, c, data, origin) { this.initEvent(type, b, c); put(this, 'data', data); put(this, 'origin', origin); });
  put(document, 'createEvent', name => {
    const key = String(name).toLowerCase(), C = made[NAMES[key]] || Object.values(made).find(C => C.name.toLowerCase() === key);
    if (!C) throw new G.DOMException('No such kind of event: ' + name, 'NotSupportedError');
    return new C('');
  });

  // ---------------------------------------------------------------- who listens
  const all = new WeakMap();        // target -> Map(type -> [{ f, capture, once, passive, gone }])
  const captures = o => typeof o === 'object' && o ? !!o.capture : !!o;
  function add(target, type, f, o) {
    if (f === null || f === undefined || typeof f !== 'function' && typeof f !== 'object') return;
    const capture = captures(o);
    type = String(type);
    let types = all.get(target);
    if (!types) all.set(target, types = new Map());
    const list = types.get(type);
    if (list && list.some(x => x.f === f && x.capture === capture)) return;
    if (!until(o, () => remove(target, type, f, capture))) return;
    const x = { f, capture, once: !!(o && o.once), passive: !!(o && o.passive), gone: false };
    if (list) list.push(x); else types.set(type, [x]);
  }
  function remove(target, type, f, o) {
    const types = all.get(target), list = types && types.get(type = String(type)), capture = captures(o);
    if (!list) return;
    const i = list.findIndex(x => x.f === f && x.capture === capture);
    if (i < 0) return;
    list[i].gone = true;
    if (list.length > 1) list.splice(i, 1); else types.delete(type);
  }
  function call(ev, s, on, seen, capture, phase) {
    const types = all.get(on), list = types && types.get(s.type);
    if (!list) return;
    s.target = seen; s.current = on; s.phase = phase;
    for (const x of [...list]) {
      if (x.gone || x.capture !== capture) continue;
      if (x.once) remove(on, s.type, x.f, capture);
      s.passive = x.passive;
      guard(x.f, on, ev);
      s.passive = false;
      if (s.stop > 1) break;
    }
  }

  /** The way from the target up to the window: [[node, who the target is for those there], ...] */
  function way(target, s) {
    const path = [];
    if (!target.nodeType) return [[target, target]];
    const root = target.getRootNode ? target.getRootNode() : null;
    let seen = target;
    for (let n = target; n;) {
      path.push([n, seen]);
      if (n.nodeType === 11 && n.host) {
        if (n === root && !s.composed) break;       // stays inside of the component
        const inside = seen.getRootNode ? seen.getRootNode() === n : false;
        n = n.host; if (inside) seen = n;
        continue;
      }
      const up = n.parentNode, shadow = up && up.nodeType === 1 ? rootOf(up) : null;
      if (shadow) {       // shown at a <slot> of the component: what is around that one learns of it too
        const name = n.getAttribute && n.getAttribute('slot') || '';
        const slot = [...shadow.querySelectorAll('slot')].find(x => (x.getAttribute('name') || '') === name);
        if (slot) { n = slot; continue; }
      }
      if (n === document && s.type !== 'load') path.push([G, seen]);
      n = up;
    }
    return path;
  }
  /** Returns false if someone prevented what would come next. */
  function dispatch(target, ev) {
    const s = ev && ev[S];
    if (!s) throw new TypeError("Failed to execute 'dispatchEvent': parameter 1 is not of type 'Event'.");
    if (s.path) throw new G.DOMException('The event is already being dispatched.', 'InvalidStateError');
    const path = s.path = target === G ? [[G, s.type === 'load' ? document : G]] : way(target, s), before = G.event;
    for (const [n] of path) ready(n, s.type);
    G.event = ev;
    for (let i = path.length - 1; i >= 0 && !s.stop; i--) { const [n, seen] = path[i]; call(ev, s, n, seen, true, n === seen ? 2 : 1); }
    for (let i = 0; i < path.length && !s.stop; i++) {
      const [n, seen] = path[i];
      if (i && !s.bubbles && n !== seen) continue;
      const phase = !i || n === seen ? 2 : 3, own = n === G && s.type !== 'error' && G['on' + s.type];
      call(ev, s, n, seen, false, phase);
      if (typeof own === 'function' && s.stop < 2) { s.target = seen; s.current = G; s.phase = phase; if (guard(own, G, ev) === false) ev.preventDefault(); }
    }
    G.event = before;
    s.target = path[path.length - 1][1]; s.current = null; s.phase = 0; s.path = null; s.stop = 0;
    return !s.prevented;
  }
  return { add, remove, dispatch };
}
