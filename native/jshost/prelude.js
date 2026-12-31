/*
 * QuickJS has no Intl. This is enough of it for dates, numbers and sorting to look right in a dozen
 * languages; others get English. Frameworks compare what a script writes with what the server wrote,
 * and start the page over if it differs, so the details matter.
 */
if (typeof Intl === 'undefined') {
  const words = s => s.split(' ');
  const NB = '\u00a0', NNB = '\u202f';
  // months, short months, days from Sunday, short days, patterns (day month year, month year, day month; with a name, then numbers; D and P have two digits), group and decimal sign, 12 hours, where money goes
  const L = {
    en: { M: words('January February March April May June July August September October November December'), m: words('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'),
      D: words('Sunday Monday Tuesday Wednesday Thursday Friday Saturday'), d: words('Sun Mon Tue Wed Thu Fri Sat'), pat: ["M d, y", "M y", "M d", "m/d/y", "m/y", "m/d"], g: ',', p: '.', h12: true, money: '$n', at: ' at ', and: ', and ', or: ', or ' },
    de: { M: words('Januar Februar März April Mai Juni Juli August September Oktober November Dezember'), m: words('Jan. Feb. März Apr. Mai Juni Juli Aug. Sept. Okt. Nov. Dez.'),
      D: words('Sonntag Montag Dienstag Mittwoch Donnerstag Freitag Samstag'), d: words('So Mo Di Mi Do Fr Sa'), pat: ["d. M y", "M y", "d. M", "d.m.y", "m/y", "d.m."], g: '.', p: ',', at: ' um ', and: ' und ', or: ' oder ' },
    fr: { M: words('janvier février mars avril mai juin juillet août septembre octobre novembre décembre'), m: words('janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.'),
      D: words('dimanche lundi mardi mercredi jeudi vendredi samedi'), d: words('dim. lun. mar. mer. jeu. ven. sam.'), pat: ["d M y", "M y", "d M", "D/P/y", "P/y", "D/P"], g: NNB, p: ',', w: ' ', at: ' à ', and: ' et ', or: ' ou ' },
    es: { M: words('enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'), m: words('ene feb mar abr may jun jul ago sept oct nov dic'),
      D: words('domingo lunes martes miércoles jueves viernes sábado'), d: words('dom lun mar mié jue vie sáb'), pat: ["d 'de' M 'de' y", "M 'de' y", "d 'de' M", "d/m/y", "m/y", "d/m"], g: '.', p: ',', four: true, and: ' y ', or: ' o ' },
    it: { M: words('gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre'), m: words('gen feb mar apr mag giu lug ago set ott nov dic'),
      D: words('domenica lunedì martedì mercoledì giovedì venerdì sabato'), d: words('dom lun mar mer gio ven sab'), pat: ["d M y", "M y", "d M", "D/P/y", "P/y", "D/P"], g: '.', p: ',', four: true, w: ' ', and: ' e ', or: ' o ' },
    nl: { M: words('januari februari maart april mei juni juli augustus september oktober november december'), m: words('jan feb mrt apr mei jun jul aug sep okt nov dec'),
      D: words('zondag maandag dinsdag woensdag donderdag vrijdag zaterdag'), d: words('zo ma di wo do vr za'), pat: ["d M y", "M y", "d M", "d-m-y", "m-y", "d-m"], g: '.', p: ',', w: ' ', money: '$ n', at: ' om ', and: ' en ', or: ' of ' },
    pl: { M: words('stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia'), m: words('sty lut mar kwi maj cze lip sie wrz paź lis gru'),
      D: words('niedziela poniedziałek wtorek środa czwartek piątek sobota'), d: words('niedz. pon. wt. śr. czw. pt. sob.'), pat: ["d M y", "M y", "d M", "d.P.y", "P.y", "d.P"], g: NB, p: ',', four: true, and: ' i ', or: ' lub ' },
    pt: { M: words('janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro'), m: words('jan. fev. mar. abr. mai. jun. jul. ago. set. out. nov. dez.'),
      D: words('domingo segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado'), d: words('dom. seg. ter. qua. qui. sex. sáb.'), pat: ["d 'de' M 'de' y", "M 'de' y", "d 'de' M", "D/P/y", "P/y", "D/P"], g: '.', p: ',', money: '$ n', at: ' às ', and: ' e ', or: ' ou ' },
    lt: { M: words('sausio vasario kovo balandžio gegužės birželio liepos rugpjūčio rugsėjo spalio lapkričio gruodžio'), m: words('saus. vas. kov. bal. geg. birž. liep. rugp. rugs. spal. lapkr. gruod.'),
      D: words('sekmadienis pirmadienis antradienis trečiadienis ketvirtadienis penktadienis šeštadienis'), d: words('sk pr an tr kt pn št'), pat: ["y 'm.' M d 'd.'", "y 'm.' M", "M d 'd.'", "y-P-D", "y-P", "P-D"], g: NB, p: ',', first: true, and: ' ir ', or: ' ar ' },
    ru: { M: words('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'), m: words('янв. февр. мар. апр. мая июн. июл. авг. сент. окт. нояб. дек.'),
      D: words('воскресенье понедельник вторник среда четверг пятница суббота'), d: words('вс пн вт ср чт пт сб'), pat: ["d M y 'г.'", "M y 'г.'", "d M", "D.P.y", "P.y", "D.P"], g: NB, p: ',', at: ' в ', and: ' и ', or: ' или ' },
    sv: { M: words('januari februari mars april maj juni juli augusti september oktober november december'), m: words('jan. feb. mars apr. maj juni juli aug. sep. okt. nov. dec.'),
      D: words('söndag måndag tisdag onsdag torsdag fredag lördag'), d: words('sön mån tis ons tors fre lör'), pat: ["d M y", "M y", "d M", "y-P-D", "y-P", "d/m"], g: NB, p: ',', w: ' ', at: ' kl. ', and: ' och ', or: ' eller ' },
    ja: { M: [...Array(12)].map((_, i) => i + 1 + '月'), m: [...Array(12)].map((_, i) => i + 1 + '月'), D: words('日曜日 月曜日 火曜日 水曜日 木曜日 金曜日 土曜日'), d: words('日 月 火 水 木 金 土'),
      pat: ["y'年'Md'日'", "y'年'M", "Md'日'", "y/m/d", "y/m", "m/d"], g: ',', p: '.', money: '$n', and: '、', or: 'または' },
  };
  L.zh = { ...L.ja, D: words('星期日 星期一 星期二 星期三 星期四 星期五 星期六'), d: words('周日 周一 周二 周三 周四 周五 周六'), and: '和', or: '或' };
  const british = ["d M y","M y","d M","D/P/y","P/y","D/P"], iso = ["M d, y", "M y", "M d", "y-P-D", "y-P", "P-D"];
  const REGION = { 'en-GB': { pat: british, h12: false, us: 'US$', and: ' and ', or: ' or ' }, 'en-AU': { pat: british, w: ' ', and: ' and ', or: ' or ' }, 'en-IE': { pat: british, h12: false, w: ' ' }, 'en-CA': { pat: iso }, 'en-US': { month3: 1 },
    'pt-PT': { money: '' }, 'es-MX': { g: ',', p: '.', money: '$n', four: false }, 'es-US': { g: ',', p: '.', money: '$n', four: false }, 'de-CH': { g: '’', p: '.', money: '$ n' }, 'de-AT': { money: '$ n' }, 'fr-CA': { g: NB } };
  // Months standing alone, and short dates that aren't the long one with a shorter name.
  L.lt.S = words('sausis vasaris kovas balandis gegužė birželis liepa rugpjūtis rugsėjis spalis lapkritis gruodis'); L.pl.S = words('styczeń luty marzec kwiecień maj czerwiec lipiec sierpień wrzesień październik listopad grudzień');
  L.ru.S = words('январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь');
  L.es.short = ["d M y", "M y", "d M"]; L.lt.short = ["y-P-D", "y-P", "P-D"]; L.ja.medium = "y/P/D"; L.de.medium = "D.P.y"; L.zh.pat = L.ja.pat;
  const known = new Map();
  const canonical = l => String(l).replace(/_/g, '-').split('-').map((p, i) => i === 0 ? p.toLowerCase() : p.length === 2 ? p.toUpperCase() : p.length === 4 ? p[0].toUpperCase() + p.slice(1).toLowerCase() : p).join('-');
  const pick = l => {
    for (let one of [].concat(l ?? 'en-US')) {
      one = canonical(one);
      let got = known.get(one);
      if (got) return got;
      const base = one.replace(/-u-.*$/, ''), language = base.split('-')[0];
      if (L[language]) { known.set(one, got = { ...L[language], ...REGION[base], name: base, language }); return got; }
    }
    return pick('en-US');
  };

  // ---- time zones: minutes from UTC, and how summer time goes: E(urope), U(SA), A(ustralia), Z (New Zealand)
  const ZONES = { UTC: [0], 'Etc/UTC': [0], GMT: [0], 'Europe/Vilnius': [120, 'E'], 'Europe/London': [0, 'E'], 'Europe/Dublin': [0, 'E'], 'Europe/Lisbon': [0, 'E'], 'Atlantic/Reykjavik': [0],
    'America/New_York': [-300, 'U'], 'America/Toronto': [-300, 'U'], 'America/Detroit': [-300, 'U'], 'America/Chicago': [-360, 'U'], 'America/Denver': [-420, 'U'], 'America/Phoenix': [-420], 'America/Los_Angeles': [-480, 'U'], 'America/Vancouver': [-480, 'U'], 'America/Anchorage': [-540, 'U'], 'Pacific/Honolulu': [-600],
    'America/Halifax': [-240, 'U'], 'America/Sao_Paulo': [-180], 'America/Argentina/Buenos_Aires': [-180], 'America/Bogota': [-300], 'America/Mexico_City': [-360], 'Europe/Istanbul': [180], 'Europe/Moscow': [180], 'Asia/Riyadh': [180], 'Africa/Nairobi': [180], 'Africa/Johannesburg': [120], 'Africa/Lagos': [60], 'Africa/Cairo': [120],
    'Asia/Dubai': [240], 'Asia/Karachi': [300], 'Asia/Kolkata': [330], 'Asia/Calcutta': [330], 'Asia/Dhaka': [360], 'Asia/Bangkok': [420], 'Asia/Jakarta': [420], 'Asia/Ho_Chi_Minh': [420], 'Asia/Shanghai': [480], 'Asia/Hong_Kong': [480], 'Asia/Singapore': [480], 'Asia/Manila': [480], 'Asia/Taipei': [480], 'Australia/Perth': [480],
    'Asia/Tokyo': [540], 'Asia/Seoul': [540], 'Australia/Sydney': [600, 'A'], 'Australia/Melbourne': [600, 'A'], 'Australia/Brisbane': [600], 'Pacific/Auckland': [720, 'Z'] };
  for (const c of words('Berlin Paris Madrid Rome Amsterdam Brussels Vienna Prague Warsaw Budapest Copenhagen Stockholm Oslo Zurich Belgrade Zagreb Luxembourg')) ZONES['Europe/' + c] = [60, 'E'];
  for (const c of words('Riga Tallinn Helsinki Athens Bucharest Sofia Kiev Kyiv')) ZONES['Europe/' + c] = [120, 'E'];
  const sunday = (y, month, n) => { const first = new Date(Date.UTC(y, month, 1)).getUTCDay(), last = new Date(Date.UTC(y, month + 1, 0)); return n > 0 ? 1 + (7 - first) % 7 + (n - 1) * 7 : last.getUTCDate() - last.getUTCDay(); };
  const offset = (t, zone) => {
    const [base, rule] = ZONES[zone];
    if (!rule) return base;
    const y = new Date(t + base * 6e4).getUTCFullYear(), at = (m, n, hour) => Date.UTC(y, m, sunday(y, m, n), 0, hour);
    const summer = rule === 'E' ? t >= at(2, -1, 60) && t < at(9, -1, 60) : rule === 'U' ? t >= at(2, 2, 120 - base) && t < at(10, 1, 60 - base)
      : rule === 'A' ? !(t >= at(3, 1, 120 - base) && t < at(9, 1, 120 - base)) : !(t >= at(3, 1, 120 - base) && t < at(8, -1, 120 - base));
    return base + (summer ? 60 : 0);
  };
  let own;
  const ownZone = () => {
    if (own) return own;
    const y = new Date().getFullYear(), winter = new Date(y, 0, 1), summer = new Date(y, 6, 1);
    for (const z in ZONES) if (offset(+winter, z) === -winter.getTimezoneOffset() && offset(+summer, z) === -summer.getTimezoneOffset()) return own = z;
    return own = 'UTC';
  };
  const zoneOf = z => {
    if (z === undefined) return undefined;
    const name = String(z), found = Object.keys(ZONES).find(k => k.toLowerCase() === name.toLowerCase());
    if (found) return found;
    const m = /^([+-])(\d\d):?(\d\d)?$/.exec(name);
    if (m) { ZONES[name] = [(m[1] === '-' ? -1 : 1) * (m[2] * 60 + +(m[3] || 0))]; return name; }
    if (/^[A-Z]\w+\/[\w/+-]+$/.test(name)) return undefined;        // a real one, most likely: the console's own then
    throw new RangeError('Invalid time zone specified: ' + name);
  };

  // ---- dates
  const two = n => String(n).padStart(2, '0');
  const DATE = /^(weekday|year|month|day|dateStyle)$/, TIME = /^(hour|minute|second|timeStyle|dayPeriod|fractionalSecondDigits)$/;
  const dateParts = (value, o, l, need) => {
    const t = value === undefined ? Date.now() : +new Date(value);
    if (isNaN(t)) throw new RangeError('Invalid time value');
    const has = Object.keys(o).filter(k => o[k] !== undefined);
    if (!has.some(k => DATE.test(k) || TIME.test(k)) || need && !has.some(k => (need === 'date' ? DATE : TIME).test(k) || /Style$/.test(k)))
      o = { ...o, ...(need !== 'time' && { year: 'numeric', month: 'numeric', day: 'numeric' }), ...(need !== 'date' && need && { hour: 'numeric', minute: '2-digit', second: '2-digit' }) };
    const filled = o.hour && !has.includes('hour'), styled = o.dateStyle, zone = zoneOf(o.timeZone);
    if (styled) o = { ...o, year: styled === 'short' && l.language === 'en' ? '2-digit' : 'numeric', day: 'numeric', month: styled === 'short' ? 'numeric' : styled === 'medium' ? 'short' : 'long', weekday: styled === 'full' ? 'long' : undefined };
    if (o.timeStyle) o = { ...o, hour: 'numeric', minute: '2-digit', second: o.timeStyle === 'short' ? undefined : '2-digit', timeZoneName: o.timeStyle === 'long' ? 'short' : undefined };
    const d = zone ? new Date(t + offset(t, zone) * 6e4) : new Date(t), get = k => zone ? d['getUTC' + k]() : d['get' + k]();
    const out = [], push = (type, v) => { out.push({ type, value: String(v) }); }, literal = v => { if (out.length && out.at(-1).type === 'literal') out.at(-1).value += v; else push('literal', v); };
    const month = get('Month'), named = o.month === 'long' || o.month === 'short' || o.month === 'narrow', which = o.year && o.day ? 0 : o.year ? 1 : 2, asian = l.language === 'ja' || l.language === 'zh';
    const weekday = o.weekday && (o.weekday === 'long' ? l.D : o.weekday === 'narrow' ? l.D.map(x => x[0].toUpperCase()) : l.d)[get('Day')];
    const day = two => push('day', two ? String(get('Date')).padStart(2, '0') : get('Date')), year = () => push('year', o.year === '2-digit' ? two(get('FullYear') % 100) : get('FullYear'));
    const before = weekday && !l.first && !asian;
    if (before) { push('weekday', weekday); if (o.month || o.day || o.year) literal(named && (l.us ? o.year ? ', ' : ' ' : l.w) || ', '); }
    if (o.month && (o.year || o.day)) {
      const pattern = styled === 'medium' && l.medium ? l.medium : (o.month === 'short' && l.short || l.pat)[which + (named ? 0 : 3)];
      for (const x of pattern.match(/'[^']*'|[yMmPdD]|[^yMmPdD']+/g)) {
        if (x[0] === "'") literal(x.slice(1, -1)); else if (x === 'y') year(); else if (x === 'd' || x === 'D') day(x === 'D' || o.day === '2-digit');
        else if (x === 'M') push('month', o.month === 'long' ? (o.day ? l.M : l.S || l.M)[month] : o.month === 'narrow' ? l.M[month][0].toUpperCase() : l.m[month]);
        else if (x === 'm' || x === 'P') push('month', x === 'P' || o.month === '2-digit' ? two(month + 1) : month + 1); else literal(x);
      }
    } else if (o.month) push('month', named ? o.month === 'long' ? (l.S || l.M)[month] : o.month === 'narrow' ? l.M[month][0].toUpperCase() : l.m[month] : o.month === '2-digit' ? two(month + 1) : month + 1);
    else { if (o.year) { year(); if (asian) literal('年'); } if (o.day) { if (o.year) literal(' '); day(o.day === '2-digit'); if (asian) literal('日'); } }
    if (weekday && !before) { if (out.length && !asian) literal(', '); push('weekday', weekday); }
    if (o.hour || o.minute || o.second) {
      if (out.length) literal(styled === 'long' || styled === 'full' ? l.at || ', ' : asian || l.first || l.language === 'sv' ? ' ' : ', ');
      const cycle = o.hourCycle, h12 = o.hour12 ?? (cycle ? cycle === 'h12' || cycle === 'h11' : !!l.h12), h = get('Hours');
      if (o.hour) push('hour', h12 ? o.hour === '2-digit' ? two(h % 12 || 12) : h % 12 || 12 : o.hour === '2-digit' || (o.timeStyle || filled) && !/^(es|ja|zh)$/.test(l.language) ? two(h) : h);
      if (o.minute) { if (o.hour) literal(':'); push('minute', o.hour || o.minute === '2-digit' ? two(get('Minutes')) : get('Minutes')); }
      if (o.second) { if (o.hour || o.minute) literal(':'); push('second', o.minute || o.second === '2-digit' ? two(get('Seconds')) : get('Seconds')); }
      if (o.fractionalSecondDigits) { literal('.'); push('fractionalSecond', String(get('Milliseconds')).padStart(3, '0').slice(0, o.fractionalSecondDigits)); }
      if (o.hour && h12) { literal(' '); push('dayPeriod', l.language === 'en' && /GB|AU/.test(l.name) ? h < 12 ? 'am' : 'pm' : h < 12 ? 'AM' : 'PM'); }
    }
    if (o.timeZoneName) { const m = zone ? offset(t, zone) : -new Date(t).getTimezoneOffset(), a = Math.abs(m); literal(' '); push('timeZoneName', m ? 'GMT' + (m < 0 ? '-' : '+') + Math.floor(a / 60) + (a % 60 ? ':' + two(a % 60) : '') : 'UTC'); }
    return out;
  };
  const joined = parts => { let s = ''; for (const p of parts) s += p.value; return s; };

  // ---- numbers
  const SIGNS = { USD: '$', EUR: '€', GBP: '£', JPY: '¥', INR: '₹', KRW: '₩', CNY: 'CN¥', BRL: 'R$', PLN: 'zł', UAH: '₴', ILS: '₪', VND: '₫', AUD: 'A$', CAD: 'CA$', NZD: 'NZ$', MXN: 'MX$', HKD: 'HK$', TRY: '₺', RUB: '₽', CZK: 'Kč', SEK: 'kr', NOK: 'kr', DKK: 'kr.', HUF: 'Ft' };
  const LOCAL = { pl: ['PLN'], sv: ['SEK'], ru: ['RUB'], en: ['USD', 'EUR', 'GBP', 'JPY', 'INR', 'KRW', 'CNY', 'BRL', 'ILS', 'VND', 'AUD', 'CAD', 'NZD', 'MXN', 'HKD'] };
  const UNITS = { kilometer: 'km', meter: 'm', centimeter: 'cm', mile: 'mi', foot: 'ft', inch: 'in', kilogram: 'kg', gram: 'g', pound: 'lb', liter: 'L', celsius: '°C', fahrenheit: '°F', percent: '%', byte: 'byte', kilobyte: 'kB', megabyte: 'MB', gigabyte: 'GB', terabyte: 'TB', second: 'sec', minute: 'min', hour: 'hr', day: 'day', week: 'wk', month: 'mth', year: 'yr', millisecond: 'ms', 'kilometer-per-hour': 'km/h', 'mile-per-hour': 'mph' };
  const round = (n, digits) => { const s = n.toFixed(digits); if (n > 1e21) return s; const k = +(n + 'e' + digits); return isNaN(k) ? s : (+(Math.round(k) + 'e-' + digits)).toFixed(digits); };      // 1.005 -> 1.01, as others do
  const numberParts = (value, o, l) => {
    let n = typeof value === 'bigint' ? value : Number(value), out = [], unit = '';
    const push = (type, v) => out.push({ type, value: v }), minus = n < 0 || Object.is(n, -0);
    if (typeof n === 'bigint') { if (n < 0n) n = -n; } else n = Math.abs(n);
    const money = o.style === 'currency', percent = o.style === 'percent', compact = o.notation === 'compact', code = money ? String(o.currency).toUpperCase() : '';
    const digits = o.maximumSignificantDigits !== undefined || o.minimumSignificantDigits !== undefined, plain = /^(JPY|KRW|VND|HUF)$/.test(code) && code !== 'HUF' ? 0 : 2;
    if (percent) n = Number(n) * 100;
    if (compact && n >= 1000) {
      const steps = l.language === 'en' ? [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']] : l.language === 'lt' ? [[1e12, 'trln.'], [1e9, 'mlrd.'], [1e6, 'mln.'], [1e3, 'tūkst.']] : l.language === 'fr' ? [[1e9, 'Md'], [1e6, 'M'], [1e3, 'k']] : l.language === 'de' ? [[1e9, 'Mrd.'], [1e6, 'Mio.']] : [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
      for (const [size, name] of steps) if (Number(n) >= size * (size > 1e3 ? .9995 : 1)) { n = Number(n) / size; unit = name; if (o.compactDisplay === 'long' && l.language === 'en') unit = { T: 'trillion', B: 'billion', M: 'million', K: 'thousand' }[name]; break; }
    }
    let s;
    if (typeof n === 'number' && !isFinite(n)) s = isNaN(n) ? 'NaN' : '∞';
    else if (digits) { const max = o.maximumSignificantDigits ?? 21, min = o.minimumSignificantDigits ?? 1; s = +n === 0 ? '0' : (+Number(n).toPrecision(Math.min(max, 21))).toFixed(Math.max(0, max - 1 - Math.floor(Math.log10(Number(n))))).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
      while (s.replace(/^0\.0*|\D/g, '').length < min) s += s.includes('.') ? '0' : '.0'; }
    else {
      const min = o.minimumFractionDigits ?? (money && !compact ? o.maximumFractionDigits !== undefined ? Math.min(plain, o.maximumFractionDigits) : plain : 0), max = Math.max(min, o.maximumFractionDigits ?? (money && !compact ? plain : percent ? 0 : compact ? (Number(n) < 100 && round(Number(n), 1).length < 4 ? 1 : 0) : 3));
      s = typeof n === 'bigint' ? n + (min ? '.' + '0'.repeat(min) : '') : round(n, Math.min(max, 20));
      if (s.includes('.')) { let end = s.length; const keep = s.indexOf('.') + 1 + min; while (end > keep && s[end - 1] === '0') end--; s = s.slice(0, end).replace(/\.$/, ''); }
      if (o.trailingZeroDisplay === 'stripIfInteger') s = s.replace(/\.0+$/, '');
    }
    let [i, f] = s.split('.');
    if (o.minimumIntegerDigits) i = i.padStart(o.minimumIntegerDigits, '0');
    const zero = !/[1-9∞N]/.test(s), sign = o.signDisplay || 'auto';
    const shown = sign === 'never' ? '' : minus && !(zero && /negative|exceptZero/.test(sign)) && (!zero || sign === 'auto' && Object.is(value, -0)) ? '-' : (sign === 'always' || sign === 'exceptZero' && !zero) ? '+' : '';
    const symbol = money && (o.currencyDisplay === 'code' ? code : o.currencyDisplay === 'name' ? code : o.currencyDisplay === 'narrowSymbol' ? (SIGNS[code] || code).replace(/^[A-Z]+(?=[$¥])/, '') : (l.language === 'en' ? code === 'USD' && l.us ? l.us : LOCAL.en.includes(code) ? SIGNS[code] : code : l.name === 'pt-BR' && code === 'BRL' ? 'R$' : code === 'USD' && /^(pt|sv|nl|fr|es)$/.test(l.language) ? l.language === 'fr' ? '$US' : 'US$' : code === 'USD' && /^(lt|pl|it)$/.test(l.language) ? 'USD' : (LOCAL[l.language] || []).includes(code) || /^(EUR|USD|GBP|JPY|INR)$/.test(code) ? SIGNS[code] : code));
    const front = money && (l.money || '').startsWith('$'), brackets = minus && o.currencySign === 'accounting';
    if (brackets) push('literal', '('); else if (shown && !(front && l.money === '$ n' && l.language === 'nl')) push(shown === '-' ? 'minusSign' : 'plusSign', shown === '-' && /^(lt|sv)$/.test(l.language) ? '−' : shown);
    if (front) { push('currency', symbol); if (l.money === '$ n' || /[a-z]$/i.test(symbol)) push('literal', NB); if (shown && l.language === 'nl') push('minusSign', shown); }
    const grouped = o.useGrouping !== false && o.useGrouping !== 'false' && i.length > (l.four || compact || o.useGrouping === 'min2' ? 4 : 3) && /^\d+$/.test(i);
    if (grouped) { const g = i.replace(/\B(?=(\d{3})+$)/g, ',').split(','); g.forEach((x, k) => { if (k) push('group', l.g); push('integer', x); }); } else push(i === '∞' ? 'infinity' : i === 'NaN' ? 'nan' : 'integer', i);
    if (f) { push('decimal', l.p); push('fraction', f); }
    if (unit) { if (l.language !== 'en' || unit.length > 1) push('literal', l.language === 'en' ? ' ' : NB); push('compact', unit); }
    if (percent) { if (/^(de|fr|es|lt|ru|sv)$/.test(l.language)) push('literal', NB); push('percentSign', '%'); }
    if (money && !front) { push('literal', NB); push('currency', symbol); }
    if (o.style === 'unit') { const u = UNITS[o.unit] || o.unit, long = o.unitDisplay === 'long'; if (!/^[%°]/.test(u) || long) push('literal', o.unitDisplay === 'narrow' ? '' : ' '); push('unit', long ? String(o.unit) + (s === '1' ? '' : 's') : u + (/^(day|byte|wk|mth|yr)$/.test(u) && s !== '1' && l.language === 'en' ? 's' : '')); }
    if (brackets) push('literal', ')');
    return out;
  };

  // ---- sorting: letters without their marks first, then the marks, then small before capital
  const bare = s => { for (let i = 0; i < s.length; i++) if (s.charCodeAt(i) > 127) return s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l').replace(/Ł/g, 'L').replace(/ß/g, 'ss'); return s; };
  const order = (a, b, o, l) => {
    a = String(a); b = String(b);
    if (a === b) return 0;
    if (o.ignorePunctuation) { a = a.replace(/[\p{P}\s]/gu, ''); b = b.replace(/[\p{P}\s]/gu, ''); }
    let x = bare(a).toLowerCase(), y = bare(b).toLowerCase();
    // In these languages some marked letters have a place of their own.
    if (l.language === 'lt' || l.language === 'pl') { const own = l.language === 'lt' ? /[čšž]/g : /[ąćęłńóśźż]/g, key = s => s.toLowerCase().normalize('NFC').replace(own, c => bare(c) + '\u{10ffff}'); x = key(a); y = key(b); x = x.replace(/[^\u{10ffff}]/gu, bare); y = y.replace(/[^\u{10ffff}]/gu, bare); }
    if (o.numeric) { const p = x.match(/\d+|\D+/g) || [], q = y.match(/\d+|\D+/g) || []; for (let i = 0; i < Math.min(p.length, q.length); i++) { const n = /^\d/.test(p[i]) && /^\d/.test(q[i]) ? p[i] - q[i] : p[i] < q[i] ? -1 : p[i] > q[i] ? 1 : 0; if (n) return n < 0 ? -1 : 1; } if (p.length !== q.length) return p.length < q.length ? -1 : 1; }
    else if (x !== y) {
      const rank = c => c > '\udbfe' && c < '\ue000' ? 4 : /[\s]/.test(c) ? 0 : /[\p{L}]/u.test(c) ? 3 : /\d/.test(c) ? 2 : 1;       // spaces, signs, digits, letters
      for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return (rank(x[i]) - rank(y[i]) || (x[i] < y[i] ? -1 : 1)) < 0 ? -1 : 1;
      return x.length < y.length ? -1 : 1;
    }
    const level = o.sensitivity || 'variant';
    if (level === 'base') return 0;
    if (level !== 'case') { const p = a.toLowerCase(), q = b.toLowerCase(); if (p !== q) return p < q ? -1 : 1; }
    if (level === 'accent') return 0;
    for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i] !== b[i]) return a[i] === a[i].toLowerCase() ? o.caseFirst === 'upper' ? 1 : -1 : o.caseFirst === 'upper' ? -1 : 1;
    return 0;
  };
  const plural = (n, o, l) => {
    n = Math.abs(Number(n)); const t = n % 10, h = n % 100, whole = Number.isInteger(n);
    if (o.type === 'ordinal') return l.language !== 'en' ? 'other' : t === 1 && h !== 11 ? 'one' : t === 2 && h !== 12 ? 'two' : t === 3 && h !== 13 ? 'few' : 'other';
    switch (l.language) {
      case 'fr': case 'pt': return n < 2 ? 'one' : 'other';
      case 'lt': return !whole ? 'many' : t === 1 && (h < 11 || h > 19) ? 'one' : t >= 2 && (h < 11 || h > 19) ? 'few' : 'other';
      case 'pl': return !whole ? 'other' : n === 1 ? 'one' : t >= 2 && t <= 4 && (h < 12 || h > 14) ? 'few' : 'many';
      case 'ru': return !whole ? 'other' : t === 1 && h !== 11 ? 'one' : t >= 2 && t <= 4 && (h < 12 || h > 14) ? 'few' : 'many';
      case 'ja': case 'zh': return 'other';
      default: return n === 1 ? 'one' : 'other';
    }
  };

  // ---- the classes
  const kind = (name, methods, extra = () => ({})) => {
    const F = { [name]: function (l, o) { if (!new.target) return new F(l, o); this.l = pick(l); this.o = o ? { ...o } : {}; if (methods.start) methods.start(this);
      for (const k of ['format', 'compare']) if (methods[k]) Object.defineProperty(this, k, { configurable: true, writable: true, value: (a, b) => methods[k](a, this.o, this.l, b) }); for (const k of ['l', 'o']) Object.defineProperty(this, k, { enumerable: false }); } }[name];
    for (const k in methods) if (k !== 'start' && k !== 'format' && k !== 'compare') F.prototype[k] = function (a, b) { return methods[k](a, this.o, this.l, b); };
    F.prototype.resolvedOptions = function () { return { locale: this.l.name, numberingSystem: 'latn', ...extra(this), ...this.o }; };
    Object.defineProperty(F.prototype, Symbol.toStringTag, { value: 'Intl.' + name });
    F.supportedLocalesOf = l => [].concat(l || []).map(canonical).filter(x => L[x.split('-')[0]]);
    return F;
  };
  const range = (a, b) => { a = joined(a); b = joined(b); return a === b ? a : a + ' – ' + b; };
  const SPAN = [['year', 'y'], ['quarter', 'q'], ['month', 'mo'], ['week', 'w'], ['day', 'd'], ['hour', 'h'], ['minute', 'min'], ['second', 's']];
  const relative = (n, o, l, u) => {
    u = String(u).replace(/s$/, ''); n = Number(n);
    if (!SPAN.some(s => s[0] === u)) throw new RangeError('Invalid unit argument');
    const a = Math.abs(n), past = n < 0 || Object.is(n, -0), shown = joined(numberParts(a, {}, l));
    if (o.numeric === 'auto') { const t = { day: { '-1': 'yesterday', 0: 'today', 1: 'tomorrow' }, year: { '-1': 'last year', 0: 'this year', 1: 'next year' }, month: { '-1': 'last month', 0: 'this month', 1: 'next month' }, week: { '-1': 'last week', 0: 'this week', 1: 'next week' }, hour: { 0: 'this hour' }, minute: { 0: 'this minute' }, second: { 0: 'now' } }[u]; if (l.language === 'en' && t && t[n] !== undefined) return t[n]; }
    if (l.language === 'lt') { const forms = { year: ['metus', 'metus', 'metų'], month: ['mėnesį', 'mėnesius', 'mėnesių'], week: ['savaitę', 'savaites', 'savaičių'], day: ['dieną', 'dienas', 'dienų'], hour: ['valandą', 'valandas', 'valandų'], minute: ['minutę', 'minutes', 'minučių'], second: ['sekundę', 'sekundes', 'sekundžių'], quarter: ['ketvirtį', 'ketvirčius', 'ketvirčių'] }[u];
      const w = forms[{ one: 0, few: 1 }[plural(a, {}, l)] ?? 2]; return past ? `prieš ${shown} ${w}` : `po ${shown} ${w}`; }
    const short = o.style === 'short' || o.style === 'narrow', w = short ? { year: 'yr.', quarter: a === 1 ? 'qtr.' : 'qtrs.', month: 'mo.', week: 'wk.', day: a === 1 ? 'day' : 'days', hour: 'hr.', minute: 'min.', second: 'sec.' }[u] : u + (a === 1 ? '' : 's');
    const s = o.style === 'narrow' ? shown + (u === 'minute' ? 'm' : SPAN.find(x => x[0] === u)[1]) : shown + ' ' + w;
    return past ? s + ' ago' : 'in ' + s;
  };
  const list = (l, o, loc) => { const a = [...l], last = o.type === 'unit' ? o.style === 'narrow' ? ' ' : ', ' : o.type === 'disjunction' ? loc.or : loc.and; return a.length < 2 ? a.join('') : a.length === 2 && loc.language === 'en' ? a.join(o.type === 'unit' ? ', ' : o.type === 'disjunction' ? ' or ' : ' and ') : a.slice(0, -1).join(', ') + last + a.at(-1); };
  const Segments = function (s, how) {
    this[Symbol.iterator] = function* () {
      if (how === 'grapheme') { let at = 0, held = ''; for (const c of s) { if (held && !/^[\u0300-\u036f\u200d\ufe0f\u{1f3fb}-\u{1f3ff}\u20e3]/u.test(c) && !held.endsWith('\u200d') && !(/^[\u{1f1e6}-\u{1f1ff}]$/u.test(held) && /^[\u{1f1e6}-\u{1f1ff}]/u.test(c))) { yield { segment: held, index: at, input: s }; at += held.length; held = ''; } held += c; } if (held) yield { segment: held, index: at, input: s }; }
      else for (const m of s.matchAll(how === 'word' ? /[\p{L}\p{N}\p{M}_]+(?:['’.][\p{L}\p{N}]+)*|\s|\p{Extended_Pictographic}[\u{1f3fb}-\u{1f3ff}\ufe0f\u200d\p{Extended_Pictographic}]*|./gsu : /[^.!?…]*[.!?…]*\s*/gsu)) if (m[0]) yield { segment: m[0], index: m.index, input: s, ...(how === 'word' && { isWordLike: /[\p{L}\p{N}]/u.test(m[0]) }) };
    };
    this.containing = (i = 0) => { for (const x of this) if (i >= x.index && i < x.index + x.segment.length) return x; };
  };
  const NumberFormat = kind('NumberFormat', { format: (n, o, l) => joined(numberParts(n, o, l)), formatToParts: numberParts, formatRange: (a, o, l, b) => range(numberParts(a, o, l), numberParts(b, o, l)),
    start: f => { if (f.o.style === 'currency' && !f.o.currency) throw new TypeError('Currency code is required with currency style.'); } }, () => ({ style: 'decimal', notation: 'standard', minimumIntegerDigits: 1, minimumFractionDigits: 0, maximumFractionDigits: 3 }));
  const DateTimeFormat = kind('DateTimeFormat', { format: (d, o, l) => joined(dateParts(d, o, l)), formatToParts: (d, o, l) => dateParts(d, o, l), formatRange: (a, o, l, b) => range(dateParts(a, o, l), dateParts(b, o, l)),
    start: f => { const z = zoneOf(f.o.timeZone); if (z) f.o.timeZone = z; else delete f.o.timeZone; } }, () => ({ calendar: 'gregory', timeZone: ownZone() }));
  const Locale = class Locale { constructor(tag, o = {}) { this.baseName = canonical(tag).replace(/-u-.*$/, ''); const p = this.baseName.split('-'); this.language = p[0]; this.region = o.region || p.find((x, i) => i && x.length === 2); this.script = p.find(x => x.length === 4); } toString() { return this.baseName; } maximize() { return this; } minimize() { return new Locale(this.language); } getWeekInfo() { return { firstDay: this.region === 'US' ? 7 : 1, weekend: [6, 7], minimalDays: 4 }; } get weekInfo() { return this.getWeekInfo(); } get textInfo() { return { direction: /^(ar|he|fa|ur)$/.test(this.language) ? 'rtl' : 'ltr' }; } getTextInfo() { return this.textInfo; } };
  globalThis.Intl = {
    NumberFormat, DateTimeFormat, Locale,
    Collator: kind('Collator', { compare: (a, o, l, b) => order(a, b, o, l) }, () => ({ usage: 'sort', sensitivity: 'variant', ignorePunctuation: false, collation: 'default', numeric: false, caseFirst: 'false' })),
    PluralRules: kind('PluralRules', { select: plural }, () => ({ type: 'cardinal', pluralCategories: ['one', 'other'] })),
    ListFormat: kind('ListFormat', { format: list, formatToParts: (a, o, l) => { const x = [...a], out = []; x.forEach((v, i) => { if (i) out.push({ type: 'literal', value: i === x.length - 1 ? list(['', ''], o, l) : ', ' }); out.push({ type: 'element', value: v }); }); return out; } }),
    RelativeTimeFormat: kind('RelativeTimeFormat', { format: relative, formatToParts: (n, o, l, u) => [{ type: 'literal', value: relative(n, o, l, u) }] }, () => ({ style: 'long', numeric: 'always' })),
    Segmenter: kind('Segmenter', { segment: (s, o) => new Segments(String(s), o.granularity || 'grapheme') }, () => ({ granularity: 'grapheme' })),
    DisplayNames: kind('DisplayNames', { of: (code, o) => o.type === 'currency' ? { USD: 'US Dollar', EUR: 'Euro', GBP: 'British Pound', JPY: 'Japanese Yen' }[code] || code : o.type === 'language' ? { en: 'English', de: 'German', fr: 'French', es: 'Spanish', it: 'Italian', lt: 'Lithuanian', pl: 'Polish', pt: 'Portuguese', nl: 'Dutch', ru: 'Russian', ja: 'Japanese', zh: 'Chinese', sv: 'Swedish' }[code] || code
      : { US: 'United States', GB: 'United Kingdom', DE: 'Germany', FR: 'France', ES: 'Spain', IT: 'Italy', LT: 'Lithuania', LV: 'Latvia', EE: 'Estonia', PL: 'Poland', PT: 'Portugal', NL: 'Netherlands', JP: 'Japan', CN: 'China', CA: 'Canada', AU: 'Australia', IE: 'Ireland', SE: 'Sweden', BR: 'Brazil', IN: 'India' }[code] || code }),
    getCanonicalLocales: l => [...new Set([].concat(l || []).map(canonical))], supportedValuesOf: k => k === 'timeZone' ? Object.keys(ZONES).filter(z => z.includes('/')).sort() : k === 'currency' ? Object.keys(SIGNS).sort() : [],
  };
  Object.defineProperty(globalThis.Intl, Symbol.toStringTag, { value: 'Intl' });
  const set = (o, k, value) => Object.defineProperty(o, k, { configurable: true, writable: true, value });
  set(Number.prototype, 'toLocaleString', function (l, o) { return joined(numberParts(+this, o || {}, pick(l))); });
  set(BigInt.prototype, 'toLocaleString', function (l, o) { return joined(numberParts(BigInt(this), o || {}, pick(l))); });
  const written = need => function (l, o) { return isNaN(this) ? 'Invalid Date' : joined(dateParts(this, o || {}, pick(l), need)); };
  set(Date.prototype, 'toLocaleDateString', written('date')); set(Date.prototype, 'toLocaleTimeString', written('time')); set(Date.prototype, 'toLocaleString', written('any'));
  set(String.prototype, 'localeCompare', function (b, l, o) { return order(this, b, o || {}, pick(l)); });
}
