// Owner rule (1 Dec): DhaShu's own icon set. Hand-written SVG in the brand mark's style (the D + dot
// in the admin header): a 24 px grid, 1.8 px round strokes, simple geometry; the filled variant only
// for selected / active states. Colour is always currentColor, so an icon follows its text, active
// and disabled states in light and dark, and keeps the text's WCAG AA contrast. One icon per meaning,
// used the same way everywhere. No emoji, no stock packs, no generated art.
//
// Use: `icon('check')` returns the SVG markup (decorative: aria-hidden). In markup built as plain
// strings, write `<i data-icon="check"></i>`: hydrateIcons(root) (run after every render) swaps in the
// SVG. An icon-only button needs its own aria-label and a 44 px target (the button, not the icon).

const P = {
  // class="f": the shape filled in the selected state; class="cut": a mark inside it, drawn in the page
  // colour when filled (so the tick stays visible). Line-only icons get a heavier stroke when selected.
  // status
  check: '<path d="M5 12.5l4.2 4.2L19 7"/>',
  success: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M8 12.3l2.7 2.7L16.2 9.5"/>',
  progress: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M12 7.5V12l3 2"/>',
  warning: '<path class="f" d="M12 3.8L21 19.5H3z"/><path class="cut" d="M12 10v4.2"/><circle cx="12" cy="16.9" r=".6" class="dot cut"/>',
  lock: '<rect class="f" x="5" y="10.5" width="14" height="9.5" rx="2.2"/><path d="M8.2 10.5V8a3.8 3.8 0 0 1 7.6 0v2.5"/>',
  todo: '<circle class="f" cx="12" cy="12" r="8.5"/>',
  verified: '<path class="f" d="M12 3.5l6.8 2.6v5.2c0 4.4-2.9 7.5-6.8 9.2-3.9-1.7-6.8-4.8-6.8-9.2V6.1z"/><path class="cut" d="M8.8 12.2l2.3 2.3 4.2-4.4"/>',
  // things
  payment: '<rect class="f" x="3.5" y="6" width="17" height="12" rx="2.2"/><path class="cut" d="M3.5 10h17"/><path class="cut" d="M7 14.5h3.5"/>',
  calendar: '<rect class="f" x="4" y="5.5" width="16" height="14.5" rx="2.2"/><path d="M8 3.5v4M16 3.5v4"/><path class="cut" d="M4 10h16"/>',
  guru: '<path class="f" d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-7.5L7 20.5V17H5A1.5 1.5 0 0 1 3.5 15.5V7A1.5 1.5 0 0 1 5 5.5z"/><circle cx="15" cy="11.2" r="1.3" class="dot cut"/>',
  mail: '<rect class="f" x="3.5" y="5.5" width="17" height="13" rx="2.2"/><path class="cut" d="M4.5 7l7.5 6 7.5-6"/>',
  private: '<path class="f" d="M2.8 12s3.4-6 9.2-6 9.2 6 9.2 6-3.4 6-9.2 6-9.2-6-9.2-6z"/><circle class="cut" cx="12" cy="12" r="2.6"/><path d="M4 20L20 4"/>',
  star: '<path class="f" d="M12 4l2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',
  improve: '<path d="M12 19V5"/><path d="M6.5 10.5L12 5l5.5 5.5"/>',
  maybe: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M9.6 9.6a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1.1.9-1.1 1.6v.4"/><circle cx="12" cy="16.9" r=".6" class="dot cut"/>',
  no: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M6 18L18 6"/>',
  pause: '<rect class="f" x="7" y="5.5" width="3.2" height="13" rx="1"/><rect class="f" x="13.8" y="5.5" width="3.2" height="13" rx="1"/>',
  thumb_up: '<path class="f" d="M7.5 10.5v9H4.5v-9z"/><path class="f" d="M7.5 10.5L11 4.5c1.4 0 2.2 1 2 2.4l-.5 3h5.2c1.3 0 2.2 1.2 1.9 2.4l-1.4 5.6c-.3 1-1.2 1.6-2.2 1.6H7.5"/>',
  thumb_down: '<path class="f" d="M7.5 13.5v-9H4.5v9z"/><path class="f" d="M7.5 13.5L11 19.5c1.4 0 2.2-1 2-2.4l-.5-3h5.2c1.3 0 2.2-1.2 1.9-2.4l-1.4-5.6c-.3-1-1.2-1.6-2.2-1.6H7.5"/>',
  // movement
  back: '<path d="M19 12H5.5"/><path d="M11 6.5L5.5 12l5.5 5.5"/>',
  forward: '<path d="M5 12h13.5"/><path d="M13 6.5l5.5 5.5-5.5 5.5"/>',
  chevron: '<path d="M9.5 6l6 6-6 6"/>',
  external: '<path d="M10 5H6.5A1.5 1.5 0 0 0 5 6.5v11A1.5 1.5 0 0 0 6.5 19h11a1.5 1.5 0 0 0 1.5-1.5V14"/><path d="M13.5 5H19v5.5"/><path d="M19 5l-8 8"/>',
  close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  // places and topics (Dec: the tab bar's and Guru's own drawings joined this one set)
  home: '<path class="f" d="M3 11l9-8 9 8v9h-5v-6h-8v6H3z"/>',
  reach: '<circle class="f" cx="12" cy="12" r="9"/><path class="cut" d="m16 8-2 6-6 2 2-6z"/>',
  vision: '<circle class="f" cx="12" cy="12" r="8"/><circle class="cut" cx="12" cy="12" r="3"/>',
  stats: '<path d="M5 19V11M12 19V5M19 19v-6"/>',
  heart: '<path class="f" d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
  edit: '<path class="f" d="M4 20h4l10-10-4-4L4 16z"/>',
  phone: '<path class="f" d="M7 4h4l1 5-2.5 1.5a11 11 0 0 0 4 4L15 12l5 1v4a2 2 0 0 1-2 2A15 15 0 0 1 5 6a2 2 0 0 1 2-2z"/>',
  together: '<path class="f" d="M4 6h10v7H8l-4 3z"/><path d="M14 9h6v7l-3-2h-5v-2"/>',
  trash: '<path d="M5 7h14M10 7V5h4v2"/><path class="f" d="M7 7l1 13h8l1-13"/>',
  eye: '<path class="f" d="M2.8 12s3.4-6 9.2-6 9.2 6 9.2 6-3.4 6-9.2 6-9.2-6-9.2-6z"/><circle class="cut" cx="12" cy="12" r="2.6"/>',
  mic: '<rect class="f" x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  send: '<path class="f" d="M4 12 20 4l-6 16-3-7z"/>',
  help: '<circle class="f" cx="12" cy="12" r="9"/><circle class="cut" cx="12" cy="12" r="3.5"/><path class="cut" d="M5.6 5.6l3.9 3.9M14.5 14.5l3.9 3.9M18.4 5.6l-3.9 3.9M9.5 14.5l-3.9 3.9"/>',
  // admin-fixes (2 Dec): admin menu, notes and receipts, same grid and stroke
  users: '<circle class="f" cx="9" cy="8.5" r="3.2"/><path class="f" d="M3.5 19a5.5 5.5 0 0 1 11 0z"/><path d="M15.2 5.6a3 3 0 0 1 0 5.8M17 14.2a5.2 5.2 0 0 1 3.5 4.8"/>',
  audit: '<rect class="f" x="5" y="3.5" width="14" height="17" rx="2.2"/><path class="cut" d="M8.5 8h7M8.5 12h7M8.5 16h4"/>',
  receipt: '<path class="f" d="M6 3.5h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4z"/><path class="cut" d="M9 8h6M9 11.5h6M9 15h3.5"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
};
export const ICONS = Object.freeze(Object.keys(P));

// filled: the selected / active variant (shapes are filled with currentColor, marks cut out).
export function icon(name, {filled = false, size = 20, className = ''} = {}) {
  const body = P[name];
  if (!body) throw new Error('Unknown icon: ' + name);
  return `<svg class="icon icon-${name}${filled ? ' is-filled' : ''}${className ? ' ' + className : ''}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

// Placeholder used in markup built as strings: <i data-icon="check"></i> (add data-filled for the
// selected variant). Decorative by design; the label lives on the text or the button.
export const slot = (name, filled = false) => `<i class="icon-slot" data-icon="${name}"${filled ? ' data-filled' : ''} aria-hidden="true"></i>`;

export function hydrateIcons(root) {
  root?.querySelectorAll?.('i[data-icon]').forEach((el) => {
    if (el.firstElementChild) return;
    const name = el.dataset.icon;
    if (!P[name]) return;
    el.innerHTML = icon(name, {filled: el.hasAttribute('data-filled'), size: Number(el.dataset.size) || 20});
  });
}
