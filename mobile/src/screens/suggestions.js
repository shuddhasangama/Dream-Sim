import {icon} from '../icons.js';
import {SUPPORT_EMAIL} from '../config.js';
import {expectExternal} from '../appLock.js';
import {dietLabel} from '../choiceLabels.js';
import {scheduleTime} from '../dates.js';

function noRestaurant(r, safe, plan) {
  const mine = r.my_date_preferences;
  const list = value => (Array.isArray(value) ? value : [value]).filter(Boolean).join(', ');
  const row = (label, value) => value ? `<div class="stat-row"><span>${label}</span><strong>${safe(value)}</strong></div>` : '';
  const body = ['Hello DhaShu Support,', '', 'No suitable restaurant was found. Please confirm cancellation and refund both paid date fees.',
    `Date: ${scheduleTime(plan?.datetime)} IST`, `Date plan: ${plan?.id}`, 'My receipt number: '].join('\n');
  const mail = `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent('Date cancellation request')}&body=${encodeURIComponent(body)}`;
  return `<details><summary>Review date preferences</summary>
    ${row('Meeting area',list(r.areas))}
    ${row('Cuisine',list(mine?.cuisine ?? plan?.booking?.cuisines))}
    ${row('Budget per person',list(mine?.budget ?? plan?.booking?.budget_bands))}
    ${row('Your diet',dietLabel(mine?.diet))}
    <p class="hint">These preferences are saved for this date. Changes in Stats apply to future dates.</p>
  </details>
  ${canRequestCancellation(r, plan) ? `<details><summary>Request cancellation</summary>
    <p>Once support confirms the cancellation, both of you will receive a refund of the date fees you paid.</p>
    <p class="hint">Send the email to ${SUPPORT_EMAIL} with your receipt number from Settings → Payments. Your plan stays active until support confirms.</p>
    <a class="secondary button-link" data-date-support href="${safe(mail)}">Draft cancellation email</a>
  </details>` : ''}`;
}

function canRequestCancellation(r, plan) {
  return plan?.status === 'pending_signatures' && plan.id && !plan.my_signed && !plan.partner_signed &&
    !r.my_choice && !r.partner_choice && !r.selected && !r.options.length;
}

function broaderSearch(filters) {
  const labels = {
    cuisine: 'Any cuisine',
    reviews: 'Minimum reviews 50 → 20',
    rating: 'Minimum rating 4.0 → 3.8',
    radius: 'Search radius 3 km → 5 km'
  };
  const changes = Object.entries(labels).filter(([key]) => filters?.includes(key)).map(([,text]) => text);
  if (!changes.length) return '';
  return `<div class="hint"><strong>We widened the search</strong>
    <p>${changes.join(' · ')}</p>
    <p>Your saved preferences haven’t changed. Choose only if you’re comfortable.</p></div>`;
}

