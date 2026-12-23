// ui-ux 8: one shared, accessible confirm sheet for risky actions (delete account,
// leave a relationship, sign out, discard unsaved changes, exit the app). Replaces
// window.confirm. Lives outside #app so re-renders never close it by accident.
// ask() resolves true (confirmed) or false (cancelled: button, backdrop, Escape or
// Android back). Focus moves into the sheet and is trapped there; it returns to the
// element that opened it.
// Help text: `html` is fixed markup written in our own code (never user or server text) shown instead of `body`;
// `cancel: false` leaves one button that closes the sheet.
export const PRESETS = {
  discard: {title: 'Leave without saving?', body: 'You have unsaved changes. If you leave now they will be lost.', confirm: 'Leave', cancel: 'Keep editing', danger: true},
  exit: {title: 'Exit DhaShu?', body: 'You will stay signed in.', confirm: 'Exit', cancel: 'Stay'},
  signOut: {title: 'Sign out?', body: 'You will need your phone number and password to sign in again.', confirm: 'Sign out', cancel: 'Cancel'},
  signOutAll: {title: 'Sign out of all devices?', body: 'Every phone signed in to your account, including this one, will be signed out.', confirm: 'Sign out everywhere', cancel: 'Cancel', danger: true},
  deleteAccount: {title: 'Delete your account?', body: 'You have 30 days to change your mind by signing in again. After that your account is removed.', confirm: 'Continue', cancel: 'Cancel', danger: true},
  refresh: {title: 'Refresh this screen?', body: 'Any unsaved edits on this screen will be discarded.', confirm: 'Refresh', cancel: 'Cancel', danger: true},
};

export function createConfirm(doc = document) {
  let host = null, resolver = null, opener = null;
  // Escape closes the sheet wherever focus is (even if it was moved off the sheet).
  const onKey = (e) => { if (host && e.key === 'Escape') { e.preventDefault(); close(false); } };
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  function close(result) {
    if (!host) return;
    host.remove(); host = null;
    doc.removeEventListener('keydown', onKey, true);
    doc.body.classList.remove('has-sheet');
    const done = resolver; resolver = null;
    try { opener?.focus?.(); } catch { /* opener gone after a re-render */ }
    done?.(result);
  }
  function ask(options = {}) {
    if (host) close(false);
    const o = typeof options === 'string' ? {...PRESETS[options]} : {...options};
    opener = doc.activeElement;
    host = doc.createElement('div');
    host.className = 'confirm-host';
    host.innerHTML = `<div class="confirm-backdrop" data-confirm="cancel"></div>
      <div class="confirm-sheet" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-body">
        <div class="p-sheet-handle" aria-hidden="true"></div>
        <h2 id="confirm-title">${esc(o.title || 'Are you sure?')}</h2>
        ${o.html ? `<div id="confirm-body" class="confirm-text">${o.html}</div>` : o.body ? `<p id="confirm-body">${esc(o.body)}</p>` : '<p id="confirm-body" class="sr-only">Confirm or cancel.</p>'}
        <div class="confirm-actions">
          <button type="button" class="${o.danger ? 'danger' : 'primary'}" data-confirm="ok">${esc(o.confirm || 'Confirm')}</button>
          ${o.cancel === false ? '' : `<button type="button" class="secondary" data-confirm="cancel">${esc(o.cancel || 'Cancel')}</button>`}
        </div>
      </div>`;
    doc.body.appendChild(host);
    doc.body.classList.add('has-sheet');
    doc.addEventListener('keydown', onKey, true);
    host.addEventListener('click', (e) => {
      const which = e.target.closest?.('[data-confirm]')?.dataset.confirm;
      if (which) close(which === 'ok');
    });
    host.addEventListener('keydown', (e) => {
      if (e.key !== 'Tab') return;
      const items = [...host.querySelectorAll('button')];
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && doc.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && doc.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    // Safe default focus: the non-destructive choice for a dangerous action.
    host.querySelector(o.danger ? '[data-confirm="cancel"].secondary' : '[data-confirm="ok"]')?.focus();
    return new Promise((resolve) => { resolver = resolve; });
  }
  return {ask, close, isOpen: () => !!host};
}

// One shared instance for the whole app (screens import confirmAction).
let shared = null, override = null;
export function confirmAction(options) {
  if (override) return Promise.resolve(override(options));
  if (!shared) shared = createConfirm(document);
  return shared.ask(options);
}
export const confirmOpen = () => !!shared?.isOpen();
export const closeConfirm = () => shared?.close(false);
// Tests only: answer every confirm with fn(options).
export function setConfirmImpl(fn) { override = fn; }
