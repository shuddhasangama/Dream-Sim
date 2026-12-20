// One set of plan names and icons for signup and Home.
export const PLAN_ROWS = [
  {key: 'grow', label: 'Family',
   icon: '<path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-8h6v8"/>'},
  {key: 'two', label: '2together',
   icon: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/>'},
  {key: 'explore', label: 'Travel together',
   icon: '<path d="m22 2-7 20-4-9-9-4 20-7ZM11 13 22 2"/>'},
  {key: 'custom', label: 'Custom together',
   icon: '<path d="M3 6h18M3 18h18"/><circle cx="8" cy="6" r="3"/><circle cx="16" cy="18" r="3"/>'},
];

export function planLabel(data) {
  return PLAN_ROWS.find(p => p.key === data?.template_key)?.label || data?.template_label;
}

// attr: the data attribute the caller binds to ('data-signup-plan' in signup, 'data-vision-plan' in Home).
export function render({selected, safe, attr = 'data-signup-plan', disabled = false, readOnly = false, label = 'Twogether plan'}) {
  return `<div class="plan-rows signup-plans" role="group" aria-label="${safe(label)}">${PLAN_ROWS.map((p) => {
    const on = selected === p.key;
    return `<div class="plan-row-wrap${on ? ' is-selected' : ''}"><button type="button" class="plan-row${on ? ' is-selected' : ''}" ${attr}="${safe(p.key)}" aria-pressed="${on}"
      aria-labelledby="plan-${safe(p.key)}-label" ${disabled || readOnly ? 'disabled' : ''}>
      <svg class="plan-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">${p.icon}</svg>
      <span class="plan-row-text"><span class="plan-row-label" id="plan-${safe(p.key)}-label">${safe(p.label)}</span></span>
      <span class="plan-selection" aria-hidden="true">${on ? '<i class="icon-slot plan-check" data-icon="success" data-filled data-size="26" aria-hidden="true"></i>' : '<span class="plan-ring"></span>'}</span></button></div>`;
  }).join('')}</div>`;
}
