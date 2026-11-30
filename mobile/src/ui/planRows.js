// vis-vision: the Together plan as four selectable rows (Family, Together, Travel together,
// Custom), each with an icon, a label, a short description and a clear selection marker.
// Custom is always visible. The required follow-up for the chosen plan sits right under it.
// The same rows are used in signup and in the Home Vision editor (one look everywhere).
export const PLAN_ROWS = [
  {key: 'grow', label: 'Family', desc: 'Kids, living together and travel, with emotional closeness at the heart.',
   icon: '<path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-8h6v8"/>'},
  {key: 'two', label: 'Together', desc: 'Living together and travelling as a couple, without kids.',
   icon: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/>'},
  {key: 'explore', label: 'Travel together', desc: 'Exploring the world side by side, with emotional closeness.',
   icon: '<path d="m22 2-7 20-4-9-9-4 20-7ZM11 13 22 2"/>'},
  {key: 'custom', label: 'Customise your plan', desc: 'Choose your own pillars and add up to four of your own.',
   icon: '<path d="M3 6h18M3 18h18"/><circle cx="8" cy="6" r="3"/><circle cx="16" cy="18" r="3"/>'},
];

// The rule a chosen plan still needs, shown beside it (Custom rules: at least one of Kids,
// Cohabitate or Travel; Emotional intimacy optional on Custom only).
export function followUp(key) {
  if (key === 'custom') return 'Pick at least one of Kids, Cohabitate or Travel below. Emotional intimacy is optional on Custom.';
  if (key === 'grow') return 'Includes emotional intimacy, Kids, Cohabitate and Travel. Choose your details below.';
  if (key === 'two') return 'Includes emotional intimacy, Cohabitate and Travel. Choose your details below.';
  if (key === 'explore') return 'Includes emotional intimacy and Travel. Choose your details below.';
  return '';
}

// attr: the data attribute the caller binds to ('data-signup-plan' in signup, 'data-vision-plan' in Home).
export function render({selected, safe, attr = 'data-signup-plan', disabled = false, readOnly = false, label = 'Together Plan', note = followUp}) {
  return `<div class="plan-rows signup-plans" role="group" aria-label="${safe(label)}">${PLAN_ROWS.map((p) => {
    const on = selected === p.key;
    return `<div class="plan-row-wrap${on ? ' is-selected' : ''}"><button type="button" class="plan-row${on ? ' is-selected' : ''}" ${attr}="${safe(p.key)}" aria-pressed="${on}"
      aria-labelledby="plan-${safe(p.key)}-label" aria-describedby="plan-${safe(p.key)}-desc" ${disabled || readOnly ? 'disabled' : ''}>
      <svg class="plan-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">${p.icon}</svg>
      <span class="plan-row-text"><span class="plan-row-label" id="plan-${safe(p.key)}-label">${safe(p.label)}</span><span class="plan-row-desc" id="plan-${safe(p.key)}-desc">${safe(p.desc)}</span></span>
      <span class="plan-selection" aria-hidden="true">${on ? '<svg viewBox="0 0 24 24" class="plan-check"><circle cx="12" cy="12" r="11"/><path d="m7 12.5 3.2 3.2L17 9"/></svg>' : '<span class="plan-ring"></span>'}</span></button>
      ${on && note(p.key) && !readOnly ? `<p class="plan-follow-up hint" role="status">${safe(note(p.key))}</p>` : ''}</div>`;
  }).join('')}</div>`;
}
