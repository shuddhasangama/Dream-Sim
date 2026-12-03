// dec3 phone fixes E1 (owner, 3 Dec): on every page, opening a dropdown / accordion closes the one that was open
// ("How it works", Verification sections, Home folds, Stats / Vision sections, the Week video fold).
// It follows the member's own tap only (a click on a <summary> or an explainer header; Enter / Space fire click
// too), never a section opened by code, so a screen can still open a section for the member. A section inside the
// opened one (or holding it) is left alone, and a sheet / dialog is its own scope. Closing a fold with a video
// pauses it at once (ui/videoPlayer.js does that in the same tap).

const SCOPE = '.p-sheet, dialog, [role="dialog"], [role="alertdialog"], main';

export function scopeOf(el, doc = el?.ownerDocument) {
  return el?.closest?.(SCOPE) || doc;
}

const related = (a, b) => a === b || a.contains(b) || b.contains(a);

export function closeOthers(keep, scope = scopeOf(keep)) {
  if (!keep || !scope?.querySelectorAll) return 0;
  let closed = 0;
  scope.querySelectorAll('details[open]').forEach((d) => {
    if (related(d, keep) || d.closest('[data-multi-open]') || scopeOf(d) !== scope) return;
    d.querySelectorAll('video').forEach((v) => v.pause?.());                // silent at once, same tap
    d.open = false; closed += 1;
  });
  scope.querySelectorAll('[data-explainer].is-open').forEach((box) => {
    if (related(box, keep) || scopeOf(box) !== scope) return;
    const head = box.querySelector('.explainer-head');
    if (head?.getAttribute('aria-expanded') === 'true') { head.click(); closed += 1; }   // its own close + animation
  });
  return closed;
}

export function bindOneOpen(doc = globalThis.document) {
  if (!doc?.addEventListener || doc.__oneOpen) return;
  doc.__oneOpen = true;
  doc.addEventListener('click', (e) => {
    const target = e.target;
    if (!target?.closest) return;
    const summary = target.closest('summary');
    if (summary) {
      const fold = summary.parentElement;
      if (fold?.tagName === 'DETAILS' && !fold.open) closeOthers(fold);      // it is about to open
      return;
    }
    const head = target.closest('.explainer-head');
    if (head && head.getAttribute('aria-expanded') !== 'true') {
      const box = head.closest('[data-explainer]');
      if (box) closeOthers(box);
    }
  }, true);
}
