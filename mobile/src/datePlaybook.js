import {expectExternal} from './appLock.js';
import {icon} from './icons.js';
import {confirmAction} from './ui/confirmSheet.js';
import {download, isCancel} from './ui/receiptImage.js';

const escape = value => String(value ?? '').replace(/[&<>"']/g, ch =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]));

// Only enhance the exact reference written by suggest_restaurants.agreement_venue.
// Never infer the venue of an older agreement from today's date plan.
export function agreedPlace(clause) {
  if (String(clause?.n) !== '2' || clause.title !== 'Time and place') return null;
  const match = /^(.+)\. Google Place ID ([A-Za-z0-9_-]{1,256})\. Google Maps (\S+)$/.exec(clause.body);
  if (!match) return null;
  const [, meeting, id, maps] = match;
  const destination = 'Place ID ' + id;
  const search = new URLSearchParams({api: '1', query: destination, query_place_id: id});
  if (maps !== 'https://www.google.com/maps/search/?' + search) return null;
  const params = new URLSearchParams({api: '1', destination, destination_place_id: id});
  return {meeting, id, maps, directions: 'https://www.google.com/maps/dir/?' + params};
}

const reason = 'The Google Place ID identifies the restaurant branch you both chose, even when several restaurants share an address.';
function clauseMarkup(c, file) {
  const place = agreedPlace(c);
  if (!place) {
    const text = typeof c === 'string' ? c : c.text || c.label || c.term || [c.title,c.body].filter(Boolean).join(' — ');
    return `<div class="clause">${escape(text)}</div>`;
  }
  const link = (url, label) => `<a href="${escape(url)}" target="_blank" rel="noopener noreferrer" data-playbook-map>${label}${file ? '' : icon('external',{size:16})}</a>`;
  return `<div class="clause playbook-place">
    <strong>2. Time and place</strong>
    <div>${escape(place.meeting)}</div>
    <div class="place-ref"><strong>Google Place ID</strong>
      ${file ? '' : `<button class="chevron-btn" type="button" data-place-help aria-haspopup="dialog" aria-label="About Google Place ID">${icon('info')}</button>
      <button class="chevron-btn" type="button" data-place-refresh aria-label="Refresh restaurant name" title="Refresh restaurant name">${icon('refresh')}</button>`}
    </div>
    <code translate="no">${escape(place.id)}</code>
    ${file ? `<p>${reason}</p>` : `<div data-name-result aria-live="polite"></div>`}
    <div class="playbook-links">${link(place.maps,'Google Maps')}${link(place.directions,'Get directions')}</div>
    ${file ? '' : '<div role="status" data-map-error></div>'}
  </div>`;
}

export function datePlaybook(data) {
  return `${data.clauses.map(c => clauseMarkup(c, false)).join('')}
    <button class="secondary" type="button" data-playbook-download>Download playbook</button>
    <div role="status" data-download-error></div>`;
}

// A portable, script-free reading copy. Include only agreement text and the
// member's signing status. Live Places responses and identity data stay out.
export function playbookFile(data) {
  const signedAt = data.signature_receipt?.signed_at_utc || data.my_signed_at;
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DhaShu · Rules of engagement</title>
<style>
body{max-width:44rem;margin:2rem auto;padding:0 5%;color:#29231f;font:1rem/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header{color:#96442c;font-weight:700}h1{font: bold 2rem Georgia,serif;margin:1rem 0}
.clause{padding:1rem 0;border-bottom:1px solid #e3d9d2;break-inside:avoid}
.playbook-place{background:#faf2ec;padding:1rem;border-radius:1rem}
.place-ref{margin-top:.7rem}code,p{font-size:.9rem}
.playbook-links{display:flex;gap:1.3rem;flex-wrap:wrap}a{color:#8d3b20;font-weight:600;padding:.5rem 0}
</style></head><body><header>DhaShu · Date playbook</header><h1>Rules of engagement</h1>
<p>${signedAt ? 'Signed by you · ' + escape(signedAt) : data.complete ? 'Your completed playbook' : 'Unsigned preview'}</p>
${data.clauses.map(c => clauseMarkup(c,true)).join('')}
</body></html>`;
}

async function nativeFiles() {
  const [{Filesystem, Directory, Encoding}, {Share}] = await Promise.all([import('@capacitor/filesystem'), import('@capacitor/share')]);
  return {Filesystem, Directory, Encoding, Share};
}

export async function savePlaybook(data, platform = 'web', load = nativeFiles) {
  const name = `dhashu-playbook-${Date.now()}.html`;
  const html = playbookFile(data);
  if (platform === 'web') return download(new Blob([html], {type:'text/html;charset=utf-8'}), name);
  const {Filesystem, Directory, Encoding, Share} = await load();
  const directory = Directory.Cache;
  // The receiving app may still be reading after the share sheet closes.
  // Clean up only our own old temporary files on subsequent exports.
  const entries = await Filesystem.readdir({path:'',directory}).catch(() => null);
  for (const entry of entries?.files || []) {
    const match = /^dhashu-playbook-(\d{13})\.html$/.exec(entry.name);
    if (match && Date.now() - Number(match[1]) > 3600000)
      await Filesystem.deleteFile({path:entry.name,directory}).catch(() => {});
  }
  const saved = await Filesystem.writeFile({path:name, data:html, directory, encoding:Encoding.UTF8});
  expectExternal('share');
  await Share.share({title:'DhaShu date playbook', files:[saved.uri], dialogTitle:'Save playbook'});
}

async function lookup(ctx, id, active) {
  const path = `/api/v1/date-plans/${encodeURIComponent(ctx.data.plan_id)}/restaurant`;
  const current = await ctx.session.get(path);
  if (!active() || current?.mode !== 'suggest' || current.selected?.place_id !== id ||
      !Number.isInteger(current.revision) || !current.selected.can_load) return null;
  const result = await ctx.session.post(path + '/suggestions/details', {revision:current.revision, place_id:id});
  return result?.selected?.place_id === id && result.selected.name ? result.selected : null;
}

function liveDetails(place) {
  const sources = (place.attributions || []).map(a => {
    let url;
    try { url = new URL(a.providerUri); } catch { /* text only */ }
    return url?.protocol === 'https:' && !url.username && !url.password
      ? `<a href="${escape(url.href)}" target="_blank" rel="noopener noreferrer">${escape(a.provider)}</a>` : escape(a.provider);
  });
  return `<strong>${escape(place.name)}</strong>${place.address ? '<div>' + escape(place.address) + '</div>' : ''}
    <div class="hint"><span translate="no">Google Maps</span>${sources.length ? ' · ' + sources.join(' · ') : ''}</div>`;
}

export function bindDatePlaybook(root, ctx) {
  const save = root.querySelector('[data-playbook-download]');
  if (!save) return;
  save.addEventListener('click', async () => {
    const error = root.querySelector('[data-download-error]');
    save.disabled = true;
    error.textContent = '';
    try { await savePlaybook(ctx.data, ctx.platform); }
    catch (e) { if (!isCancel(e)) error.textContent = 'Could not save the playbook. Please try again.'; }
    finally { save.disabled = false; }
  });
  const place = agreedPlace(ctx.data.clauses.find(c => String(c.n) === '2'));
  if (!place) return;
  root.querySelector('[data-place-help]').addEventListener('click', () => confirmAction({
    title:'Why a Google Place ID?', body:reason + ' If only the ID appears, tap the circular arrows beside this info button to see the restaurant name and address. Your agreement stays the same.',
    confirm:'Got it', cancel:false,
  }));
  const error = root.querySelector('[data-map-error]');
  root.querySelectorAll('[data-playbook-map]').forEach(link => link.addEventListener('click', async e => {
    expectExternal('maps');
    if (!ctx.payments?.browser?.open) return;
    e.preventDefault();
    error.textContent = '';
    try { await ctx.payments.browser.open({url:link.href}); }
    catch { error.textContent = 'Could not open Google Maps. Please try again.'; }
  }));
  const refresh = root.querySelector('[data-place-refresh]');
  const result = root.querySelector('[data-name-result]');
  const active = () => refresh.isConnected && (!ctx.isCurrent || ctx.isCurrent());
  refresh.addEventListener('click', async () => {
    if (refresh.disabled) return;
    refresh.disabled = true;
    result.textContent = 'Checking Google Maps…';
    try {
      const fresh = await lookup(ctx, place.id, active);
      if (!active()) return;
      if (fresh) {
        result.innerHTML = liveDetails(fresh);
        refresh.hidden = true;
      } else {
        result.textContent = 'Name unavailable. Open Google Maps to check the branch.';
      }
    } catch {
      if (active()) result.textContent = 'Could not refresh. Try again or open Google Maps.';
    } finally { refresh.disabled = false; }
  });
}
