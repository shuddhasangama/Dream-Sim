// next-fixes item 10 (owner, 2 Dec): a background refresh must be invisible. Before this, every poll, resume or
// push-triggered reload replaced the whole screen (root.innerHTML): the same content was rebuilt, nodes were
// thrown away and recreated, and keepView had to put the scroll back afterwards.
//
// quietPaint(root, nextHtml, prevHtml) is used ONLY for background renders of the same screen:
//   'same'    the screen's HTML did not change: the DOM is not touched at all;
//   'patched' only text and attributes changed: exactly those nodes are updated in place (same DOM nodes, so
//             listeners, focus, scroll, open sections and typed text stay), each changed element fades in
//             briefly (no fade with reduced motion);
//   'full'    the structure changed (a card appeared or went away): the caller falls back to its normal
//             render, which keeps the scroll anchor and open sections (ui/keepView.js).
// Three-way rule: a value is only written when the live DOM still holds what the previous render put there,
// so anything the member changed locally (an opened <details>, typed text, a ticking countdown) is kept.
// Inside our icons (i[data-icon], hydrated with an SVG after render) the live DOM is not compared.

export const FADE_CLASS = 'bg-updated';
export const FADE_MS = 180;
const LOCAL_ATTRS = new Set(['open', 'value', 'checked', 'selected', 'data-csp-styled']);

function parse(doc, html) {
  const t = doc.createElement('template');
  t.innerHTML = html;
  return t.content;
}
const isIcon = (node) => node.nodeType === 1 && node.tagName === 'I' && node.hasAttribute('data-icon');

// Walk old, new and live together. Returns false when the structure differs (caller paints in full).
function collect(oldNode, newNode, live, out) {
  const a = oldNode.childNodes, b = newNode.childNodes, c = live.childNodes;
  if (a.length !== b.length) return false;
  if (!isIcon(live) && c.length !== a.length) return false;
  for (let i = 0; i < a.length; i += 1) {
    const o = a[i], n = b[i];
    if (o.nodeType !== n.nodeType) return false;
    if (isIcon(live)) continue;                                   // hydrated icon: compared by its attributes only
    const l = c[i];
    if (!l || l.nodeType !== o.nodeType) return false;
    if (o.nodeType === 3 || o.nodeType === 8) {
      if (o.nodeValue !== n.nodeValue && l.nodeValue === o.nodeValue) out.push({kind: 'text', live: l, value: n.nodeValue});
      continue;
    }
    if (o.nodeType !== 1) continue;
    if (o.tagName !== n.tagName || l.tagName !== o.tagName) return false;
    const names = new Set([...o.getAttributeNames(), ...n.getAttributeNames()]);
    for (const name of names) {
      const before = o.getAttribute(name), after = n.getAttribute(name);
      if (before === after) continue;
      if (LOCAL_ATTRS.has(name)) continue;                        // the member's own state: never overwritten
      if (name !== 'style' && l.getAttribute(name) !== before) continue;   // changed locally since: keep it
      out.push({kind: 'attr', live: l, name, value: after});
    }
    if (!collect(o, n, l, out)) return false;
  }
  return true;
}

export function quietPaint(root, nextHtml, prevHtml, {doc = globalThis.document, reducedMotion = false, setTimer = globalThis.setTimeout} = {}) {
  if (!root || typeof prevHtml !== 'string') return 'full';
  if (nextHtml === prevHtml) return 'same';
  const changes = [];
  if (!collect(parse(doc, prevHtml), parse(doc, nextHtml), root, changes)) return 'full';
  if (!changes.length) return 'same';                             // only local differences (e.g. an open section)
  const touched = new Set();
  for (const ch of changes) {
    if (ch.kind === 'text') { ch.live.nodeValue = ch.value; if (ch.live.parentElement) touched.add(ch.live.parentElement); continue; }
    if (ch.value === null) ch.live.removeAttribute(ch.name); else ch.live.setAttribute(ch.name, ch.value);
    if (ch.name === 'data-icon') ch.live.replaceChildren();       // re-hydrated with the new icon by the caller
    if (ch.name !== 'class') touched.add(ch.live);
  }
  if (!reducedMotion) {
    for (const el of touched) {
      el.classList.add(FADE_CLASS);
      setTimer?.(() => el.classList.remove(FADE_CLASS), FADE_MS + 40);
    }
  }
  return 'patched';
}
