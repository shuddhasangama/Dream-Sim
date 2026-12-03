// ui-ux 11: skeleton loaders in brand clay for each screen's first load, instead of a
// blank space or a bare "Loading…". Decorative (aria-hidden) with one status line.
const bar = (cls = '') => `<span class="sk sk-bar ${cls}"></span>`;
const ringCol = () => `<span class="sk-ring-col"><span class="sk sk-ring"></span>${bar('sk-ring-name')}${bar('sk-ring-status')}</span>`;
const card = (inner) => `<div class="sk-card">${inner}</div>`;

// speed-verify add-on 1: each shape follows its screen's real blocks (heights measured at
// 375 px), so nothing jumps when the content arrives (e2e/speed.spec.js checks positions).
const SHAPES = {
  // dec3 phone fixes K2 (owner, 3 Dec): design A's order and sizes (greeting, the white ring card with three 92 px
  // rings and their two text lines, the dark Next step card, the Week card), so nothing moves when Home arrives.
  dashboard: () => `<div class="sk-home-head"><div class="sk-guru-lines">${bar('sk-eyebrow')}${bar('sk-title')}</div><span class="sk sk-orb is-small"></span></div><div class="sk-ring-card"><div class="sk-rings">${ringCol().repeat(3)}</div></div><div class="sk sk-next-card is-dark"></div><div class="sk-card sk-week-home">${bar('sk-eyebrow')}${bar('sk-short')}</div>`,
  reach: () => `<div class="sk sk-hero"></div>${bar()}${bar('sk-short')}${card(bar() + bar('sk-short'))}`,
  week: () => `<div class="sk-card sk-week-card">${bar('sk-eyebrow')}${bar('sk-title')}${bar()}${bar('sk-short')}</div><div class="sk-week-title">${bar('sk-title')}<span class="sk sk-pill"></span></div><div class="sk-days">${'<span class="sk sk-day"></span>'.repeat(7)}</div><div class="sk-card sk-week-list">${bar()}${bar()}${bar('sk-short')}</div>`,
  // Matches the Guru layout: header with the round G, next-step card, chip row, chat bubbles, message box.
  guru: () => `<div class="sk-guru-head"><span class="sk sk-orb"></span><div class="sk-guru-lines">${bar('sk-short')}${bar('sk-pill')}</div></div><div class="sk sk-next-card"></div><div class="sk-chips">${bar('sk-chip')}${bar('sk-chip')}${bar('sk-chip')}</div><div class="sk-card sk-chat"><span class="sk sk-bubble"></span><span class="sk sk-bubble is-me"></span><span class="sk sk-bubble"></span><div class="sk sk-input"></div></div>`,
  verify: () => `${bar('sk-title')}${card(bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
  settings: () => `${bar('sk-title')}${card(bar() + bar())}${card(bar() + bar())}${card(bar())}`,
  // chemistry-ui: header (title, line, progress ring), then activity cards (icon + name).
  chemistry: () => `<div class="chem-sk-head"><div class="chem-sk-lines">${bar('sk-title')}${bar()}</div><span class="sk chem-sk-ring"></span></div>${'<div class="sk-card chem-sk-card"><span class="sk chem-sk-icon"></span><span class="sk sk-bar"></span></div>'.repeat(5)}`,
  default: () => `${bar('sk-title')}${card(bar() + bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
};

export function skeleton(key) {
  const shape = SHAPES[key] || SHAPES.default;
  return `<div class="skeleton" data-skeleton="${key in SHAPES ? key : 'default'}"><div aria-hidden="true">${shape()}</div><p class="sr-only" role="status">Loading…</p></div>`;
}
export const SKELETON_KEYS = Object.keys(SHAPES).filter((k) => k !== 'default');
