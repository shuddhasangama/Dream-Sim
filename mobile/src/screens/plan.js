import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {scheduleTime} from '../dates.js';
import {greetingSelect,greetingLabel} from '../ui/greeting.js';
import {updateRestaurant} from './suggestions.js';
import { pairContext } from './pairContext.js';
import { restaurantPanel, bindRestaurant } from './restaurant.js';
// Date plan (§2.4). Reached generically via journey/status's own "plan"
// surface — once a date exists, journey_api.py already routes it here, so
// no custom loader is needed, unlike ceremony.js.

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  if (data.can_retry_weekend) return `<section class="card"><h1>Last weekend’s plan expired</h1>
    <p>You didn’t both sign. You can close this test plan, keep your match and choose new times from Wednesday at 6:00 PM. Both of you will sign the new plan.</p>
    <button type="button" class="primary" id="retry-weekend">Close this plan and try again</button></section>`;
  const debrief = ['debrief','post_debrief','next_step_agreement'].includes(ctx.journey?.next_action?.date_context?.phase) || data.status === 'completed';
  // Venue changes refresh just the restaurant panel, without reloading the plan.
  const selected = ['expired','changed','cancelled','unavailable','empty'].includes(data.restaurant?.state)
    ? null : data.restaurant?.selected;
  const venueNeeded = !data.my_signed && data.status !== 'confirmed' &&
    (data.restaurant ? !selected : !!data.venue_step);
  const suggestions = data.restaurant?.mode === 'suggest';
  const manual = data.restaurant?.mode === 'manual';
  const venue = selected?.name || (!data.restaurant && data.venue);
  const voted = data.restaurant?.my_approval || data.restaurant?.my_choice;
  const venueHint = !data.restaurant ? 'No options are available. Refresh the plan or contact hello@dhashu.com.'
    : data.restaurant.state === 'different' || (voted && data.restaurant.partner_approval && voted !== data.restaurant.partner_approval)
    ? 'You chose different venues. Choose the same option to sign.'
    : voted ? 'Your choice is saved. Both of you need to choose the same venue.' : 'Choose a venue above to unlock the agreement.';
  return `<section class="intro"><span class="eyebrow">DATE PLAN</span><h1>${safe((ctx.journey?.current_date_plan?.id === data.id && ctx.journey.current_date_plan.display_status === 'completed_awaiting_agreement') || data.status === 'completed' ? 'Date completed' : data.status === 'cancelled' ? 'Date cancelled' : data.readiness?.label || (data.status === 'confirmed' ? 'Confirmed' : 'Pending signatures'))}</h1></section>
    ${!debrief && data.booking && !manual && !suggestions ? `<section class="card"><h2>Date preferences</h2><p>${data.booking.neighbourhoods.map(p => safe(p.name)).join(', ')}</p><p>${data.booking.cuisines.map(safe).join(', ')} · ${data.booking.budget_bands.map(safe).join(', ')} per person</p><p class="hint">Cuisine and budget are suggestions. No table has been reserved.</p></section>` : ''}
    <section class="card">
      <div class="stat-row"><span>Agreed time</span><strong>${safe(scheduleTime(data.datetime))}</strong></div>
      <div class="stat-row"><span>Meal</span><strong>${safe(data.meal)}</strong></div>
      ${venue && (!suggestions || debrief) ? `<div class="stat-row"><span>Venue</span><strong>${safe(venue)}</strong></div>` : ''}
      ${data.cuisine && !manual && !suggestions ? `<div class="stat-row"><span>Cuisine</span><strong>${safe(data.cuisine)}</strong></div>` : ''}
      ${data.budget_estimate && !manual && !suggestions ? `<div class="stat-row"><span>Budget</span><strong>${safe(data.budget_estimate)}</strong></div>` : ''}
      <div class="stat-row"><span>Bill split</span><strong>${safe(data.bill_split)}</strong></div>
      ${data.status === 'confirmed' ? `<div class="date-actions"><button type="button" class="secondary" id="date-add-calendar">Add to calendar</button>${data.venue && !manual && !suggestions ? '<button type="button" class="secondary" id="date-directions">Directions</button>' : ''}</div>
      <p class="hint" id="date-action-note" role="status"></p>` : ''}
    </section>
    ${!debrief && data.boundaries ? `<section class="card">
      <h2>Personal boundaries</h2>
      <div class="stat-row"><span>You</span><strong>${safe(greetingLabel(data.boundaries.mine))}</strong></div>
      <div class="stat-row"><span>Your match</span><strong>${safe(greetingLabel(data.boundaries.partner))}</strong></div>
      <details><summary>Change my greeting</summary><form id="date-boundary">
        ${greetingSelect(data.boundaries.options,data.boundaries.override,safe,data.boundaries.default)}
        <button type="submit" class="secondary">Save for this date</button>
      </form></details>${data._boundarySaved?'<p role="status">Greeting updated.</p>':''}
    </section>` : ''}
    ${debrief ? '' : restaurantPanel(data.restaurant, safe, data)}
    <section class="card guidance">
      <div class="stat-row"><span>You signed</span><strong>${data.my_signed ? 'Yes' : 'Not yet'}</strong></div>
      <div class="stat-row"><span>Your match signed</span><strong>${data.partner_signed ? 'Yes' : 'Not yet'}</strong></div>
      ${data.face_simulation_available ? `<p class="hint">Face verification runs as a beta simulation — never a live biometric check.</p>` : ''}
      ${venueNeeded && !suggestions && !manual ? `<p role="status">${safe(venueHint)}</p>` : ''}
      <button id="to-ceremony" class="primary" type="button" ${venueNeeded?'disabled':''}>${data.my_signed ? 'Review signed playbook' : 'Read and sign'} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>
    </section>
    ${pairContext(ctx)}`;
}

export function bind(root, ctx) {
  root.querySelector('#retry-weekend')?.addEventListener('click', async () => {
    let done = false;
    await ctx.run(async () => {
      await ctx.session.post(`/api/v1/date-plans/${encodeURIComponent(ctx.data.id)}/retry-weekend`, {});
      await ctx.refreshJourney();
      done = true;
    });
    if (done) ctx.navigateTo('week');
  });
  root.querySelector('#date-boundary')?.addEventListener('submit', e=>{
    e.preventDefault();
    const chosen = new FormData(e.target).get('boundary');
    ctx.run(async ()=>{
      const saved = await ctx.session.put(`/api/v1/date-plans/${encodeURIComponent(ctx.data.id)}/boundary`,
        {value:chosen==='profile'?null:chosen});
      updateRestaurant(ctx, saved.restaurant, {...saved,_boundarySaved:true});
      await ctx.refreshJourney();
    });
  });
  bindRestaurant(root, ctx);
  // forms C12/C13: the phone's own calendar and maps. Only what the app already shows (time, venue).
  const note = root.querySelector('#date-action-note');
  const place = {venue: ctx.data?.restaurant?.mode === 'suggest' ? ctx.data.restaurant.selected?.maps_url : ctx.data?.restaurant?.selected?.name || ctx.data?.venue, address: ctx.data?.restaurant?.selected?.address};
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
