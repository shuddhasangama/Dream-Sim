import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
// forms batch Part C: dates in real life. Add to calendar (an .ics file shared through the phone,
// no calendar permission), Directions (Google Maps on Android, Apple Maps on iPhone, the web
// otherwise) and LOCAL reminders (@capacitor/local-notifications, no Firebase). Lock-screen
// text never names the match or the place ("You have a DhaShu date tomorrow").
const pad = (n) => String(n).padStart(2, '0');
// 2026-12-05T19:30 (local) -> 20261205T193000 ; Date -> 20261205T140000Z
export function icsLocal(value) {
  const m = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
  return m ? `${m[1]}${m[2]}${m[3]}T${m[4]}${m[5]}00` : null;
}
export const icsUtc = (date) => `${date.getUTCFullYear()}${pad(date.getUTCMonth() + 1)}${pad(date.getUTCDate())}T${pad(date.getUTCHours())}${pad(date.getUTCMinutes())}${pad(date.getUTCSeconds())}Z`;
const escapeIcs = (text) => String(text || '').replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');

// plan: {id, datetime, venue, address?, meal}. Two hours long, a reminder one hour before.
export function icsFor(plan, now = new Date()) {
  const start = icsLocal(plan?.datetime);
  if (!start) throw new Error('This date has no time yet.');
  const [, y, mo, d, h, mi] = String(plan.datetime).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/).map(Number);
  const later = new Date(y, mo - 1, d, h + 2, mi);                           // two hours, local wall time
  const end = `${later.getFullYear()}${pad(later.getMonth() + 1)}${pad(later.getDate())}T${pad(later.getHours())}${pad(later.getMinutes())}00`;
  const where = [plan.venue, plan.address].filter(Boolean).join(', ');
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//DhaShu//Date//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'BEGIN:VEVENT',
    `UID:${escapeIcs(String(plan.id || 'date').replace(/[^A-Za-z0-9:-]/g, '-'))}@dhashu`, `DTSTAMP:${icsUtc(now)}`,
    `DTSTART:${start}`, `DTEND:${end}`, 'SUMMARY:DhaShu date', where ? `LOCATION:${escapeIcs(where)}` : null,
    'DESCRIPTION:Your DhaShu date. Open the app for the details and your date plan.',
    'BEGIN:VALARM', 'TRIGGER:-PT1H', 'ACTION:DISPLAY', 'DESCRIPTION:DhaShu date in one hour', 'END:VALARM',
    'END:VEVENT', 'END:VCALENDAR'].filter(Boolean).join('\r\n') + '\r\n';
}

// platform: 'android' | 'ios' | 'web'
export function mapsUrl({venue, address, lat, lng}, platform = 'web') {
  const query = lat != null && lng != null ? `${lat},${lng}` : [venue, address].filter(Boolean).join(', ');
  if (!query) return null;
  const q = encodeURIComponent(query);
  if (platform === 'ios') return `maps://?q=${q}` + (lat != null ? `&ll=${lat},${lng}` : '');
  if (platform === 'android') return lat != null ? `geo:${lat},${lng}?q=${q}` : `geo:0,0?q=${q}`;
  return `https://www.google.com/maps/search/?api=1&query=${q}`;
}

// Save the .ics to the app's cache and open the share sheet (Android and iPhone let the member
// pick their calendar). Web preview: a download.
export async function addToCalendar(plan, {platform = 'web', load = defaultLoad} = {}) {
  const text = icsFor(plan);
  const name = 'dhashu-date.ics';
  if (platform === 'web') {
    const url = URL.createObjectURL(new Blob([text], {type: 'text/calendar'}));
    const a = Object.assign(document.createElement('a'), {href: url, download: name});
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    return 'download';
  }
  const {Filesystem, Directory, Encoding, Share} = await load();
  const saved = await Filesystem.writeFile({path: name, data: text, directory: Directory.Cache, encoding: Encoding.UTF8});
  expectExternal('share');
  await Share.share({title: 'DhaShu date', files: [saved.uri], dialogTitle: 'Add to calendar'});
  return 'shared';
}
async function defaultLoad() {
  const [{Filesystem, Directory, Encoding}, {Share}] = await Promise.all([import('@capacitor/filesystem'), import('@capacitor/share')]);
  return {Filesystem, Directory, Encoding, Share};
}

