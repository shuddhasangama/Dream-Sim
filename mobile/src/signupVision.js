import * as planRows from './ui/planRows.js';   // vis-vision: one look for the plan in signup and Home
// Initial setup: versioned server vocabulary, separate from profile evolution.
const PLANS=[['grow','Family'],['two','Together'],['explore','Travel together'],['custom','Customise your plan']];
// Client answer 1: Custom lets the member add up to four pillars of their own.
export const MAX_CUSTOM=4;
const PILLARS=['Intimacy','Kids','Cohabitate','Travel together'];
const LABELS={'Travel together':'Travel','Chores split':'Chores','Expenses sharing':'Expenses'};
const ICONS={grow:'<path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-8h6v8"/>',two:'<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/>',explore:'<path d="m22 2-7 20-4-9-9-4 20-7ZM11 13 22 2"/>',custom:'<path d="M3 6h18M3 18h18"/><circle cx="8" cy="6" r="3"/><circle cx="16" cy="18" r="3"/>'};
export const empty=()=>({plan:null,pillars:{Intimacy:['Emotional']},kids_intent:'undecided',focus:'Intimacy',custom_pillars:[]});
// Owner decision 2026-11-28: Emotional intimacy is required on Family, Together and Travel
// together, and optional on Custom; a set without it can only be Custom.
export function emotionalOptional(draft){return draft?.plan==='custom';}
export function inferPlan(pillars,custom=[]){
 if(custom.length)return 'custom';
 if(!(pillars.Intimacy||[]).includes('Emotional'))return 'custom';
 const keys=Object.keys(pillars).sort().join('|');
 if(keys===[...PILLARS].sort().join('|'))return 'grow';
 if(keys===['Intimacy','Cohabitate','Travel together'].sort().join('|'))return 'two';
 if(keys===['Intimacy','Travel together'].sort().join('|'))return 'explore';
 return 'custom';
}
// bug-vision: a plan the member chose as Custom stays Custom (their own pillars and the
// optional Emotional box must not vanish because a toggle happens to match a named plan).
export const OTHER_PILLARS=['Kids','Cohabitate','Travel together'];
export function missingForPlan(draft){
 if(!draft?.plan)return 'Choose your Twogether plan to continue.';
 if(!OTHER_PILLARS.some(k=>Object.hasOwn(draft.pillars||{},k)))return 'Add at least one pillar: Kids, Cohabitate or Travel.';
 if(draft.plan!=='custom'&&!(draft.pillars?.Intimacy||[]).includes('Emotional'))return 'Emotional intimacy is required on this plan.';
 return null;
}
function align(next){
 next.plan=next.plan==='custom'?'custom':inferPlan(next.pillars,next.custom_pillars||[]);
 next.kids_intent='Kids' in next.pillars?'want':next.plan==='two'?'no':'undecided';
 return next;
}
export function choose(data,key){
 const item=(data.signup_presets||[]).find(p=>p.key===key);
 if(!item)throw Error('The updated signup choices are unavailable.');
 const pillars=key==='custom'?{Intimacy:['Emotional']}:structuredClone(item.choices);
 if(['grow','two'].includes(key))pillars.Intimacy=[...new Set([...(pillars.Intimacy||[]),'Physical'])];
 return {plan:key,pillars,kids_intent:item.kids_intent,focus:'Intimacy',custom_pillars:[]};
}
// Matched Home uses the same Twogether rows and pillar grid, populated only
// from saved choices. Never apply a signup preset to an existing member.
export function savedDraft(data){
 const pillars=Object.fromEntries((data.goals||[]).map(({key,stance})=>[key,Array.isArray(stance)?stance:stance?[stance]:[]]));
 const custom=data.custom_pillars||[];
 const plan=data.template_key || (Object.keys(pillars).length ? inferPlan(pillars,custom) : null);
 return {plan,pillars,custom_pillars:custom,focus:'Intimacy',kids_intent:data.kids_intent};
}
export function savedVision(data,safe){
 return render({data:{...data,_signupVision:savedDraft(data)},safe,readOnly:true});
}
export function render({data,safe,readOnly=false,home=false}){
 const draft=data?._signupVision||empty(),focus='Intimacy';
 const available=readOnly||!!data?.signup_presets;
 const choices=data.signup_pillar_options?.[focus]||data.pillar_options?.[focus]||[];
 const options=readOnly?[...new Set([...choices,...(draft.pillars[focus]||[])])]:choices;
 const active=Object.hasOwn(draft.pillars,focus);
 return `<section class="card signup-vision"><h1>Twogether plan</h1><p class="hint" ${home&&readOnly?'id="vision-change-later"':''}>${readOnly?(home?'Changes open during Reality Check, Sunday 9pm to Monday 11am.':'View only while matched.'):'Choose a starting point. Make it yours.'}</p>
 ${planRows.render({selected:draft.plan,safe,attr:readOnly||home?'data-vision-plan':'data-signup-plan',readOnly,disabled:!available})}
 ${available?`${readOnly?'<div>':'<form id="signup-vision-form">'}<h2 class="pillars-heading">Your plan</h2><p class="hint">${readOnly?'Your saved choices.':'Your plan includes these pillars. Adjust the optional ones.'}</p><div class="signup-focus-grid">${PILLARS.map(key=>{
  const included=Object.hasOwn(draft.pillars,key),detailed=key==='Intimacy',optional=emotionalOptional(draft);
  return `<div class="signup-pillar-tile ${focus===key?'is-focused':''}"><div class="signup-pillar-heading">
   ${detailed&&!readOnly?`<button type="button" class="signup-focus-title" data-signup-focus="${safe(key)}" aria-expanded="${focus===key}" aria-controls="signup-pillar-detail">${safe(LABELS[key]||key)}</button>`:`<span>${safe(LABELS[key]||key)}</span>`}
   ${key==='Intimacy'&&!optional&&(!readOnly||included)?'':`<label class="signup-switch"><input type="checkbox" role="switch" ${readOnly?'disabled':''} data-signup-pillar="${safe(key)}" aria-label="Include ${safe(LABELS[key]||key)}" ${included?'checked':''}><span aria-hidden="true"></span></label>`}
   </div><small>${key==='Intimacy'&&!optional&&(!readOnly||included)?'Required':included?'Included':'Optional'}</small></div>`;
 }).join('')}</div>
 <section id="signup-pillar-detail" aria-label="${safe(focus)} choices"><h2>${focus==='Intimacy'?'Closeness that matters':'Sharing a home'}</h2>
 ${!active&&!readOnly?`<p class="hint">Switch on ${focus==='Intimacy'?'Intimacy':'Cohabitate'} to choose your priorities.</p>`:''}
 ${focus==='Intimacy'&&emotionalOptional(draft)?'<p class="hint">On the Custom plan, Emotional intimacy is optional.</p>':''}
 ${!readOnly&&draft.plan==='custom'&&!OTHER_PILLARS.some(k=>Object.hasOwn(draft.pillars,k))?'<p class="hint" data-vision-needs>Switch on at least one of Kids, Cohabitate or Travel to continue.</p>':''}
 <div class="signup-focus-choices">${options.map(value=>`<label><input type="checkbox" data-signup-choice="${safe(focus)}" value="${safe(value)}" ${(!readOnly&&value==='Emotional'&&!emotionalOptional(draft))||active&&draft.pillars[focus].includes(value)?'checked':''} ${readOnly||(value==='Emotional'&&!emotionalOptional(draft))||!active?'disabled':''}><span>${safe(LABELS[value]||value)}</span></label>`).join('')}</div></section>
 ${home&&!readOnly&&draft.plan==='custom'?ownPillars(draft,safe):''}
 ${readOnly&&draft.custom_pillars.length?`<section class="signup-own-pillars"><h2>Your own pillars</h2><ul>${draft.custom_pillars.map(name=>`<li>${safe(name)}</li>`).join('')}</ul></section>`:''}
 ${readOnly?'</div>':'</form>'}`:'<p role="alert">The updated signup is not available on this server yet.</p>'}

 ${data?._error?`<p class="warn" role="alert">${safe(data._error)}</p>`:''}</section>`;
}
export function ownPillars(draft,safe){
 const own=draft.custom_pillars||[];
 return `<section class="signup-own-pillars" aria-label="Your own pillars"><h2>Your own pillars</h2>
  <ul>${own.map(name=>`<li>${safe(name)} <button type="button" class="text-button" data-remove-own-pillar="${safe(name)}">Remove</button></li>`).join('')}</ul>
  ${own.length<MAX_CUSTOM?`<div><input id="own-pillar" maxlength="40" placeholder="For example, Faith" aria-label="Name a pillar of your own"><button type="button" id="add-own-pillar">Add pillar</button></div>`:''}
  <p class="hint">Up to ${MAX_CUSTOM} pillars of your own, alongside the four above.</p></section>`;
}
export function addOwnPillar(draft,name){
 const clean=String(name||'').trim().replace(/\s+/g,' ');
 const taken=[...PILLARS,'Travel',...(draft.custom_pillars||[])].map(x=>x.toLocaleLowerCase());
 if(!clean||clean.length>40)throw Error('Name your pillar in 1 to 40 characters.');
 if(taken.includes(clean.toLocaleLowerCase()))throw Error('Choose a pillar that is not already listed.');
 if((draft.custom_pillars||[]).length>=MAX_CUSTOM)throw Error(`Add up to ${MAX_CUSTOM} pillars of your own.`);
 return {...structuredClone(draft),plan:'custom',custom_pillars:[...(draft.custom_pillars||[]),clean]};
}
export function bind(root,{data,run,patch}){
 const update=next=>run(async()=>patch({...data,_saved:false,_signupVision:next,_signupDirty:true,_error:''}));
 root.querySelector('#add-own-pillar')?.addEventListener('click',()=>{let next;try{next=addOwnPillar(data._signupVision||empty(),root.querySelector('#own-pillar').value);}catch(e){run(async()=>patch({...data,_error:e.message}));return;}update(next);});
 root.querySelectorAll('[data-remove-own-pillar]').forEach(button=>button.addEventListener('click',()=>{const next=structuredClone(data._signupVision||empty());next.custom_pillars=(next.custom_pillars||[]).filter(x=>x!==button.dataset.removeOwnPillar);update(next);}));
 root.querySelectorAll('[data-signup-plan],[data-vision-plan]:not(:disabled)').forEach(button=>button.addEventListener('click',()=>{
  const plan=button.dataset.signupPlan||button.dataset.visionPlan;
  if(plan!==data._signupVision?.plan)update(choose(data,plan));
 }));
 root.querySelectorAll('[data-signup-focus]').forEach(button=>button.addEventListener('click',()=>update({...structuredClone(data._signupVision||empty()),focus:button.dataset.signupFocus})));
 root.querySelectorAll('[data-signup-pillar]').forEach(input=>input.addEventListener('change',()=>{
  const next=structuredClone(data._signupVision||empty()),key=input.dataset.signupPillar;
  if(input.checked)next.pillars[key]=key==='Intimacy'?['Emotional']:[];else delete next.pillars[key];
  next.focus='Intimacy';update(align(next));
 }));
 root.querySelectorAll('[data-signup-choice]').forEach(input=>input.addEventListener('change',()=>{
  const next=structuredClone(data._signupVision||empty()),key=input.dataset.signupChoice;
  next.pillars[key]=[...root.querySelectorAll('[data-signup-choice]')].filter(el=>el.dataset.signupChoice===key&&el.checked).map(el=>el.value);
  if(key==='Intimacy'&&!next.pillars[key].length&&emotionalOptional(next))delete next.pillars[key];   // Custom: Intimacy left out
  update(align(next));
 }));
}
export async function save(session,data,declare=false){
 const draft=data._signupVision;
 if(!emotionalOptional(draft)&&draft?.pillars?.Intimacy&&!draft.pillars.Intimacy.includes('Emotional'))draft.pillars.Intimacy.unshift('Emotional');
 const missing=missingForPlan(draft);   // bug-vision: say exactly what is missing; never ask for anything hidden
 if(missing)throw Error(missing);
 const result=await session.put('/api/v1/profile/vision/template',{schema_version:2,...(declare?{declare:true}:{}),template:draft.plan,pillars:draft.pillars,kids_intent:draft.kids_intent,...(draft.plan==='custom'?{custom_pillars:draft.custom_pillars||[]}:{})});
 const saved=Object.fromEntries((result.goals||[]).map(g=>[g.key,g.stance||[]]));
 if(result.schema_version!==2||result.template_key!==draft.plan||Object.keys(saved).length!==Object.keys(draft.pillars).length||Object.entries(draft.pillars).some(([key,values])=>!saved[key]||values.length!==saved[key].length||values.some(v=>!saved[key].includes(v))))throw Error('Could not confirm your saved plan. Please try again.');
 return result;
}
