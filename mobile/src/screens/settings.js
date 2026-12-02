import {dayMonth} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {sentence} from '../errors.js';
import {avatarMarkup, uploadPrompt} from '../ui/avatar.js';
// e2e-flow 8: Settings, grouped. Account (phone, change password, sign out, sign out of
// all devices), Security (app lock; active-session listing is not offered by the server,
// so "sign out of all devices" is the control), Privacy (what is shared and when, policy
// links), Notifications (preferences saved on the server; push itself is off until
// Firebase is set up — docs/PUSH_NOTIFICATIONS.md), Help (FAQ, contact, report a problem),
// About (version, build, licences) and Delete account.
// Every action is carried out by main.js through ctx.settings (one place for sign-out,
// confirm sheets and navigation); this module only renders and wires buttons.
export const NOTIFICATION_KINDS = [
  {key: 'matches', label: 'New matches', hint: 'When your weekly matches are ready.'},
  {key: 'dates', label: 'Date reminders', hint: 'The day before and one hour before a date you have planned.'},
  {key: 'partner', label: 'Messages and replies', hint: 'When your match or Guru replies.'},
  {key: 'verification', label: 'Verification updates', hint: 'When a check finishes or needs you.'},
  {key: 'guru_billing', label: 'Guru renewal reminders', hint: 'Two days before Guru renews, and if a renewal does not go through.'},
  {key: 'news', label: 'News and tips', hint: 'Occasional product news. Off unless you turn it on.'},
];

export const FAQ = [
  ['How does matching work?', 'Each week you get a small number of matches chosen from your Vision, Stats and Chemistry. You decide on each one, and a date opens only when you both say yes.'],
  ['Why do I need to be verified?', 'Every member confirms their identity and background before matching, so the people you meet are who they say they are.'],
  ['Who can see my details?', 'Members you can match with see the profile details used for matching. Your name stays hidden until after your first date. Your phone, ID and checks are never shown.'],
  ['How do I change my password?', 'Open Settings, then Account, then Change password. You will confirm with an SMS code first.'],
  ['How do I delete my account?', 'Open Settings, then Delete account. You have 30 days to change your mind by signing in again.'],
  ['I found a problem. What should I do?', 'Use Report a problem in Settings, or write to us. Please do not include passwords or ID numbers.'],
];

export const LICENCES = [
  ['Capacitor and official plugins', 'MIT'], ['Native biometric plugin', 'MIT'],
  ['DM Sans, Newsreader, IBM Plex Mono fonts', 'SIL Open Font License 1.1'], ['Vite', 'MIT'],
];

const maskPhone = (p) => { const s = String(p || ''); return s.length > 4 ? s.slice(0, 3) + ' ••••• ' + s.slice(-4) : s ? '••••' : 'Not available'; };

export async function load(session) {
  const [prefs, password, notices] = await Promise.allSettled([
    session.get('/api/v1/settings/notifications'),
    session.get('/api/v1/auth/password/status'),
    session.get('/api/v1/security/notices'),
  ]);
  if (prefs.status === 'rejected' && prefs.reason?.status === 401) throw prefs.reason;
  return {
    notifications: prefs.status === 'fulfilled' ? prefs.value : null,
    _notificationsError: prefs.status === 'rejected',
    phone: password.status === 'fulfilled' ? password.value.phone : null,
    passwordSet: password.status === 'fulfilled' ? !!password.value.password_set : null,
    notices: notices.status === 'fulfilled' ? (notices.value.notices || []) : [],
  };
}

// security 3.3: recent sign-in and password notices (codes and dates only).
export const NOTICE_TEXT = {new_device_sign_in: 'A new phone signed in to your account', password_changed: 'Your password was changed',
  refresh_token_reuse: 'We signed you out everywhere to keep your account safe', refresh_wrong_device: 'A sign-in from another phone was blocked'};
export function securityNotices(list, safe) {
  const items = (list || []).filter((n) => NOTICE_TEXT[n.kind]).slice(0, 5);
  if (!items.length) return '';
  return `<div class="security-notices" role="status"><strong>Recent security notices</strong><ul class="settings-list">${items.map((n) => `<li>${safe(NOTICE_TEXT[n.kind])} · ${safe(dayMonth(n.at))}</li>`).join('')}</ul>
    <p class="hint">Not you? Sign out of all devices and change your password.</p></div>`;
}

function group(title, id, inner) {
  return `<section class="card settings-group" aria-labelledby="${id}"><h2 id="${id}">${title}</h2>${inner}</section>`;
}
const row = (id, label, hint = '', cls = 'settings-row') => `<button type="button" id="${id}" class="${cls}"><span>${label}</span>${hint ? `<small>${hint}</small>` : ''}<span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></button>`;
const link = (href, label) => `<a class="settings-row" href="${href}" target="_blank" rel="noopener"><span>${label}</span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="external" aria-hidden="true"></i></span></a>`;

