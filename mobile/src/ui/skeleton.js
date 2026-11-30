// ui-ux 11: skeleton loaders in brand clay for each screen's first load, instead of a
// blank space or a bare "Loading…". Decorative (aria-hidden) with one status line.
const bar = (cls = '') => `<span class="sk sk-bar ${cls}"></span>`;
const card = (inner) => `<div class="sk-card">${inner}</div>`;

const SHAPES = {
  dashboard: () => `${bar('sk-title')}<div class="sk-rings"><span class="sk sk-ring"></span><span class="sk sk-ring"></span><span class="sk sk-ring"></span></div>${card(bar() + bar('sk-short'))}${card(bar() + bar() + bar('sk-short'))}`,
  reach: () => `<div class="sk sk-hero"></div><div class="sk-chips">${bar('sk-chip')}${bar('sk-chip')}${bar('sk-chip')}</div>${card(bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
  week: () => `${bar('sk-title')}<div class="sk-days">${'<span class="sk sk-day"></span>'.repeat(7)}</div>${card(bar() + bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
  guru: () => `${bar('sk-title')}${card(bar() + bar() + bar('sk-short'))}<div class="sk sk-input"></div>`,
  verify: () => `${bar('sk-title')}${card(bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
  settings: () => `${bar('sk-title')}${card(bar() + bar())}${card(bar() + bar())}${card(bar())}`,
  default: () => `${bar('sk-title')}${card(bar() + bar() + bar('sk-short'))}${card(bar() + bar('sk-short'))}`,
};

export function skeleton(key) {
  const shape = SHAPES[key] || SHAPES.default;
  return `<div class="skeleton" data-skeleton="${key in SHAPES ? key : 'default'}"><div aria-hidden="true">${shape()}</div><p class="sr-only" role="status">Loading…</p></div>`;
}
export const SKELETON_KEYS = Object.keys(SHAPES).filter((k) => k !== 'default');
