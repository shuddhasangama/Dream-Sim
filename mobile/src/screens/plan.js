import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import { pairContext } from './pairContext.js';
import { restaurantPanel, bindRestaurant } from './restaurant.js';
// Date plan (§2.4). Reached generically via journey/status's own "plan"
// surface — once a date exists, journey_api.py already routes it here, so
// no custom loader is needed, unlike ceremony.js.

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const suggestions = data.restaurant?.mode === 'suggest';
  const manual = data.restaurant?.mode === 'manual';
  const selected = manual ? data.restaurant.selected : null;
  return `<section class="intro"><span class="eyebrow">DATE PLAN</span><h1>${safe((ctx.journey?.current_date_plan?.id === data.id && ctx.journey.current_date_plan.display_status === 'completed_awaiting_agreement') || data.status === 'completed' ? 'Date completed' : data.status === 'cancelled' ? 'Date cancelled' : data.readiness?.label || (data.status === 'confirmed' ? 'Confirmed' : 'Pending signatures'))}</h1></section>
    ${pairContext(ctx)}
    ${restaurantPanel(data.restaurant, safe)}
    ${data.booking && !manual && !suggestions ? `<section class="card"><h2>Agreed date preferences</h2><p>${data.booking.neighbourhoods.map(p => safe(p.name)).join(', ')}</p><p>${data.booking.cuisines.map(safe).join(', ')} · ${data.booking.budget_bands.map(safe).join(', ')} per person</p><p class="hint">Restaurant booking is pending. No table has been reserved.</p></section>` : ''}
    <section class="card">
      <div class="stat-row"><span>When</span><strong>${safe(data.datetime)}</strong></div>
      <div class="stat-row"><span>Meal</span><strong>${safe(data.meal)}</strong></div>
      ${(selected || data.venue) && !suggestions ? `<div class="stat-row"><span>Venue</span><strong>${safe(selected?.name || data.venue)}</strong></div>` : ''}
      ${data.cuisine && !manual && !suggestions ? `<div class="stat-row"><span>Cuisine</span><strong>${safe(data.cuisine)}</strong></div>` : ''}
      ${data.budget_estimate && !manual && !suggestions ? `<div class="stat-row"><span>Budget</span><strong>${safe(data.budget_estimate)}</strong></div>` : ''}
      <div class="stat-row"><span>Bill split</span><strong>${safe(data.bill_split)}</strong></div>
      ${data.status === 'confirmed' ? `<div class="date-actions"><button type="button" class="secondary" id="date-add-calendar">Add to calendar</button>${data.venue && !manual && !suggestions ? '<button type="button" class="secondary" id="date-directions">Directions</button>' : ''}</div>
      <p class="hint" id="date-action-note" role="status"></p>` : ''}
    </section>
    <section class="card guidance">
      <div class="stat-row"><span>You signed</span><strong>${data.my_signed ? 'Yes' : 'Not yet'}</strong></div>
      <div class="stat-row"><span>Your match signed</span><strong>${data.partner_signed ? 'Yes' : 'Not yet'}</strong></div>
      ${data.face_simulation_available ? `<p class="hint">Face verification runs as a beta simulation — never a live biometric check.</p>` : ''}
      <button id="to-ceremony" class="primary" type="button">${data.my_signed ? 'Review signed playbook' : 'Read and sign'} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>
    </section>`;
}

export function bind(root, ctx) {
  bindRestaurant(root, ctx);
  // forms C12/C13: the phone's own calendar and maps. Only what the app already shows (time, venue).
  const note = root.querySelector('#date-action-note');
  const place = {venue: ctx.data?.restaurant?.mode === 'suggest' ? ctx.data.restaurant.selected?.maps_url : ctx.data?.venue, address: ctx.data?.restaurant?.selected?.address};
  root.querySelector('#date-add-calendar')?.addEventListener('click', async () => {
    try { const how = await ctx.realLife.addToCalendar({...ctx.data, venue: place.venue, address: place.address}, {platform: ctx.platform}); if (note) note.textContent = how === 'shared' ? 'Choose your calendar app to save the date.' : 'Calendar file downloaded.'; }
    catch { if (note) note.textContent = 'The calendar could not be opened. Try again.'; }
  });
  root.querySelector('#date-directions')?.addEventListener('click', () => {
    const url = ctx.realLife.mapsUrl(place, ctx.platform === 'ios' ? 'ios' : 'web');   // Android: the https link opens Google Maps
    if (!url) return;
    expectExternal('maps');
    if (ctx.platform === 'ios') location.href = url; else (ctx.payments?.browser?.open({url}) || Promise.reject()).catch(() => window.open(url, '_blank', 'noopener'));
  });
  const { navigateTo } = ctx;
  root.querySelector('#to-ceremony')?.addEventListener('click', () => navigateTo('ceremony', { planId: ctx.data.id }));
}
