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
