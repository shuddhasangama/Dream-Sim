// Zone buttons operate on named checkboxes only. Only IDs or an explicit Any are submitted.
document.querySelectorAll('[data-areas]').forEach(group => {
  const limit = Number(group.dataset.max);
  const any = group.querySelector('input[value="Any"]');
  const boxes = [...group.querySelectorAll('[data-area-zone]')];
  const zones = [...group.querySelectorAll('[data-zone]')].map(button => ({
    button, members: boxes.filter(box => box.dataset.areaZone === button.dataset.zone)
  }));
  const count = items => items.filter(b => b.checked).length;
  function sync(over = false) {
    group.querySelector('[role=status]').textContent = over ? 'Choose up to ' + limit + ' areas in total.' : '';
    for (const {button, members} of zones) {
      const n = count(members);
      button.setAttribute('aria-pressed', n === members.length ? 'true' : n ? 'mixed' : 'false');
      button.querySelector('span').textContent = n ? n + '/' + members.length : 'All ' + members.length;
    }
  }
  group.addEventListener('change', ({target}) => {
    if (target.checked) {
      if (target === any) boxes.forEach(box => { box.checked = false; });
      else any.checked = false;
      if (limit && count(boxes) > limit) {
        target.checked = false;
        return sync(true);
      }
    }
    sync();
  });
  for (const {button, members} of zones) button.addEventListener('click', () => {
    const add = count(members) < members.length;
    if (add && limit && count(boxes) - count(members) + members.length > limit) return sync(true);
    any.checked = false;
    members.forEach(box => { box.checked = add; });
    sync();
  });
  sync();
});
