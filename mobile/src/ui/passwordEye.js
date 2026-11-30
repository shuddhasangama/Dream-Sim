// ui-ux 18: show / hide password. The input keeps its own autocomplete attribute;
// only its type flips. The button is a real 44 px button with a changing label.
const EYE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 5.1A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17.6 17.6 0 0 0 2 12s3.6 7 10 7a10 10 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';

// Wraps every password input inside `root` (idempotent, so it is safe after each render).
export function bindEyes(root) {
  root.querySelectorAll('input[type="password"], input[data-password-shown]').forEach((input) => {
    if (input.parentElement?.classList.contains('password-wrap')) return;
    const wrap = input.ownerDocument.createElement('span');
    wrap.className = 'password-wrap';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const btn = input.ownerDocument.createElement('button');
    btn.type = 'button';
    btn.className = 'password-eye';
    wrap.appendChild(btn);
    paint(input, btn);
    btn.addEventListener('click', () => { toggle(input, btn); input.focus(); });
  });
}

export function toggle(input, btn) {
  const show = input.type === 'password';
  input.type = show ? 'text' : 'password';
  if (show) input.dataset.passwordShown = '1'; else delete input.dataset.passwordShown;
  paint(input, btn);
  return show;
}

function paint(input, btn) {
  const shown = input.type !== 'password';
  btn.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
  btn.setAttribute('aria-pressed', shown ? 'true' : 'false');
  btn.innerHTML = shown ? EYE_OFF : EYE;
}
