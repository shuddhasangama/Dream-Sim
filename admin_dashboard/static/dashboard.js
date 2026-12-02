'use strict';
const $ = id => document.getElementById(id);
const labels={overview:'Overview',users:'Users',sessions:'Sessions',checks:'Verification & errors',marketing:'Marketing',audit:'Access audit',activities:'Activity review',markets:'City readiness',waitlist:'Waitlist invites',problems:'Problem reports',guru:'Guru',signzy:'Signzy pauses',payments:'Payments',resets:'Verification resets',providers:'Provider status'};
let payFilter={},sessFilter={},userSort='',memberId=null;
let section='overview',page=1,query='',csrf='',busy=false,serial=0,cohort='',cohortLabel='',checkFilter=null,detailId=null,canViewUsers=false;
// admin-fixes: the last invite made on this page (its code is shown once, kept only in memory), the test-entry
// toggle, the sections this admin may open, the admin's own email (autofill guard) and the Back/Forward flag.
let lastInvite=null,showTests=false,allowedSections=[],adminEmail='',popping=false,typedSearch=false;
// admin-fixes item 9: the sidebar in groups, in the owner's order. Pages this admin may not open are left out.
const GROUPS=[['Overview',['overview']],['Members',['users','sessions','problems','activities']],['Verification',['checks','resets','signzy']],['Money',['payments','guru']],['Growth',['marketing','waitlist','markets']],['System',['providers','audit']]];
const NAV_ICONS={overview:'home',users:'users',sessions:'lock',problems:'warning',activities:'star',checks:'verified',resets:'back',signzy:'pause',payments:'payment',guru:'guru',marketing:'stats',waitlist:'mail',markets:'reach',providers:'eye',audit:'audit'};
// Owner icon rule (1 Dec): the admin's copy of DhaShu's own SVG icon set (mobile/src/icons.js, same
// drawings): 24 px grid, 1.8 px round strokes, currentColor only, decorative (aria-hidden). No emoji.
const ICON_PATHS={check:'<path d="M5 12.5l4.2 4.2L19 7"/>',success:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M8 12.3l2.7 2.7L16.2 9.5"/>',warning:'<path class="f" d="M12 3.8L21 19.5H3z"/><path class="cut" d="M12 10v4.2"/><circle cx="12" cy="16.9" r=".6" class="dot cut"/>',no:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M6 18L18 6"/>',todo:'<circle class="f" cx="12" cy="12" r="8.5"/>',pause:'<rect class="f" x="7" y="5.5" width="3.2" height="13" rx="1"/><rect class="f" x="13.8" y="5.5" width="3.2" height="13" rx="1"/>',back:'<path d="M19 12H5.5"/><path d="M11 6.5L5.5 12l5.5 5.5"/>',
 // admin-fixes: the rest of the app's own drawings used by the grouped menu, plus users/audit/receipt/search in the same style.
 home:'<path class="f" d="M3 11l9-8 9 8v9h-5v-6h-8v6H3z"/>',lock:'<rect class="f" x="5" y="10.5" width="14" height="9.5" rx="2.2"/><path d="M8.2 10.5V8a3.8 3.8 0 0 1 7.6 0v2.5"/>',
 verified:'<path class="f" d="M12 3.5l6.8 2.6v5.2c0 4.4-2.9 7.5-6.8 9.2-3.9-1.7-6.8-4.8-6.8-9.2V6.1z"/><path class="cut" d="M8.8 12.2l2.3 2.3 4.2-4.4"/>',
 payment:'<rect class="f" x="3.5" y="6" width="17" height="12" rx="2.2"/><path class="cut" d="M3.5 10h17"/><path class="cut" d="M7 14.5h3.5"/>',
 guru:'<path class="f" d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-7.5L7 20.5V17H5A1.5 1.5 0 0 1 3.5 15.5V7A1.5 1.5 0 0 1 5 5.5z"/><circle cx="15" cy="11.2" r="1.3" class="dot cut"/>',
 mail:'<rect class="f" x="3.5" y="5.5" width="17" height="13" rx="2.2"/><path class="cut" d="M4.5 7l7.5 6 7.5-6"/>',
 star:'<path class="f" d="M12 4l2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',stats:'<path d="M5 19V11M12 19V5M19 19v-6"/>',
 reach:'<circle class="f" cx="12" cy="12" r="9"/><path class="cut" d="m16 8-2 6-6 2 2-6z"/>',eye:'<path class="f" d="M2.8 12s3.4-6 9.2-6 9.2 6 9.2 6-3.4 6-9.2 6-9.2-6-9.2-6z"/><circle class="cut" cx="12" cy="12" r="2.6"/>',
 users:'<circle class="f" cx="9" cy="8.5" r="3.2"/><path class="f" d="M3.5 19a5.5 5.5 0 0 1 11 0z"/><path d="M15.2 5.6a3 3 0 0 1 0 5.8M17 14.2a5.2 5.2 0 0 1 3.5 4.8"/>',
 audit:'<rect class="f" x="5" y="3.5" width="14" height="17" rx="2.2"/><path class="cut" d="M8.5 8h7M8.5 12h7M8.5 16h4"/>',
 receipt:'<path class="f" d="M6 3.5h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4z"/><path class="cut" d="M9 8h6M9 11.5h6M9 15h3.5"/>',
 search:'<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'};
function icon(name){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');for(const [k,v] of Object.entries({class:'icon icon-'+name,viewBox:'0 0 24 24',width:'18',height:'18',fill:'none',stroke:'currentColor','stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',focusable:'false'}))svg.setAttribute(k,v);svg.innerHTML=ICON_PATHS[name];return svg;}
function iel(tag,name,text,cls){const node=el(tag,undefined,cls);node.append(icon(name),document.createTextNode(' '+text));return node;}
function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
function date(value){if(value===null||value===undefined||value==='')return '—';let d;if(typeof value==='number'||/^\d{10}(\.\d+)?$/.test(String(value)))d=new Date(Number(value)*1000);else d=new Date(value);if(Number.isNaN(d.valueOf()))return String(value);return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(d)+' IST';}
function human(key){const names={user_id:'Account',bgv_status:'Verification',auth_enabled:'Login enabled',verified_phone:'Phone verified',last_seen_at:'Last active',created_at:'Created',signup_flow:'Signup flow',account_last_active_at:'Account last active'};return names[key]||key.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());}
// admin-fixes item 6: plain words for raw values (no 1/0, no internal codes without a label).
const FLAG_KEYS=new Set(['auth_enabled','verified_phone','verified_email','locked','reviewer','active','resettable','test_payment','contact_verified']);
const NULL_WORDS={locked_at:'Not locked',lock_reason:'—',revoked_at:'—',refund_reason:'—',blocked_by:'—'};
const CODE_KEYS=new Set(['state','status','journey_state','bgv_status','payment_status','refund_status','mode','product','type','kind','step','category','action','previous_state','operation','environment','error_type','resume']);
const CODE_WORDS={captured:'Paid',authorized:'Authorised, not captured',unpaid:'Not paid',none:'No refund',processed:'Refunded',requested:'Refund requested',declared:'Declared (not verified yet)',preproduction:'Sandbox (preproduction)',production:'Production',outcome_unknown:'Outcome unknown',needs_review:'Needs review',not_confirmed:'Not confirmed',awaiting_consent:'Awaiting consent',checkout_ready:'Checkout ready',not_completed:'Not completed',refund_pending:'Refund in progress',invitation_expired:'Invitation expired',test:'Test',live:'Live',sandbox:'Sandbox',live_pilot:'Live pilot',mobile:'App',web:'Web'};
function plain(k,v){if(v===null||v===undefined||v==='')return NULL_WORDS[k]??(timeFields.has(k)?'—':'Not recorded');if(timeFields.has(k)||k==='locked_at')return k==='paused_until'&&v===0?'Manual resume required':date(v);if(typeof v==='boolean')return v?'Yes':'No';
 if(FLAG_KEYS.has(k)&&['0','1'].includes(String(v)))return String(v)==='1'?'Yes':'No';if(CODE_KEYS.has(k)&&typeof v==='string'&&/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/.test(v))return CODE_WORDS[v]||human(v);return String(v);}
// admin-fixes item 2: a typed filter is a search, never a login field, so a browser's saved login is not put in it.
function plainInput(name,type='search'){const i=el('input');i.type=type;i.name=name;for(const [k,v] of Object.entries({autocomplete:'off',autocapitalize:'off',autocorrect:'off',spellcheck:'false','data-1p-ignore':'true','data-lpignore':'true','data-form-type':'other'}))i.setAttribute(k,v);return i;}
const timeFields=new Set(['sent_at','used_at','created_at','updated_at','occurred_at','signed_in_at','access_expires_at','expires_at','revoked_at','last_seen_at','account_last_active_at','paused_until']);
function userTools(){if(section!=='users'||memberId)return;const root=$('report');const form=el('form',undefined,'filters filter-row');const lab=el('label',undefined,'filter-field');lab.append(el('span','Sort'));const s=el('select');
 for(const [v,t] of [['','Newest first'],['active','Recently active'],['oldest','Oldest first'],['account','Account id']]){const o=el('option',t);o.value=v;o.selected=userSort===v;s.append(o);}lab.append(s);form.append(lab);
 s.addEventListener('change',()=>{userSort=s.value;page=1;load();});root.append(form);}
