// ui-ux 10 + 12: instant press feedback and a busy button. The app re-renders the
// whole screen while an action runs, so the pressed button is remembered by a stable
// signature and marked again after each render: pressed state + small spinner +
// "Saving…" for Save buttons. The global busy flag already blocks a second tap.
export function signature(el) {
  const b = el?.closest?.('button, [role="button"]');
  if (!b) return null;
  if (b.id) return `#${b.id}`;
  const form = b.closest('form');
  const text = (b.textContent || '').trim().slice(0, 60);
  return `${form?.id ? `form#${form.id} ` : ''}button::${text}`;
}

export function find(root, sig) {
  if (!sig) return null;
  if (sig.startsWith('#')) { try { return root.querySelector(sig); } catch { return null; } }
  const [scope, text] = sig.split('button::');
  const within = scope.trim() ? root.querySelector(scope.trim()) : root;
  return [...(within?.querySelectorAll('button') || [])].find((b) => (b.textContent || '').trim().slice(0, 60) === text) || null;
}

export const isSaveLabel = (text) => /^\s*save\b/i.test(String(text || ''));

export function markBusy(root, sig) {
  const b = find(root, sig);
  if (!b || b.classList.contains('is-busy')) return b;
  b.classList.add('is-busy');
  b.setAttribute('aria-busy', 'true');
  b.disabled = true;
  if (isSaveLabel(b.textContent)) b.textContent = 'Saving…';
  b.insertAdjacentHTML('afterbegin', '<span class="spinner" aria-hidden="true"></span>');
  return b;
}

// Records the last pressed button (capture phase, before the action starts).
export function trackPresses(doc, onPress) {
  const record = (e) => { const sig = signature(e.target); if (sig) onPress(sig); };
  doc.addEventListener('click', record, true);
  doc.addEventListener('submit', (e) => { const sig = signature(e.submitter || e.target.querySelector('button[type="submit"], button:not([type])')); if (sig) onPress(sig); }, true);
}
