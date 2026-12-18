import {optionLabel} from './choiceLabels.js';
import {ftInInputs, readHeight, heightLabel} from './heightUnits.js';
import {limitGroup, bindLimits, bindFilters, bindFormKit, refreshCounts, sectionCard, progressBar, errorHtml} from './ui/limitChoice.js';   // dec3: count, gentle 4th tap, wraps
import {statQuestion, NEVER_MARRIED, neverMarriedNote} from './statsFields.js';   // dec3 phone fixes D: one set of answer rules
const LABELS={nationality:'Nationality',education:'Education',employment_category:'Employment category',profession:'Profession',employer:'Employer / business',income_band:'Income band',marital_history:'Marital history',has_children:'Already have children?',ethnicity:'Ethnicity',religion:'Religion',languages:'Languages',height_cm:'Height (cm, or feet and inches)',weight_kg:'Weight (kg)',waist_in:'Waist (in)',diet:'Diet',smoking:'Smoking',drinking:'Drinking',fitness_routine:'Fitness routine',cuisine:'Cuisine',budget:'Food budget per person',neighbourhoods:'Neighbourhoods',food_needs:'Dietary needs / food allergies',venue_accessibility:'Venue accessibility',share_verification_summary:'Share check summaries and dates with matches'};
const MULTI=['neighbourhoods','religion','ethnicity','languages','cuisine','budget'];
const TEXT=['profession','employer','food_needs','venue_accessibility'];
const GROUPS={work:['education','employment_category','profession','employer','income_band'],background:['nationality','marital_history','has_children','ethnicity','religion','languages','share_verification_summary'],lifestyle:['height_cm','weight_kg','waist_in','smoking','drinking','fitness_routine'],date:['neighbourhoods','diet','budget','cuisine','food_needs','venue_accessibility']};
// dec3 phone fixes D: a server refusal names its field first ("Religion: choose up to two."), so it shows under that field.
export function fieldErrors(message){
 const byField={},rest=[];
 for(const part of String(message||'').split('; ').filter(Boolean)){
  const low=part.toLowerCase();
  const key=Object.keys(LABELS).find(k=>low.startsWith(LABELS[k].toLowerCase()+':')||low.startsWith(k.replace(/_/g,' ')+':'))||(low.includes('budget')?'budget':null);
  if(key)byField[key]=part;else rest.push(part);
 }
 return {byField,general:rest.join('; ')};
}
export function neighbourhoodFields(city, selected, options, safe){
 const places=options.neighbourhoods_by_city?.[city]||[];
 return limitGroup({name:'s__neighbourhoods',legend:'Where would you like to meet? <span class="legend-hint">(up to three)</span>',max:3,safe,id:'signup-meet',
  helper:'Places for your dates. They can differ from where you live.',
  items:places.map(p=>({value:p.id,label:p.name})),chosen:Array.isArray(selected)?selected:[],
  empty:city?'No neighbourhoods are listed for your city yet. You can leave this for now.':'Choose your city in Basics to see neighbourhoods.'});
}
const filled=v=>Array.isArray(v)?v.length>0:v!==null&&v!==undefined&&v!=='';
// Use signup's own categories and field names for the member's saved Stats.
export function savedStats({dashboardStats,profile,safe},personal){
 const values={...dashboardStats.details};
 for(const row of dashboardStats.rows||[]) values[row.key]=row.value;
 for(const key of ['gender','city','neighbourhoods','food_needs','venue_accessibility','employer','profession']){
  values[key]??=profile?.[key]??profile?.stats?.[key];
 }
 values.ethnicity??=personal?.ethnicity;
 const labels={age:'Age',gender:'Gender',city:'City',...LABELS,height_cm:'Height',children_count:'Number of children',
  disclosure:'Disclosure',categories:'Health & accessibility',note:'Anything else a match should know?'};
 const health=personal?.health;
 if(health){
  values.disclosure=({undisclosed:'Prefer not to share',none:'Nothing I wish to disclose',shared:'I want to share details'})[health.disclosure];
  values.categories=(health.categories||[]).map(k=>personal.categories?.[k]||k);
  values.note=health.note;
 }
 const show=v=>Array.isArray(v)?v.map(show).join(', '):typeof v==='boolean'?(v?'Yes':'No'):String(v??'');
 const tile=k=>{
  const v=values[k];
  const answer=k==='height_cm'?heightLabel(v):show(optionLabel(k,v));
  return `<div class="p-fact-tile"><div class="p-fact-key${labels[k].length>16?' long-label':''}">${safe(labels[k])}</div><div class="p-fact-value">${safe(answer||'Not provided')}</div></div>`;
 };
 const card=(title,keys,open=false)=>sectionCard({title,tag:'details',open,safe,
  answered:keys.filter(k=>filled(values[k])).length,total:keys.length,
  body:`<div class="p-fact-grid">${keys.map(tile).join('')}</div>`});
 return `<section class="card signup-stats-modern form-card saved-stats">
  <header class="section-banner"><h1>About you</h1><p class="hint">View only while matched.</p></header>
  <div class="stats-form" data-multi-open>
   ${card('Basics',['age','gender','city'],true)}
   ${card('Date preferences',GROUPS.date)}
   ${card('Work &amp; education',GROUPS.work)}
   ${card('Background &amp; family',GROUPS.background.concat(filled(values.children_count)?['children_count']:[]))}
   ${card('Lifestyle',GROUPS.lifestyle)}
   ${health?card('Health &amp; accessibility',['disclosure','categories','note'].filter(k=>k==='disclosure'||filled(values[k]))):''}
  </div></section>`;
}
export function render({data,safe}){
 const values=data.values||{},opts=data.options||{},health=values.health||{};
 const errors=data._fieldErrors||{};
 const never=values.marital_history===NEVER_MARRIED;
 const field=key=>{
  if(key==='neighbourhoods')return `<div id="signup-meet-box" class="meet-box">${neighbourhoodFields(values.city,values.neighbourhoods,opts,safe)}</div>`;
  if(TEXT.includes(key)&&!opts.fields?.[key])return `<label class="field-cell" data-question><span class="field-label q-label">${safe(LABELS[key])}</span><input name="s__${key}" maxlength="200" value="${safe(values[key]??'')}" placeholder="Optional" aria-describedby="q-s__${key}-err"><span class="q-error" id="q-s__${key}-err" aria-live="polite"${errors[key]?` data-error-for="${key}" role="alert"`:''}>${errorHtml(errors[key],safe)}</span></label>`;
  const options=opts.fields?.[key]||(MULTI.includes(key)?[]:null);
  const has=key==='has_children';
  const html=statQuestion({key,name:'s__'+key,value:has&&never?'No':values[key],options,range:opts.ranges?.[key],safe,labelText:LABELS[key],error:errors[key],
   hidden:has&&never,disabled:has&&never,wrapAttrs:has?'data-has-children':'',extra:key==='height_cm'?ftInInputs(values[key],safe,'s__'):''});
  return has?`${html}<p class="q-note" data-never-married-note ${never?'':'hidden'}>${safe(neverMarriedNote)}</p>`:html;
 };
 const ageField=data.identity_confirmed
  ? `<input name="age" type="number" required readonly value="${safe(values.age??'')}">`
  : `<select name="age" required><option value="">Choose your age</option>${Array.from({length:120-18+1},(_,i)=>{
    const age=18+i;
    return `<option value="${age}"${Number(values.age)===age?' selected':''}>${age}</option>`;
   }).join('')}</select>`;
 const basicsDone=['age','gender','city'].filter(k=>filled(values[k])).length;
 const count=keys=>{const asked=keys.filter(k=>!(k==='has_children'&&never));return [asked.filter(k=>filled(values[k])).length,asked.length];};
 const card=(id,title,helper,keys,extra='')=>{const [n,total]=count(keys);return sectionCard({id,title,helper,tag:'details',safe,answered:n,total,open:keys.some(k=>errors[k]),body:keys.map(field).join('')+extra});};
 const anyError=Object.keys(errors).some(k=>!['age','gender','city'].includes(k));
 const sums=[GROUPS.date,GROUPS.work,GROUPS.background,GROUPS.lifestyle].map(count);
  return `<section class="card signup-stats-modern form-card"><header class="section-banner"><h1>About you</h1><p class="hint">Start with the required details. Everything else is optional.</p></header><form id="signup-stats-modern" class="stats-form" novalidate>
 ${progressBar({answered:basicsDone+sums.reduce((a,[n])=>a+n,0),total:3+sums.reduce((a,[,t])=>a+t,0),safe,label:'Your answers'}).replace('data-form-progress','data-form-progress data-live')}
 <p id="signup-selection-note" role="status" class="hint"></p>
 ${data.age_discrepancy?'<p role="status" class="form-info">Your verified age differs from the age you entered. Your profile now uses the DigiLocker age. Contact support if the document is incorrect.</p>':''}<details class="form-section is-basics" id="signup-basics" data-form-section ${['age','gender','city'].some(k=>errors[k])?'open':''}><summary class="form-section-head"><span class="form-section-title">Basics · required</span><span class="form-section-count" data-section-count aria-live="polite">${basicsDone} of 3 answered</span></summary><fieldset><legend class="visually-hidden">Basics · required</legend>
 <div class="form-section-body"><label class="field-cell" data-question><span class="field-label q-label">Age</span>${ageField}</label><p class="hint">${data.identity_confirmed?'Age confirmed by DigiLocker.':'You must be 18 or older. DigiLocker will confirm your age during verification.'}</p>
 <label class="field-cell" data-question><span class="field-label q-label">Gender · self-declared</span><select name="gender" required><option value="">Choose for matching</option>${(opts.gender||[]).map(v=>`<option value="${safe(v)}" ${values.gender===v?'selected':''}>${safe(v)}</option>`).join('')}</select></label><label class="field-cell" data-question><span class="field-label q-label">City</span><select name="city" required><option value="">Choose your city</option>${(opts.cities||[]).map(c=>`<option value="${safe(c.name)}" ${values.city===c.name?'selected':''}>${safe(c.name)}</option>`).join('')}</select></label></div></fieldset></details>
 <details class="optional-section" id="signup-optional" ${anyError?'open':''}><summary>Optional · add now or set up later</summary><p class="hint">None of these are needed to continue. You can finish them later from Home.</p>
 ${card('signup-date-preferences','Date preferences · optional for now','Set these now or return after matching, before choosing availability. Your date neighbourhoods can differ from where you live. You can choose up to three.',GROUPS.date,'<button type="button" id="date-preferences-later" class="text-button">Set up later</button>')}
 ${card('signup-work','Work &amp; education','Self-declared. Education and income are checked during verification.',GROUPS.work)}
 ${card('signup-background','Background &amp; family','Shown on your match profile. Religion and ethnicity: one or two.',GROUPS.background)}
 ${card('signup-lifestyle','Lifestyle','Numbers can be typed or set with − and +.',GROUPS.lifestyle)}
 ${sectionCard({id:'signup-health',title:'Health &amp; accessibility · optional',helper:'Self-declared; not medically verified. Shared only with your consent.',tag:'details',safe,attrs:'data-count-skip',body:`<label class="field-cell" data-question><span class="field-label q-label">Disclosure</span><select name="health_disclosure"><option value="undisclosed" ${!health.disclosure||health.disclosure==='undisclosed'?'selected':''}>Prefer not to share</option><option value="none" ${health.disclosure==='none'?'selected':''}>Nothing I wish to disclose</option><option value="shared" ${health.disclosure==='shared'?'selected':''}>I want to share details</option></select></label><div id="signup-health-details" ${health.disclosure==='shared'?'':'hidden'}>${Object.entries(opts.health||{}).map(([key,label])=>`<label class="checkbox-row"><input type="checkbox" name="health_category" value="${safe(key)}" ${(health.categories||[]).includes(key)?'checked':''}> ${safe(label)}</label>`).join('')}<label class="field-cell">Anything else a match should know?<textarea name="health_note" maxlength="500">${safe(health.note||'')}</textarea></label><label class="checkbox-row"><input type="checkbox" name="health_consent" ${health.consent?'checked':''}> I consent to storing and sharing these health/accessibility details with my matches.</label></div>`})}
 </details>
 <div class="form-savebar" data-savebar><div class="form-message-area" aria-live="polite">${data._error?`<p role="alert" class="warn form-error-summary">${safe(data._error)}</p>`:''}${data._saved?'<p class="save-note is-saved">Saved.</p>':''}</div><button class="primary" type="submit">Save and continue</button></div></form></section>`;
}
// Re-count the sections and the bar (after answers are put back from a draft).
export function refresh(root){const form=root?.querySelector?.('#signup-stats-modern');if(!form)return;form.querySelectorAll('.chip-option').forEach(c=>c.classList.toggle('is-selected',!!c.querySelector('input')?.checked));syncNever(form);refreshCounts(form);}
function syncNever(form){
 const never=(form.elements.s__marital_history?.value||'')===NEVER_MARRIED;   // a select or a radio group (RadioNodeList)
 const wrap=form.querySelector('[data-has-children]'),note=form.querySelector('[data-never-married-note]');
 if(wrap){wrap.hidden=never;if(wrap.tagName==='FIELDSET')wrap.disabled=never;wrap.querySelectorAll('input,select').forEach(i=>{i.disabled=never;});}
 if(note)note.hidden=!never;
}
export function bind(root,{session,run,patch,data,safe=String,onSaved}){
 const form=root.querySelector('#signup-stats-modern');if(!form)return;
 root.querySelector('#date-preferences-later')?.addEventListener('click',()=>{const panel=root.querySelector('#signup-date-preferences');panel.open=false;panel.querySelector('summary').focus();});
 // dec3 root cause ("the answer field sometimes did not show"): the neighbourhood list was built only from the SAVED
 // city. A city chosen on the form but not saved yet (or restored from a draft after the render) left the old
 // "Choose your city" line in place. The list now follows the city on the form, at bind and on every change.
 const meetFor=(city,keep)=>{const box=root.querySelector('#signup-meet-box');if(!box)return;box.innerHTML=neighbourhoodFields(city,keep,data.options,safe);bindLimits(box);bindFilters(box);box.dataset.city=city||'';refreshCounts(form);};
 const shownCity=()=>root.querySelector('#signup-meet-box')?.dataset.city;
 root.querySelector('#signup-meet-box')?.setAttribute('data-city',(data.values||{}).city||'');
 form.elements.city.addEventListener('change',()=>{meetFor(form.elements.city.value,[]);root.querySelector('#signup-selection-note').textContent='City changed. Choose your date neighbourhoods again, or leave them for later.';});
 const resync=()=>{const c=form.elements.city.value;if(c&&c!==shownCity())meetFor(c,c===(data.values||{}).city?(data.values||{}).neighbourhoods||[]:[]);};
 resync();queueMicrotask(resync);setTimeout(resync,0);   // a draft restored right after bind
 bindFormKit(form);   // chips, filters, steppers, "x of y answered", Save loading state
 form.addEventListener('change',e=>{if(e.target?.name==='s__marital_history'){syncNever(form);refreshCounts(form);}});
 syncNever(form);refreshCounts(form);
 form.elements.health_disclosure.addEventListener('change',()=>{root.querySelector('#signup-health-details').hidden=form.elements.health_disclosure.value!=='shared';});
 form.addEventListener('submit',event=>{event.preventDefault();if(!form.reportValidity())return;const input=new FormData(form),fields={};
  for(const key of Object.values(GROUPS).flat()){
   if(MULTI.includes(key))fields[key]=input.getAll('s__'+key);
   else if(key==='height_cm'){const height=readHeight({cm:input.get('s__height_cm'),ft:input.get('s__height_ft'),inch:input.get('s__height_in')},...(data.options.ranges?.height_cm||[]));
    if(height.error){root.querySelector('#signup-selection-note').textContent=height.error;return;}fields[key]=height.cm;}
   else{const value=input.get('s__'+key);fields[key]=value===null||value===''?null:data.options.ranges?.[key]?Number(value):value;}
  }
  if(fields.marital_history===NEVER_MARRIED)fields.has_children='No';   // dec3 phone fixes D: never married = no children
  const health={disclosure:input.get('health_disclosure'),categories:input.getAll('health_category'),note:input.get('health_note')||'',consent:input.has('health_consent')};
  const body={age:Number(input.get('age')),gender:input.get('gender'),city:input.get('city'),fields,health};
  run(async()=>{try{const next=await session.put('/api/v1/signup/stats',body);const confirmed=await session.get('/api/v1/signup/state/lite');if(confirmed.next_step<2)throw Error('Could not confirm your saved Stats.');patch({...next,_saved:true});if(onSaved)await onSaved();}
   catch(error){const parsed=fieldErrors(error.message);patch({...data,values:{...data.values,...fields,age:body.age,gender:body.gender,city:body.city,health},_saved:false,_fieldErrors:parsed.byField,_error:parsed.general||(Object.keys(parsed.byField).length?'Please check the fields marked above.':error.message)});}});
 });
}