function table(title,rows){const root=$('report');if(title)root.append(el('h2',title));if(!rows.length){root.append(el('p','No records to show.','empty'));return;}
 const wrap=el('div',undefined,'table-wrap'),t=el('table'),thead=el('thead'),tr=el('tr'),keys=Object.keys(rows[0]);for(const k of keys)tr.append(el('th',human(k)));thead.append(tr);t.append(thead);const body=el('tbody');
 for(const row of rows){const r=el('tr');for(const k of keys){const td=el('td'),v=row[k];td.dataset.field=k;let text=plain(k,v);const raw=v===null||v===undefined?'':String(v);
 if(section==='checks'&&k==='checks'){const b=el('button',text,'quiet');b.addEventListener('click',()=>{checkFilter={operation:row.operation,environment:row.environment,state:row.state};page=1;$('page-title').textContent=row.operation+' · '+row.state;load();});td.append(b);}else if(section==='marketing'&&canViewUsers&&['registrations','users'].includes(k)){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(k==='registrations'?'city:'+row.city:'payment:'+row.mode,k==='registrations'?row.city+' registrations':row.mode+' payments'));td.append(b);}else if(section==='overview'&&k==='accounts'&&v!==null){const filter=row.stage!==undefined?'stage:'+row.stage:{'Vision saved':'vision','Stats saved':'stats','Signup submitted':'submitted'}[row.milestone];if(filter){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(filter,row.stage||row.milestone));td.append(b);}else td.textContent=text;}else if(canViewUsers&&k==='user_id'){const b=el('button',text,'quiet');b.addEventListener('click',()=>detail(text));td.append(b);}else if(k==='status'||k==='state'||k==='bgv_status'){const cls=['verified','matched','Access valid'].includes(raw)?'good':['pending','queued','Refresh available'].includes(raw)?'warn':'';td.append(el('span',text,'status '+cls));}else td.textContent=text;r.append(td);}body.append(r);}t.append(body);wrap.append(t);root.append(wrap);
}
function fail(error,button){$('report-error').hidden=false;$('report-error').textContent=error.message;if(button)button.disabled=false;}
// prd-waitlist: create an invite (link shown once), optionally text it, and follow its status.
// admin-fixes item 5: the page re-reads after an invite is made (the new invite and the person's 'invited'
// status show at once); the new code stays on top until you leave the page. A missing setting is named and
// the buttons say why they are off; a localhost/http link is never shown on a deployed admin. The same
// person registered twice shows once ("2 registrations"); the smoke-test entry is a "Test entry", last,
// behind "Show test entries", and is not offered an invite unless shown.
function renderWaitlist(data){const root=$('report');
 root.append(el('p',`Invite codes are single-use and expire after ${data.invite_days} days. The link is shown once; only a hash is kept.`+(data.can_send?' SMS sending is on (MSG91).':' SMS sending is off: copy the link and share it yourself.'),'muted'));
 const missing=data.missing_settings||[];for(const m of missing)root.append(iel('p','warning',m.message,'warn-line'));
 if(data.link_problem)root.append(iel('p','warning',data.link_problem,'warn-line'));
 if(lastInvite){const made=el('section',undefined,'card invite-made');made.setAttribute('role','status');made.append(iel('h2','success','Invite created'));
  const code=el('p','Code ');code.append(el('code',lastInvite.code));made.append(code);
  made.append(el('p',lastInvite.link?lastInvite.link:(lastInvite.link_problem||'No link could be made.'),lastInvite.link?'':'warn-line'));
  made.append(el('p',`${lastInvite.contact||''} · ${lastInvite.status==='sent'?'Text sent':'Pending: share it now'} · expires ${date(lastInvite.expires_at)}. The code is not shown again after you leave this page.`,'muted'));
  const copy=(label,value)=>{const b=el('button',label,'quiet');b.type='button';b.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(value);toast('Copied');}catch{fail(new Error('Copy did not work here. Select the text and copy it.'));}});made.append(b);};
  copy('Copy code',lastInvite.code);if(lastInvite.link)copy('Copy link',lastInvite.link);root.append(made);}
 root.append(el('h2','People waiting'));
 const entries=data.entries||[],tests=entries.filter(e=>e.test_entry),shown=entries.filter(e=>!e.test_entry||showTests);
 if(tests.length){const line=el('label',undefined,'toggle-line');const box=el('input');box.type='checkbox';box.checked=showTests;box.addEventListener('change',()=>{showTests=box.checked;render(data);});line.append(box,el('span',`Show test entries (${tests.length})`));root.append(line);}
 if(!shown.length)root.append(el('p',entries.length?'Only test entries are waiting.':'No one is waiting.','empty'));
 const off=missing.length?missing[0].message:'';
 for(const entry of shown){const card=el('form',undefined,'card wait-card');const who=el('p',`${entry.contact} · ${entry.city} · ${plain('status',entry.status)}`);
   if(entry.registrations>1)who.append(el('span',`${entry.registrations} registrations`,'chip'));if(entry.test_entry)who.append(el('span','Test entry','chip test'));card.append(who);
   let phone=null;if(data.can_send){const label=el('label','Mobile number to text (optional, not stored)');phone=plainInput('invite_phone','tel');phone.maxLength=16;phone.placeholder='+91XXXXXXXXXX';label.append(phone);card.append(label);}
   const button=el('button',data.can_send?'Create invite (and text it)':'Create invite link');button.type='submit';if(off){button.disabled=true;button.title=off;}
   const out=el('p','');out.setAttribute('role','status');if(off)out.textContent=off;card.append(button,out);
   card.addEventListener('submit',async e=>{e.preventDefault();if(off)return;button.disabled=true;const old=button.textContent;button.textContent='Creating…';button.setAttribute('aria-busy','true');
    try{const body={entry_id:entry.entry_id};if(phone&&phone.value.trim())body.phone=phone.value.trim();const made=await api('/api/waitlist/invites',{method:'POST',body:JSON.stringify(body)});
     lastInvite={...made,contact:entry.contact};await load();}
    catch(error){button.textContent=old;button.removeAttribute('aria-busy');fail(error,button);}});root.append(card);}
 table('Invites',(data.invites||[]).map(i=>({contact:i.contact,city:i.city,status:i.status,created_at:i.created_at,expires_at:i.expires_at,sent_at:i.sent_at,used_at:i.used_at})));
 for(const invite of (data.invites||[]).filter(i=>i.status==='pending')){const b=el('button',`Mark ${invite.contact} as sent`,'quiet');b.addEventListener('click',async()=>{b.disabled=true;try{await api('/api/waitlist/invites/sent',{method:'POST',body:JSON.stringify({invite_id:invite.invite_id})});await load();}catch(error){fail(error,b);}});root.append(b);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// guru-batch Part 5: "Test Guru AI" sends one fixed prompt with the server's own key and shows only the outcome.
function renderGuru(data){const root=$('report');
 const line=el('p',`AI replies: ${data.ai_configured?'configured':'not configured'}${data.model?' · model '+data.model:''}`);line.id='guru-ai-line';root.append(line);if(data.billing_mode==='test')root.append(el('p',`Guru testers: ${data.guru_testers||0} (test mode)`,'muted'));
 const button=el('button','Test Guru AI');const out=el('div',undefined,'card');out.hidden=true;
 button.addEventListener('click',async()=>{button.disabled=true;out.hidden=false;out.replaceChildren(el('p','Testing…'));
  try{const r=await api('/api/guru/test-ai',{method:'POST',body:'{}'});line.textContent=`AI replies: ${r.configured?'configured':'not configured'}${r.model?' · model '+r.model:''}`;out.replaceChildren(el('h2',`Result: ${r.result}`),el('p',`Configured: ${r.configured?'yes':'no'} · Model: ${r.model||'not set'} · Latency: ${r.latency_ms===null?'—':r.latency_ms+' ms'}`));
   if(r.detail)out.append(el('p',r.detail));if(r.reply)out.append(el('blockquote',r.reply));}
  catch(error){out.replaceChildren(el('p',error.message));}finally{button.disabled=false;}});
 root.append(button,out);table('Reply ratings (counts only, no text)',data.rows||[]);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// speed-verify add-on 5: Signzy pauses — error code, when it paused, how it resumes and the last automatic re-check.
function renderSignzy(data){const root=$('report');const rows=data.rows||[];
 const active=rows.filter(r=>r.active);const banner=el('section',undefined,'card state-banner '+(active.length?'is-bad':'is-good'));
 banner.append(iel('h2',active.length?'no':'success',active.length?`${active.length} active pause${active.length>1?'s':''}`:'No active pause'));
 for(const r of active)banner.append(el('p',`${r.environment} · ${r.operation==='*'?'all checks':r.operation} · ${r.error_code} · since ${date(r.paused_at)} · resume: ${r.resume}`));
 root.append(banner);if(rows.some(r=>!r.active))root.append(el('h2','History'));
 root.append(el('p',`Authentication pauses re-check themselves after ${(data.backoff_minutes||[]).join(', ')} minutes (then hourly) and resume when the provider accepts the credentials. Billing and credit pauses need a manual resume.`));
 if(!rows.length)root.append(el('p','No provider pauses recorded.'));
 for(const r of rows.filter(x=>!x.active)){const card=el('div',undefined,'card');card.append(el('h2',`Resolved · ${r.error_code}`),
   el('p',`${r.environment} · ${r.operation==='*'?'all checks':r.operation} · paused ${date(r.paused_at)} · resume: ${r.resume}`),
   el('p',`Re-checks: ${r.recheck_count} · last ${r.last_recheck_at?date(r.last_recheck_at):'—'}${r.active&&r.next_recheck_at?' · next '+date(r.next_recheck_at):''}`));
  if(r.resume_reason)card.append(el('p','Resolved: '+r.resume_reason));root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify A5: Admin › Payments — filters, refund with a reason (owner only, audited).
// admin-fixes items 3 + 6: one card per payment with its receipt (number, masked Razorpay id, paid time,
// "View receipt" = the member's own receipt), actions in their own column, and the refund as an inline
// confirm (amount + reason) shown only for a refundable payment; a paid one that cannot be refunded says why.
function rupees(minor){return '₹'+(Number(minor||0)/100).toLocaleString('en-IN');}
function busyButton(button,text){const old=button.textContent;button.disabled=true;button.setAttribute('aria-busy','true');button.lastChild.textContent=' '+text;return()=>{button.disabled=false;button.removeAttribute('aria-busy');button.lastChild.textContent=old.startsWith(' ')?old:' '+old.trim();};}
async function showReceipt(p,slot,button){if(slot.firstChild){slot.replaceChildren();button.setAttribute('aria-expanded','false');return;}const done=busyButton(button,'Opening…');
 try{const r=await api('/api/payments/receipt/'+encodeURIComponent(p.id));const box=el('section',undefined,'receipt-panel');box.setAttribute('aria-label','Receipt '+r.receipt_number);box.append(iel('h3','receipt',`Receipt ${r.receipt_number}`));
  const dl=el('dl');for(const [k,v] of [['Product',r.label],['Amount',rupees(r.amount)],['Paid',date(r.paid_at)],['Status',r.status_label||plain('status',r.status)],['Payment reference',r.payment_reference||'—'],['Member',r.member],['Test payment',r.test_payment?'Yes (no real money moved)':'No'],['Note',r.note]]){dl.append(el('dt',k),el('dd',v));}
  box.append(dl);slot.replaceChildren(box);button.setAttribute('aria-expanded','true');}catch(error){fail(error);}finally{done();}}
function refundConfirm(p,slot,opener){slot.replaceChildren();const box=el('div',undefined,'refund-confirm');box.setAttribute('role','group');box.setAttribute('aria-label','Confirm refund');
 box.append(el('p',`Refund ${rupees(p.amount)} in full to member ${p.member}? The step it unlocked closes again.`));
 const reason=plainInput('refund_reason','text');reason.placeholder='Reason for the refund (5–300 characters)';reason.maxLength=300;reason.setAttribute('aria-label','Reason for the refund');reason.required=true;
 const ok=iel('button','back','Confirm refund','danger');ok.type='button';const cancel=el('button','Cancel','quiet');cancel.type='button';
 cancel.addEventListener('click',()=>{slot.replaceChildren();opener.disabled=false;opener.focus();});
 ok.addEventListener('click',async()=>{if(reason.value.trim().length<5){fail(new Error('Give a reason of at least 5 characters.'));reason.focus();return;}const done=busyButton(ok,'Refunding…');cancel.disabled=true;
  try{await api('/api/payments/refund',{method:'POST',body:JSON.stringify({purchase_id:p.id,reason:reason.value.trim()})});toast('Refunded');await load();}catch(error){done();cancel.disabled=false;fail(error);}});
 box.append(reason,ok,cancel);slot.append(box);opener.disabled=true;reason.focus();}
function renderPayments(data){const root=$('report');
 root.append(el('p',data.test_mode?`Billing mode: ${data.mode} · Test payments (no real money moves).`:`Billing mode: ${data.mode}.`));
 root.append(el('p',data.webhook_last_received_at?`Webhook last received: ${date(data.webhook_last_received_at)}`:`Webhook last received: never. ${data.webhook_hint||''}`,data.webhook_last_received_at?'muted':'warn-line'));
 const form=el('form',undefined,'card filters filter-row');form.setAttribute('aria-label','Filter payments');
 for(const [key,options] of [['status',['','paid','refunded','pending','failed','cancelled','not_completed']],['product',['','verification','date_mechanics','relationship_entry','engagement_marriage','guru']],['mode',['','test','live','sandbox','live_pilot']]]){
  const label=el('label',undefined,'filter-field');label.append(el('span',human(key)));const select=el('select');select.name=key;for(const o of options){const opt=el('option',o?human(o):'All');opt.value=o;opt.selected=(payFilter[key]||'')===o;select.append(opt);}label.append(select);form.append(label);}
 const apply=el('button','Apply filters');form.append(apply);if(Object.keys(payFilter).length){const clear=el('button','Clear','quiet');clear.type='button';clear.addEventListener('click',()=>{payFilter={};page=1;load();});form.append(clear);}form.addEventListener('submit',e=>{e.preventDefault();payFilter={};for(const s of form.querySelectorAll('select'))if(s.value)payFilter[s.name]=s.value;page=1;load();});root.append(form);
 const abuse=Object.entries(data.abuse_24h||{}).filter(([,v])=>v.events);
 root.append(el('p',abuse.length?'Last 24 hours: '+abuse.map(([k,v])=>`${human(k)} ${v.events} (${v.members} member${v.members===1?'':'s'})`).join(' · '):'Last 24 hours: no suspicious payment activity.'));
 const totals=Object.entries(data.paid_totals||{});if(totals.length)root.append(el('p','Paid: '+totals.map(([k,v])=>human(k)+' '+rupees(v)).join(' · ')));
 root.append(el('p',`${(data.payments||[]).length} result${(data.payments||[]).length===1?'':'s'}`,'result-count'));
 if(!(data.payments||[]).length){root.append(el('p',Object.keys(payFilter).length?'No payments match these filters. Clear them to see every payment.':'No payments yet. Test payments appear here as soon as a member pays.','empty'));}
 for(const p of data.payments||[]){const card=el('section',undefined,'card pay-card');card.dataset.payment=p.id;
  card.append(el('h2',`${human(p.product)} · ${rupees(p.amount)}${p.test_payment?' · Test':''}`));
  const actions=el('div',undefined,'pay-actions');card.append(actions);
  card.append(el('p',`Member ${p.member} · ${plain('status',p.status)} · ${date(p.created_at)}${p.paid_until?' · paid until '+date(p.paid_until):''}${p.subscription_status?' · subscription '+p.subscription_status:''}`));
  if(p.receipt){const meta=el('p',undefined,'pay-meta pay-wide');meta.append(el('span',`Receipt ${p.receipt_number}`),el('span',`Payment ${p.payment_reference||'—'}`),el('span',`Paid ${date(p.paid_at)}`));card.append(meta);}
  if(p.refund_reason)card.append(el('p','Refund reason: '+p.refund_reason,'pay-wide'));
  const slot=el('div',undefined,'pay-wide');
  if(p.receipt){const view=iel('button','receipt','View receipt','quiet');view.type='button';view.setAttribute('aria-expanded','false');view.addEventListener('click',()=>showReceipt(p,slot,view));actions.append(view);}
  if(p.can_refund){const b=iel('button','back','Refund in full','danger');b.type='button';b.addEventListener('click',()=>refundConfirm(p,slot,b));actions.append(b);}
  else if(p.status==='paid'&&p.refund_note){const b=iel('button','back','Refund in full','quiet');b.type='button';b.disabled=true;b.title=p.refund_note;actions.append(b);card.append(el('p',p.refund_note,'refund-note pay-wide'));}
  card.append(slot);root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify B6: "Reset this step" for verification stuck as outcome unknown / stalled
// (digilocker-stuck: and DigiLocker sessions that ended 'unavailable', with the reason).
function renderResets(data){const root=$('report');
 root.append(el('p','Check with the provider first that no result was produced and no charge completed. A reset only lets the member start this step again; nothing is sent to the provider.'));
 if(!(data.rows||[]).length)root.append(el('p','No verification steps are stuck.','empty'));
 for(const r of data.rows||[]){const card=el('div',undefined,'card');const who=el('button',`Member ${r.user_id}`,'link');who.addEventListener('click',()=>openMember(r.user_id));
  card.append(el('h2',`${r.label} · ${r.state}`));const line=el('p');line.append(who,document.createTextNode(` · ${r.provider} · ${r.age_hours===null?'—':r.age_hours+' h'} · Next: ${r.next_action||''}`));card.append(line);
  if(r.reason)card.append(el('p','Reason: '+r.reason+(r.pause_active===true?' · Signzy pause active':r.pause_active===false?' · Signzy pause resolved':'')));
  if(r.resettable===false){card.append(el('p','Not resettable here: '+r.why_not,'muted'));root.append(card);continue;}
  const check=el('label','I checked with the provider: no result and no completed charge');const box=el('input');box.type='checkbox';check.prepend(box);
  const reason=el('input');reason.placeholder='Reason (what the provider said)';reason.maxLength=300;reason.setAttribute('aria-label','Reason');const b=el('button','Reset this step');
  b.addEventListener('click',async()=>{if(!box.checked||reason.value.trim().length<10){fail(new Error('Confirm the provider check and give a reason of at least 10 characters.'));return;}b.disabled=true;
   try{await api('/api/verification/reset',{method:'POST',body:JSON.stringify({user_id:r.user_id,step:r.step,reason:reason.value.trim(),provider_checked:true})});await load();}catch(error){fail(error,b);}});
  card.append(check,reason,b);root.append(card);}
 table('Recent resets',(data.history||[]).map(h=>({user_id:h.user_id,step:h.step,previous_state:h.previous_state,reason:h.reason,by:h.actor,created_at:h.created_at})));
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// full-journey: Provider status. A live check runs only when the owner presses "Check now" (5 per
// 10 minutes, audited). Results show OK or the exact problem and which setting to fix; never a key.
const providerNames={signzy:'Signzy',razorpay:'Razorpay',msg91:'MSG91',openai_text:'OpenAI · Guru (text)',openai_images:'OpenAI · Avatar (images)',firebase:'Firebase (push)',sentry:'Sentry'};
function providerResult(box,r){box.replaceChildren();const head=iel('p',r.status==='ok'?'success':r.status==='not_configured'?'todo':'warning',r.status==='ok'?'OK':r.status==='not_configured'?'Not configured':'Problem','provider-status is-'+r.status);box.append(head);
 const list=el('ul',undefined,'provider-items');for(const i of r.items||[]){const li=el('li',undefined,i.ok?'is-ok':'is-problem');li.append(iel('strong',i.ok?'check':'no',i.label));if(i.detail)li.append(el('span',' · '+i.detail));if(i.fix)li.append(el('span',' · Fix: '+i.fix,'provider-fix'));list.append(li);}
 box.append(list);if(r.latency_ms!==undefined)box.append(el('p',`${r.latency_ms} ms · checked ${date(r.checked_at||Math.floor(Date.now()/1000))}`,'muted'));}
function renderProviders(data){const root=$('report');
 root.append(el('p',`Each check makes one safe request with the server's own settings. Nothing runs until you press Check now. Keys are never shown and no member data is sent. Up to ${data.check_limit||20} checks per ${data.check_window_minutes||10} minutes${data.avatar_test_limit?` (the avatar test image, which costs money: ${data.avatar_test_limit})`:''}; every check is recorded in the access audit.`,'muted'));
 for(const key of data.providers){const card=el('section',undefined,'card provider-card');card.append(el('h2',providerNames[key]||key));const box=el('div',undefined,'provider-result');box.append(el('p','Not checked yet.','muted'));
  const button=el('button','Check now');button.addEventListener('click',async()=>{button.disabled=true;button.textContent='Checking…';
   try{providerResult(box,await api('/api/providers/check',{method:'POST',body:JSON.stringify({provider:key})}));}catch(error){box.replaceChildren(el('p',error.message,'provider-status is-problem'));}finally{button.disabled=false;button.textContent='Check now';}});
  card.append(button);
  const extra=(label,path,show)=>{const b=el('button',label,'quiet');b.addEventListener('click',async()=>{b.disabled=true;const old=b.textContent;b.textContent='Working…';try{const r=await api(path,{method:'POST',body:'{}'});show(r);}catch(error){box.replaceChildren(el('p',error.message,'provider-status is-problem'));}finally{b.disabled=false;b.textContent=old;}});card.append(b);};
  if(key==='firebase')extra('Send test push to my phone','/api/providers/test-push',r=>box.replaceChildren(iel('p',r.result==='sent'?'success':'warning',r.detail)));
  if(key==='sentry')extra('Send Sentry test','/api/providers/sentry-test',r=>box.replaceChildren(iel('p',r.sent?'success':'warning',r.sent?`Sent. Event id ${r.event_id}. ${r.detail}`:`${r.detail}${r.fix?' · Fix: '+r.fix:''}`)));
  if(key==='openai_images')extra('Test avatar (built-in sample picture)','/api/providers/test-avatar',r=>{box.replaceChildren(iel('p',r.result==='ok'?'success':'warning',r.detail+(r.latency_ms?` · ${r.latency_ms} ms`:'')));if(r.image){const img=el('img');img.src=r.image;img.alt='Sample avatar generated from the built-in picture';img.className='provider-avatar';box.append(img);}});
  card.append(box);root.append(card);}
 if(!data.owner_member_set)root.append(el('p','To send a test push to your phone, set DHASHU_OWNER_MEMBER_ID to your own member id on dhashu-admin.','muted'));
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
function toast(text){const t=el('div',text,'admin-toast');t.setAttribute('role','status');document.body.append(t);setTimeout(()=>t.classList.add('is-on'),10);setTimeout(()=>{t.classList.remove('is-on');setTimeout(()=>t.remove(),300);},2200);}
function openMember(id){if(!canViewUsers)return;memberId=id;$('page-title').textContent='Member '+id;load();}
// 12: member detail (owner / support), read-only, masked, audited on the server.
function renderMember(data){const root=$('report');const back=iel('button','back','Back','quiet');back.addEventListener('click',()=>{memberId=null;$('page-title').textContent=labels[section];load();});root.append(back);
 const a=data.account;const card=el('section',undefined,'card');card.append(el('h2',`Member ${a.user_id}`),el('p',`${a.phone} · ${a.city} · ${a.signup_flow} · journey ${plain('journey_state',a.journey_state)} · verification ${plain('bgv_status',a.bgv_status)} · login ${a.auth_enabled?'enabled':'disabled'} · last active ${date(a.last_seen_at)}${a.guru?' · Guru: '+a.guru:''}`));root.append(card);
 memberExtras(a.user_id);table('Sessions',data.sessions||[]);table('Verification steps',data.verification||[]);table('Payments',(data.payments||[]).map(p=>({...p,amount:rupees(p.amount)})));table('Problem reports (no message text)',data.problems||[]);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// 5: sessions: filters by member and status; owner revokes one session or all of a member's (reason required).
function renderSessions(data){const root=$('report');const owner=$('admin-role').textContent==='owner';
 const form=el('form',undefined,'card filters filter-row');const m=el('label',undefined,'filter-field');m.append(el('span','Member'));const mi=plainInput('session_member');mi.setAttribute('role','searchbox');mi.value=sessFilter.member||'';mi.placeholder='Member id';mi.maxLength=128;m.append(mi);
 const st=el('label',undefined,'filter-field');st.append(el('span','Status'));const ss=el('select');for(const o of ['',...data.statuses]){const opt=el('option',o||'All');opt.value=o;opt.selected=(sessFilter.status||'')===o;ss.append(opt);}st.append(ss);
 form.append(m,st,el('button','Apply filters'));form.addEventListener('submit',e=>{e.preventDefault();sessFilter={};if(mi.value.trim())sessFilter.member=mi.value.trim();if(ss.value)sessFilter.status=ss.value;page=1;load();});root.append(form);
 root.append(el('p',`${data.total} session${data.total===1?'':'s'}`,'result-count'));for(const n of data.notes||[])root.append(el('p',n,'muted'));
 if(owner&&sessFilter.member){const all=el('button',`Revoke all sessions for ${sessFilter.member}`,'danger');all.addEventListener('click',async()=>{const reason=prompt('Reason (shown in the audit):');if(!reason||reason.trim().length<3)return;all.disabled=true;try{const r=await api('/api/sessions/revoke-member',{method:'POST',body:JSON.stringify({user_id:sessFilter.member,reason:reason.trim()})});toast(`Revoked ${r.revoked}`);await load();}catch(error){fail(error,all);}});root.append(all);}
 if(!data.rows.length){root.append(el('p','No sessions match these filters.','empty'));}
 const wrap=el('div',undefined,'table-wrap'),t=el('table');const head=el('tr');for(const h of ['Reference','Account','Type','Status','Signed in','Expires','Last active',...(owner?['']:[])])head.append(el('th',h));const thead=el('thead');thead.append(head);t.append(thead);const body=el('tbody');
 for(const r of data.rows){const tr=el('tr');const who=el('button',r.user_id,'link');who.addEventListener('click',()=>openMember(r.user_id));const acc=el('td');acc.append(who);
  tr.append(el('td',r.reference),acc,el('td',r.type),el('td',r.status),el('td',date(r.signed_in_at)),el('td',date(r.expires_at)),el('td',date(r.account_last_active_at)));
  if(owner){const td=el('td');if(r._session_id&&r.status!=='Revoked'){const b=el('button','Revoke','quiet');b.addEventListener('click',async()=>{const reason=prompt('Reason (shown in the audit):');if(!reason||reason.trim().length<3)return;b.disabled=true;try{await api('/api/sessions/revoke',{method:'POST',body:JSON.stringify({session_id:r._session_id,reason:reason.trim()})});toast('Revoked');await load();}catch(error){fail(error,b);}});td.append(b);}tr.append(td);}
  body.append(tr);}
 t.append(body);wrap.append(t);root.append(wrap);
 $('pagination').hidden=!(data.has_more||page>1);$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;$('updated').textContent='Updated '+date(data.generated_at);}
function render(data){const root=$('report');root.replaceChildren();
 if(section==='signzy'){renderSignzy(data);return;}
 if(section==='payments'){renderPayments(data);exportButton('payments',payFilter);return;}
 if(section==='resets'){renderResets(data);return;}
 if(section==='waitlist'&&data.invites){renderWaitlist(data);exportButton('waitlist');return;}
 if(section==='guru'){renderGuru(data);return;}
 if(section==='providers'){renderProviders(data);return;}
  if(section==='problems'&&data.admins){renderProblems(data);return;}
 if(memberId&&data.account){renderMember(data);return;}
 if(section==='sessions'&&data.statuses){renderSessions(data);return;}
 if(section==='activities'&&data.suggestions&&!data.suggestions.length){root.append(el('p','No activity suggestions to review. Members\' own activities appear here when someone adds one that is not on the list yet.','empty'));$('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=page<=1;$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=true;return;}   // adithya-merge: an empty later page keeps Previous
 if(data.markets){
   root.append(el('p','Weekly matches and dates need all four of Verification, Payments, Restaurants and Support ready, and the city not paused. Pausing stops new allocations; existing dates continue.'));
   for(const item of data.markets){const card=el('form',undefined,'card market-card');card.append(el('h2',item.name));
     const need=['verification','payments','restaurants','support'].filter(k=>!item[k]).map(human);
     card.append(iel('p',item.paused?'pause':need.length?'warning':'success',item.paused?'Paused: no new matches or dates':need.length?'Not ready: needs '+need.join(', '):'Ready for dates',item.paused||need.length?'market-summary is-bad':'market-summary is-good'));
     for(const key of ['discovery','verification','payments','restaurants','support','paused']){const label=el('label',undefined,'switch-row');const input=el('input');input.type='checkbox';input.setAttribute('role','switch');input.name=key;input.checked=!!item[key];label.append(el('span',human(key)),input);card.append(label);}
     const button=el('button','Save readiness');card.append(button);card.addEventListener('submit',async e=>{e.preventDefault();const values={};for(const input of card.querySelectorAll('input'))values[input.name]=input.checked;
       if(values.paused!==!!item.paused&&!confirm(values.paused?`Pause ${item.name}? No new matches or dates start; existing dates continue.`:`Un-pause ${item.name}? New matches and dates can start again.`))return;button.disabled=true;
       try{await api('/api/markets/readiness',{method:'POST',body:JSON.stringify({code:item.id,values})});toast('Saved');await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}
     });root.append(card);
   }
 }
 if(data.suggestions){
   root.append(el('p','Map suggestions to a curated activity. Existing canonical answers win conflicts; previous answers are archived.'));
   for(const item of data.suggestions){const card=el('div',undefined,'card');card.append(el('h2',item.name),el('p',item.state));
     const choice=el('select');for(const name of data.activity_options){const option=el('option',name);option.value=name;choice.append(option);}
     const button=el('button','Approve mapping');button.addEventListener('click',async()=>{button.disabled=true;try{await api('/api/activities/review',{method:'POST',body:JSON.stringify({name:item.name,canonical:choice.value})});await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}});
     card.append(choice,button);root.append(card);
   }
 }
 if(data.launch){const cards=el('div',undefined,'cards launch-cards');for(const c of data.launch){const card=el('button',undefined,'card launch-card');card.type='button';card.append(el('span',c.label,'launch-label'),el('strong',c.value===null?'—':String(c.value),'launch-value'));card.addEventListener('click',()=>select(c.section));cards.append(card);}root.append(el('h2','Launch'),cards);}
 if(data.metrics){const cards=el('div',undefined,'cards');for(const m of data.metrics){const c=el('div',undefined,'card');const clickable=m.filter&&canViewUsers&&Number(m.value)>0;const number=el(clickable?'button':'p',m.value===null?'Not recorded':Number(m.value).toLocaleString('en-IN'),'metric');if(number.tagName==='BUTTON'){number.type='button';number.setAttribute('aria-label','View '+m.label);number.addEventListener('click',()=>openCohort(m.filter,m.label));}c.append(el('p',m.label,'metric-label'),number,el('p',m.note,'note'));cards.append(c);}root.append(cards);}
 if(section==='overview'&&!cohort&&!memberId&&!detailId){if(data.health)renderHealth(data.health);if(data.open_problems!==undefined&&data.open_problems!==null){const c=el('p',undefined,'result-count');const b=el('button',`Open problem reports: ${data.open_problems}`,'link');b.type='button';b.addEventListener('click',()=>{problemStatus='open';select('problems');});c.append(b);if(canOpenSection('problems'))$('report').append(c);}renderFunnelCard();}
  if(data.groups)table('Journey stages',data.groups);if(data.funnel)table('Recorded signup milestones',data.funnel);
 if(cohort||data.account||checkFilter){const back=iel('button','back',data.account?'Back to list':checkFilter?'Back to verification counts':'Back to overview','quiet');back.addEventListener('click',()=>{if(data.account){detailId=null;$('page-title').textContent=cohortLabel||labels[section];load();}else select(checkFilter?'checks':'overview');});root.prepend(back);}if(data.account){table('Account',data.account);if(Array.isArray(data.account)&&data.account[0]&&data.account[0].user_id){const full=el('button','Full member page (sessions, verification, payments, reports)','quiet');const id=data.account[0].user_id;full.addEventListener('click',()=>openMember(id));$('report').append(full);}}if(data.account&&data.can_lock)lockControls(root,data.account[0]);if(data.lock_history&&data.lock_history.length)table('Lock history',data.lock_history);if(data.checks)table('Recent verification records',data.checks);
  if(data.rows){userTools();if(section==='users'&&!memberId&&!detailId)exportButton('users',{q:query,cohort,sort:userSort});if(section==='users'&&query&&!memberId&&!data.rows.length)searchEmpty();else table('',data.rows);}if(data.stuck_by_step)table('Where members are in verification',data.stuck_by_step);if(data.stuck)table('Members still verifying (blocked first)',data.stuck.map(m=>({user:m.user_id,step:m.step,state:m.state,blocked_by:m.blocker||'—',waiting_days:m.days??'—'})));if(data.pauses)table('Active provider pauses',data.pauses);if(data.errors)table('Recent application errors',data.errors);
 if(data.cities)table('Registrations by city',data.cities);if(data.payments)table('Captured payments by mode',data.payments);if(data.waitlist)renderMarketingWaitlist(data.waitlist);
 if(data.unavailable)table('Integrations still needed',data.unavailable.map(x=>({metric:x,status:'Not connected'})));
 const notes=el('div',undefined,'notes');for(const note of data.notes||[])notes.append(el('p',note));root.append(notes);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=!('has_more' in data);$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;
}
function searchEmpty(){const box=el('div',undefined,'empty search-empty');box.setAttribute('role','status');box.append(el('span',`No members match '${query}'`));const c=el('button','Clear','quiet');c.type='button';c.addEventListener('click',()=>select('users'));box.append(c);$('report').append(box);}
// admin-fixes item 6: website (waitlist) registrations, counts only; test entries are counted apart.
function renderMarketingWaitlist(w){const root=$('report');root.append(el('h2','Website registrations (waitlist)'));
 if(w.unavailable){root.append(iel('p','warning',w.unavailable,'warn-line'));return;}
 root.append(el('p',`${w.registrations} registration${w.registrations===1?'':'s'}; ${w.test_entries} test entr${w.test_entries===1?'y':'ies'} not counted. By day covers the last ${w.days} days (UTC).`,'muted'));
 table('By city',w.by_city||[]);table('By day',w.by_day||[]);
 if(allowedSections.includes('waitlist')){const go=el('button','Open Waitlist invites','link');go.type='button';go.addEventListener('click',()=>select('waitlist'));root.append(go);}}

// ── admin-fixes Part B ─────────────────────────────────────────────────────────────────────
const canOpenSection=n=>allowedSections.includes(n);
function loading(box){box.replaceChildren(el('div',undefined,'skeleton'),el('div',undefined,'skeleton'));box.setAttribute('aria-busy','true');}
function retryLine(box,error,again){box.removeAttribute('aria-busy');const p=el('p',error.message+' ','warn-line');const b=el('button','Retry','quiet');b.type='button';b.addEventListener('click',again);p.append(b);box.replaceChildren(p);}
// F. health strip: green / amber / red always with words; read-only.
function renderHealth(chips){const strip=el('div',undefined,'health-strip');strip.setAttribute('role','list');strip.setAttribute('aria-label','Service health');
 for(const c of chips||[]){const chip=el('span',undefined,'health-chip is-'+c.tone);chip.setAttribute('role','listitem');chip.dataset.chip=c.key;chip.append(icon(c.tone==='green'?'success':c.tone==='red'?'no':'warning'),el('strong',c.label+':'),document.createTextNode(' '+c.text));strip.append(chip);}
 $('report').prepend(strip);}
// A. sign-up funnel with city / range / test filters; a step opens the members stuck there.
let funnelFilter={city:'',days:'all',tests:false};
function renderFunnelCard(){const card=el('section',undefined,'card funnel-card');card.setAttribute('aria-labelledby','funnel-title');const h=el('h2','Sign-up funnel');h.id='funnel-title';card.append(h);
 const body=el('div');card.append(body);$('report').append(card);loadFunnel(body);}
async function loadFunnel(body){loading(body);
 try{const q=new URLSearchParams({city:funnelFilter.city,days:funnelFilter.days});if(funnelFilter.tests)q.set('tests','1');const f=await api('/api/funnel?'+q);body.removeAttribute('aria-busy');body.replaceChildren();
  const form=el('form',undefined,'filter-row');form.setAttribute('aria-label','Funnel filters');
  const cityL=el('label',undefined,'filter-field');cityL.append(el('span','City'));const city=el('select');city.name='funnel_city';for(const c of ['',...f.cities]){const o=el('option',c||'All cities');o.value=c;o.selected=c===funnelFilter.city;city.append(o);}cityL.append(city);
  const rangeL=el('label',undefined,'filter-field');rangeL.append(el('span','Joined'));const range=el('select');range.name='funnel_days';for(const [v,t] of [['7','Last 7 days'],['30','Last 30 days'],['all','All time']]){const o=el('option',t);o.value=v;o.selected=v===funnelFilter.days;range.append(o);}rangeL.append(range);
  const testL=el('label',undefined,'toggle-line');const tests=el('input');tests.type='checkbox';tests.checked=funnelFilter.tests;testL.append(tests,el('span','Include test accounts'));
  for(const c of [city,range,tests])c.addEventListener('change',()=>{funnelFilter={city:city.value,days:range.value,tests:tests.checked};loadFunnel(body);});
  form.append(cityL,rangeL,testL);body.append(form);
  const top=Math.max(1,...f.steps.map(s=>s.count));const list=el('ol',undefined,'funnel');
  for(const s of f.steps){const li=el('li');const name=s.clickable&&canViewUsers&&s.count>=0?el('button',s.label,'step'):el('span',s.label,'step');
   if(name.tagName==='BUTTON'){name.type='button';name.setAttribute('aria-label',`${s.label}: open members stuck before this step`);name.addEventListener('click',()=>openCohort('stuck:'+s.key,'Stuck before '+s.label));}
   const bar=el('div',undefined,'bar');bar.setAttribute('role','img');bar.setAttribute('aria-label',`${s.label}: ${s.count}`);const fill=el('span');fill.style.width='0%';bar.append(fill);requestAnimationFrame(()=>{fill.style.width=(100*s.count/top)+'%';});
   const n=el('span',undefined,'drop');n.append(el('strong',String(s.count)));if(s.drop!==null)n.append(document.createTextNode(` · −${s.drop}${s.drop_pct!==null?' ('+s.drop_pct+'%)':''}`));
   if(s.key==='chemistry'&&f.chemistry_unknown)n.append(document.createTextNode(` · ${f.chemistry_unknown} unknown`));li.append(name,bar,n);list.append(li);}
  body.append(list);body.append(el('p',f.chemistry_note+(f.include_tests?'':` ${f.test_accounts_left_out} test account${f.test_accounts_left_out===1?'':'s'} left out.`),'muted'));}
 catch(error){retryLine(body,error,()=>loadFunnel(body));}}
// B + C. member timeline (paged) and internal notes on the member page.
function memberExtras(id){const root=$('report');
 const notesCard=el('section',undefined,'card notes-panel');notesCard.setAttribute('aria-labelledby','notes-title');const nh=el('h2','Internal notes (never shown to the member)');nh.id='notes-title';notesCard.append(nh);const notesBody=el('div');notesCard.append(notesBody);
 const tl=el('section',undefined,'card');tl.setAttribute('aria-labelledby','timeline-title');const th=el('h2','Timeline');th.id='timeline-title';tl.append(th);const tlBody=el('div');tl.append(tlBody);
 root.append(notesCard,tl);loadNotes(id,notesBody);loadTimeline(id,tlBody,1);}
async function loadTimeline(id,box,p){loading(box);
 try{const t=await api(`/api/members/${encodeURIComponent(id)}/timeline?page=${p}`);box.removeAttribute('aria-busy');box.replaceChildren();
  if(!t.events.length){box.append(el('p','Nothing recorded yet.','empty'));return;}
  const list=el('ol',undefined,'timeline');for(const e of t.events){const li=el('li');li.append(icon(e.icon||'todo'),el('span',e.label),el('span','by '+e.who,'who'),el('span',date(e.at),'when'));
   if(e.receipt_id&&allowedSections.includes('payments')){const b=iel('button','receipt','Receipt '+e.receipt_number,'link');b.type='button';b.addEventListener('click',async()=>{try{const r=await api('/api/payments/receipt/'+encodeURIComponent(e.receipt_id));toast(`Receipt ${r.receipt_number} · ${rupees(r.amount)} · ${r.status_label||r.status}`);}catch(error){fail(error);}});li.append(b);}
   list.append(li);}
  box.append(list);const pager=el('div',undefined,'pagination');const newer=el('button','Newer','quiet');newer.type='button';newer.disabled=p<=1;newer.addEventListener('click',()=>loadTimeline(id,box,p-1));
  const older=el('button','Older','quiet');older.type='button';older.disabled=!t.has_more;older.addEventListener('click',()=>loadTimeline(id,box,p+1));pager.append(newer,el('span',`Page ${p} · ${t.total} events`),older);box.append(pager);}
 catch(error){retryLine(box,error,()=>loadTimeline(id,box,p));}}
async function loadNotes(id,box,fresh){if(!fresh)loading(box);
 try{const data=fresh||await api(`/api/members/${encodeURIComponent(id)}/notes`);box.removeAttribute('aria-busy');box.replaceChildren();const max=data.max_length||1000;
  const form=el('form');form.setAttribute('aria-label','Add a note');const area=el('textarea');area.name='admin_note';area.maxLength=max;area.setAttribute('aria-label','New note');area.placeholder='A short internal note (plain text)';
  const count=el('span',`0 / ${max}`,'muted');area.addEventListener('input',()=>{count.textContent=`${area.value.length} / ${max}`;});const add=el('button','Add note');add.type='submit';
  form.append(area,count,add);form.addEventListener('submit',async ev=>{ev.preventDefault();if(!area.value.trim())return;add.disabled=true;try{const r=await api('/api/members/notes',{method:'POST',body:JSON.stringify({user_id:id,body:area.value})});toast('Note added');loadNotes(id,box,{...data,notes:r.notes});}catch(error){add.disabled=false;fail(error);}});
  box.append(form);if(!(data.notes||[]).length)box.append(el('p','No notes yet.','muted'));
  for(const n of data.notes||[]){const item=el('article',undefined,'note');item.append(el('div',`${n.author_email} · ${date(n.created_at)}${n.replaces_id?' · edited':''}`,'meta'),el('p',n.body));const actions=el('div',undefined,'actions');
   const edit=el('button','Edit','quiet');edit.type='button';edit.addEventListener('click',()=>{const a2=el('textarea');a2.value=n.body;a2.maxLength=max;a2.setAttribute('aria-label','Edit note');const save=el('button','Save as new version');save.type='button';const cancel=el('button','Cancel','quiet');cancel.type='button';
    cancel.addEventListener('click',()=>loadNotes(id,box,data));save.addEventListener('click',async()=>{save.disabled=true;try{const r=await api('/api/members/notes',{method:'POST',body:JSON.stringify({user_id:id,body:a2.value,replaces:n.id})});toast('Note saved');loadNotes(id,box,{...data,notes:r.notes});}catch(error){save.disabled=false;fail(error);}});
    item.replaceChildren(a2,save,cancel);a2.focus();});actions.append(edit);
   if(data.can_delete){const del=el('button','Delete','quiet');del.type='button';del.addEventListener('click',async()=>{if(!confirm('Delete this note? It is hidden here and kept in the audit record.'))return;del.disabled=true;try{const r=await api('/api/members/notes/delete',{method:'POST',body:JSON.stringify({note_id:n.id})});toast('Note deleted');loadNotes(id,box,{...data,notes:r.notes});}catch(error){del.disabled=false;fail(error);}});actions.append(del);}
   item.append(actions);box.append(item);}}
 catch(error){retryLine(box,error,()=>loadNotes(id,box));}}
// D. problem reports with Open / In progress / Resolved, an assignee and an internal reply note.
let problemStatus='';
function renderProblems(data){const root=$('report');
 const form=el('form',undefined,'card filters filter-row');form.setAttribute('aria-label','Filter problem reports');const l=el('label',undefined,'filter-field');l.append(el('span','Status'));const sel=el('select');sel.name='problem_status';
 for(const [v,t] of [['','All'],['open','Open'],['in_progress','In progress'],['resolved','Resolved']]){const o=el('option',t);o.value=v;o.selected=v===problemStatus;sel.append(o);}l.append(sel);form.append(l);sel.addEventListener('change',()=>{problemStatus=sel.value;load();});root.append(form);
 root.append(el('p',`${data.rows.length} report${data.rows.length===1?'':'s'}`,'result-count'));if(!data.rows.length)root.append(el('p','No problem reports match.','empty'));
 for(const r of data.rows){const card=el('section',undefined,'card triage-row');card.dataset.report=r.id;card.append(el('h2',`${human(r.category)} · ${plain('status',r.triage)}`),el('p',`${r.member} · ${date(r.created_at)}${r.app_version?' · app '+r.app_version:''}${r.triaged_by?' · updated by '+r.triaged_by:''}`,'muted'));
  if(r.message)card.append(el('p',r.message));
  const controls=el('div',undefined,'triage-controls');const st=el('label',undefined,'filter-field');st.append(el('span','Status'));const s=el('select');s.name='triage';for(const [v,t] of [['open','Open'],['in_progress','In progress'],['resolved','Resolved']]){const o=el('option',t);o.value=v;o.selected=v===r.triage;s.append(o);}st.append(s);
  const as=el('label',undefined,'filter-field');as.append(el('span','Assignee'));const a=el('select');a.name='assignee';for(const e of ['',...(data.admins||[])]){const o=el('option',e||'Nobody');o.value=e;o.selected=e===(r.assignee||'');a.append(o);}as.append(a);
  const nl=el('label',undefined,'filter-field');nl.append(el('span','Reply note (internal)'));const note=plainInput('reply_note','text');note.maxLength=1000;note.value=r.reply_note||'';nl.append(note);
  const save=el('button','Save');save.type='button';save.addEventListener('click',async()=>{save.disabled=true;try{await api('/api/problems/triage',{method:'POST',body:JSON.stringify({report_id:r.id,triage:s.value,assignee:a.value,reply_note:note.value})});toast('Saved');await load();}catch(error){save.disabled=false;fail(error);}});
  controls.append(st,as,nl,save);card.append(controls);root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// E. CSV export of the current list (owner only; the server limits and audits every export).
function exportButton(kind,params){if($('admin-role').textContent!=='owner')return;const line=el('div',undefined,'export-line');const b=iel('button','receipt','Export CSV','quiet');b.type='button';
 b.addEventListener('click',async()=>{b.disabled=true;try{const r=await fetch('/api/export/'+kind+'?'+new URLSearchParams(params||{}),{credentials:'same-origin'});
  if(!r.ok){let m='Export failed.';try{m=(await r.json()).error||m;}catch{}throw new Error(m);}const blob=await r.blob();const name=(r.headers.get('Content-Disposition')||'').match(/filename="([^"]+)"/)?.[1]||kind+'.csv';
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000);toast('Export downloaded');}catch(error){fail(error);}finally{b.disabled=false;}});
 line.append(b);$('report').prepend(line);}
// G. one search box in the header: id, phone (with or without +91), email or full name; "/" focuses it.
let jumpTimer=null,jumpRows=[],jumpTyped=false;
function jumpList(rows){const list=$('member-jump-list');list.replaceChildren();jumpRows=rows.slice(0,5);
 jumpRows.forEach((r,i)=>{const li=el('li',`${r.user_id} · ${r.phone} · ${r.city}`);li.id='jump-'+i;li.setAttribute('role','option');li.setAttribute('aria-selected',i===0?'true':'false');li.addEventListener('mousedown',e=>{e.preventDefault();jumpTo(r.user_id);});list.append(li);});
 if(!jumpRows.length&&$('member-jump').value.trim()){const li=el('li','No members match');li.setAttribute('role','option');li.setAttribute('aria-disabled','true');list.append(li);}
 list.hidden=!list.children.length;$('member-jump').setAttribute('aria-expanded',String(!list.hidden));$('member-jump').setAttribute('aria-activedescendant',jumpRows.length?'jump-0':'');}
function jumpTo(id){$('member-jump').value='';jumpList([]);if(!canViewUsers)return;section='users';cohort='';cohortLabel='';checkFilter=null;detailId=null;query='';page=1;memberId=id;applyChrome();load();}
async function jumpSearch(){const v=$('member-jump').value.trim().slice(0,128);if(v.length<2){jumpList([]);return;}try{const r=await api('/api/search/users',{method:'POST',body:JSON.stringify({q:v,page:1})});if($('member-jump').value.trim()===v)jumpList(r.rows||[]);}catch(error){jumpList([]);fail(error);}}
function lockControls(root,account){const locked=!!account.locked;const box=el('div',undefined,'lock-controls');const note=el('p',locked?'Locked: this member cannot sign in.':'Locking signs this member out everywhere and blocks sign-in.');const button=el('button',locked?'Unlock member':'Lock member',locked?'quiet':'danger');button.addEventListener('click',async()=>{const reason=window.prompt((locked?'Reason for unlocking':'Reason for locking')+' (10-500 characters, recorded in the audit log):');if(reason===null)return;button.disabled=true;try{await api(locked?'/api/members/unlock':'/api/members/lock',{method:'POST',body:JSON.stringify({user_id:account.user_id,reason})});await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}});box.append(note,button);root.append(box);}
async function detail(user_id){detailId=user_id;$('page-title').textContent='User support summary';await load();}
async function api(path,opts={}){const response=await fetch(path,{credentials:'same-origin',...opts,headers:{'Content-Type':'application/json',...(opts.method?{'X-CSRF-Token':csrf}:{}),...opts.headers}});let data;try{data=await response.json();}catch{data={error:'The dashboard service could not return this report.'};}if(!response.ok){if(response.status===401&&path!=='/api/login')showLogin(true);throw new Error(data.error||'Request failed.');}return data;}
// admin-fixes item 10: a session that ends while the workspace is open says so on the sign-in page.
function showLogin(expired=false){const wasOpen=!$('workspace').hidden;$('workspace').hidden=true;$('login').hidden=false;$('report').replaceChildren();csrf='';const n=$('login-notice');n.hidden=!(expired&&wasOpen);n.textContent=expired&&wasOpen?'Your session ended. Sign in again to continue.':'';}
async function load(){writeURL();const requestId=++serial;busy=true;$('refresh').disabled=true;$('report-error').hidden=true;$('report').setAttribute('aria-busy','true');
 try{const data=memberId?await api('/api/members/'+encodeURIComponent(memberId)):detailId?await api('/api/user-summary',{method:'POST',body:JSON.stringify({user_id:detailId})}):checkFilter?await api('/api/check-records?'+new URLSearchParams({...checkFilter,page})):section==='users'&&query?await api('/api/search/users',{method:'POST',body:JSON.stringify({q:query,page,sort:userSort,filter:cohort})}):await api('/api/reports/'+section+'?page='+page+(cohort?'&filter='+encodeURIComponent(cohort):'')+(section==='payments'?'&'+new URLSearchParams(payFilter):'')+(section==='sessions'?'&'+new URLSearchParams(sessFilter):'')+(section==='users'&&userSort?'&sort='+userSort:'')+(section==='problems'&&problemStatus?'&status='+problemStatus:''));if(requestId===serial)render(data);}
 catch(error){if(requestId===serial){$('report-error').textContent=error.message;$('report-error').hidden=false;$('report').replaceChildren();$('pagination').hidden=true;}}
 finally{if(requestId===serial){busy=false;$('refresh').disabled=false;$('report').setAttribute('aria-busy','false');}}
}
// admin-fixes item 7: every view has its own address (?s=users&q=…&p=2 …): refresh keeps it, Back/Forward
// work and a copied link opens it after sign-in. Only this page's own query string is read: never a URL to
// leave to. Every value is length-limited here and checked again by the server.
function stateParams(){const o={};if(section!=='overview')o.s=section;if(query)o.q=query;if(page>1)o.p=String(page);if(userSort&&section==='users')o.sort=userSort;if(cohort){o.cohort=cohort;if(cohortLabel)o.cl=cohortLabel;}
 if(memberId)o.member=memberId;if(detailId)o.detail=detailId;if(checkFilter){o.op=checkFilter.operation;o.env=checkFilter.environment;o.st=checkFilter.state;}
 if(section==='payments')for(const k of ['status','product','mode'])if(payFilter[k])o['p'+k]=payFilter[k];if(section==='sessions'){if(sessFilter.member)o.smember=sessFilter.member;if(sessFilter.status)o.sstatus=sessFilter.status;}if(section==='problems'&&problemStatus)o.pr=problemStatus;
 return new URLSearchParams(o).toString();}
function writeURL(){const qs=stateParams();const want=location.pathname+(qs?'?'+qs:'');if(want===location.pathname+location.search)return;history[popping?'replaceState':'pushState']({admin:1},'',want);}
function readURL(){const u=new URLSearchParams(location.search);const cut=(k,n=128)=>(u.get(k)||'').slice(0,n);const s=u.get('s')||'overview';
 section=allowedSections.includes(s)?s:(allowedSections.includes('overview')?'overview':allowedSections[0]);
 query=section==='users'?cut('q'):'';page=Math.max(1,Math.min(10000,parseInt(u.get('p'),10)||1));const sort=u.get('sort')||'';userSort=['active','oldest','account','created'].includes(sort)?sort:'';
 cohort=section==='users'?cut('cohort',100):'';cohortLabel=cohort?cut('cl',100):'';memberId=cut('member')||null;detailId=cut('detail')||null;
 checkFilter=section==='checks'&&u.get('op')?{operation:cut('op',100),environment:cut('env',100),state:cut('st',100)}:null;
 payFilter={};for(const k of ['status','product','mode'])if(u.get('p'+k))payFilter[k]=cut('p'+k,40);sessFilter={};if(u.get('smember'))sessFilter.member=cut('smember');if(u.get('sstatus'))sessFilter.status=cut('sstatus',40);problemStatus=['open','in_progress','resolved'].includes(u.get('pr'))?u.get('pr'):'';}
function applyChrome(){$('page-title').textContent=memberId?'Member '+memberId:detailId?'User support summary':checkFilter?checkFilter.operation+' · '+checkFilter.state:cohortLabel||labels[section];
 $('search-area').hidden=section!=='users'||!!memberId||!!detailId;$('user-search').value=query;typedSearch=false;
 for(const b of document.querySelectorAll('#navigation button[data-section]')){const on=b.dataset.section===section;b.classList.toggle('active',on);if(on)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}}
const compactQuery=matchMedia('(max-width:1023px)');
function setMenu(open){document.querySelector('aside').classList.toggle('menu-open',open);$('menu-toggle').setAttribute('aria-expanded',String(open));}
function syncNavMode(){for(const s of document.querySelectorAll('.nav-group>summary')){if(compactQuery.matches)s.removeAttribute('tabindex');else s.tabIndex=-1;}if(!compactQuery.matches){for(const d of document.querySelectorAll('.nav-group'))d.open=true;setMenu(false);}}
function buildNav(){const nav=$('navigation');nav.replaceChildren();
 for(const [title,names] of GROUPS){const items=names.filter(n=>allowedSections.includes(n));if(!items.length)continue;const group=el('details',undefined,'nav-group');group.open=true;const sum=el('summary',title);
  sum.addEventListener('click',e=>{if(!compactQuery.matches)e.preventDefault();});group.append(sum);
  for(const name of items){const b=el('button');b.type='button';b.dataset.section=name;b.append(icon(NAV_ICONS[name]||'todo'),el('span',labels[name]));b.addEventListener('click',()=>{select(name);setMenu(false);});group.append(b);}
  nav.append(group);}
 syncNavMode();}
async function openWorkspace(){const identity=await api('/api/session');csrf=identity.csrf;canViewUsers=identity.sections.includes('users');adminEmail=String(identity.email||'').toLowerCase();if(identity.demo)document.querySelector('header .eyebrow').textContent='LOCAL PREVIEW · SAMPLE DATA';$('admin-email').textContent=identity.email;$('admin-role').textContent=identity.role;
 allowedSections=Object.keys(labels).filter(n=>identity.sections.includes(n));buildNav();readURL();$('login').hidden=true;$('workspace').hidden=false;applyChrome();popping=true;load();popping=false;}
function openCohort(filter,label){select('users',filter,label);}
function select(name,filter='',label=''){if(name!==section)lastInvite=null;cohort=filter;cohortLabel=label;checkFilter=null;detailId=null;memberId=null;section=name;page=1;query='';if(name!=='payments')payFilter={};if(name!=='sessions')sessFilter={};applyChrome();load();}
// admin-fixes item 10: one generic message above the button, the real wait when locked, one spinner while busy.
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.target.querySelector('.login-submit');if(b.disabled)return;b.disabled=true;b.setAttribute('aria-busy','true');$('login-error').textContent='';$('login-notice').hidden=true;
 try{await api('/api/login',{method:'POST',body:JSON.stringify({email:$('email').value,password:$('password').value,code:$('code').value})});$('password').value='';$('code').value='';await openWorkspace();}
 catch(error){$('login-error').textContent=error.message;$('code').value='';}finally{b.disabled=false;b.removeAttribute('aria-busy');}});
$('password-toggle').addEventListener('click',()=>{const t=$('password-toggle'),show=t.getAttribute('aria-pressed')!=='true';$('password').type=show?'text':'password';t.setAttribute('aria-pressed',String(show));t.setAttribute('aria-label',show?'Hide password':'Show password');$('password').focus();});
$('logout').addEventListener('click',async()=>{try{await api('/api/logout',{method:'POST',body:'{}'});serial++;showLogin();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;}});
$('refresh').addEventListener('click',()=>{if(!busy)load();});function runSearch(){const v=$('user-search').value.trim().slice(0,128);if(v===query)return;query=v;detailId=null;memberId=null;page=1;$('page-title').textContent=cohortLabel||'Users';load();}
$('search-form').addEventListener('submit',e=>{e.preventDefault();clearTimeout(searchTimer);runSearch();});
let searchTimer=null;for(const kind of ['keydown','paste','drop'])$('user-search').addEventListener(kind,()=>{typedSearch=true;});
$('user-search').addEventListener('input',()=>{const box=$('user-search');if(!typedSearch&&adminEmail&&box.value.trim().toLowerCase()===adminEmail){box.value='';return;}clearTimeout(searchTimer);const v=box.value.trim();if(v.length===1)return;searchTimer=setTimeout(runSearch,350);});
$('menu-toggle').addEventListener('click',()=>setMenu(!document.querySelector('aside').classList.contains('menu-open')));
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.querySelector('aside.menu-open')){setMenu(false);$('menu-toggle').focus();}});
compactQuery.addEventListener('change',syncNavMode);
for(const kind of ['keydown','paste','drop'])$('member-jump').addEventListener(kind,()=>{jumpTyped=true;});
$('member-jump').addEventListener('input',()=>{const box=$('member-jump');if(!jumpTyped&&adminEmail&&box.value.trim().toLowerCase()===adminEmail){box.value='';return;}clearTimeout(jumpTimer);jumpTimer=setTimeout(jumpSearch,300);});
$('member-jump').addEventListener('keydown',e=>{if(e.key==='Escape'){$('member-jump').value='';jumpList([]);}});
$('member-jump').addEventListener('blur',()=>setTimeout(()=>jumpList([]),150));
$('header-search').addEventListener('submit',async e=>{e.preventDefault();clearTimeout(jumpTimer);if(!jumpRows.length)await jumpSearch();if(jumpRows.length)jumpTo(jumpRows[0].user_id);});
document.addEventListener('keydown',e=>{if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey)return;const t=e.target;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT'||t.isContentEditable))return;if($('workspace').hidden)return;e.preventDefault();$('member-jump').focus();});
window.addEventListener('popstate',()=>{if($('workspace').hidden||!allowedSections.length)return;readURL();applyChrome();popping=true;load();popping=false;});$('clear-search').addEventListener('click',()=>select('users'));$('previous').addEventListener('click',()=>{if(page>1&&!busy){page--;load();}});$('next').addEventListener('click',()=>{if(!busy){page++;load();}});
openWorkspace().catch(()=>showLogin());
