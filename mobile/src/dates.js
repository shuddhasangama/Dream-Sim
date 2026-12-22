// bgv-results (owner, phone test 2 Dec): dates showed as "12/2/2026, 11:35:31 AM" (US order,
// the phone's locale). ONE formatter for every screen: Indian order, India time (IST, UTC+5:30,
// no daylight saving), short month, 12-hour clock with lower-case am/pm:
//   dateTime -> "2 Dec 2026, 11:35 am"     date -> "2 Dec 2026"     time -> "11:35 am"
//   dayMonth -> "2 Dec"                     longDate -> "2 December 2026"
// Accepts an ISO string, a Date, epoch seconds or epoch milliseconds. Anything unreadable -> ''.
const SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const IST_MS = 330 * 60000;

export function toDate(value) {
  if (value === null || value === undefined || value === '') return null;
  let d;
  if (value instanceof Date) d = value;
  else if (typeof value === 'number' || (typeof value === 'string' && /^\d+(\.\d+)?$/.test(value.trim()))) {
    const n = Number(value);
    d = new Date(n < 1e12 ? n * 1000 : n);              // seconds (API) or milliseconds (JS)
  } else d = new Date(String(value));
  return Number.isNaN(d.getTime()) ? null : d;
}

function ist(value) {
  const d = toDate(value);
  if (!d) return null;
  const s = new Date(d.getTime() + IST_MS);                // read the UTC fields of the shifted time
  return {y: s.getUTCFullYear(), m: s.getUTCMonth(), d: s.getUTCDate(), h: s.getUTCHours(), min: s.getUTCMinutes()};
}

export function clockTime(hour, minute=0) {
  const h = Number(hour);
  return `${h%12 || 12}:${String(Number(minute)).padStart(2,'0')} ${h<12?'AM':'PM'}`;
}

// Wall-clock strings in a plan are already IST. Never parse them in device time.
export function scheduleTime(value) {
  const raw = String(value ?? '');
  if (/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(raw)) {
    const local = /(?:Z|[+-]\d\d:\d\d)$/.test(raw) ? raw : raw.replace(' ','T') + '+05:30';
    const p = ist(local);
    if (p) return `${date(local)}, ${clockTime(p.h,p.min)}`;
  }
  return raw.replace(/\b([01]?\d|2[0-3]):([0-5]\d)(?:\s*([ap]m))?\b/gi,
    (_, h, m, suffix) => suffix ? `${Number(h)}:${m} ${suffix.toUpperCase()}` : clockTime(h,m));
}

export function time(value) {
  const p = ist(value);
  if (!p) return '';
  const h12 = p.h % 12 || 12;
  return `${h12}:${String(p.min).padStart(2, '0')} ${p.h < 12 ? 'am' : 'pm'}`;
}
export function date(value) { const p = ist(value); return p ? `${p.d} ${SHORT[p.m]} ${p.y}` : ''; }
export function longDate(value) { const p = ist(value); return p ? `${p.d} ${LONG[p.m]} ${p.y}` : ''; }
export function dayMonth(value) { const p = ist(value); return p ? `${p.d} ${SHORT[p.m]}` : ''; }
export function dateTime(value) { const p = ist(value); return p ? `${date(value)}, ${time(value)}` : ''; }

// quick-fixes item 11 (owner, 2 Dec): members never see "Week 48"; they see real dates in IST.
//   formatWeek(48) -> "This week · 30 Nov – 6 Dec" (when 48 is the current week)
//   next / previous week -> "Next week · 7 – 13 Dec" / "Last week · 23 – 29 Nov"; any other week -> "14 – 20 Dec"
//   a year is added only when it differs from the current year: "28 Dec 2026 – 3 Jan 2027"
// WEEK_ONE_MONDAY is the ONE mobile copy of the server's clock.WEEK_ONE_MONDAY (the API sends only the week
// number); tests/weekDates.test.js pins it to clock.py, so the two can never drift apart.
export const WEEK_ONE_MONDAY = '2026-01-05';
const DAY_MS = 86400000;
const weekOneUtc = () => Date.parse(WEEK_ONE_MONDAY + 'T00:00:00Z');
// The calendar week (1 = the week of 5 Jan 2026) that contains this moment in India time.
export function weekOf(value = Date.now()) {
  const d = toDate(value);
  if (!d) return null;
  const istDay = Math.floor((d.getTime() + IST_MS) / DAY_MS) * DAY_MS;      // IST midnight, as a UTC day
  return Math.floor((istDay - weekOneUtc()) / (7 * DAY_MS)) + 1;
}
// Monday and Sunday of a week as {d, m, y} calendar dates (no time zone: they are dates, not moments).
export function weekDays(week) {
  const start = new Date(weekOneUtc() + (Number(week) - 1) * 7 * DAY_MS), end = new Date(start.getTime() + 6 * DAY_MS);
  const parts = (x) => ({d: x.getUTCDate(), m: x.getUTCMonth(), y: x.getUTCFullYear()});
  return {start: parts(start), end: parts(end)};
}
export function weekRange(week, {now = Date.now()} = {}) {
  if (week === null || week === undefined || week === '' || !Number.isInteger(Number(week))) return '';
  const {start: a, end: b} = weekDays(week);
  const year = (toDate(now) && new Date(toDate(now).getTime() + IST_MS).getUTCFullYear()) || b.y;
  const day = (p, withYear) => `${p.d} ${SHORT[p.m]}${withYear ? ' ' + p.y : ''}`;
  if (a.y !== b.y) return `${day(a, true)} – ${day(b, true)}`;            // crosses a year: written out in full
  const otherYear = a.y !== year;
  if (a.m !== b.m) return `${day(a, false)} – ${day(b, otherYear)}`;      // crosses a month
  return `${a.d} – ${day(b, otherYear)}`;
}
// current: the journey clock's week when the app has it (simulated clocks follow it); else this IST week.
export function formatWeek(week, {current, now = Date.now()} = {}) {
  const range = weekRange(week, {now});
  if (!range) return '';
  const here = Number.isInteger(Number(current)) && current !== null && current !== undefined ? Number(current) : weekOf(now);
  const n = Number(week);
  const label = n === here ? 'This week' : n === here + 1 ? 'Next week' : n === here - 1 ? 'Last week' : '';
  return label ? `${label} · ${range}` : range;
}

// next-fixes item 9 (owner, 2 Dec): an exact checkpoint in a week, in IST words: weekMoment(49, 'Mon', 12) -> "Mon 7 Dec, 12:00".
// Built on weekDays (the same WEEK_ONE_MONDAY epoch), so it can never disagree with formatWeek.
const DAY_KEYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export function weekMoment(week, day, hour = 0) {
  const i = DAY_KEYS.indexOf(day);
  if (i < 0 || week === null || week === undefined || week === '' || !Number.isInteger(Number(week))) return '';
  const d = new Date(weekOneUtc() + ((Number(week) - 1) * 7 + i) * DAY_MS);
  return `${day} ${d.getUTCDate()} ${SHORT[d.getUTCMonth()]}, ${clockTime(hour)}`;
}