// ── local reminders ─────────────────────────────────────────────────────────────────────
// Ids are stable per purpose so a moved or cancelled date replaces or removes its reminders.
export const REMINDER_IDS = {dateDayBefore: 1001, dateHourBefore: 1002, guruRenewal: 2001, guruGrace: 2002};
export const REMINDER_TEXT = {
  dateDayBefore: {title: 'DhaShu', body: 'You have a DhaShu date tomorrow.'},
  dateHourBefore: {title: 'DhaShu', body: 'Your DhaShu date is in one hour.'},
  guruRenewal: {title: 'DhaShu', body: 'Guru renews in 2 days.'},
  guruGrace: {title: 'DhaShu', body: 'Your previous Guru subscription did not renew. The guide is free.'},
};

// state: {date: {datetime, status} | null, guru: {state, next_renewal, grace_until} | null}
// prefs: {dates: bool, guru_billing: bool}. Returns what should be scheduled (future only).
export function reminderPlan(state, prefs = {}, now = Date.now()) {
  const out = [];
  const at = (id, when) => { if (when > now + 60e3) out.push({id: REMINDER_IDS[id], at: new Date(when), ...REMINDER_TEXT[id], extra: {kind: id}}); };
  const date = state?.date;
  if (prefs.dates !== false && date?.datetime && date.status === 'confirmed') {
    const start = new Date(date.datetime).getTime();
    if (!Number.isNaN(start)) { at('dateDayBefore', start - 24 * 3600e3); at('dateHourBefore', start - 3600e3); }
  }
  const guru = state?.guru;
  if (prefs.guru_billing !== false && guru) {
    if (guru.state === 'active' && guru.next_renewal) at('guruRenewal', guru.next_renewal * 1000 - 2 * 86400e3);
    if (guru.state === 'grace') out.push({id: REMINDER_IDS.guruGrace, at: new Date(now + 5 * 60e3), ...REMINDER_TEXT.guruGrace, extra: {kind: 'guruGrace'}});
  }
  return out;
}

// Cancel every DhaShu reminder, then schedule the plan. Returns the number scheduled.
// notifications: the LocalNotifications plugin (or a fake in tests).
// A held test clock does not trigger time-based cloud reminders. Let the
// device announce a new milestone on a foreground poll, once per change.
export function milestoneAlert(before, after, preferences) {
  if(!before?.clock?.held || !after?.clock?.held || !after.user?.user_id ||
     before.user?.user_id !== after.user.user_id || !preferences) return null;
  const old = before.next_action, next = after.next_action;
  if(!old || !next || (old.headline===next.headline && old.body===next.body)) return null;
  const paired = !!after.current_lock_in;
  if(paired ? (!preferences.dates || !preferences.partner) : !preferences.matches) return null;
  return {id: 20801, sound:'default', title:'DhaShu', body:'Your next step has changed. Open DhaShu to see it.',
    extra:{kind:'week'}};
}

export async function syncReminders(notifications, plan) {
  if (!notifications) return 0;
  await notifications.cancel({notifications: Object.values(REMINDER_IDS).map((id) => ({id}))});
  if (!plan.length) return 0;
  await notifications.schedule({notifications: plan.map((n) => ({id: n.id, title: n.title, body: n.body, sound:'default', schedule: {at: n.at, allowWhileIdle: true}, extra: n.extra}))});
  return plan.length;
}
export async function clearReminders(notifications) { return syncReminders(notifications, []); }
