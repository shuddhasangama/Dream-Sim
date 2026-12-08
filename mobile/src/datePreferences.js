// Client answer 3 (2026-11-27): date preferences (neighbourhood, diet, cuisine, budget)
// are optional at signup and required before accepting a match or planning a date.
// When the server refuses with 409 'date_preferences_required', main.js opens this
// sheet with the server's own message; saving it returns the member to what they were
// doing to try again. GET/PUT /api/v1/profile/date-preferences.
import {dietLabel} from './choiceLabels.js';   // next-fixes item 8: Everything reads Non-vegetarian
import {limitGroup, bindLimits as bindLimitGroups, chipGroup, sectionCard, bindFormKit} from './ui/limitChoice.js';
// dec3 phone fixes D: main.js binds this sheet with bindLimits(form); for the form that also wires the rest of the kit
// (filter, tap-to-clear budget, live counts, Save loading state).
export function bindLimits(root) { if (root?.id === 'date-prefs-form') bindFormKit(root); else bindLimitGroups(root); }
export const CODE = 'date_preferences_required';

export function isPrompt(error) { return error?.code === CODE; }

export function render(state, safe) {
  const values = state.values || {}, options = state.options || {}, missing = new Set(state.missing || []);
  const needed = (k) => (missing.has(k) ? ' · needed' : '');
  const filled = (v) => (Array.isArray(v) ? v.length > 0 : !!v);
  const keys = ['neighbourhoods', 'diet', 'cuisine', 'budget'];
  const answered = keys.filter((k) => filled(values[k])).length;
  // dec3 phone fixes D (owner, 3 Dec): one section card, chips for cuisine (a filter over a long list) and ONE
  // food budget (radio chips, tap again to clear), "x of 4 answered", and a sticky Save bar.
  const budget = Array.isArray(values.budget) ? values.budget.slice(0, 1) : values.budget ? [values.budget] : [];
  return `<main class="container"><section class="card date-preferences" aria-labelledby="date-prefs-title">
    <h1 id="date-prefs-title">Your date preferences</h1>
    ${state._prompt ? `<p role="alert" class="notice">${safe(state._prompt)}</p>` : ''}
    <p class="hint">Optional at sign-up. Needed before you accept a match or plan a date, so a venue suits you both.</p>
    ${state._error ? `<p role="alert" class="warn">${safe(state._error)}</p>` : ''}
    <form id="date-prefs-form" class="stats-form" data-autofocus novalidate>
      <label>City for dating<select name="city" id="date-prefs-city" ${state.location_locked?'disabled':''}>${[...new Set([state.city,...(state.cities||[])])].filter(Boolean).map(c=>`<option value="${safe(c)}" ${c===state.city?'selected':''}>${safe(c)}</option>`).join('')}</select></label>
      <p class="hint">One city at a time. City and neighbourhoods lock while REACH is locked.</p>
      ${sectionCard({id: 'date-prefs-section', title: 'Where and what you eat', helper: 'Used to pick a venue you both enjoy.', answered, total: keys.length, safe, body: `
      <fieldset ${state.location_locked&&values.neighbourhoods?.length?'disabled':''}>${limitGroup({name: 'neighbourhoods', legend: `Where would you like to meet? <span class="legend-hint">(up to three)</span>${needed('neighbourhoods')}`, max: 3, safe, id: 'date-prefs-meet',
        items: (options.neighbourhoods || []).map((p) => ({value: p.id, label: p.name})), chosen: values.neighbourhoods || [],
        empty: state.city ? 'No neighbourhoods are listed for your city yet, so this is not needed.' : 'Choose a dating city to select neighbourhoods.'})}</fieldset>
      <label class="field-cell" data-question><span class="field-label q-label">Diet${needed('diet')}</span><select name="diet" ${state.diet_locked ? 'disabled' : ''}><option value="">Choose…</option>
        ${(options.diet || []).map((d) => `<option value="${safe(d)}" ${values.diet === d ? 'selected' : ''}>${safe(dietLabel(d))}</option>`).join('')}</select>
      ${state.diet_locked ? '<small class="hint q-help">Change your diet in Stats.</small>' : ''}</label>
      ${chipGroup({name: 'cuisine', legend: `Cuisine${needed('cuisine')}`, items: (options.cuisine || []).map((c) => ({value: c, label: c})), chosen: values.cuisine || [], safe, id: 'date-prefs-cuisine', helper: 'Choose every cuisine you enjoy.'})}
      ${chipGroup({name: 'budget', legend: `Budget per person${needed('budget')}`, items: (options.budget || []).map((c) => ({value: c, label: c})), chosen: budget, type: 'radio', safe, id: 'date-prefs-budget', helper: 'Choose one: what you usually spend on one meal out.'})}`})}
      <div class="form-savebar" data-savebar>
        <button class="primary" type="submit">Save date preferences</button>
        <button class="secondary" type="button" id="date-prefs-close">Not now</button>
      </div>
    </form>
  </section></main>`;
}

// The PUT body from the form (diet only when the member may set it here).
export function bodyFrom(form, state) {
  const data = new FormData(form);
  const body = {cuisine: data.getAll('cuisine'), budget: data.getAll('budget')};
  if(!state.location_locked && data.get('city')) body.city=data.get('city');
  if ((!state.location_locked || !state.values?.neighbourhoods?.length) && (state.options?.neighbourhoods || []).length) body.neighbourhoods = data.getAll('neighbourhoods');
  if (!state.diet_locked && data.get('diet')) body.diet = data.get('diet');
  return body;
}

export function stillNeeded(state) {
  return (state.missing || []).map((k) => state.labels?.[k] || k);
}
