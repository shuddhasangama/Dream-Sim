import { avatarMarkup } from '../ui/avatar.js';
import {scheduleTime} from '../dates.js';

export function visionAnswers(visions) {
  if (!visions?.length) return [];
  const keys = ['Intimacy', 'Kids', 'Cohabitate', 'Travel together'];
  return [...new Set([...keys, ...visions.map(v=>v.key)])].map(key=>{
    const item = visions.find(v=>v.key===key);
    const detail = Array.isArray(item?.stance) ? item.stance.join(', ') : item?.stance;
    return {key, value: detail || (item ? 'Yes' : 'No')};
  });
}
// Shared owned-pair context. Never infer identity from a device or another account.
export function pairContext(ctx) {
  const pair=ctx.journey?.current_lock_in, plan=ctx.journey?.current_date_plan;
  return `<details class="card pair-context"><summary><strong>Your match</strong></summary><h2>${ctx.safe(pair?.partner_name || 'Your current match')}</h2>${pair?.partner_avatar?.photo?`<img class="avatar-mini" src="${ctx.safe(pair.partner_avatar.photo)}" alt="Partner avatar"><p class="hint">AI avatar</p>`:avatarMarkup({name: pair?.name_hidden ? '' : pair?.partner_name, size: 'md', alt: 'Partner picture'}, ctx.safe)}<p>${ctx.safe([pair?.partner_summary?.city,pair?.partner_summary?.age,pair?.partner_summary?.profession].filter(Boolean).join(' · '))}</p>${pair?.name_hidden?'<p class="hint">Names are revealed after meeting. This is the partner with whom you expressed mutual interest.</p>':''}<p>${plan ? `${ctx.safe(scheduleTime(plan.datetime))} · ${ctx.safe(plan.readiness?.label || plan.status?.replaceAll('_',' '))}` : 'No date confirmed yet.'}</p><details><summary>Your Visions</summary><div class="vision-columns">${[["Your Vision",pair?.my_vision_label,pair?.my_visions,pair?.my_avatar],["Partner’s Vision",pair?.partner_vision_label,pair?.partner_summary?.visions,pair?.partner_avatar]].map(([title,label,visions,avatar])=>`<div><h3>${ctx.safe(title)}</h3>${avatar?.photo?`<img class="avatar-mini" src="${ctx.safe(avatar.photo)}" alt="${ctx.safe(title)} avatar"><p class="hint">AI avatar</p>`:''}<p>${ctx.safe(label||'Individual Vision')}</p>${visionAnswers(visions).map(v=>`<p>${ctx.safe(v.key)} · ${ctx.safe(v.value)}</p>`).join('')||'<p>Not available.</p>'}</div>`).join('')}</div></details></details>`;
}