// push batch: this phone's push state, one line and at most one action.
export function pushLine(s, safe) {
  const state = s.push || {text: s.pushAvailable ? 'Push notifications are on for this phone.' : 'Push notifications are not switched on in this version yet. Your choices are saved and will be used as soon as they are.', action: null};
  const action = state.action === 'open_settings' ? '<button type="button" class="secondary" id="settings-push-open">Open settings</button>'
    : state.action === 'enable' ? '<button type="button" class="secondary" id="settings-push-enable">Turn on notifications</button>' : '';
  return `<p class="hint" id="settings-push-state" role="status">${safe(state.text)}</p>${action}`;
}

// quick-fixes item 14 (owner, 2 Dec): "Lock DhaShu", shown only while App lock is on. Immediately is the default
// (also for members who turned the lock on before this choice existed).
export const LOCK_AFTER_OPTIONS = [['immediately', 'Immediately', 'Whenever you leave DhaShu or lock your phone'], ['1m', 'After 1 minute', 'Away for more than a minute'], ['5m', 'After 5 minutes', 'Away for more than 5 minutes']];
export function lockAfterChoice(s, safe) {
  const current = s.lockAfter || 'immediately';
  return `<fieldset class="settings-lock-after" role="radiogroup" aria-labelledby="settings-lock-after-title"><legend id="settings-lock-after-title">Lock DhaShu</legend>${LOCK_AFTER_OPTIONS.map(([value, label, hint]) =>
    `<label class="settings-choice"><input type="radio" name="settings-lock-after" value="${value}" ${value === current ? 'checked' : ''}><span><strong>${safe(label)}</strong><small>${safe(hint)}</small></span></label>`).join('')}</fieldset>`;
}
export function render(ctx) {
  const {data, safe, settings: s = {}} = ctx;
  if (!data) return '<section class="card">Loading settings…</section>';
  const prefs = data.notifications?.preferences || {};
  const c = s.config || {};
  return `<section class="intro"><h1 id="settings-title" tabindex="-1">Settings</h1></section>
    ${group('Account', 'set-account', `
      <div class="settings-avatar">${avatarMarkup({photo: s.avatarPhoto, name: s.displayName, size: 'md', alt: 'Your avatar'}, safe)}${uploadPrompt(!!s.avatarPhoto, safe, 'settings-avatar-prompt')}</div>
      <p class="settings-fact"><span>Phone</span><strong>${safe(maskPhone(data.phone))}</strong></p>
      ${row('settings-password', data.passwordSet === false ? 'Set your password' : 'Change password', 'Confirmed with an SMS code')}
      ${row('settings-signout', 'Sign out')}
      ${row('settings-signout-all', 'Sign out of all devices', 'Every phone signed in to your account')}`)}
    ${group('Payments', 'set-payments', `
      ${row('settings-payments', 'Payments and receipts', 'History, receipts and your Guru subscription')}
      <a class="settings-row" href="#" id="settings-refund-policy"><span>Refund &amp; cancellation policy</span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></a>`)}
    ${group('Security', 'set-security', `
      ${s.lockAvailable ? `<label class="settings-switch"><span><strong>App lock</strong><small>Fingerprint, face or device PIN when you open DhaShu</small></span><input type="checkbox" id="settings-app-lock" role="switch" ${s.lockEnabled ? 'checked' : ''}></label>${s.lockEnabled ? lockAfterChoice(s, safe) : ''}`
        : '<p class="hint">App lock needs fingerprint, face or a device PIN set up on this phone.</p>'}
      ${securityNotices(data.notices, safe)}
      <p class="hint">Signed in on another phone you no longer use? Sign out of all devices above.</p>`)}
    ${group('Privacy', 'set-privacy', `
      <ul class="settings-list">
        <li><strong>While matching:</strong> members you can match with see the profile details used for matching, such as your Vision.</li>
        <li><strong>Your name:</strong> stays hidden from a match until you have both given feedback after your first date.</li>
        <li><strong>Never shared:</strong> your phone number, ID documents, check results and private Guru notes.</li>
      </ul>
      ${c.privacy_url ? link(safe(c.privacy_url), 'Privacy policy') : ''}${c.terms_url ? link(safe(c.terms_url), 'Terms of use') : ''}
      ${!c.privacy_url || !c.terms_url ? '<p class="hint">The full privacy policy and terms will be linked here. Until then, ask us anything at the address below.</p>' : ''}
      ${row('settings-guru-delete', 'Delete all my Guru data', 'Private chat, saved notes, checklist and ratings')}`)}
    ${group('Notifications', 'set-notifications', data._notificationsError ? '<p class="hint">Your notification choices could not be loaded. Pull down or try again later.</p>' : `
      <form id="settings-notifications">${NOTIFICATION_KINDS.map((k) => `<label class="settings-switch"><span><strong>${safe(k.label)}</strong><small>${safe(k.hint)}</small></span><input type="checkbox" role="switch" name="notify_${k.key}" ${prefs[k.key] ? 'checked' : ''}></label>`).join('')}
      <button type="submit" class="primary">Save notification choices</button>
      ${data._notificationsSaved ? '<p role="status" class="save-note form-status">Saved.</p>' : ''}${data._notificationsErrorText ? `<p role="alert" class="warn">${safe(data._notificationsErrorText)}</p>` : ''}</form>
      ${pushLine(s, safe)}`)}
    ${group('Help', 'set-help', `
      <div class="settings-faq">${FAQ.map(([q, a]) => `<details><summary>${safe(q)}</summary><p>${safe(a)}</p></details>`).join('')}</div>
      <a class="settings-row" href="mailto:${safe(s.support || 'hello@dhashu.com')}"><span>Contact support</span><small>${safe(s.support || 'hello@dhashu.com')}</small><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="mail" aria-hidden="true"></i></span></a>
      ${row('settings-report', 'Report a problem', 'Tell us what went wrong')}`)}
    ${group('About', 'set-about', `
      <p class="settings-fact"><span>Version</span><strong id="settings-version">${safe(s.version || '—')}</strong></p>
      <p class="settings-fact"><span>Build</span><strong id="settings-build">${safe(s.build || '—')}</strong></p>
      <details><summary>Open-source licences</summary><ul class="settings-list">${LICENCES.map(([n, l]) => `<li>${safe(n)} — ${safe(l)}</li>`).join('')}</ul></details>
      ${c.delete_account_url ? link(safe(c.delete_account_url), 'How account deletion works') : ''}`)}
    <section class="card settings-group danger-zone" aria-labelledby="set-delete"><h2 id="set-delete">Delete account</h2>
      <p class="hint">You have 30 days to change your mind by signing in again.</p>
      <button type="button" id="settings-delete" class="danger">Delete account</button></section>`;
}

