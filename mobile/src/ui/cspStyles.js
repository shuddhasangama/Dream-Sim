// ui-ux Part F (found in review): screens still carry ~35 inline style="…" attributes
// (ring colours, spacing). The release CSP is style-src 'self', which blocks inline
// style ATTRIBUTES, so in the real app those styles were silently dropped while the
// dev preview (which adds 'unsafe-inline') looked right. Setting the same declarations
// through the CSSOM is allowed by CSP, so after each render they are re-applied here.
// The attribute text comes only from the app's own templates (values inside are
// already escaped by the screens), never from a server string used as CSS.
export function applyInlineStyles(root) {
  let n = 0;
  root?.querySelectorAll?.('[style]').forEach((el) => {
    const css = el.getAttribute('style');
    if (!css || el.dataset.cspStyled === css) return;
    el.style.cssText = css;
    el.dataset.cspStyled = css;
    n += 1;
  });
  return n;
}
