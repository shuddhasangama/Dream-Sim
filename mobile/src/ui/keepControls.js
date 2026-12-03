// dec3 root cause ("checkboxes untick while a button is loading"): run() paints a busy frame of the SAME screen
// with root.innerHTML, rebuilt from the last SAVED data, so ticks and choices the member had just made (the very
// ones being saved) flipped back while the request ran. A busy repaint now carries the member's current control
// state across. Keyed by form + name + value, so a control that no longer exists is simply skipped.
const key = (el) => `${el.form?.id || el.closest('form,[id]')?.id || ''}|${el.name || el.id}|${el.type === 'checkbox' || el.type === 'radio' ? el.value : ''}`;
export function captureControls(root) {
  const out = new Map();
  root.querySelectorAll('main input, main select, main textarea').forEach((el) => {
    if (!el.name && !el.id) return;
    if (el.type === 'checkbox' || el.type === 'radio') out.set(key(el), {checked: el.checked});
    else if (el.type !== 'file' && el.type !== 'password' && el.type !== 'hidden') out.set(key(el), {value: el.value});
  });
  return out;
}
export function restoreControls(root, saved) {
  if (!saved?.size) return 0;
  let n = 0;
  root.querySelectorAll('main input, main select, main textarea').forEach((el) => {
    const s = saved.get(key(el));
    if (!s) return;
    if ('checked' in s && el.checked !== s.checked) { el.checked = s.checked; n += 1; }
    else if ('value' in s && el.value !== s.value) { el.value = s.value; n += 1; }
  });
  return n;
}
