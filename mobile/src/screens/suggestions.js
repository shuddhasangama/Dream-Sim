import {icon} from '../icons.js';

// The server shares place IDs only. Keep fresh display fields on the current screen.
export function suggestionsPanel(r, safe, validMap) {
  const maps = (url, label) => validMap(url)
    ? `<button type="button" class="secondary" data-restaurant-map="${safe(url)}">${label}</button>` : '';
  const messages = {
    ready: r.can_search ? 'Find a place you both like.' : 'Explore restaurants on Google Maps.',
    searching: 'Looking for restaurants…',
    options: 'Pick the same place to agree.',
    waiting: r.my_choice ? 'Waiting for your match to choose.' : 'Your match has picked. Choose your favourite.',
    different: 'Different choices. Accept your match’s pick or choose again.',
    chosen: 'You both chose this place. Contact the restaurant to book.',
    booked: 'One of you marked this table as booked.',
    empty: 'No suitable options found. Try Google Maps.',
    unavailable: 'Suggestions are unavailable. Try Google Maps.'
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
    <h2>${r.state === 'booked' ? 'Marked as booked' : r.selected ? 'Agreed restaurant' : 'Choose a restaurant'}</h2>
    ${r.areas?.length ? `<p class="hint">${safe(r.areas.join(' · '))}</p>` : ''}
    <p role="status">${safe(messages[r.state])}</p>
    ${!r.selected ? '<p class="hint">Book directly. Confirm hours, prices and diet with the restaurant.</p>' : ''}
    ${options.length ? `
      <div class="places-results"><strong translate="no">Google Maps</strong>
      ${options.map(o => card(o, Boolean(r.selected))).join('')}</div>` : ''}
    ${r.details_unavailable ? '<p role="status">Details unavailable. Open the restaurant in Google Maps.</p>' : ''}
    ${r.note ? `<p>Booking note · ${safe(r.note)}</p>` : ''}
    ${r.state === 'chosen' ? `<label>Booking note for your match (optional)<input id="booking-note" maxlength="160" placeholder="For example, table for two at 7:30"></label>
      <button type="button" class="primary" data-suggest="booked">Mark as booked</button>` : ''}
    ${r.can_search ? `<button type="button" class="primary" data-suggest="search">${options.length ? 'Find new options' : 'Find restaurants'}</button>` : ''}
    ${!options.length && (['empty', 'unavailable'].includes(r.state) || (!r.can_search && r.state !== 'searching')) ? maps(r.maps_url, 'Search on Google Maps') : ''}
  </section>`;
}

// Preserve only what is already on this screen when the pair's status changes.
// On navigation or reload, use the ID links supplied by the server.
export function updateRestaurant(ctx, next, plan=ctx.data) {
  const current = ctx.data.restaurant;
  if (current?.mode === 'suggest' && next?.mode === 'suggest') {
    const visible = [current.selected, ...current.options].filter(o => o?.name);
    const show = o => ({...visible.find(v => v.place_id === o.place_id), ...o});
    next = {...next, options: next.options.map(show), selected: next.selected && show(next.selected)};
  }
  ctx.patch({...plan, restaurant: next});
}

export function bindSuggestions(root, ctx) {
  const path = `/api/v1/date-plans/${encodeURIComponent(ctx.data.id)}/restaurant`;
  const panel = root.querySelector('[data-suggestions]');
  const current = ctx.data.restaurant;
  // A fresh visit may have IDs only. The server controls provider opt-in, quota
  // and per-place cooldown. Never retain Google content outside this screen.
  const options = current.selected ? [current.selected] : current.options.slice(0,3);
  const missing = options.filter(o=>o.can_load && !o.name);
  if (panel && !ctx.busy && missing.length && !current._detailsTried && !document.hidden) {
    const active = () => panel.isConnected && (!ctx.isCurrent || ctx.isCurrent());
    void (async ()=>{
      const cards = new Map();
      let latest = current;
      for (const place of missing) {
        if (!active()) return;
        try {
          latest = await ctx.session.post(path+'/suggestions/details',{revision:current.revision,place_id:place.place_id});
          for (const o of [latest.selected,...latest.options]) if (o?.name) cards.set(o.place_id,o);
        } catch { break; } // Maps links remain usable on quota or connectivity errors.
      }
      if (!active()) return;
      const fill = o => cards.get(o.place_id) || o;
      await ctx.run(async ()=>updateRestaurant(ctx,{...latest,_detailsTried:true,options:latest.options.map(fill),
        selected:latest.selected && fill(latest.selected)}));
    })();
  }
  // Only read our shared list. Polling never calls Google or starts another search.
  if (panel && !ctx.busy && ['ready','options','searching','waiting','different'].includes(current.state)) {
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
          const next = await ctx.session.post(`${path}/suggestions/${action}`, body);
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
