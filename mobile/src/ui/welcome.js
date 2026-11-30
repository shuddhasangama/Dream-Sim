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

export function seen(store) {
  try { return store?.getItem(SEEN_FLAG) === '1'; } catch { return true; }   // storage blocked: never trap the member
}
export function markSeen(store) {
  try { store?.setItem(SEEN_FLAG, '1'); } catch { /* storage blocked */ }
}

export function render(index, safe) {
  const i = Math.max(0, Math.min(SLIDES.length - 1, index | 0));
  const s = SLIDES[i], last = i === SLIDES.length - 1;
  return `<main class="welcome" aria-roledescription="carousel" aria-label="How DhaShu works">
    <div class="welcome-top"><span class="eyebrow">HOW DHASHU WORKS</span><button type="button" id="welcome-skip" class="text-button">Skip</button></div>
    <section class="welcome-slide" aria-roledescription="slide" aria-label="${i + 1} of ${SLIDES.length}">
      <svg class="welcome-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${s.icon}</svg>
      <h1 id="welcome-title" tabindex="-1">${safe(s.title)}</h1>
      <p>${safe(s.body)}</p>
    </section>
    <div class="welcome-dots" aria-hidden="true">${SLIDES.map((_, n) => `<span class="${n === i ? 'is-active' : ''}"></span>`).join('')}</div>
    <p class="sr-only" role="status">Slide ${i + 1} of ${SLIDES.length}</p>
    <div class="welcome-actions">
      ${i > 0 ? '<button type="button" id="welcome-prev" class="secondary">Back</button>' : ''}
      <button type="button" id="welcome-next" class="primary">${last ? 'Get started' : 'Next'}</button>
    </div>
  </main>`;
}

export function bind(root, {index, onIndex, onDone}) {
  root.querySelector('#welcome-skip')?.addEventListener('click', onDone);
  root.querySelector('#welcome-prev')?.addEventListener('click', () => onIndex(index - 1));
  root.querySelector('#welcome-next')?.addEventListener('click', () => (index >= SLIDES.length - 1 ? onDone() : onIndex(index + 1)));
}
