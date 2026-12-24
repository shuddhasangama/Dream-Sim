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
  refresh: '<path d="M20 4v5h-5M4 20v-5h5"/><path d="M20 9a8.5 8.5 0 0 0-15.7-.6M4 15a8.5 8.5 0 0 0 15.7.6"/>',
  external: '<path d="M10 5H6.5A1.5 1.5 0 0 0 5 6.5v11A1.5 1.5 0 0 0 6.5 19h11a1.5 1.5 0 0 0 1.5-1.5V14"/><path d="M13.5 5H19v5.5"/><path d="M19 5l-8 8"/>',
  close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  // places and topics (Dec: the tab bar's and Guru's own drawings joined this one set)
  home: '<path class="f" d="M3 11l9-8 9 8v9h-5v-6h-8v6H3z"/>',
  location: '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
  reach: '<circle class="f" cx="12" cy="12" r="9"/><path class="cut" d="m16 8-2 6-6 2 2-6z"/>',
  // dec3 phone fixes K (owner, 3 Dec): the three parts' approved drawings (Home rings, part panel, Next step,
  // Guru): Vision = eye, Stats = person, Chemistry = star. Line art only (Home draws them at 32 px, 1.7 stroke).
  vision: '<path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  stats: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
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
  // chemistry-ui (2 Dec): the collapsible chevron, add, a member's own activity, and one drawing per
  // kind of activity (shared by similar ones: one icon per meaning). Same grid and stroke.
  expand: '<path d="M6 9.5l6 6 6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  clock: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M12 7.2V12l3.4 2.2"/>',
  sparkle: '<path class="f" d="M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2L5 10.5l5.2-1.8z"/><path d="M18.5 16v4M16.5 18h4"/>',
  cook: '<path class="f" d="M4 10.5h16v4a5.5 5.5 0 0 1-5.5 5.5h-5A5.5 5.5 0 0 1 4 14.5z"/><path d="M2.5 10.5h19M9.5 7c0-1.2 1-1.6 1-2.8M14 7c0-1.2 1-1.6 1-2.8"/>',
  hike: '<path class="f" d="M2.5 19.5l7-11.5 4.2 6.8 2.6-3.6 5.2 8.3z"/><path class="cut" d="M7.6 11.2l1.9 1.5 1.6-1.4"/>',
  music: '<path d="M9 17.5V6l10-2.2v11.7"/><circle class="f" cx="6.6" cy="17.5" r="2.5"/><circle class="f" cx="16.6" cy="15.5" r="2.5"/>',
  racket: '<ellipse class="f" cx="9.5" cy="9.5" rx="5" ry="6" transform="rotate(-45 9.5 9.5)"/><path d="M13.4 13.4l6.6 6.6"/><path class="cut" d="M7 9.5h5M9.5 7v5"/>',
  yoga: '<circle class="f" cx="12" cy="5.2" r="2"/><path d="M12 8.8v5.4M6.5 11.5l5.5 2.7 5.5-2.7M4 19.5c2.8-.6 5.4-1.8 8-1.8s5.2 1.2 8 1.8"/>',
  camera: '<path class="f" d="M4 8h3.4l1.6-2.5h6L16.6 8H20v11H4z"/><circle class="cut" cx="12" cy="13.2" r="3.2"/>',
  dice: '<rect class="f" x="4" y="4" width="16" height="16" rx="3.2"/><circle class="cut dot" cx="8.6" cy="8.6" r=".9"/><circle class="cut dot" cx="12" cy="12" r=".9"/><circle class="cut dot" cx="15.4" cy="15.4" r=".9"/>',
  bike: '<circle cx="6" cy="16" r="3.5"/><circle cx="18" cy="16" r="3.5"/><path d="M6 16l3.6-7h5.2L18 16M9.6 9l2.6 7H6M13.6 6h2.4"/>',
  palette: '<path class="f" d="M12 3.5a8.5 8.5 0 1 0 0 17c1.3 0 2-.8 2-1.8 0-1.4-1.2-1.6-1.2-2.9 0-1 .8-1.8 1.8-1.8H17a3.5 3.5 0 0 0 3.5-3.5c0-3.9-3.8-7-8.5-7z"/><circle class="cut dot" cx="8" cy="11" r=".9"/><circle class="cut dot" cx="11" cy="7.6" r=".9"/><circle class="cut dot" cx="15.4" cy="8.6" r=".9"/>',
  wave: '<path d="M3 9c2 0 2-1.6 4.5-1.6S9.5 9 12 9s2.5-1.6 4.5-1.6S19 9 21 9M3 15c2 0 2-1.6 4.5-1.6S9.5 15 12 15s2.5-1.6 4.5-1.6S19 15 21 15"/>',
  run: '<circle class="f" cx="14.6" cy="4.8" r="1.9"/><path d="M6 20l3.6-5.2 3 2.2v-4.8l-3-1.6L7.2 13M12.6 12.2l2.4-2.6 2 3H20M9.6 14.8l3.4-6.2"/>',
  ball: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M3.5 12h17M12 3.5c-2.8 2.4-2.8 14.6 0 17M12 3.5c2.8 2.4 2.8 14.6 0 17"/>',
  book: '<path class="f" d="M4 5.6c3-1 5.5-1 8 .8v13c-2.5-1.8-5-1.8-8-.8z"/><path d="M12 6.4c2.5-1.8 5-1.8 8-.8v13c-3-1-5.5-1-8 .8"/>',
  film: '<rect class="f" x="3.5" y="5" width="17" height="14" rx="2.2"/><path class="cut" d="M7.5 5v14M16.5 5v14M3.5 12h4M16.5 12h4"/>',
  leaf: '<path class="f" d="M5 19C5 10 10 5 19.5 4.5 19 14 14 19 5 19z"/><path class="cut" d="M5 19l9-9"/>',
  travel: '<path class="f" d="M10.5 13.5L4 11l1.5-1.5 7 .5 4-4.4c.8-.8 2.2-.8 2.5 0 .3.8-.2 1.7-1 2.5l-4 4 .5 7L13 20.5z"/>',
  share: '<circle class="f" cx="17.5" cy="5.5" r="2.5"/><circle class="f" cx="6.5" cy="12" r="2.5"/><circle class="f" cx="17.5" cy="18.5" r="2.5"/><path d="M8.7 10.8l6.6-3.9M8.7 13.2l6.6 3.9"/>',
  // quick-fixes item 13: the Unlock button (fingerprint, face or phone PIN). Line-only: concentric ridges.
  fingerprint: '<path d="M6.3 9.2a6.3 6.3 0 0 1 11.4 0"/><path d="M8 18.6c.9-1.6 1.2-3.3 1.2-5.1a2.8 2.8 0 0 1 5.6 0c0 2.4-.4 4.6-1.4 6.6"/><path d="M12 13.4c0 2.6-.6 5-1.9 7.1"/><path d="M5.2 15.6c.6-1.2.9-2.6.9-4.1"/><path d="M17.8 11.6c.1 2.3-.2 4.6-.9 6.7"/>',
  // dec3 batch: Chemistry (now the star, see above), How it works (info, lightbulb),
  // the video player (play, pause-bar, replay, volume, mute, fullscreen, captions) and Not verified.
  // a bar chart (admin Marketing): the drawing Stats used before dec3 phone fixes K
  chart: '<path d="M5 19V11M12 19V5M19 19v-6"/>',
  chemistry: '<path d="M12 3l2.2 5.3L20 9l-4.4 3.8L17 19l-5-3-5 3 1.4-6.2L4 9l5.8-.7z"/>',
  sliders: '<path d="M5 7h8M17 7h2M5 17h2M11 17h8"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  info: '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M12 11v5.2"/><circle class="cut dot" cx="12" cy="7.9" r=".6"/>',
  bulb: '<path class="f" d="M8.6 14.6A5.6 5.6 0 1 1 15.4 14.6c-.8.7-1.2 1.4-1.2 2.4H9.8c0-1-.4-1.7-1.2-2.4z"/><path d="M9.8 19.6h4.4"/>',
  play: '<path class="f" d="M8 5.5v13l10.5-6.5z"/>',
  replay: '<path d="M5.5 12a6.5 6.5 0 1 0 2-4.7"/><path d="M5 4.5v3.6h3.6"/>',
  volume: '<path class="f" d="M4.5 9.5h3l4.5-3.8v12.6L7.5 14.5h-3z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6"/><path d="M18 6.6a7.6 7.6 0 0 1 0 10.8"/>',
  mute: '<path class="f" d="M4.5 9.5h3l4.5-3.8v12.6L7.5 14.5h-3z"/><path d="M15.5 9.5l5 5M20.5 9.5l-5 5"/>',
  fullscreen: '<path d="M4.5 9V4.5H9M15 4.5h4.5V9M19.5 15v4.5H15M9 19.5H4.5V15"/>',
  captions: '<rect class="f" x="3.5" y="6" width="17" height="12" rx="2.2"/><path class="cut" d="M10.4 10.4a2 2 0 1 0 0 3.2M16.4 10.4a2 2 0 1 0 0 3.2"/>',
  unverified: '<path class="f" d="M12 3.5l6.8 2.6v5.2c0 4.4-2.9 7.6-6.8 9.2-3.9-1.6-6.8-4.8-6.8-9.2V6.1z"/><path class="cut" d="M9.5 12h5"/>',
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
