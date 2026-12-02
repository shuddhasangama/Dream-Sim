// quick-fixes bug 9 (owner, 2 Dec): Guru answers read as short points, not one long paragraph.
// A tiny, SAFE subset of markdown for Guru's chat bubbles:
//   paragraphs (blank line) and line breaks, "- " / "* " bullets, "1. " / "1) " numbered lists,
//   **bold** and *italic*.
// Everything is HTML-escaped FIRST; only then are our own few tags added. No links, images or HTML
// ever come from the text: "<script>", "<img onerror>", "[x](javascript:…)" all stay visible as text.
// Old saved history (plain text) renders exactly as before, as paragraphs.
const ESCAPES = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
export const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ESCAPES[c]);

// Inline emphasis on ALREADY-ESCAPED text. "**" pairs first, then single "*" pairs; a lone "*" stays.
function inline(escaped) {
  return escaped
    .replace(/\*\*(?=\S)([^*\n]*?\S)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*(?=\S)([^*\n]*?\S)\*(?![*\w])/g, '$1<em>$2</em>');
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBER = /^\s*(\d{1,2})[.)]\s+(.*)$/;

export function renderRich(text) {
  const lines = escapeHtml(String(text ?? '').replace(/\r\n?/g, '\n').trim()).split('\n');
  const out = [];
  let para = [];
  let list = null;                                          // {tag:'ul'|'ol', items:[], start}
  const flushPara = () => { if (para.length) out.push(`<p>${para.map(inline).join('<br>')}</p>`); para = []; };
  const flushList = () => {
    if (!list) return;
    const start = list.tag === 'ol' && list.start !== 1 ? ` start="${list.start}"` : '';
    out.push(`<${list.tag}${start}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.tag}>`);
    list = null;
  };
  for (const line of lines) {
    const bullet = line.match(BULLET), number = !bullet && line.match(NUMBER);
    if (bullet || number) {
      const tag = bullet ? 'ul' : 'ol';
      flushPara();
      if (!list || list.tag !== tag) { flushList(); list = {tag, items: [], start: number ? Number(number[1]) : 1}; }
      list.items.push((bullet ? bullet[1] : number[2]).trim());
    } else if (!line.trim()) {
      flushPara(); flushList();
    } else {
      flushList(); para.push(line.trim());
    }
  }
  flushPara(); flushList();
  return out.join('');
}
