import {icon} from '../icons.js';

// The server shares place IDs only. Keep fresh display fields on the current screen.
export function suggestionsPanel(r, safe, validMap) {
  const maps = (url, label) => validMap(url)
    ? `<button type="button" class="secondary" data-restaurant-map="${safe(url)}">${label}</button>` : '';
  const messages = {
    ready: r.can_search ? 'Find a place you both like.' : 'Explore restaurants on Google Maps.',
    searching: 'Looking for restaurants. Refresh in a moment.',
    options: 'Each of you picks one. Choose the same place to agree.',
    waiting: r.my_choice ? 'Waiting for your match to choose.' : 'Your match has picked. Choose your favourite.',
    different: 'You picked different places. Please both choose again.',
    chosen: 'You both chose this place. Contact the restaurant to book.',
    booked: 'One of you marked this table as booked.',
    empty: 'No suitable options found. Try Google Maps.',
    unavailable: 'Suggestions are unavailable. Try Google Maps.'
  };
  function card(o, selected) {
    const picked = r.my_choice === o.place_id;
    const providers = (o.attributions || []).map(a => {
      let url;
      try { url = new URL(a.providerUri); } catch { /* text only */ }
      return url?.protocol === 'https:' && !url.username && !url.password
        ? `<a href="${safe(url.href)}" target="_blank" rel="noopener noreferrer">${safe(a.provider)}</a>` : safe(a.provider);
    });
    return `<article class="card">
      <h3>Option ${safe(o.number)}${o.name ? ' · ' + safe(o.name) : ''}</h3>
      ${o.address ? `<p>${safe(o.address)}</p>` : ''}
      ${o.rating ? `<p>${safe(o.rating)} ${icon('star', {filled:true, size:16})} · ${safe(o.reviews)} reviews · ${o.approximate ? 'Price approx. · confirm with venue' : 'Price range overlaps your budget'}</p>` : ''}
      ${providers.length ? `<p class="hint">${providers.join(' · ')}</p>` : ''}
      ${!o.name && o.can_load ? `<button type="button" class="secondary" data-suggest="details" data-place="${safe(o.place_id)}">Show name and address</button>` : ''}
      ${maps(o.maps_url, o.name ? 'Open Google Maps' : 'View restaurant on Google Maps')}
      ${selected ? '' : `<button class="primary" type="button" data-suggest="choose" data-place="${safe(o.place_id)}" ${picked ? 'disabled' : ''}>${picked ? 'Your pick' : 'Choose option ' + safe(o.number)}</button>`}
    </article>`;
  }
  const options = r.selected ? [r.selected] : r.options;
  return `<section class="card">
    <h2>${r.state === 'booked' ? 'Marked as booked' : r.selected ? 'Your choice' : 'Choose a restaurant'}</h2>
    <p role="status">${safe(messages[r.state])}</p>
    <p class="hint">You book this yourself. DhaShu has not reserved a table.</p>
    ${options.length ? `<p class="hint">${r.tier === 'enterprise' ? 'Regular hours only. Confirm special hours, prices and diet with the restaurant.' : 'Check opening hours, reviews, prices and diet with the restaurant.'}</p>
      <div class="places-results"><strong translate="no">Google Maps</strong>
      ${options.map(o => card(o, Boolean(r.selected))).join('')}</div>` : ''}
    ${r.details_unavailable ? '<p role="status">Details unavailable. Open the restaurant in Google Maps.</p>' : ''}
    ${r.note ? `<p>Booking note · ${safe(r.note)}</p>` : ''}
    ${r.state === 'chosen' ? `<label>Booking note for your match (optional)<input id="booking-note" maxlength="160" placeholder="For example, table for two at 7:30"></label>
      <button type="button" class="primary" data-suggest="booked">Mark as booked</button>` : ''}
    ${r.can_search ? `<button type="button" class="primary" data-suggest="search">${options.length ? 'Find new options' : 'Find restaurants'}</button>` : ''}
    ${!options.length && (['empty', 'unavailable'].includes(r.state) || (!r.can_search && r.state !== 'searching')) ? maps(r.maps_url, 'Search on Google Maps') : ''}
    ${r.state !== 'booked' ? '<button type="button" class="secondary" id="restaurant-refresh">Refresh status</button>' : ''}
  </section>`;
}

// Preserve only what is already on this screen when the pair's status changes.
// On navigation or reload, use the ID links supplied by the server.
export function updateRestaurant(ctx, next) {
  const current = ctx.data.restaurant;
  if (current?.mode === 'suggest' && next?.mode === 'suggest') {
    const visible = [current.selected, ...current.options].filter(o => o?.name);
    const show = o => ({...visible.find(v => v.place_id === o.place_id), ...o});
    next = {...next, options: next.options.map(show), selected: next.selected && show(next.selected)};
  }
  ctx.patch({...ctx.data, restaurant: next});
}

export function bindSuggestions(root, ctx) {
  const path = `/api/v1/date-plans/${encodeURIComponent(ctx.data.id)}/restaurant`;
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
