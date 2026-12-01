// ui-ux 18: show / hide password. The input keeps its own autocomplete attribute;
// only its type flips. The button is a real 44 px button with a changing label.
// Dec (one icon set): the shared icons. "Show" is the eye; "Hide" is the eye with a line (private).
import {icon} from '../icons.js';
const EYE = icon('eye', {size: 22});
const EYE_OFF = icon('private', {size: 22});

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
