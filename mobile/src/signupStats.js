import {ftInInputs, readHeight} from './heightUnits.js';
import {optionLabel} from './choiceLabels.js';   // next-fixes item 8
import {limitGroup, bindLimits} from './ui/limitChoice.js';   // dec3: count, gentle 4th tap, wraps
const LABELS={nationality:'Nationality',education:'Education',employment_category:'Employment category',profession:'Profession',employer:'Employer / business',income_band:'Income band',marital_history:'Marital history',has_children:'Already have children?',ethnicity:'Ethnicity',religion:'Religion',languages:'Languages',height_cm:'Height (cm, or feet and inches)',weight_kg:'Weight (kg)',waist_in:'Waist (in)',diet:'Diet',smoking:'Smoking',drinking:'Drinking',fitness_routine:'Fitness routine',cuisine:'Cuisine',budget:'Food budget per person',neighbourhoods:'Neighbourhoods',food_needs:'Dietary needs / food allergies',venue_accessibility:'Venue accessibility',share_verification_summary:'Share check summaries and dates with matches'};
const MULTI=['neighbourhoods','religion','ethnicity','languages','cuisine','budget'];
const GROUPS={work:['education','employment_category','profession','employer','income_band'],background:['nationality','marital_history','has_children','ethnicity','religion','languages','share_verification_summary'],lifestyle:['height_cm','weight_kg','waist_in','smoking','drinking','fitness_routine'],date:['neighbourhoods','diet','budget','cuisine','food_needs','venue_accessibility']};
export function neighbourhoodFields(city, selected, options, safe){
 const places=options.neighbourhoods_by_city?.[city]||[];
 return limitGroup({name:'s__neighbourhoods',legend:'Where would you like to meet? <span class="legend-hint">(up to three)</span>',max:3,safe,id:'signup-meet',
  items:places.map(p=>({value:p.id,label:p.name})),chosen:Array.isArray(selected)?selected:[],
  empty:city?'No neighbourhoods are listed for your city yet. You can leave this for now.':'Choose your city in Basics to see neighbourhoods.'});
}
export function render({data,safe}){
 const values=data.values||{},opts=data.options||{},health=values.health||{};
 const field=key=>{
  if(key==='neighbourhoods')return `<div id="signup-neighbourhoods">${neighbourhoodFields(values.city,values.neighbourhoods,opts,safe)}</div>`;
  const selected=Array.isArray(values[key])?values[key]:values[key]?[values[key]]:[];
  if(MULTI.includes(key))return `${key==='ethnicity'?`<details><summary>Ethnicity / cultural background · ${safe(selected.join(", ")||"Optional")}</summary>`:''}<fieldset class="signup-stats-multi"><legend>${safe(LABELS[key])}${['religion','ethnicity'].includes(key)?' · up to two':''}</legend><div>${(opts.fields?.[key]||[]).map(v=>`<label><input type="checkbox" name="s__${key}" value="${safe(v)}" ${selected.includes(v)?'checked':''}> ${safe(v)}</label>`).join('')}</div></fieldset>${key==='ethnicity'?'</details>':''}`;
  return `<label>${safe(LABELS[key])}${opts.fields?.[key]?`<select name="s__${key}"><option value="">Not shared</option>${opts.fields[key].map(v=>`<option value="${safe(v)}" ${values[key]===v?'selected':''}>${safe(optionLabel(key,v))}</option>`).join('')}</select>`:`<input name="s__${key}" ${opts.ranges?.[key]?`type="number" min="${opts.ranges[key][0]}" max="${opts.ranges[key][1]}"`:'maxlength="200"'} value="${safe(values[key]??'')}" placeholder="Optional">${key==='height_cm'?ftInInputs(values[key],safe,'s__'):''}`}</label>`;
 };
 return `<section class="card signup-stats-modern"><header class="section-banner"><h1>About you</h1><p class="hint">Start with the required details.</p></header><form id="signup-stats-modern" novalidate><p id="signup-selection-note" role="status" class="hint"></p>
 ${data.age_discrepancy?'<p role="status">Your verified age differs from the age you entered. Your profile now uses the DigiLocker age. Contact support if the document is incorrect.</p>':''}<fieldset><legend>Basics · required</legend><label>Age<input name="age" type="number" inputmode="numeric" required min="18" max="120" step="1" value="${safe(values.age??'')}" ${data.identity_confirmed?'readonly':''}></label><p class="hint">${data.identity_confirmed?'Age confirmed by DigiLocker.':'Enter your age to explore REACH. DigiLocker will provide your name and confirm your age during verification.'}</p>
 <label>Gender · self-declared<select name="gender" required><option value="">Choose for matching</option>${(opts.gender||[]).map(v=>`<option value="${safe(v)}" ${values.gender===v?'selected':''}>${safe(v)}</option>`).join('')}</select></label><label>City<select name="city" required><option value="">Choose your city</option>${(opts.cities||[]).map(c=>`<option value="${safe(c.name)}" ${values.city===c.name?'selected':''}>${safe(c.name)}</option>`).join('')}</select></label></fieldset>
 <details class="optional-section" id="signup-optional"><summary>Optional · add now or set up later</summary><p class="hint">None of these are needed to continue. You can finish them later from Home.</p>
 <details id="signup-date-preferences"><summary>Date preferences · optional for now</summary><p class="hint">Set these now or return after matching, before choosing availability. Your date neighbourhoods can differ from where you live. You can choose up to three.</p>${GROUPS.date.map(key=>key==='neighbourhoods'?field(key):`<details class="preference-row"><summary>${safe(LABELS[key])}</summary>${field(key)}</details>`).join('')}<button type="button" id="date-preferences-later" class="text-button">Set up later</button></details>
 <details><summary>Work &amp; education</summary>${GROUPS.work.map(field).join('')}</details>
 <details><summary>Background &amp; family</summary>${GROUPS.background.map(field).join('')}</details>
 <details><summary>Lifestyle</summary>${GROUPS.lifestyle.map(field).join('')}</details>
 <details><summary>Health &amp; accessibility · optional</summary><label>Disclosure<select name="health_disclosure"><option value="undisclosed" ${!health.disclosure||health.disclosure==='undisclosed'?'selected':''}>Prefer not to share</option><option value="none" ${health.disclosure==='none'?'selected':''}>Nothing I wish to disclose</option><option value="shared" ${health.disclosure==='shared'?'selected':''}>I want to share details</option></select></label><div id="signup-health-details" ${health.disclosure==='shared'?'':'hidden'}><p class="hint">Self-declared; not medically verified.</p>${Object.entries(opts.health||{}).map(([key,label])=>`<label class="checkbox-row"><input type="checkbox" name="health_category" value="${safe(key)}" ${(health.categories||[]).includes(key)?'checked':''}> ${safe(label)}</label>`).join('')}<label>Anything else a match should know?<textarea name="health_note" maxlength="500">${safe(health.note||'')}</textarea></label><label class="checkbox-row"><input type="checkbox" name="health_consent" ${health.consent?'checked':''}> I consent to storing and sharing these health/accessibility details with my matches.</label></div></details>
 </details>
 <div class="form-message-area" aria-live="polite">${data._error?`<p role="alert" class="warn form-error-summary">${safe(data._error)}</p>`:''}</div><button class="primary" type="submit">Save and continue</button>${data._saved?'<p class="save-note">Saved.</p>':''}</form></section>`;
}
export function bind(root,{session,run,patch,data,safe=String,onSaved}){
 const form=root.querySelector('#signup-stats-modern');if(!form)return;
 root.querySelector('#date-preferences-later')?.addEventListener('click',()=>{const panel=root.querySelector('#signup-date-preferences');panel.open=false;panel.querySelector('summary').focus();});
 // dec3 root cause ("the answer field sometimes did not show"): the neighbourhood list was built only from the SAVED
 // city. A city chosen on the form but not saved yet (or restored from a draft after the render) left the old
 // "Choose your city" line in place. The list now follows the city on the form, at bind and on every change.
 const meetFor=(city,keep)=>{const box=root.querySelector('#signup-neighbourhoods');if(!box)return;box.innerHTML=neighbourhoodFields(city,keep,data.options,safe);bindLimits(box);box.dataset.city=city||'';};
 const shownCity=()=>root.querySelector('#signup-neighbourhoods')?.dataset.city;
 root.querySelector('#signup-neighbourhoods')?.setAttribute('data-city',(data.values||{}).city||'');
 form.elements.city.addEventListener('change',()=>{meetFor(form.elements.city.value,[]);root.querySelector('#signup-selection-note').textContent='City changed. Choose your date neighbourhoods again, or leave them for later.';});
 const resync=()=>{const c=form.elements.city.value;if(c&&c!==shownCity())meetFor(c,c===(data.values||{}).city?(data.values||{}).neighbourhoods||[]:[]);};
 resync();queueMicrotask(resync);setTimeout(resync,0);   // a draft restored right after bind
 bindLimits(root.querySelector('#signup-neighbourhoods')||form);
 
 for(const key of ['religion','ethnicity'])form.querySelectorAll(`[name="s__${key}"]`).forEach(input=>input.addEventListener('change',()=>{if(form.querySelectorAll(`[name="s__${key}"]:checked`).length>2){input.checked=false;root.querySelector('#signup-selection-note').textContent=`Choose up to two ${key} options.`;}}));

 form.elements.health_disclosure.addEventListener('change',()=>{root.querySelector('#signup-health-details').hidden=form.elements.health_disclosure.value!=='shared';});
 form.addEventListener('submit',event=>{event.preventDefault();if(!form.reportValidity())return;const input=new FormData(form),fields={};
  for(const key of Object.values(GROUPS).flat()){
   if(MULTI.includes(key))fields[key]=input.getAll('s__'+key);
   else if(key==='height_cm'){const height=readHeight({cm:input.get('s__height_cm'),ft:input.get('s__height_ft'),inch:input.get('s__height_in')},...(data.options.ranges?.height_cm||[]));
    if(height.error){root.querySelector('#signup-selection-note').textContent=height.error;return;}fields[key]=height.cm;}
   else{const value=input.get('s__'+key);fields[key]=value===null||value===''?null:data.options.ranges?.[key]?Number(value):value;}
  }
  const health={disclosure:input.get('health_disclosure'),categories:input.getAll('health_category'),note:input.get('health_note')||'',consent:input.has('health_consent')};
  const body={age:Number(input.get('age')),gender:input.get('gender'),city:input.get('city'),fields,health};
  run(async()=>{try{const next=await session.put('/api/v1/signup/stats',body);const confirmed=await session.get('/api/v1/signup/state/lite');if(confirmed.next_step<2)throw Error('Could not confirm your saved Stats.');patch({...next,_saved:true});if(onSaved)await onSaved();}
   catch(error){patch({...data,values:{...data.values,...fields,age:body.age,gender:body.gender,city:body.city,health},_saved:false,_error:error.message});}});
 });
}