// The server shares place IDs only. Keep fresh display fields on the current screen.
export function suggestionsPanel(r, safe, validMap, plan) {
  const maps = (url, label) => validMap(url)
    ? `<button type="button" class="secondary" data-restaurant-map="${safe(url)}">${label}</button>` : '';
  const messages = {
    ready: r.can_search ? 'Find a place you both like.' : 'Restaurant search is temporarily unavailable.',
    searching: 'Looking for restaurants…',
    options: 'Pick the same place to agree.',
    waiting: r.my_choice ? 'Waiting for your match to choose.' : 'Your match has picked. Choose your favourite.',
    different: 'Different choices. Accept your match’s pick or choose again.',
    chosen: 'You both chose this place. Contact the restaurant to book.',
    booked: 'One of you marked this table as booked.',
    empty: canRequestCancellation(r, plan)
      ? 'No restaurant matched your date preferences. Review them below or request cancellation.'
      : 'No restaurant matched your date preferences. Review them below.',
    unavailable: 'We couldn’t complete the restaurant search. Please try again later.'
  };
  function card(o, selected) {
    const picked = r.my_choice === o.place_id;
    const partner = r.partner_choice === o.place_id;
    const providers = (o.attributions || []).map(a => {
      let url;
      try { url = new URL(a.providerUri); } catch { /* text only */ }
      return url?.protocol === 'https:' && !url.username && !url.password
        ? `<a href="${safe(url.href)}" target="_blank" rel="noopener noreferrer">${safe(a.provider)}</a>` : safe(a.provider);
    });
    return `<article class="place-option">
      <h3>${o.name ? safe(o.name) : selected ? 'Agreed restaurant' : `Restaurant ${String.fromCharCode(65 + options.indexOf(o))}`}</h3>
      ${partner && !selected ? '<p class="hint">Your match’s choice</p>' : ''}
      ${o.rating ? `<p class="hint">${safe(o.rating)} ${icon('star', {filled:true, size:16})} · ${safe(o.reviews)} reviews · ${o.approximate ? 'Price approx.' : 'Budget overlap'}</p>` : ''}
      ${o.address ? `<details><summary>Address</summary><p>${safe(o.address)}</p></details>` : ''}
      ${providers.length ? `<p class="hint">${providers.join(' · ')}</p>` : ''}
      ${!o.name && o.can_load ? `<button type="button" class="text-button" data-suggest="details" data-place="${safe(o.place_id)}">Show name and address</button>` : ''}
      <div class="place-actions">${maps(o.maps_url, 'Google Maps')}
      ${selected ? '' : `<button class="primary" type="button" data-suggest="choose" data-place="${safe(o.place_id)}" ${picked ? 'disabled' : ''}>${picked ? 'Your choice' : partner ? 'Accept and confirm' : 'Choose'}</button>`}</div>
    </article>`;
  }
  const options = r.selected ? [r.selected] : r.options.slice(0, 3);
  return `<section class="card" data-suggestions>
    <h2>${r.state === 'booked' ? 'Marked as booked' : r.selected ? 'Agreed restaurant' : options.length ? 'Choose a restaurant' : 'Restaurant search'}</h2>
    ${r.areas?.length ? `<p class="hint">${safe(r.areas.join(' · '))}</p>` : ''}
    <p role="status">${safe(messages[r.state])}</p>
    ${options.length && !r.selected ? broaderSearch(r.relaxed_filters) : ''}
    ${!options.length && r.state === 'empty' ? noRestaurant(r, safe, plan) : ''}
    ${options.length && !r.selected ? '<p class="hint">Book directly. Confirm hours, prices and diet with the restaurant.</p>' : ''}
    ${options.length ? `
      <div class="places-results"><strong translate="no">Google Maps</strong>
      ${options.map(o => card(o, Boolean(r.selected))).join('')}</div>` : ''}
    ${options.length && r.details_unavailable ? '<p role="status">Details unavailable. Open the restaurant in Google Maps.</p>' : ''}
    ${r.note ? `<p>Booking note · ${safe(r.note)}</p>` : ''}
    ${r.state === 'chosen' ? `<label>Booking note for your match (optional)<input id="booking-note" maxlength="160" placeholder="For example, table for two at 7:30"></label>
      <button type="button" class="primary" data-suggest="booked">Mark as booked</button>` : ''}
    ${r.can_search ? `<button type="button" class="primary" data-suggest="search">${options.length ? 'Find new options' : 'Find restaurants'}</button>` : ''}
  </section>`;
}

// Preserve only what is already on this screen when the pair's status changes.
// On navigation or reload, use the ID links supplied by the server.
export function visiblePlan(previous, plan) {
  const current=previous?.restaurant, next=plan?.restaurant;
  if(!plan?.id || previous?.id!==plan.id || current?.mode!=='suggest'||next?.mode!=='suggest')return plan;
  const visible=[current.selected,...(current.options||[])].filter(o=>o?.name && o.place_id);
  const show=o=>({...visible.find(v=>v.place_id===o.place_id),...o});
  const restaurant={...next,options:next.selected?[]:(next.options||[]).map(show),selected:next.selected && show(next.selected)};
  return {...plan,restaurant};
}

export function updateRestaurant(ctx, next, plan=ctx.data) {
  ctx.patch(visiblePlan(ctx.data,{...plan,restaurant:next}));
}

