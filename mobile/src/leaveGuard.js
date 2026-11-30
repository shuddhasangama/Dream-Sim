// vis-chem: warn before leaving a screen with unsaved changes. A screen arms the
// guard with a function that says whether it is dirty; navigation asks first.
// ui-ux 8/10: the question is asked with the shared confirm sheet (not window.confirm),
// so confirmLeave() may return a Promise<boolean>; callers always `await` it.
import {confirmAction, PRESETS} from './ui/confirmSheet.js';

let isDirty = null;
let ask = () => confirmAction(PRESETS.discard);

export const MESSAGE = 'You have unsaved changes. Leave without saving?';

export function arm(dirtyFn) { isDirty = dirtyFn; }
export function disarm() { isDirty = null; }

// true = go ahead (nothing unsaved, or the member chose to leave). A Promise when the
// answer comes from the confirm sheet.
export function confirmLeave() {
  if (!isDirty || !isDirty()) return true;
  const answer = ask(MESSAGE);
  const settle = (ok) => { if (ok) isDirty = null; return !!ok; };
  return answer && typeof answer.then === 'function' ? answer.then(settle) : settle(answer);
}

export function dirty() { return !!(isDirty && isDirty()); }

// Tests only: replace the question.
export function setAsk(fn) { ask = fn; }

if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', (event) => {
    if (dirty()) { event.preventDefault(); event.returnValue = MESSAGE; }
  });
}
