// dec3 batch item 1a: ONE "How it works" dropdown for the whole app (admin has the same pattern in dashboard.js).
// Closed: info icon, DM Sans 600 title, optional chip, chevron that turns 180°. Open: the height grows 250 ms, the
// content fades in, steps read as a numbered mini-timeline. Full-row 48 px header button, aria-expanded /
// aria-controls, Enter/Space (a real button), open/closed remembered per page for the session; the first time a
// member sees one it starts open, after that closed. Reduced motion: no height or fade animation.
const SESSION = 'dhashu.explainers', SEEN = 'dhashu.explainersSeen';
const read = (store, k) => { try { return JSON.parse(globalThis[store]?.getItem(k) || '{}'); } catch { return {}; } };
const write = (store, k, v) => { try { globalThis[store]?.setItem(k, JSON.stringify(v)); } catch { /* storage blocked */ } };
export function isOpen(id, startClosed = false) {
  const session = read('sessionStorage', SESSION);
  if (id in session) return !!session[id];
  if (startClosed) return false;                   // dec3 phone fixes C: a page whose own content already says it
  return !read('localStorage', SEEN)[id];          // first sight: open; once seen: closed by default
}
export function remember(id, open) {
  write('sessionStorage', SESSION, {...read('sessionStorage', SESSION), [id]: !!open});
  write('localStorage', SEEN, {...read('localStorage', SEEN), [id]: true});
}
// steps: [[title, text], ...] (numbered timeline); body: extra HTML (already escaped) after the steps.
export function explainer({id, title, chip = '', steps = [], body = '', icon = 'info', startClosed = false}, safe) {
  const open = isOpen(id, startClosed);
  return `<section class="explainer ${open ? 'is-open' : ''}" data-explainer="${safe(id)}">
    <button type="button" class="explainer-head" id="${safe(id)}-head" aria-expanded="${open}" aria-controls="${safe(id)}-body">
      <span class="explainer-icon" aria-hidden="true"><i class="icon-slot" data-icon="${safe(icon)}" aria-hidden="true"></i></span>
      <span class="explainer-title">${safe(title)}</span>${chip ? `<span class="explainer-chip">${safe(chip)}</span>` : ''}
      <span class="explainer-chevron" aria-hidden="true"><i class="icon-slot" data-icon="expand" aria-hidden="true"></i></span>
    </button>
    <div class="explainer-body" id="${safe(id)}-body" role="region" aria-labelledby="${safe(id)}-head" ${open ? '' : 'hidden'}><div class="explainer-inner">
      ${steps.length ? `<ol class="explainer-steps">${steps.map(([t, x]) => `<li><strong>${safe(t)}</strong>${x ? `<span>${safe(x)}</span>` : ''}</li>`).join('')}</ol>` : ''}
      ${body}
    </div></div>
  </section>`;
}
export function bindExplainers(root) {
  const still = () => globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  root.querySelectorAll('[data-explainer]').forEach((box) => {
    const head = box.querySelector('.explainer-head'), body = box.querySelector('.explainer-body');
    if (!head || head.dataset.bound) return;
    head.dataset.bound = '1';
    if (box.classList.contains('is-open')) remember(box.dataset.explainer, true);   // seen
    head.addEventListener('click', () => {
      const open = head.getAttribute('aria-expanded') !== 'true';
      head.setAttribute('aria-expanded', String(open)); box.classList.toggle('is-open', open);
      remember(box.dataset.explainer, open);
      if (!open) body.querySelectorAll('video').forEach((v) => v.pause());   // silent at once, not after the close animation
      if (still() || !body.animate) { body.hidden = !open; return; }
      if (open) {
        body.hidden = false; const h = body.scrollHeight;
        body.animate([{height: '0px', opacity: 0}, {height: h + 'px', opacity: 1}], {duration: 250, easing: 'cubic-bezier(.2,.7,.2,1)'});
      } else {
        const h = body.scrollHeight;
        body.animate([{height: h + 'px', opacity: 1}, {height: '0px', opacity: 0}], {duration: 200, easing: 'ease-out'}).onfinish = () => { if (head.getAttribute('aria-expanded') === 'false') body.hidden = true; };
      }
    });
  });
}
