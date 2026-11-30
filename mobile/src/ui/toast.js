// ui-ux 7: one shared toast for short confirmations ("Saved ✓"). It lives outside the
// re-rendered #app, so a re-render never restarts or drops it. It sits above the tab
// bar (CSS), never over buttons, and hides itself. Errors are NOT toasts: field errors
// stay by their field and screen errors stay in the screen (role=alert).
export const TOAST_MS = 4000;

export function createToast(doc = document, {timeout = TOAST_MS, setTimer = setTimeout, clearTimer = clearTimeout} = {}) {
  // The toast carries id="notice" only while it holds a message, so it never clashes
  // with the in-screen error notice (role=alert) that uses the same id.
  let el = doc.querySelector('p.toast');
  if (!el) {
    el = doc.createElement('p');
    el.className = 'toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.setAttribute('aria-atomic', 'true');
    doc.body.appendChild(el);
  }
  let timer = null, last = '';
  const api = {
    element: el,
    get text() { return el.textContent; },
    get visible() { return el.classList.contains('is-visible'); },
    show(text) {
      const value = String(text || '');
      if (!value) return api.hide();
      last = value;
      el.id = 'notice';
      el.textContent = value;
      el.classList.add('is-visible');
      if (timer) clearTimer(timer);
      timer = setTimer(() => { el.classList.remove('is-visible'); timer = null; }, timeout);
    },
    // Shows a message only once: render() calls this on every pass.
    sync(text) { if (String(text || '') !== last) api.show(text); },
    hide() { if (timer) clearTimer(timer); timer = null; el.classList.remove('is-visible'); },
    clear() { api.hide(); el.textContent = ''; el.removeAttribute('id'); last = ''; },
    lifted(on) { el.classList.toggle('above-tabbar', !!on); },
  };
  return api;
}
