// chemistry-ui (owner, 2 Dec): ONE collapsible look for the whole app. The browser's ▼/▸ disclosure
// triangle is gone everywhere (ui.css: summary list-style none + no webkit marker); in its place our
// own chevron icon (icons.js 'expand'), turned 180° when open (200 ms ease, none with reduced motion).
//
// Two forms, same chevron:
//  1. A <details>/<summary> section: put summaryChevron() at the end of the <summary>. CSS turns it
//     when the <details> is open. Summaries without it still get the same chevron drawn by CSS.
//  2. A group with its own header button (when the body holds other <details>, or needs a "2 chosen"
//     chip): section(...) builds the header + a 44 px round chevron button (aria-expanded,
//     aria-controls, "Show / Hide <name>") + an animated body; bindCollapsibles(root) wires it up.
import {icon} from '../icons.js';

export const summaryChevron = () => `<span class="summary-chevron" aria-hidden="true">${icon('expand', {size: 18})}</span>`;

const esc = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
export const buttonLabel = (open, name) => `${open ? 'Hide' : 'Show'} ${name}`;

// Header button markup for a collapsible region whose body has id `controls`.
export function chevronButton({controls, name, open = true}) {
  return `<button type="button" class="chevron-btn" data-collapsible="${esc(controls)}" data-collapsible-name="${esc(name)}" aria-expanded="${open}" aria-controls="${esc(controls)}" aria-label="${esc(buttonLabel(open, name))}">${icon('expand', {size: 20})}</button>`;
}

// A whole collapsible section: header (title, optional chip, chevron) + body.
export function section({id, title, body, open = true, chip = '', headingLevel = 3, className = ''}) {
  const bodyId = `${id}-body`;
  return `<section class="collapsible${className ? ' ' + className : ''}" id="${esc(id)}" data-open="${open}">
    <div class="collapsible-head"><h${headingLevel} class="collapsible-title">${title}</h${headingLevel}>${chip ? `<span class="collapsible-chip" data-collapsible-chip>${chip}</span>` : ''}${chevronButton({controls: bodyId, name: stripTags(title), open})}</div>
    <div class="collapsible-body" id="${esc(bodyId)}" ${open ? '' : 'inert'}><div class="collapsible-inner">${body}</div></div></section>`;
}
const stripTags = (html) => String(html).replace(/<[^>]*>/g, '').trim();

// Open or close one collapsible by its button. Returns the new state.
export function setOpen(button, open) {
  const root = button.closest('.collapsible');
  const body = button.ownerDocument.getElementById(button.getAttribute('aria-controls'));
  button.setAttribute('aria-expanded', String(open));
  button.setAttribute('aria-label', buttonLabel(open, button.dataset.collapsibleName || ''));
  root?.setAttribute('data-open', String(open));
  if (body) { if (open) body.removeAttribute('inert'); else body.setAttribute('inert', ''); }
  return open;
}

// Wire every chevron button inside root (idempotent: a button is bound once). onToggle(id, open)
// lets a screen remember which sections are open across a re-render.
export function bindCollapsibles(root, {onToggle} = {}) {
  let bound = 0;
  root?.querySelectorAll?.('button[data-collapsible]').forEach((button) => {
    if (button.dataset.collapsibleBound) return;
    button.dataset.collapsibleBound = '1'; bound += 1;
    button.addEventListener('click', () => {
      const open = setOpen(button, button.getAttribute('aria-expanded') !== 'true');
      onToggle?.(button.closest('.collapsible')?.id, open);
    });
  });
  return bound;
}

// Which collapsible sections are open now (ids), for a screen to restore after it re-renders.
export const openIds = (root) => [...(root?.querySelectorAll?.('.collapsible[data-open="true"]') || [])].map((s) => s.id);
