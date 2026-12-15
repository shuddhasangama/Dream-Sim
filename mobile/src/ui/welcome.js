// ui-ux 2: three short, skippable slides before sign-in / sign-up, first launch only.
// Only a "seen" flag is stored on the device — never anything personal.
export const SEEN_FLAG = 'dhashu.welcomeSeen';

export const SLIDES = [
  {title: 'Start with your Vision', body: 'Tell us the life you want to build: kids, home, travel and the closeness that matters to you.',
    icon: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="0.8"/>'},
  {title: 'Only verified members', body: 'Everyone confirms their identity and background before they can match. No fake profiles.',
    icon: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>'},
  {title: 'A few matches each week', body: 'Each week you get a small number of compatible matches, then plan a real date together.',
    icon: '<rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M12 13.2c-1-1.3-3-0.6-2.6 1 .3 1.1 2.6 2.6 2.6 2.6s2.3-1.5 2.6-2.6c.4-1.6-1.6-2.3-2.6-1z"/>'},
];

// While background checks are switched off on the server (app config verification_required: false) the app must
// not promise verified members.
export const UNCHECKED_SLIDE = {title: 'Your privacy first', body: 'Your phone number is never shown, and your name stays hidden from a match until after your first date. You can report or block anyone.', icon: SLIDES[1].icon};
export const slidesFor = (checksOff) => checksOff ? SLIDES.map((s, i) => (i === 1 ? UNCHECKED_SLIDE : s)) : SLIDES;

export function seen(store) {
  try { return store?.getItem(SEEN_FLAG) === '1'; } catch { return true; }   // storage blocked: never trap the member
}
export function markSeen(store) {
  try { store?.setItem(SEEN_FLAG, '1'); } catch { /* storage blocked */ }
}

// Shared slide component (welcome slides, and the Guru intro reuses it).
export function renderSlides({slides, index, safe, label, eyebrow, prefix, tag = 'main', extraClass = '', doneLabel = 'Get started'}) {
  const i = Math.max(0, Math.min(slides.length - 1, index | 0));
  const s = slides[i], last = i === slides.length - 1;
  return `<${tag} class="welcome ${extraClass}" aria-roledescription="carousel" aria-label="${safe(label)}">
    <div class="welcome-top"><span class="eyebrow">${safe(eyebrow)}</span><button type="button" id="${prefix}-skip" class="text-button">Skip</button></div>
    <section class="welcome-slide" aria-roledescription="slide" aria-label="${i + 1} of ${slides.length}">
      <svg class="welcome-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${s.icon}</svg>
      <h1 id="${prefix}-title" tabindex="-1">${safe(s.title)}</h1>
      <p>${safe(s.body)}</p>
    </section>
    <div class="welcome-dots" aria-hidden="true">${slides.map((_, n) => `<span class="${n === i ? 'is-active' : ''}"></span>`).join('')}</div>
    <p class="sr-only" role="status">Slide ${i + 1} of ${slides.length}</p>
    <div class="welcome-actions">
      ${i > 0 ? `<button type="button" id="${prefix}-prev" class="secondary">Back</button>` : ''}
      <button type="button" id="${prefix}-next" class="primary">${last ? safe(doneLabel) : 'Next'}</button>
    </div>
  </${tag}>`;
}

export function bindSlides(root, {prefix, count, index, onIndex, onDone}) {
  root.querySelector(`#${prefix}-skip`)?.addEventListener('click', onDone);
  root.querySelector(`#${prefix}-prev`)?.addEventListener('click', () => onIndex(index - 1));
  root.querySelector(`#${prefix}-next`)?.addEventListener('click', () => (index >= count - 1 ? onDone() : onIndex(index + 1)));
}

export function render(index, safe, {checksOff = false} = {}) {
  return renderSlides({slides: slidesFor(checksOff), index, safe, label: 'How DhaShu works', eyebrow: 'HOW DHASHU WORKS', prefix: 'welcome'});
}

export function bind(root, {index, onIndex, onDone}) {
  bindSlides(root, {prefix: 'welcome', count: SLIDES.length, index, onIndex, onDone});
}