// A view owns its in-flight calls and attempted IDs. Discard on navigation.
// Never retain a resolved Google payload in this request registry.
const calls=new WeakMap();
export function detailRequest(view,session,path,revision,id,manual=false){
  let requests=calls.get(view);
  if(!requests){requests=new Map();calls.set(view,requests);}
  const key=path+'|'+id;
  if(requests.has(key)&&(!manual||requests.get(key)))return requests.get(key);
  const call=session.post(path+'/suggestions/details',{revision,place_id:id})
    .finally(()=>requests.set(key,null));
  requests.set(key,call);
  return call;
}

export function bindSuggestions(root, ctx) {
  const path = `/api/v1/date-plans/${encodeURIComponent(ctx.data.id)}/restaurant`;
  const panel = root.querySelector('[data-suggestions]');
  root.querySelector('[data-date-support]')?.addEventListener('click', () => expectExternal('mail'));
  const current = ctx.data.restaurant;
  // A fresh visit may have IDs only. The server controls provider opt-in, quota
  // and per-place cooldown. Never retain Google content outside this screen.
  const options = current.selected ? [current.selected] : current.options.slice(0,3);
  const missing = options.filter(o=>o.can_load && !o.name);
  const view=ctx.visit||ctx.data;
  if (panel && !ctx.busy && missing.length && !document.hidden) {
    // A redraw can detach the panel while a call is in progress. Apply the
    // response only to the current visit and the IDs still on the server list.
    const active=()=>ctx.isCurrent?ctx.isCurrent():panel.isConnected;
    void (async()=>{
      for(const place of missing){
        if(!active()||document.hidden)return;
        const plan=ctx.currentPlan?.()||ctx.data, r=plan.restaurant;
        if(plan.id!==ctx.data.id||r?.mode!=='suggest')return;
        const visible=r.selected?[r.selected]:r.options;
        if(!visible.some(o=>o.place_id===place.place_id && o.can_load && !o.name))continue;
        const call=detailRequest(view,ctx.session,path,r.revision,place.place_id);
        if(!call)continue;
        let result;
        try {result=await call;}catch{return;}
        if(!active())return;
        const now=ctx.currentPlan?.()||ctx.data;
        if(now.id!==plan.id || now.restaurant?.mode!=='suggest')return;
        if(ctx.showDetails)ctx.showDetails(result);
        else if(panel.isConnected)await ctx.run(async()=>updateRestaurant(ctx,result));
      }
    })();
  }
  // Only read our shared list. Polling never calls Google or starts another search.
  if (panel && !ctx.busy && ['ready','options','searching','waiting','different','empty','unavailable'].includes(current.state)) {
    const active = () => panel.isConnected && (!ctx.isCurrent || ctx.isCurrent());
    const poll = async () => {
      if (!active()) return;
      if (!document.hidden) {
        try {
          const next = await ctx.session.get(path);
          if (!active()) return;
          if (next && (next.revision !== current.revision || next.state !== current.state || next.partner_choice !== current.partner_choice || next.can_search !== current.can_search)) {
            await ctx.run(async () => {
              await ctx.refreshJourney?.().catch(()=>{});
              if (!ctx.isCurrent || ctx.isCurrent()) updateRestaurant(ctx, next);
            });
          }
        } catch { /* Keep the current list during a temporary outage. */ }
      }
      if (active()) setTimeout(poll, 10000);
    };
    setTimeout(poll, current.state === 'searching' ? 3000 : 10000);
  }
  for (const button of root.querySelectorAll('[data-suggest]')) {
    button.addEventListener('click', () => {
      // ctx.run redraws the form immediately, so read the note before calling it.
      const action = button.dataset.suggest;
      const body = {revision: ctx.data.restaurant.revision};
      if (action === 'choose' || action === 'details') body.place_id = button.dataset.place;
      if (action === 'booked') body.note = root.querySelector('#booking-note').value.trim();
      return ctx.run(async () => {
        try {
          const next = action==='details'
            ? await detailRequest(view,ctx.session,path,body.revision,body.place_id,true)
            : await ctx.session.post(`${path}/suggestions/${action}`, body);
          if (action === 'choose') await ctx.refreshJourney?.().catch(()=>{});
          if (action === 'search') ctx.patch({...ctx.data, restaurant: next});
          else updateRestaurant(ctx, next);
        } catch (error) {
          if ([409, 429].includes(error.status)) updateRestaurant(ctx, await ctx.session.get(path));
          throw error;
        }
      });
    });
  }
}
