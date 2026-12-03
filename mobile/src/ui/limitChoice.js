// dec3 batch (date preferences: "Where would you like to meet? (up to three)"). One helper for every
// "choose up to N" group: the count is always shown ("2 of 3 chosen"), a 4th tap is undone with a gentle
// line instead of an error, and the choices wrap as chips on small screens.
export function countText(n, max) { return `${n} of ${max} chosen`; }
export const limitText = (max) => `You can choose up to ${max === 3 ? 'three' : max === 2 ? 'two' : max}. Untick one to choose another.`;
export function limitGroup({name, legend, items, chosen = [], max = 3, safe, id = '', empty = ''}) {
  const picked = items.filter((x) => chosen.includes(x.value)).length;
  const gid = id || `limit-${name}`;
  return `<fieldset class="limit-group" data-limit="${max}" data-limit-name="${safe(name)}" id="${safe(gid)}">
    <legend>${legend}</legend>
    ${items.length ? `<p class="limit-count" id="${safe(gid)}-count" aria-live="polite">${countText(picked, max)}</p>
    <div class="limit-chips">${items.map((x) => `<label class="limit-chip"><input type="checkbox" name="${safe(name)}" value="${safe(x.value)}" ${chosen.includes(x.value) ? 'checked' : ''} aria-describedby="${safe(gid)}-count"><span>${safe(x.label)}</span></label>`).join('')}</div>
    <p class="limit-note" id="${safe(gid)}-note" role="status" aria-live="polite"></p>` : `<p class="hint limit-empty">${empty}</p>`}
  </fieldset>`;
}
// Wire every limit group inside root (idempotent per render).
export function bindLimits(root) {
  root.querySelectorAll('fieldset.limit-group[data-limit]').forEach((group) => {
    const max = Number(group.dataset.limit), name = group.dataset.limitName;
    const boxes = () => [...group.querySelectorAll(`input[name="${name}"]`)];
    const count = group.querySelector('.limit-count'), note = group.querySelector('.limit-note');
    const sync = () => { const n = boxes().filter((b) => b.checked).length; if (count) count.textContent = countText(n, max); group.classList.toggle('is-full', n >= max); };
    group.addEventListener('change', (e) => {
      if (e.target.name !== name) return;
      if (e.target.checked && boxes().filter((b) => b.checked).length > max) {
        e.target.checked = false;
        if (note) { note.textContent = limitText(max); note.classList.remove('is-shown'); void note.offsetWidth; note.classList.add('is-shown'); }
      } else if (note) note.textContent = '';
      sync();
    });
    sync();
  });
}
