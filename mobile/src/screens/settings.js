import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {dayMonth} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {sentence} from '../errors.js';
import {expectExternal} from '../appLock.js';
import {avatarMarkup, uploadPrompt} from '../ui/avatar.js';
import {statusChip} from '../ui/chip.js';
import {confirmAction} from '../ui/confirmSheet.js';
import {takeSelfie, captureError} from './avatar.js';
import {policyUrl} from '../ui/policyLinks.js';   // Play launch: https-only policy links
// e2e-flow 8: Settings, grouped. Account (phone, change password, sign out, sign out of
// all devices), Security (app lock; active-session listing is not offered by the server,
// so "sign out of all devices" is the control), Privacy (what is shared and when, policy
// links), Notifications (preferences saved on the server; push itself is off until
// Firebase is set up — docs/PUSH.md), Help (FAQ, contact, report a problem),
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
  const [prefs, password, notices, avatar] = await Promise.allSettled([
    session.get('/api/v1/settings/notifications'),
    session.get('/api/v1/auth/password/status'),
    session.get('/api/v1/security/notices'),
    session.get('/api/v1/profile/avatar'),   // dec3: tap the avatar to make a new one (one parallel round)
  ]);
  if (prefs.status === 'rejected' && prefs.reason?.status === 401) throw prefs.reason;
  return {
    notifications: prefs.status === 'fulfilled' ? prefs.value : null,
    _notificationsError: prefs.status === 'rejected',
    phone: password.status === 'fulfilled' ? password.value.phone : null,
    passwordSet: password.status === 'fulfilled' ? !!password.value.password_set : null,
    notices: notices.status === 'fulfilled' ? (notices.value.notices || []) : [],
    avatar: avatar.status === 'fulfilled' ? avatar.value : null,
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
// dec3 phone fixes O3: a legal page row, same row style and chevron. bind() opens data-legal-url in the in-app browser.
const attr = (v) => String(v).replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
const legalRow = (id, label, url) => `<a class="settings-row" href="#" id="${id}" data-legal-url="${attr(url)}"><span>${label}</span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></a>`;
export function legalLinks(config) {
  const c = config || {};
  return {privacy: policyUrl(c.privacy_url) || '/privacy', deletion: policyUrl(c.delete_account_url) || '/delete-account', terms: policyUrl(c.terms_url)};
}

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
// dec3 (Settings): tap the avatar for a new one. A sheet with the current avatar and, once made, two new
// options as a preview. Save keeps the chosen new one; Cancel keeps the current one (nothing changes).
// The server allows it once every 30 days, 5 times in all (avatar_service.regenerate). Sooner than that, support
// decides (a prefilled email). The replaced avatar can be deleted only after the new one has been saved.
let sheet = null;   // null | 'open'  (module state: survives the re-renders while it is being made)
let choice = null, pollTimer = null, selfie = null;
export function resetAvatarSheet() { sheet = null; choice = null; selfie = null; clearTimeout(pollTimer); pollTimer = null; }
// The prefilled email. No photo and no phone number: support finds the account from the address or asks.
export function supportMail(a, {userId = ''} = {}) {
  const body = ['Hello DhaShu support,', '', 'I would like to make a new avatar before my next one is due.', 'Reason: ', '',
    `New avatars made so far: ${a?.regenerations_used ?? 0} of ${a?.regenerations_max ?? 5}`,
    a?.regenerate_after ? `Next one due: ${dayMonth(a.regenerate_after)}` : '', userId ? `Member reference: ${userId}` : ''].filter((x, i) => x || i < 5).join('\n');
  return `mailto:${encodeURIComponent(a?.support_email || 'hello@dhashu.com').replace('%40', '@')}?subject=${encodeURIComponent('Request: new avatar')}&body=${encodeURIComponent(body)}`;
}
const leftLine = (a) => a.regenerations_left == null ? '' : `<p class="avatar-regen-left">${a.regenerations_left} of ${a.regenerations_max} new avatars left</p>`;
const oldAvatar = (a, safe) => a.can_delete_previous && a.previous_avatar ? `<div class="avatar-regen-old"><img src="${safe(a.previous_avatar)}" alt="Your old avatar"><span>Your old avatar. Only you can see it.</span><button type="button" class="text-button" id="avatar-old-delete">Delete</button></div>` : '';
export function avatarSheet(a, safe, {error = '', userId = ''} = {}) {
  if (!sheet || !a) return '';
  const staged = selfie || (a.needs_selfie ? a.verified_selfie_preview : null);
  const current = a.avatar?.photo;
  const making = a.regenerating && ['queued', 'submitting'].includes(a.state);
  const ready = a.regenerating && a.state === 'ready' && (a.options || []).length === 2;
  const head = `<h2 id="avatar-sheet-title">${ready ? 'Choose your new avatar' : 'Make a new avatar'}</h2>`;
  let body;
  if (ready) {
    body = `<p>Preview only. Your current avatar stays until you save.</p>
      <div class="avatar-regen-grid" role="radiogroup" aria-label="New avatar options">
        <figure class="avatar-regen-current"><img src="${safe(current)}" alt="Your current avatar"><figcaption>Current</figcaption></figure>
        ${a.options.map((src, i) => `<button type="button" role="radio" class="avatar-regen-option ${choice === i ? 'is-chosen' : ''}" aria-checked="${choice === i}" data-avatar-choice="${i}"><img src="${safe(src)}" alt="New option ${i + 1}"><span>Option ${i + 1}</span></button>`).join('')}
      </div>
      <div class="sheet-actions"><button type="button" class="primary" id="avatar-regen-save" ${choice === null ? 'disabled aria-describedby="avatar-regen-why"' : ''}>Save</button>
        <button type="button" class="secondary" id="avatar-regen-cancel">Cancel</button></div>
      ${choice === null ? '<p class="hint" id="avatar-regen-why">Choose one of the two new options to save it.</p>' : ''}`;
  } else if (making) {
    body = `<p role="status" aria-live="polite">Making two new options from your stored selfie. This takes about a minute; you can close this and come back.</p>
      <div class="avatar-regen-grid" aria-hidden="true"><figure class="avatar-regen-current"><img src="${safe(current)}" alt=""><figcaption>Current</figcaption></figure><span class="sk avatar-regen-sk"></span><span class="sk avatar-regen-sk"></span></div>
      <div class="sheet-actions"><button type="button" class="secondary" id="avatar-regen-close">Close</button></div>`;
  } else if (a.needs_selfie && !staged) {
    body = `<div class="avatar-regen-grid is-single"><figure class="avatar-regen-current"><img src="${safe(current)}" alt="Your current avatar"><figcaption>Current</figcaption></figure></div>
      ${leftLine(a)}<p>We removed your earlier selfie to protect your privacy. Take a new one to make two new options. Your current avatar stays unless you save a new one.</p>
      <div class="sheet-actions"><button type="button" class="primary" id="avatar-regen-selfie">Take a new selfie</button>
        <button type="button" class="secondary" id="avatar-regen-close">Cancel</button></div>`;
  } else if (a.can_regenerate || (a.needs_selfie && staged)) {
    body = `<div class="avatar-regen-grid is-single"><figure class="avatar-regen-current"><img src="${safe(current)}" alt="Your current avatar"><figcaption>Current</figcaption></figure>${a.needs_selfie ? `<figure class="avatar-regen-current"><img src="${safe(staged)}" alt="Your new selfie"><figcaption>New selfie</figcaption></figure>` : ''}</div>
      ${leftLine(a)}<p>We make two new options from ${a.needs_selfie ? 'this selfie' : 'the selfie you already took'}. Your current avatar stays unless you save a new one. Once every ${safe(a.regenerate_every_days || 30)} days.</p>
      <details class="dl-consent-again"><summary>Tapping Make new options agrees to this</summary><p>${safe(a.regenerate_consent_text)}</p></details>
      <div class="sheet-actions"><button type="button" class="primary" id="avatar-regen-start">Make new options</button>
        ${a.needs_selfie && selfie ? '<button type="button" class="secondary" id="avatar-regen-selfie">Retake selfie</button>' : ''}
        <button type="button" class="secondary" id="avatar-regen-close">Cancel</button></div>`;
  } else {
    const when = a.regenerate_after ? dayMonth(a.regenerate_after) : '';
    body = `<div class="avatar-regen-grid is-single"><figure class="avatar-regen-current"><img src="${safe(current)}" alt="Your current avatar"><figcaption>Current</figcaption></figure></div>
      <p role="status">${a.regenerations_left === 0 ? `You have made all ${safe(a.regenerations_max)} new avatars.` : when ? `You can make a new avatar once every ${safe(a.regenerate_every_days || 30)} days. Next one from ${safe(when)}.` : 'A new avatar cannot be made right now.'}${a.can_request_support ? ' Need one sooner? Ask our team.' : ''}</p>
      <div class="sheet-actions">${a.can_request_support ? `<a class="primary avatar-support" id="avatar-regen-support" href="${safe(supportMail(a, {userId}))}">Request to Customer Support</a>` : ''}<button type="button" class="secondary" id="avatar-regen-close">Close</button></div>`;
  }
  return `<div class="confirm-backdrop" id="avatar-sheet-backdrop"></div><section class="confirm-sheet avatar-regen-sheet" role="dialog" aria-modal="true" aria-labelledby="avatar-sheet-title" id="avatar-sheet">${head}${error ? `<p role="alert" class="warn">${safe(error)}</p>` : ''}${body}${ready || making ? '' : oldAvatar(a, safe)}</section>`;
}
export function render(ctx) {
  const {data, safe, settings: s = {}} = ctx;
  if (!data) return skeleton('settings');
  const prefs = data.notifications?.preferences || {};
  const c = s.config || {};
  // dec3 phone fixes O3 (owner, 3 Dec): "Legal & privacy", always shown. Privacy policy and How account deletion
  // works use the server's https links, else our own pages (/privacy, /delete-account on the API host); Terms only
  // when terms_url is set. All open in the in-app browser, like the refund policy.
  const legal = legalLinks(c);
  return `<section class="intro"><h1 id="settings-title" tabindex="-1">Settings</h1></section>
    ${group('Account', 'set-account', `
      ${(() => { const photo = data.avatar?.avatar?.photo || s.avatarPhoto;
        return photo ? `<button type="button" class="settings-avatar settings-avatar-btn" id="settings-avatar" aria-haspopup="dialog">${avatarMarkup({photo, name: s.displayName, size: 'md', alt: ''}, safe)}<span><strong>Your avatar</strong><small>Tap to make a new one</small></span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></button>`
          : `<div class="settings-avatar">${avatarMarkup({photo, name: s.displayName, size: 'md', alt: 'Your avatar'}, safe)}${uploadPrompt(false, safe, 'settings-avatar-prompt')}</div>`; })()}
      ${''/* dec3 phone fixes L/L2: the row (and its badge, the Home header chip's look) opens Verification directly */}
      ${s.checksOff ? '' : `<button type="button" id="settings-verification" class="settings-row settings-row-status"><span>Verification</span><small>${s.verified ? 'Your checks and receipt' : 'Finish verifying to receive matches'}</small><span class="verify-pill settings-status ${s.verified ? 'is-verified' : 'is-pending'}"><i class="icon-slot" data-icon="${s.verified ? 'check' : 'unverified'}" aria-hidden="true"></i>${s.verified ? 'Verified' : 'Verify'}</span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></button>`}
      <p class="settings-fact"><span>Phone</span><strong>${safe(maskPhone(data.phone))}</strong></p>
      ${row('settings-password', data.passwordSet === false ? 'Set your password' : 'Change password', 'Confirmed with an SMS code')}
      ${row('settings-signout', 'Sign out')}
      ${row('settings-signout-all', 'Sign out of all devices', 'Every phone signed in to your account')}`)}
    ${group('Payments', 'set-payments', `
      ${row('settings-payments', 'Payments and receipts', 'History, receipts and your Guru subscription')}`)}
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
      ${row('settings-guru-delete', 'Delete all my Guru data', 'Private chat, saved notes, checklist and ratings')}`)}
    ${group('Notifications', 'set-notifications', data._notificationsError ? '<p class="hint">Your notification choices could not be loaded. Pull down or try again later.</p>' : `
      <form id="settings-notifications">${NOTIFICATION_KINDS.map((k) => `<label class="settings-switch"><span><strong>${safe(k.label)}</strong><small>${safe(k.hint)}</small></span><input type="checkbox" role="switch" name="notify_${k.key}" ${prefs[k.key] ? 'checked' : ''}></label>`).join('')}
      <button type="submit" class="primary">Save notification choices</button>
      ${data._notificationsSaved ? '<p role="status" class="save-note form-status">Saved.</p>' : ''}${data._notificationsErrorText ? `<p role="alert" class="warn">${safe(data._notificationsErrorText)}</p>` : ''}</form>
      ${pushLine(s, safe)}`)}
    ${group('Help', 'set-help', `
      <div class="settings-faq">${FAQ.filter(([q]) => !(s.checksOff && q === 'Why do I need to be verified?')).map(([q, a]) => `<details><summary>${safe(q)}</summary><p>${safe(a)}</p></details>`).join('')}</div>
      <a class="settings-row" href="mailto:${safe(s.support || 'hello@dhashu.com')}"><span>Contact support</span><small>${safe(s.support || 'hello@dhashu.com')}</small><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="mail" aria-hidden="true"></i></span></a>
      ${row('settings-report', 'Report a problem', 'Tell us what went wrong')}`)}
    ${group('About', 'set-about', `
      <p class="settings-fact"><span>Version</span><strong id="settings-version">${safe(s.version || '—')}</strong></p>
      <p class="settings-fact"><span>Build</span><strong id="settings-build">${safe(s.build || '—')}</strong></p>
      <details><summary>Open-source licences</summary><ul class="settings-list">${LICENCES.map(([n, l]) => `<li>${safe(n)} — ${safe(l)}</li>`).join('')}</ul></details>`)}
    ${group('Legal &amp; privacy', 'set-legal', `
      ${legalRow('settings-privacy-policy', 'Privacy policy', legal.privacy)}
      <a class="settings-row" href="#" id="settings-refund-policy"><span>Refund &amp; cancellation policy</span><span aria-hidden="true" class="settings-chevron"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></span></a>
      ${legalRow('settings-deletion-info', 'How account deletion works', legal.deletion)}
      ${legal.terms ? legalRow('settings-terms', 'Terms of use', legal.terms) : ''}`)}
    <section class="card settings-group danger-zone" aria-labelledby="set-delete"><h2 id="set-delete">Delete account</h2>
      <p class="hint">You have 30 days to change your mind by signing in again.</p>
      <button type="button" id="settings-delete" class="danger">Delete account</button>
      ${legalRow('settings-delete-info', 'How account deletion works', legal.deletion)}</section>
    ${avatarSheet(data.avatar, safe, {error: data._avatarError || '', userId: ctx.journey?.user?.user_id || ''})}`;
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
  // Legal & privacy rows open in the in-app browser, like the refund policy (a /path is on our API host).
  root.querySelectorAll('[data-legal-url]').forEach((a) => a.addEventListener('click', (e) => {
    e.preventDefault();
    const url = a.getAttribute('data-legal-url');
    if (url && (/^\/[^/]/.test(url) || policyUrl(url))) Promise.resolve(ctx.payments?.openLink?.(url)).catch(() => {});
  }));
  root.querySelectorAll('[data-open-avatar]').forEach((b) => b.addEventListener('click', () => ctx.navigateTo('avatar')));
  root.querySelector('#settings-verification')?.addEventListener('click', () => ctx.navigateTo('verify'));
  bindAvatarSheet(root, ctx);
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

function bindAvatarSheet(root, ctx) {
  const a = ctx.data?.avatar;
  const show = (next) => { ctx.patch(next); ctx.rerender?.(); };   // patch alone stores; a tap outside run() also paints
  const reload = async () => { const avatar = await ctx.session.get('/api/v1/profile/avatar'); if (sheet) show({...ctx.data, avatar, _avatarError: ''}); return avatar; };
  const fail = (err) => ctx.patch({...ctx.data, _avatarError: sentence(err)});
  root.querySelector('#settings-avatar')?.addEventListener('click', () => { sheet = 'open'; choice = null; selfie = null; show({...ctx.data, _avatarError: ''}); });
  const close = () => { resetAvatarSheet(); show({...ctx.data, _avatarError: ''}); root.querySelector('#settings-avatar')?.focus?.({preventScroll: true}); };
  root.querySelector('#avatar-regen-close')?.addEventListener('click', close);
  root.querySelector('#avatar-sheet-backdrop')?.addEventListener('click', () => { if (!root.querySelector('#avatar-regen-save')) close(); });
  root.querySelector('#avatar-sheet')?.addEventListener('keydown', (e) => { if (e.key === 'Escape') { if (root.querySelector('#avatar-regen-cancel')) root.querySelector('#avatar-regen-cancel').click(); else close(); } });
  root.querySelector('#avatar-regen-start')?.addEventListener('click', () => ctx.run(async () => {
    try { const photo = selfie || a.verified_selfie_preview; if (a.needs_selfie && photo) await ctx.session.post('/api/v1/profile/avatar/selfie', {image: photo});
      selfie = null; const avatar = await ctx.session.post('/api/v1/profile/avatar/regenerate', {consent: true, consent_version: a.regenerate_consent_version}); ctx.patch({...ctx.data, avatar, _avatarError: ''}); }
    catch (err) { fail(err); }
  }));
  root.querySelector('#avatar-regen-selfie')?.addEventListener('click', () => ctx.run(async () => {
    try { const photo = await takeSelfie(); if (photo) selfie = photo; ctx.patch({...ctx.data, _avatarError: photo ? '' : 'Photo not used. Nothing was uploaded.'}); }
    catch (err) { ctx.patch({...ctx.data, _avatarError: captureError(err)}); }
  }));
  root.querySelector('#avatar-regen-support')?.addEventListener('click', () => expectExternal('mail'));
  root.querySelector('#avatar-old-delete')?.addEventListener('click', async () => {
    if (!(await confirmAction({title: 'Delete your old avatar?', body: 'It is removed for good. Your current avatar stays as it is.', confirm: 'Delete old avatar', cancel: 'Keep it', danger: true}))) return;
    ctx.run(async () => {
      try { const avatar = await ctx.session.delete('/api/v1/profile/avatar'); ctx.patch({...ctx.data, avatar, _avatarError: ''}); }
      catch (err) { fail(err); }
    });
  });
  root.querySelectorAll('[data-avatar-choice]').forEach((b) => b.addEventListener('click', () => { choice = Number(b.dataset.avatarChoice); show({...ctx.data}); }));
  root.querySelector('#avatar-regen-save')?.addEventListener('click', () => ctx.run(async () => {
    if (choice === null) return;
    try {
      const avatar = await ctx.session.post('/api/v1/profile/avatar/accept', {index: choice});
      resetAvatarSheet(); ctx.patch({...ctx.data, avatar, _avatarError: '', _saved: true});
      await ctx.refreshProfile?.();   // Home and the header pick up the new picture
    } catch (err) { fail(err); }
  }));
  root.querySelector('#avatar-regen-cancel')?.addEventListener('click', () => ctx.run(async () => {
    try { const avatar = await ctx.session.post('/api/v1/profile/avatar/keep', {}); resetAvatarSheet(); ctx.patch({...ctx.data, avatar, _avatarError: ''}); }
    catch (err) { fail(err); }
  }));
  // While the new options are being made and the sheet is open: look again every few seconds (no spinner).
  clearTimeout(pollTimer); pollTimer = null;
  if (sheet && a?.regenerating && ['queued', 'submitting'].includes(a.state)) {
    pollTimer = setTimeout(() => { if (sheet) reload().catch(() => {}); }, Number(globalThis.__avatarPollMs) || 4000);
  }
  const box = root.querySelector('#avatar-sheet');
  if (box && !box.contains(document.activeElement)) box.querySelector('button')?.focus?.({preventScroll: true});
}
