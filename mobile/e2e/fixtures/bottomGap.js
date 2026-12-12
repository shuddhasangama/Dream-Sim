// signup-pay owner request: the gap below the last piece of content.
// Returns {gap, last, tabbar, covered}: gap = document bottom (scrolled fully down) minus the bottom of
// the last visible content element; when the tab bar shows, covered lists content it overlaps.
export async function bottomGap(page) {
  return page.evaluate(async () => {
    window.scrollTo(0, document.documentElement.scrollHeight);
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const tabbar = [...document.querySelectorAll('.p-tabbar')].find((t) => t.getBoundingClientRect().height > 0 && getComputedStyle(t).display !== 'none');
    // The footer tagline is decoration: the space above it is what the member sees as empty.
    const skip = (el) => el.closest('.p-tabbar,.toast,.confirm-sheet,.cropper,footer,[hidden],[aria-hidden="true"]');
    const leaves = [...document.querySelectorAll('#app *')].filter((el) => {
      // Closed details can retain geometry even though their children are not painted.
      if (skip(el) || !el.checkVisibility()) return false;
      const control = /^(BUTTON|A|INPUT|SELECT|TEXTAREA|IMG|VIDEO|svg|DETAILS|SUMMARY)$/.test(el.tagName) || el.classList.contains('card');
      if (el.children.length && !control) return false;
      const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
      return r.height > 0 && r.width > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && cs.position !== 'fixed' && (el.textContent.trim() || ['INPUT', 'BUTTON', 'IMG', 'svg', 'VIDEO', 'TEXTAREA', 'SELECT'].includes(el.tagName));
    });
    let last = null, bottom = 0;
    for (const el of leaves) { const b = el.getBoundingClientRect().bottom; if (b > bottom) { bottom = b; last = el; } }
    // The end of the page's content: the screen's main box plus the app's own bottom padding. A page
    // shorter than the screen has empty space below it by nature (min-height), not extra padding.
    const app = document.querySelector('#app');
    const main = [...app.querySelectorAll(':scope > main, :scope > * > main')].filter((m) => m.getBoundingClientRect().height > 0).pop() || app;
    const docBottom = main.getBoundingClientRect().bottom + parseFloat(getComputedStyle(app).paddingBottom || '0')
      + [...app.children].filter((c) => c.getBoundingClientRect().top >= main.getBoundingClientRect().bottom - 1 && getComputedStyle(c).position !== 'fixed').reduce((h, c) => h + c.getBoundingClientRect().height, 0);
    const inset = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sab')) || 0;
    const covered = [];
    if (tabbar) {
      const t = tabbar.getBoundingClientRect();
      for (const el of leaves) {
        const r = el.getBoundingClientRect();
        if (r.bottom > t.top + 1 && r.top < t.bottom && r.right > t.left && r.left < t.right && /^(BUTTON|A|INPUT|SELECT|TEXTAREA)$/.test(el.closest('button,a,input,select,textarea')?.tagName || '')) covered.push(el.textContent.trim().slice(0, 40));
      }
    }
    return {gap: Math.round(docBottom - bottom), inset, last: (last?.textContent || last?.tagName || '').trim().slice(0, 60), tabbar: !!tabbar, covered};
  });
}
