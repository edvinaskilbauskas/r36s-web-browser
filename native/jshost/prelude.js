/* QuickJS has no Intl. Enough of it (English only) for pages that just format things. */
if (typeof Intl === 'undefined') {
  const group = (n, o = {}) => {
    n = Number(n);
    if (o.style === 'percent') return group(n * 100, { maximumFractionDigits: o.maximumFractionDigits ?? 0 }) + '%';
    if (!isFinite(n)) return String(n);
    const max = o.maximumFractionDigits ?? Math.max(o.minimumFractionDigits ?? 0, o.style === 'currency' ? 2 : 3);
    const min = o.minimumFractionDigits ?? (o.style === 'currency' ? 2 : 0);
    let [i, f = ''] = Math.abs(n).toFixed(Math.min(max, 20)).split('.');
    while (f.length > min && f.endsWith('0')) f = f.slice(0, -1);
    if (o.useGrouping !== false) i = i.replace(/\B(?=(\d{3})+$)/g, ',');
    const money = o.style === 'currency' ? ({ USD: '$', EUR: '\u20ac', GBP: '\u00a3', JPY: '\u00a5' }[o.currency] ?? o.currency + ' ') : '';
    return (n < 0 ? '-' : '') + money + i + (f ? '.' + f : '');
  };
  const MONTHS = 'January February March April May June July August September October November December'.split(' ');
  const DAYS = 'Sunday Monday Tuesday Wednesday Thursday Friday Saturday'.split(' ');
  const two = n => String(n).padStart(2, '0');
  const date = (d, o = {}) => {
    d = new Date(d ?? Date.now());
    if (isNaN(d)) throw new RangeError('Invalid time value');
    const get = k => o.timeZone === 'UTC' ? d['getUTC' + k]() : d['get' + k]();
    if (!Object.keys(o).some(k => /^(weekday|year|month|day|hour|minute|second|dateStyle|timeStyle)$/.test(k))) o = { ...o, year: 'numeric', month: 'numeric', day: 'numeric' };
    if (o.dateStyle) o = { ...o, year: 'numeric', day: 'numeric', month: o.dateStyle === 'short' ? 'numeric' : o.dateStyle === 'medium' ? 'short' : 'long' };
    if (o.timeStyle) o = { ...o, hour: 'numeric', minute: '2-digit' };
    const m = get('Month'), name = o.month === 'long' ? MONTHS[m] : o.month === 'short' ? MONTHS[m].slice(0, 3) : null;
    const day = o.day && (o.day === '2-digit' ? two(get('Date')) : String(get('Date')));
    const year = o.year && (o.year === '2-digit' ? two(get('FullYear') % 100) : String(get('FullYear')));
    const out = [];
    if (o.weekday) out.push(o.weekday === 'long' ? DAYS[get('Day')] : DAYS[get('Day')].slice(0, 3));
    if (name) out.push([name, day].filter(Boolean).join(' ')), year && out.push(year);
    else { const s = [o.month && (o.month === '2-digit' ? two(m + 1) : m + 1), day, year].filter(Boolean).join('/'); if (s) out.push(s); }
    if (o.hour || o.minute) { const h = get('Hours'), h24 = o.hour12 === false;
      out.push((h24 ? two(h) : h % 12 || 12) + ':' + two(get('Minutes')) + (o.second ? ':' + two(get('Seconds')) : '') + (h24 ? '' : h < 12 ? ' AM' : ' PM')); }
    return out.join(', ');
  };
  const kind = (format, more = {}) => {
    const F = function (l, o) { if (!(this instanceof F)) return new F(l, o); this.o = o || {}; this.format = v => format(v, this.o); };
    F.prototype.resolvedOptions = function () { return { locale: 'en-US', timeZone: 'UTC', numberingSystem: 'latn', calendar: 'gregory', ...this.o }; };
    F.prototype.formatToParts = function (v) { return [{ type: 'literal', value: this.format(v) }]; };
    F.supportedLocalesOf = () => ['en-US'];
    Object.assign(F.prototype, more);
    return F;
  };
  globalThis.Intl = {
    NumberFormat: kind(group), DateTimeFormat: kind(date),
    Collator: kind(String, { compare: (a, b) => (a = String(a), b = String(b), a.toLowerCase() < b.toLowerCase() ? -1 : a.toLowerCase() > b.toLowerCase() ? 1 : a < b ? -1 : a > b ? 1 : 0) }),
    PluralRules: kind(String, { select: n => Number(n) === 1 ? 'one' : 'other' }),
    ListFormat: kind(l => { l = [...l]; return l.length < 2 ? l.join('') : l.slice(0, -1).join(', ') + ' and ' + l.at(-1); }),
    RelativeTimeFormat: function () { this.format = (n, u) => { u = String(u).replace(/s$/, ''); const a = Math.abs(n); return n < 0 ? `${a} ${u}${a === 1 ? '' : 's'} ago` : `in ${a} ${u}${a === 1 ? '' : 's'}`; }; },
    getCanonicalLocales: l => [].concat(l || []), supportedValuesOf: () => [],
  };
  Number.prototype.toLocaleString = function (_, o) { return group(this, o); };
  Date.prototype.toLocaleDateString = function (_, o) { return date(this, o); };
  Date.prototype.toLocaleTimeString = function (_, o) { return date(this, { hour: 'numeric', minute: '2-digit', second: '2-digit', ...o }); };
  Date.prototype.toLocaleString = function (_, o) { return date(this, o || { year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' }); };
}
