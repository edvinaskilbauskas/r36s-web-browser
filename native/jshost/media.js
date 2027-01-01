/*
 * <audio> and new Audio(). sound.py plays; here is what the page sees of it.
 * Videos are not played in the page: page.py makes a link of them that plays full screen.
 */
const TYPES = /^\s*(audio\/(mpeg|mp3|mp4|x-m4a|m4a|aac|aacp|ogg|opus|webm|wav|wave|x-wav|flac|x-flac|x-aiff|aiff)|application\/ogg|video\/(mp4|webm|ogg))\s*(;|$)/i;
export const EVENTS = 'abort canplay canplaythrough durationchange emptied ended loadeddata loadedmetadata loadstart pause play playing progress ratechange seeked seeking stalled suspend timeupdate volumechange waiting'.split(' ');

export function addMedia(G, { only, define, method, send, later, fire, absolute, clock, bytesOf, used, changed }) {
  const states = new WeakMap(), playing = new Map();
  let last = null;              // what played last, for the buttons of the browser's own bar
  let count = 0;
  const audio = only('audio');
  const state = e => { let s = states.get(e); if (!s) states.set(e, s = { n: ++count, load: 0, src: null, paused: true, run: false, at: 0, since: 0, duration: NaN, ready: 0, net: 0, ended: false, volume: 1, muted: null, rate: 1, seeking: false, error: null, waits: [] }); return s; };
  const tell = (e, ...types) => { for (const t of types) fire(e, t, { bubbles: false, cancelable: false }); };
  const oops = (name, m) => new G.DOMException(m, name);
  const settle = (s, why) => { const w = s.waits; s.waits = []; for (const [yes, no] of w) why ? no(why) : yes(); };
  const order = (s, what, more) => { if (s.src) send({ t: 'sound', n: s.n, do: what, ...more }); };
  const isMuted = (e, s) => s.muted ?? e.hasAttribute('muted');
  const loud = (e, s) => order(s, 'volume', { v: isMuted(e, s) ? 0 : s.volume });
  const now = s => { const t = s.run && !s.paused ? s.at + (clock() - s.since) / 1000 * s.rate : s.at; return s.duration >= 0 ? Math.min(t, s.duration) : t; };

  const wanted = e => {
    const own = e.getAttribute('src');
    if (own != null) return own.trim() ? absolute(own.trim()) || '' : '';
    for (const c of e.querySelectorAll('source')) { const src = c.getAttribute('src'), type = c.getAttribute('type'); if (src && (!type || TYPES.test(type))) return absolute(src) || ''; }
    return null;
  };
  /** Has it got a new address? React and others set the attribute, not the property. */
  const look = (e, again) => {
    const s = state(e), src = wanted(e);
    if (src === s.src && !again) return s;
    if (s.src) send({ t: 'sound', n: s.n, do: 'drop' });
    const before = s.src !== null, played = !s.paused;
    Object.assign(s, { load: s.load + 1, src, paused: true, run: false, at: 0, duration: NaN, ready: 0, net: src ? 2 : src === null ? 0 : 3, ended: false, seeking: false, error: null, begun: clock() });
    playing.delete(s.n);
    settle(s, oops('AbortError', 'The play() request was interrupted by a new load request.'));
    changed(e);
    if (before) later(() => tell(e, ...played ? ['emptied', 'pause'] : ['emptied']), 0);
    if (src === null) return s;
    const load = s.load;
    if (!src || !/^(https?|blob|data):/.test(src)) { later(() => { if (s.load === load) fail(e, s); }, 0); return s; }
    playing.set(s.n, new WeakRef(e));
    const m = { t: 'sound', n: s.n, do: 'load', load, look: e.getAttribute('preload') !== 'none' };
    if (/^https?:/.test(src)) m.url = src;
    else { const data = bytesOf(src); if (data === null) { later(() => { if (s.load === load) fail(e, s); }, 0); return s; } m.data = data; }
    send(m);
    loud(e, s);
    if (s.rate !== 1) order(s, 'rate', { v: s.rate });
    later(() => { if (s.load === load) tell(e, 'loadstart'); }, 0);
    if (e.hasAttribute('autoplay') && used()) later(() => { if (s.load === load && s.paused) e.play().catch(() => {}); }, 0);
    return s;
  };
  const fail = (e, s) => {
    const why = 'The sound cannot be loaded or is of an unknown kind.';
    s.error = { code: 4, message: why, MEDIA_ERR_ABORTED: 1, MEDIA_ERR_NETWORK: 2, MEDIA_ERR_DECODE: 3, MEDIA_ERR_SRC_NOT_SUPPORTED: 4 };
    s.net = 3; s.run = false; s.paused = true;
    held.delete(e); changed(e);
    settle(s, oops('NotSupportedError', why));
    tell(e, 'error');
  };
  const held = new Set();       // what plays stays, even if the page forgets it

  const ranges = s => { const has = s.ready > 0 && s.duration > 0 && s.duration < Infinity, one = v => i => { if (!has || i !== 0) throw oops('IndexSizeError', 'No such range'); return v; }; return { length: has ? 1 : 0, start: one(0), end: one(s.duration) }; };
  const get = (name, f, set) => define(audio, name, { get() { return f(look(this), this); }, set: set ? function (v) { set(state(this), this, v); } : () => {} });
  define(audio, 'src', { get() { const v = this.getAttribute('src'); return v ? absolute(v) ?? v : ''; }, set(v) { this.setAttribute('src', v); look(this, true); } });
  get('currentSrc', s => s.src || '');
  get('paused', s => s.paused); get('ended', s => s.ended); get('duration', s => s.duration); get('readyState', s => s.ready); get('networkState', s => s.net);
  get('seeking', s => s.seeking); get('error', s => s.error);
  for (const k of ['buffered', 'seekable', 'played']) get(k, ranges);
  get('currentTime', now, (s, e, v) => {
    v = +v; if (!Number.isFinite(v)) throw new TypeError('currentTime is not a finite number');
    look(e);
    s.at = Math.max(0, s.duration >= 0 ? Math.min(v, s.duration) : v); s.since = clock(); s.run = false; s.ended = false;
    if (!s.src) return;
    s.seeking = true; order(s, 'seek', { at: s.at }); later(() => { if (s.seeking) tell(e, 'seeking'); }, 0);
  });
  get('volume', s => s.volume, (s, e, v) => { v = +v; if (!(v >= 0 && v <= 1)) throw oops('IndexSizeError', 'The volume is not between 0 and 1'); if (v === s.volume) return; s.volume = v; loud(e, s); later(() => tell(e, 'volumechange'), 0); });
  get('muted', (s, e) => isMuted(e, s), (s, e, v) => { if (!!v === isMuted(e, s)) return; s.muted = !!v; loud(e, s); later(() => tell(e, 'volumechange'), 0); });
  get('playbackRate', s => s.rate, (s, e, v) => { v = Math.max(0.5, Math.min(2, +v || 1)); if (v === s.rate) return; s.at = now(s); s.since = clock(); s.rate = v; order(s, 'rate', { v }); later(() => tell(e, 'ratechange'), 0); });
  for (const k of ['loop', 'autoplay', 'controls']) define(audio, k, { get() { return this.hasAttribute(k); }, set(v) { this.toggleAttribute(k, !!v); } });
  for (const [k, d] of [['preload', 'metadata'], ['crossOrigin', null]]) define(audio, k, { get() { return this.getAttribute(k) ?? d; }, set(v) { if (v == null) this.removeAttribute(k); else this.setAttribute(k, v); } });
  get('defaultMuted', (s, e) => e.hasAttribute('muted'), (s, e, v) => e.toggleAttribute('muted', !!v));
  method(audio, 'canPlayType', t => TYPES.test(t) ? /codecs/i.test(t) ? 'probably' : 'maybe' : '');
  // Many write a.src = ...; a.load(). It is being loaded then, and once is enough.
  method(audio, 'load', function () { const s = state(this); look(this, !(s.src && s.ready === 0 && s.paused && !s.error && !s.at && clock() - s.begun < 100)); });
  method(audio, 'play', function () {
    const s = look(this);
    if (!s.src || s.error) return Promise.reject(oops('NotSupportedError', 'There is nothing to play.'));
    if (!used()) return Promise.reject(oops('NotAllowedError', 'play() needs a press of a button first.'));
    if (!s.paused && s.run) return Promise.resolve();
    const done = new Promise((yes, no) => s.waits.push([yes, no]));
    if (s.paused) {
      if (s.ended) { s.ended = false; s.at = 0; }
      s.paused = false; held.add(this); changed(this); last = this;
      order(s, 'play');
      later(() => tell(this, 'play'), 0);
    }
    return done;
  });
  method(audio, 'pause', function () {
    const s = look(this);
    if (s.paused) return;
    s.at = now(s); s.paused = true; s.run = false; held.delete(this); changed(this);
    order(s, 'pause');
    settle(s, oops('AbortError', 'The play() request was interrupted by a call to pause().'));
    later(() => tell(this, 'timeupdate', 'pause'), 0);
  });
  method(audio, 'fastSeek', function (t) { this.currentTime = t; });

  // navigator.mediaSession: what the page says is playing, and its own buttons for the next and the previous one.
  const acts = new Map(), plain = v => String(v ?? '').slice(0, 300);
  let about = null, told = '', soon = false;
  const report = () => {
    if (soon) return;
    soon = true;
    later(() => {
      soon = false;
      const m = { t: 'media', title: plain(about && about.title), by: plain(about && about.artist), next: acts.has('nexttrack'), previous: acts.has('previoustrack') }, all = JSON.stringify(m);
      if (all !== told) { told = all; send(m); }
    }, 0);
  };
  const session = {
    playbackState: 'none', get metadata() { return about; }, set metadata(v) { about = v; report(); },
    setActionHandler(what, f) { if (typeof f === 'function') acts.set(String(what), f); else acts.delete(String(what)); report(); }, setPositionState() {}, setMicrophoneActive() {}, setCameraActive() {},
  };
  const act = (what, more) => { const f = acts.get(what); if (!f) return false; try { f({ action: what, ...more }); } catch {} return true; };

  return {
    look, session,
    /** The reader pressed a button of the browser's own. */
    control(what) {
      if (what === 'pause') { act('pause'); for (const e of [...held]) e.pause(); }
      else if (what === 'next' || what === 'previous') act(what + 'track');
      else if (what === 'play' && !held.size) {
        const start = () => { if (!held.size && last) last.play().catch(() => {}); };
        if (act('play')) later(start, 300); else start();
      }
    },
    press(e) { if (e.paused) e.play().catch(() => {}); else e.pause(); },
    /** What stands on the button for <audio controls>. */
    label(e) {
      const s = state(e), d = s.duration;
      return (s.error ? 'Cannot be played' : s.paused ? '\u25b6 Play' : 'Pause') + (d > 0 && d < Infinity ? ` (${Math.floor(d / 60)}:${String(Math.floor(d % 60)).padStart(2, '0')})` : '');
    },
    hear(m) {
      const ref = playing.get(m.n), e = ref && ref.deref();
      if (!e) { if (ref) { playing.delete(m.n); send({ t: 'sound', n: m.n, do: 'drop' }); } return; }
      const s = state(e);
      if (m.load !== s.load) return;
      const at = () => { if (!s.seeking) { s.at = m.at; s.since = clock(); } };
      if (m.what === 'meta') { s.duration = m.length ?? Infinity; s.ready = 4; s.net = 1; changed(e); tell(e, 'durationchange', 'loadedmetadata', 'loadeddata', 'progress', 'canplay', 'canplaythrough'); }
      else if (m.what === 'playing') { if (s.paused) return; at(); s.run = true; settle(s); tell(e, 'playing', 'timeupdate'); }
      else if (m.what === 'time') { if (s.paused) return; at(); tell(e, 'timeupdate'); }
      else if (m.what === 'waiting') { if (s.paused) return; s.at = now(s); s.run = false; tell(e, 'waiting'); }
      else if (m.what === 'seeked') { if (Math.abs(m.at - s.at) > 0.01 && s.duration > 0 && m.at < s.duration) return; s.seeking = false; tell(e, 'timeupdate', 'seeked'); }
      else if (m.what === 'paused') { if (s.paused) return; s.at = now(s); s.paused = true; s.run = false; held.delete(e); changed(e); settle(s, oops('AbortError', 'Paused by the browser.')); tell(e, 'pause'); }
      else if (m.what === 'ended') {
        if (s.paused) return;
        s.run = false;
        if (e.hasAttribute('loop')) { s.at = 0; order(s, 'play'); return; }
        s.at = s.duration < Infinity ? s.duration : s.at; s.ended = s.paused = true; held.delete(e); changed(e);
        tell(e, 'timeupdate', 'pause', 'ended');
      }
      else if (m.what === 'error') fail(e, s);
    },
  };
}