export function bind(root, ctx) {
  // push batch: this phone's push actions (Open phone settings / turn notifications on).
  root.querySelector('#settings-push-open')?.addEventListener('click', () => ctx.settings?.openPushSettings?.());
  root.querySelector('#settings-push-enable')?.addEventListener('click', () => ctx.settings?.enablePush?.());
  const s = ctx.settings || {};
  root.querySelector('#settings-password')?.addEventListener('click', () => s.changePassword?.());
  root.querySelector('#settings-signout')?.addEventListener('click', () => s.signOut?.());
  root.querySelector('#settings-signout-all')?.addEventListener('click', () => s.signOutAll?.());
  root.querySelector('#settings-app-lock')?.addEventListener('change', (e) => s.setLock?.(e.target.checked));
  root.querySelectorAll('input[name="settings-lock-after"]').forEach((input) => input.addEventListener('change', () => { if (input.checked) s.setLockAfter?.(input.value); }));
  root.querySelector('#settings-report')?.addEventListener('click', () => ctx.navigateTo('report'));
  root.querySelector('#settings-payments')?.addEventListener('click', () => ctx.navigateTo('payments'));
  root.querySelector('#settings-refund-policy')?.addEventListener('click', (e) => { e.preventDefault(); ctx.payments?.openPolicy?.(); });
  root.querySelectorAll('[data-open-avatar]').forEach((b) => b.addEventListener('click', () => ctx.navigateTo('avatar')));
  root.querySelector('#settings-delete')?.addEventListener('click', () => s.deleteAccount?.());
  root.querySelector('#settings-guru-delete')?.addEventListener('click', () => s.deleteGuruData?.());
  root.querySelector('#settings-notifications')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    // Field names are prefixed: an input named "matches" would shadow form.matches() (DOM clobbering).
    const preferences = Object.fromEntries(NOTIFICATION_KINDS.map((k) => [k.key, form.has('notify_' + k.key)]));
    ctx.run(async () => {
      try {
        const saved = await ctx.session.put('/api/v1/settings/notifications', {preferences});
        // Server-confirmed: the saved copy must match what was sent.
        const same = NOTIFICATION_KINDS.every((k) => !!saved.preferences?.[k.key] === preferences[k.key]);
        ctx.patch({...ctx.data, notifications: saved, _notificationsSaved: same, _saved: same, _notificationsErrorText: same ? '' : 'Your choices could not be confirmed. Please try again.'});
      } catch (err) {
        ctx.patch({...ctx.data, notifications: {...(ctx.data.notifications || {}), preferences}, _notificationsSaved: false, _saved: false, _notificationsErrorText: sentence(err)});
      }
    });
  });
}
