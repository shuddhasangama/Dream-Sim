'use strict';
const $ = id => document.getElementById(id);
// bgv-results: the shared number/percent/money formatter and Back/history helpers (adminFormat.js, adminHistory.js).
const F=window.AdminFormat,H=window.AdminHistory;
const reduceMotion=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
// Counts animate up to their value on load (300 ms); reduced motion shows the value at once. The final text is exact.
function countUp(node,value,format=F.num){const target=F.toNumber(value);node.textContent=format(value);if(target===null||target<=0||reduceMotion()||!Number.isInteger(target))return node;const start=performance.now(),d=300;node.classList.add('counting');
 const step=t=>{const k=Math.min(1,(t-start)/d);node.textContent=format(Math.round(target*(1-Math.pow(1-k,3))));if(k<1)requestAnimationFrame(step);else{node.textContent=format(value);node.classList.remove('counting');}};requestAnimationFrame(step);return node;}
// One short line per page: what its numbers count.
const RULES={overview:'Cards count distinct members; the sign-up funnel is cumulative (furthest step reached). Test accounts are left out unless included.',users:'One row per member account. Counts are distinct members.',sessions:'One row per sign-in session; a member can have several.',checks:'Counts are check records (one per request or session), not distinct members.',marketing:'Registrations count distinct enabled accounts by city; payments count distinct paying members per mode.',payments:'One card per payment; totals add captured payments in rupees (test and live apart).',waitlist:'One row per person (duplicate registrations grouped).',problems:'One card per report.',audit:'One row per admin action.',resets:'One row per stuck step.',signzy:'One row per provider pause.',guru:'Counts are distinct members.',markets:'One card per launch city.',activities:'One row per suggested activity.',providers:'One card per provider; checks run only when you press Check now.'};
function ruleLine(){if(memberId||detailId||!RULES[section])return;const p=el('p',RULES[section],'rule-line muted');$('report').append(p);}
const labels={overview:'Overview',users:'Users',sessions:'Sessions',checks:'Verification & errors',marketing:'Marketing',audit:'Access audit',activities:'Activity review',markets:'City readiness',waitlist:'Waitlist invites',problems:'Problem reports',guru:'Guru',signzy:'Signzy pauses',payments:'Payments',resets:'Verification resets',providers:'Provider status',rules:'Verification rules',restaurants:'Date bookings'};
let payFilter={},sessFilter={},userSort='',memberId=null,receiptId=null,reportId=null,marketingFilter={days:'all',city:''};
let section='overview',page=1,query='',csrf='',busy=false,serial=0,cohort='',cohortLabel='',checkFilter=null,detailId=null,canViewUsers=false;
// admin-fixes: the last invite made on this page (its code is shown once, kept only in memory), the test-entry
// toggle, the sections this admin may open, the admin's own email (autofill guard) and the Back/Forward flag.
let lastInvite=null,showTests=false,allowedSections=[],adminEmail='',popping=false,typedSearch=false;
// admin-fixes item 9: the sidebar in groups, in the owner's order. Pages this admin may not open are left out.
const GROUPS=[['Overview',['overview']],['Members',['users','sessions','problems','activities']],['Verification',['checks','rules','signzy']],['Dates',['restaurants']],['Money',['payments','guru']],['Growth',['marketing','waitlist','markets']],['System',['providers','audit']]];
const NAV_ICONS={overview:'home',users:'users',sessions:'lock',problems:'warning',activities:'star',checks:'verified',resets:'back',signzy:'pause',payments:'payment',guru:'guru',marketing:'chart',waitlist:'mail',markets:'reach',providers:'eye',audit:'audit',rules:'sliders',restaurants:'sliders'};
// Owner icon rule (1 Dec): the admin's copy of DhaShu's own SVG icon set (mobile/src/icons.js, same
// drawings): 24 px grid, 1.8 px round strokes, currentColor only, decorative (aria-hidden). No emoji.
const ICON_PATHS={check:'<path d="M5 12.5l4.2 4.2L19 7"/>',success:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M8 12.3l2.7 2.7L16.2 9.5"/>',warning:'<path class="f" d="M12 3.8L21 19.5H3z"/><path class="cut" d="M12 10v4.2"/><circle cx="12" cy="16.9" r=".6" class="dot cut"/>',no:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M6 18L18 6"/>',todo:'<circle class="f" cx="12" cy="12" r="8.5"/>',pause:'<rect class="f" x="7" y="5.5" width="3.2" height="13" rx="1"/><rect class="f" x="13.8" y="5.5" width="3.2" height="13" rx="1"/>',back:'<path d="M19 12H5.5"/><path d="M11 6.5L5.5 12l5.5 5.5"/>',
 // admin-fixes: the rest of the app's own drawings used by the grouped menu, plus users/audit/receipt/search in the same style.
 home:'<path class="f" d="M3 11l9-8 9 8v9h-5v-6h-8v6H3z"/>',lock:'<rect class="f" x="5" y="10.5" width="14" height="9.5" rx="2.2"/><path d="M8.2 10.5V8a3.8 3.8 0 0 1 7.6 0v2.5"/>',
 verified:'<path class="f" d="M12 3.5l6.8 2.6v5.2c0 4.4-2.9 7.5-6.8 9.2-3.9-1.7-6.8-4.8-6.8-9.2V6.1z"/><path class="cut" d="M8.8 12.2l2.3 2.3 4.2-4.4"/>',
 payment:'<rect class="f" x="3.5" y="6" width="17" height="12" rx="2.2"/><path class="cut" d="M3.5 10h17"/><path class="cut" d="M7 14.5h3.5"/>',
 guru:'<path class="f" d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-7.5L7 20.5V17H5A1.5 1.5 0 0 1 3.5 15.5V7A1.5 1.5 0 0 1 5 5.5z"/><circle cx="15" cy="11.2" r="1.3" class="dot cut"/>',
 mail:'<rect class="f" x="3.5" y="5.5" width="17" height="13" rx="2.2"/><path class="cut" d="M4.5 7l7.5 6 7.5-6"/>',
 star:'<path class="f" d="M12 4l2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',chart:'<path d="M5 19V11M12 19V5M19 19v-6"/>',
 reach:'<circle class="f" cx="12" cy="12" r="9"/><path class="cut" d="m16 8-2 6-6 2 2-6z"/>',eye:'<path class="f" d="M2.8 12s3.4-6 9.2-6 9.2 6 9.2 6-3.4 6-9.2 6-9.2-6-9.2-6z"/><circle class="cut" cx="12" cy="12" r="2.6"/>',
 users:'<circle class="f" cx="9" cy="8.5" r="3.2"/><path class="f" d="M3.5 19a5.5 5.5 0 0 1 11 0z"/><path d="M15.2 5.6a3 3 0 0 1 0 5.8M17 14.2a5.2 5.2 0 0 1 3.5 4.8"/>',
 audit:'<rect class="f" x="5" y="3.5" width="14" height="17" rx="2.2"/><path class="cut" d="M8.5 8h7M8.5 12h7M8.5 16h4"/>',
 receipt:'<path class="f" d="M6 3.5h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4z"/><path class="cut" d="M9 8h6M9 11.5h6M9 15h3.5"/>',
 search:'<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
 // dec3: Verification rules (sliders), the "How it works" info mark and the explainer's down chevron. Exact copies of
 // the app set (mobile/src/icons.js is the one source; test_icons.py checks every name and drawing).
 sliders:'<path d="M5 7h8M17 7h2M5 17h2M11 17h8"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
 info:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M12 11v5.2"/><circle class="cut dot" cx="12" cy="7.9" r=".6"/>',
 expand:'<path d="M6 9.5l6 6 6-6"/>'};
function icon(name){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');for(const [k,v] of Object.entries({class:'icon icon-'+name,viewBox:'0 0 24 24',width:'18',height:'18',fill:'none',stroke:'currentColor','stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',focusable:'false'}))svg.setAttribute(k,v);svg.innerHTML=ICON_PATHS[name];return svg;}
function iel(tag,name,text,cls){const node=el(tag,undefined,cls);node.append(icon(name),document.createTextNode(' '+text));return node;}
function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
// dec3 item 5: ONE empty state. The line keeps class "empty" (its own icon comes from CSS); an optional single
// action sits under it (a secondary button), e.g. "Show every payment" when filters hide everything.
function emptyState(text,action){const line=el('p',text,'empty');if(!action)return line;const box=el('div',undefined,'empty-state');box.setAttribute('role','status');
 const b=el('button',action.label,'quiet');b.type='button';b.addEventListener('click',action.run);box.append(line,b);return box;}
// dec3 item 6: the shared "How it works" explainer: a full-row header button (44 px+) with the info mark, the
// title, an optional label chip and a chevron that turns 180° when open; aria-expanded / aria-controls; the body
// grows smoothly (CSS grid rows, 250 ms; reduced motion: at once) and is out of the tab order while closed.
let explainerSeq=0;
function explainer(title,body,chip){const id='explainer-'+(++explainerSeq);const wrap=el('section',undefined,'explainer');
 const head=el('button',undefined,'explainer-head');head.type='button';head.id=id+'-head';head.setAttribute('aria-expanded','false');head.setAttribute('aria-controls',id);
 head.append(icon('info'),el('span',title,'explainer-title'));if(chip)head.append(el('span',chip,'chip explainer-chip'));const chev=icon('expand');chev.classList.add('explainer-chev');head.append(chev);
 const panel=el('div',undefined,'explainer-panel');panel.id=id;panel.setAttribute('role','region');panel.setAttribute('aria-labelledby',head.id);const inner=el('div',undefined,'explainer-body');inner.append(...[].concat(body));panel.append(inner);
 head.addEventListener('click',()=>{const open=head.getAttribute('aria-expanded')!=='true';head.setAttribute('aria-expanded',String(open));wrap.classList.toggle('is-open',open);});
 wrap.append(head,panel);return wrap;}
// next-fixes item 7: ONE stat card for every admin page (Overview, Guru, Marketing): a fixed two-line title area so every
// number sits on the same line, then the number, then an optional short note. Card CSS: .stat-card in dashboard.css.
function statCard(label,number,note,tag){const c=el(tag||'div',undefined,'card stat-card');if(tag==='button')c.type='button';const title=el('p',label,'metric-label');title.title=label;c.append(title,number);if(note!==undefined&&note!==null&&note!=='')c.append(typeof note==='string'?el('p',note,'note'):note);return c;}
function date(value){if(value===null||value===undefined||value==='')return '—';let d;if(typeof value==='number'||/^\d{10}(\.\d+)?$/.test(String(value)))d=new Date(Number(value)*1000);else d=new Date(value);if(Number.isNaN(d.valueOf()))return String(value);return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(d)+' IST';}
function human(key){const names={user_id:'Account',bgv_status:'Verification',auth_enabled:'Login enabled',verified_phone:'Phone verified',last_seen_at:'Last active',created_at:'Created',signup_flow:'Signup flow',account_last_active_at:'Account last active'};return names[key]||key.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());}
// admin-fixes item 6: plain words for raw values (no 1/0, no internal codes without a label).
const FLAG_KEYS=new Set(['auth_enabled','verified_phone','verified_email','locked','reviewer','active','resettable','test_payment','contact_verified']);
const NULL_WORDS={locked_at:'Not locked',lock_reason:'—',revoked_at:'—',refund_reason:'—',blocked_by:'—'};
const CODE_KEYS=new Set(['state','status','journey_state','bgv_status','payment_status','refund_status','mode','product','type','kind','step','category','action','previous_state','operation','environment','error_type','resume']);
const CODE_WORDS={captured:'Paid',authorized:'Authorised, not captured',unpaid:'Not paid',none:'No refund',processed:'Refunded',requested:'Refund requested',declared:'Declared (not verified yet)',preproduction:'Sandbox (preproduction)',production:'Production',outcome_unknown:'Outcome unknown',needs_review:'Needs review',not_confirmed:'Not confirmed',awaiting_consent:'Awaiting consent',checkout_ready:'Checkout ready',not_completed:'Not completed',refund_pending:'Refund in progress',invitation_expired:'Invitation expired',test:'Test',live:'Live',sandbox:'Sandbox',live_pilot:'Live pilot',mobile:'App',web:'Web'};
function plain(k,v){if(typeof v==='string'&&/^(nan|null|undefined)$/i.test(v.trim()))v=null;if(typeof v==='number'&&!Number.isFinite(v))v=null;if(v===null||v===undefined||v==='')return NULL_WORDS[k]??(timeFields.has(k)?'—':'Not recorded');if(timeFields.has(k)||k==='locked_at')return k==='paused_until'&&v===0?'Manual resume required':date(v);if(typeof v==='boolean')return v?'Yes':'No';
 if(FLAG_KEYS.has(k)&&['0','1'].includes(String(v)))return String(v)==='1'?'Yes':'No';if(typeof v==='number')return /amount|total|price|paise/.test(k)?F.money(v):/pct|percent/.test(k)?F.pct(v):F.num(v,1);if(CODE_KEYS.has(k)&&typeof v==='string'&&/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/.test(v))return CODE_WORDS[v]||human(v);return String(v);}
// admin-fixes item 2: a typed filter is a search, never a login field, so a browser's saved login is not put in it.
function plainInput(name,type='search'){const i=el('input');i.type=type;i.name=name;for(const [k,v] of Object.entries({autocomplete:'off',autocapitalize:'off',autocorrect:'off',spellcheck:'false','data-1p-ignore':'true','data-lpignore':'true','data-form-type':'other'}))i.setAttribute(k,v);return i;}
const timeFields=new Set(['sent_at','used_at','created_at','updated_at','occurred_at','signed_in_at','access_expires_at','expires_at','revoked_at','last_seen_at','account_last_active_at','paused_until']);
function userTools(){if(section!=='users'||memberId)return;const root=$('report');const form=el('form',undefined,'filters filter-row');const lab=el('label',undefined,'filter-field');lab.append(el('span','Sort'));const s=el('select');
 for(const [v,t] of [['','Newest first'],['active','Recently active'],['oldest','Oldest first'],['account','Account id']]){const o=el('option',t);o.value=v;o.selected=userSort===v;s.append(o);}lab.append(s);form.append(lab);
 s.addEventListener('change',()=>{userSort=s.value;page=1;load();});root.append(form);}
function table(title,rows){const root=$('report');if(title)root.append(el('h2',title));if(!rows.length){root.append(emptyState('No records to show.'));return;}
 const wrap=el('div',undefined,'table-wrap'),t=el('table'),thead=el('thead'),tr=el('tr'),keys=Object.keys(rows[0]);for(const k of keys)tr.append(el('th',human(k)));thead.append(tr);t.append(thead);const body=el('tbody');
 for(const row of rows){const r=el('tr');for(const k of keys){const td=el('td'),v=row[k];td.dataset.field=k;let text=plain(k,v);const raw=v===null||v===undefined?'':String(v);
 if(section==='checks'&&k==='checks'){const b=el('button',text,'quiet');b.addEventListener('click',()=>{checkFilter={operation:row.operation,environment:row.environment,state:row.state};page=1;$('page-title').textContent=row.operation+' · '+row.state;load();});td.append(b);}else if(section==='marketing'&&canViewUsers&&['registrations','users'].includes(k)){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(k==='registrations'?'city:'+row.city:'payment:'+row.mode,k==='registrations'?row.city+' registrations':row.mode+' payments'));td.append(b);}else if(section==='overview'&&k==='accounts'&&v!==null){const filter=row.stage!==undefined?'stage:'+row.stage:{'Vision saved':'vision','Stats saved':'stats','Signup submitted':'submitted'}[row.milestone];if(filter){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(filter,row.stage||row.milestone));td.append(b);}else td.textContent=text;}else if(canViewUsers&&k==='user_id'){const b=el('button',text,'quiet');b.addEventListener('click',()=>detail(text));td.append(b);}else if(k==='status'||k==='state'||k==='bgv_status'){const cls=['verified','matched','Access valid'].includes(raw)?'good':['pending','queued','Refresh available'].includes(raw)?'warn':'';td.append(el('span',text,'status '+cls));}else td.textContent=text;r.append(td);}body.append(r);}t.append(body);wrap.append(t);root.append(wrap);
}
function fail(error,button){$('report-error').hidden=false;$('report-error').textContent=error.message;if(button)button.disabled=false;}
// prd-waitlist + waitlist-polish: the Waitlist invites page lives in waitlist-admin.js (window.WaitlistAdmin).
function renderWaitlist(data){WaitlistAdmin.render(data);}
// guru-batch Part 5: "Test Guru AI" sends one fixed prompt with the server's own key and shows only the outcome.
function renderGuru(data){const root=$('report');
 if(data.guided){
   window.renderGuruAdmin?.(root);
   $('updated').textContent='Updated '+date(data.generated_at);
   $('pagination').hidden=true;
   return;
 }
 const line=el('p',`AI replies: ${data.ai_configured?'configured':'not configured'}${data.model?' · model '+data.model:''}`);line.id='guru-ai-line';root.append(line);if(data.billing_mode==='test')root.append(el('p',`Guru testers: ${data.guru_testers||0} (test mode)`,'muted'));
 const button=el('button','Test Guru AI');const out=el('div',undefined,'card');out.hidden=true;
 button.addEventListener('click',async()=>{button.disabled=true;out.hidden=false;out.replaceChildren(el('p','Testing…'));
  try{const r=await api('/api/guru/test-ai',{method:'POST',body:'{}'});line.textContent=`AI replies: ${r.configured?'configured':'not configured'}${r.model?' · model '+r.model:''}`;out.replaceChildren(el('h2',`Result: ${r.result}`),el('p',`Configured: ${r.configured?'yes':'no'} · Model: ${r.model||'not set'} · Latency: ${r.latency_ms===null?'—':r.latency_ms+' ms'}`));
   if(r.detail)out.append(el('p',r.detail));if(r.reply)out.append(el('blockquote',r.reply));}
  catch(error){out.replaceChildren(el('p',error.message));}finally{button.disabled=false;}});
 root.append(button,out);table('Reply ratings (counts only, no text)',data.rows||[]);if(window.renderGuruAdmin)window.renderGuruAdmin(root);   // guru-admin hook
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// speed-verify add-on 5: Signzy pauses — error code, when it paused, how it resumes and the last automatic re-check.
// dec3 phone fixes (owner, 3 Dec): every pause resumes by itself; an owner can also "Resume now" an ACTIVE pause
// (short non-personal reason in the shared reason box, audited), and "Signzy calls today" counts every request
// that left for Signzy, by operation.
function renderSignzy(data){const root=$('report');const rows=data.rows||[];const canResume=!!data.can_resume;
 const active=rows.filter(r=>r.active);setNavCount('signzy',active.length);const banner=el('section',undefined,'card state-banner '+(active.length?'is-bad':'is-good'));
 banner.append(iel('h2',active.length?'no':'success',active.length?`${active.length} active pause${active.length>1?'s':''}`:'No active pause'));
 root.append(banner);
 for(const r of active){const card=el('section',undefined,'card pause-card');card.dataset.pause=r.operation;card.dataset.code=r.error_code;
  card.append(el('h2',`${r.operation==='*'?'All Signzy checks':r.operation} · ${r.error_code}`),
   el('p',`${r.environment} · since ${date(r.paused_at)} · resume: ${r.resume}`));
  // dec3 (P0): the real reason in plain words, and when the automatic re-check runs next.
  if(r.reason)card.append(el('p','Reason: '+r.reason,'pause-reason'));
  if(r.next_recheck_at)card.append(el('p',`Next automatic re-check: ${date(r.next_recheck_at)} · re-checks so far: ${r.recheck_count}`,'note'));
  if(canResume&&r.resume!=='timed'){const holder=el('div',undefined,'pause-actions');const b=el('button','Resume now','primary');b.type='button';b.dataset.action='resume';
   b.addEventListener('click',()=>{b.disabled=true;reasonConfirm(holder,{action:'pause_resume',label:'Reason (required, 1–200 characters, no personal details; kept in the audit log)',
    question:'Resume Signzy checks now? Do this only after Signzy confirms the cause is fixed; if it is not, the next check pauses again.',confirmLabel:'Resume now',
    check:()=>{const v=holder.querySelector('textarea')?.value.trim()||'';return !v?'Write a short reason.':v.length>200?'Keep the reason to 200 characters or fewer.':null;},
    onClose:(done)=>{b.disabled=false;},
    run:async(reason)=>{await api('/api/signzy/resume',{method:'POST',body:JSON.stringify({environment:r.environment,operation:r.operation,reason})});toast('Pause resumed');await load();}});});
   holder.append(b);card.append(holder);}
  root.append(card);}
 const calls=data.calls_today||{rows:[],total:0};const callCard=el('section',undefined,'card signzy-calls');
 callCard.append(el('h2',`Signzy calls today: ${calls.total}`),el('p',`Every request that left for Signzy on ${calls.day||'today'} (India time), by operation. Probes never use a credit.`,'note'));
 if((calls.rows||[]).length){const list=el('ul',undefined,'signzy-call-list');for(const c of calls.rows){const li=el('li');li.dataset.operation=c.operation;li.append(el('strong',`${c.count}`),document.createTextNode(` · ${c.operation} · ${c.kind} · ${c.environment}`));list.append(li);}callCard.append(list);}
 else callCard.append(el('p','No Signzy calls yet today.','muted'));
 root.append(callCard);
 if(rows.some(r=>!r.active))root.append(el('h2','History'));
 root.append(explainer('How pauses resume',[el('p',`Every pause re-checks itself after ${(data.backoff_minutes||[]).join(', ')} minutes (then hourly) with one request that cannot use a credit, and resumes when Signzy accepts it. Rate and outage pauses end after their cooldown. You can also resume a pause now.`)],'Automatic'));
 if(!rows.length)root.append(emptyState('No provider pauses recorded.'));
 for(const r of rows.filter(x=>!x.active)){const card=el('div',undefined,'card');card.append(el('h2',`Resolved · ${r.error_code}`),
   el('p',`${r.environment} · ${r.operation==='*'?'all checks':r.operation} · paused ${date(r.paused_at)} · resume: ${r.resume}`),
   el('p',`Re-checks: ${r.recheck_count} · last ${r.last_recheck_at?date(r.last_recheck_at):'—'}`));
  if(r.resume_reason)card.append(el('p','Resolved: '+r.resume_reason));root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify A5: Admin › Payments — filters, refund with a reason (owner only, audited).
// admin-fixes items 3 + 6: one card per payment with its receipt (number, masked gateway id, paid time,
// "View receipt" = the member's own receipt), actions in their own column, and the refund as an inline
// confirm (amount + reason) shown only for a refundable payment; a paid one that cannot be refunded says why.
function rupees(minor){return F.money(minor);}
// quick-fixes bug 1: write into the button's own label text node, never into lastChild. lastChild can be a
// decoration (the receipt chevron span, rotated 180° when open), which then showed an upside-down copy of the label.
function busyButton(button,text){const label=[...button.childNodes].find(n=>n.nodeType===3&&n.textContent.trim())||button.appendChild(document.createTextNode(''));const old=label.textContent;const width=button.style.minWidth;button.style.minWidth=button.offsetWidth+'px';button.disabled=true;button.setAttribute('aria-busy','true');label.textContent=' '+text;return()=>{button.disabled=false;button.removeAttribute('aria-busy');label.textContent=old;button.style.minWidth=width;};}   // dec3 theme: keeps its width; a spinner shows instead of the label
// quick-fixes bug 3 (owner, 2 Dec): ONE reason box for every admin decision. The reason is optional and comes
// prefilled with a sensible default (the server stores that default when it is left empty); no minimum, at most
// 1,000 characters with a live counter; any problem shows right under the box (role="alert"), never only at the
// top of the page where it was easy to miss ("Confirm does nothing").
const REASON_MAX=1000;
const REASON_DEFAULTS={recheck:'Re-check: collect the existing result',satisfied:'Satisfied after review',not_satisfied:'Not satisfied after review',waived:'Waived by the owner',
 reset:'Reset after checking with the provider',refund:'Refund requested',lock:'Locked by the owner',unlock:'Unlocked by the owner',session_revoke:'Session revoked by the owner',
 sessions_revoke:'All sessions revoked by the owner',guru_grant:'Free Guru access given by the owner',guru_revoke:'Free Guru access removed by the owner',guru_mode:'Guru access changed by the owner',
 readiness:'City readiness changed by the owner',approve:'Approved by the owner after review',rules:'Verification rules changed by the owner',provider:'Payment gateway changed by the owner',bgv_switch:'Verification switch changed by the owner',avatar_release:'Avatar wait released after a support request',payment_clear:'Stuck payment cleared after a support request'};
let reasonSeq=0;
function reasonField(action,label){
 const wrap=el('div',undefined,'reason-field');const id='reason-'+(++reasonSeq);
 const lab=el('label',label||'Reason (optional, kept in the audit log)','reason-label');lab.htmlFor=id;
 const input=el('textarea');input.id=id;input.rows=2;input.maxLength=REASON_MAX;input.className='reason-input bgv-reason';input.value=REASON_DEFAULTS[action]||'';
 const count=el('span','','note reason-count');const error=el('p','','reason-error');error.setAttribute('role','alert');error.hidden=true;error.id=id+'-error';
 input.setAttribute('aria-describedby',error.id);
 const update=()=>{count.textContent=`${input.value.length.toLocaleString('en-IN')} / 1,000`;count.classList.toggle('is-over',input.value.length>REASON_MAX);};
 input.addEventListener('input',()=>{update();error.hidden=true;input.removeAttribute('aria-invalid');});update();
 wrap.append(lab,input,count,error);
 const field={wrap,input,value:()=>input.value.trim(),
  fail(message){error.textContent=message||'That did not work. Try again.';error.hidden=false;input.setAttribute('aria-invalid','true');},
  check(){if(input.value.length>REASON_MAX){field.fail('Keep the reason to 1,000 characters or fewer.');input.focus();return false;}return true;}};
 return field;
}
// An inline confirm with a reason: Confirm shows a busy state while saving; an error stays in the box (role="alert").
// run(reason) returns a promise; the box closes when it resolves. Escape or Cancel closes it.
function reasonConfirm(host,{action,question,confirmLabel='Confirm',danger=false,extra=null,check=null,run,onClose,label,cls=''}){
 host.querySelector(':scope > .reason-confirm')?.remove();
 const box=el('div',undefined,'refund-confirm reason-confirm'+(cls?' '+cls:''));box.setAttribute('role','group');box.setAttribute('aria-label',confirmLabel);box.dataset.confirmOpen='true';
 const field=reasonField(action,label);
 const ok=el('button',confirmLabel,danger?'danger':'');ok.type='button';const cancel=el('button','Cancel','quiet');cancel.type='button';
 const close=()=>{box.remove();onClose?.();};
 cancel.addEventListener('click',close);box.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();close();}});
 ok.addEventListener('click',async()=>{
  if(!field.check())return;
  const problem=check?.();if(problem){field.fail(problem);return;}
  const done=busyButton(ok,'Saving…');cancel.disabled=true;
  try{await run(field.value());box.remove();onClose?.(true);}
  catch(error){done();cancel.disabled=false;field.fail(error?.message);}
 });
 if(question)box.append(el('p',question));
 if(extra)box.append(extra);
 const actions=el('div',undefined,'reason-actions');actions.append(ok,cancel);
 box.append(field.wrap,actions);host.append(box);field.input.focus();field.input.select?.();
 return box;
}
async function showReceipt(p,slot,button){if(slot.firstChild){slot.replaceChildren();button.setAttribute('aria-expanded','false');return;}const done=busyButton(button,'Opening…');
 try{const r=await api('/api/payments/receipt/'+encodeURIComponent(p.id));const box=receiptBox(r);const row=el('div',undefined,'receipt-actions');const page=el('button','Open as a page','link');page.type='button';page.addEventListener('click',()=>openReceipt(p.id));row.append(page);if($('admin-role').textContent==='owner'){const pr=iel('button','receipt','Print / Download PDF','quiet');pr.type='button';pr.addEventListener('click',()=>printReceipt(p.id,box));row.append(pr);}box.append(row);slot.replaceChildren(box);box.classList.add('is-opening');requestAnimationFrame(()=>box.classList.remove('is-opening'));button.setAttribute('aria-expanded','true');}catch(error){fail(error);}finally{done();}}
// Admin Back: a receipt can also open as its own view (?s=payments&receipt=…); Back returns to the list.
// The browser prints only this receipt (print stylesheet); the server records that the owner printed it.
function printReceipt(id,box){api('/api/payments/receipt/'+encodeURIComponent(id)+'/printed',{method:'POST',body:'{}'}).catch(()=>{});document.body.classList.add('printing-receipt');box.classList.add('print-target');const done=()=>{document.body.classList.remove('printing-receipt');box.classList.remove('print-target');removeEventListener('afterprint',done);};addEventListener('afterprint',done);print();}
function openReceipt(id){receiptId=id;applyChrome();load();}
function openReport(id){reportId=id;applyChrome();load();}
function receiptBox(r){const box=el('section',undefined,'receipt-panel');box.setAttribute('aria-label','Receipt '+r.receipt_number);box.append(iel('h3','receipt',`Receipt ${r.receipt_number}`));
  const dl=el('dl');for(const [k,v] of [['Product',r.label],['Amount',rupees(r.amount)],['Paid',date(r.paid_at)],['Status',r.status_label||plain('status',r.status)],['Payment reference',r.payment_reference||'—'],['Member',r.member],['Test payment',r.test_payment?'Yes (no real money moved)':'No'],['Note',r.note]]){dl.append(el('dt',k),el('dd',v));}
  box.append(dl);return box;}
function refundConfirm(p,slot,opener){slot.replaceChildren();opener.disabled=true;
 reasonConfirm(slot,{action:'refund',question:`Refund ${rupees(p.amount)} in full to member ${p.member}? The step it unlocked closes again.`,confirmLabel:'Confirm refund',danger:true,label:'Reason for the refund (optional, kept in the audit log)',
  onClose:(saved)=>{opener.disabled=false;if(!saved)opener.focus();},
  run:async(reason)=>{await api('/api/payments/refund',{method:'POST',body:JSON.stringify({purchase_id:p.id,reason})});toast('Refunded');await load();}});}
// Payments polish (owner, 2 Dec): one compact action row (info strip + Export CSV), chevron filters that apply
// on change (address kept in sync), totals chips (test and live apart), "Started · Paid" times, member link,
// Refund in full as an outline danger button, the receipt opening with the shared chevron, owner Print / PDF.
// payments-admin.js adds the tabs (links, webhook log, gateways and switches) and each payment's details.
let payMember='';
function renderPayments(data){const root=$('report');if(window.PaymentsAdmin){PaymentsAdmin.showList();PaymentsAdmin.names(data.provider_names);}
 const top=el('div',undefined,'page-actions');const strip=el('div',undefined,'info-strip');
 strip.append(el('span',data.test_mode?`Billing mode: ${human(data.mode)} · Test payments (no real money moves).`:`Billing mode: ${human(data.mode)}.`,'info-item'));
 strip.append(el('span',data.webhook_last_received_at?`Webhook last received: ${date(data.webhook_last_received_at)}`:`Webhook last received: never. ${data.webhook_hint||''}`,data.webhook_last_received_at?'info-item':'info-item warn-line'));
 top.append(strip);root.append(top);
 const form=el('form',undefined,'card filters filter-row');form.setAttribute('aria-label','Filter payments');
 const applyPay=()=>{payFilter={};for(const s of form.querySelectorAll('select,input[type=date]'))if(s.value)payFilter[s.name]=s.value;page=1;load();};
 for(const [key,options] of [['status',['','paid','refunded','pending','failed','cancelled','not_completed']],['product',['','verification','date_mechanics','relationship_entry','engagement_marriage','late_cancellation','guru']],['provider',['','payu','google_play','apple',...(data.legacy_providers||[])]],['mode',['','test','live','sandbox','live_pilot']]]){
  const label=el('label',undefined,'filter-field');label.append(el('span',human(key)));const select=el('select');select.name=key;for(const o of options){const opt=el('option',o?(key==='product'?human(o):key==='provider'&&window.PaymentsAdmin?PaymentsAdmin.gateway(o):plain(key,o)):'All');opt.value=o;opt.selected=(payFilter[key]||'')===o;select.append(opt);}label.append(select);form.append(label);
  select.addEventListener('change',applyPay);}
 for(const [key,text] of [['from','From'],['to','To']]){const l=el('label',undefined,'filter-field');const i=el('input');i.type='date';i.name=key;i.value=payFilter[key]||'';i.addEventListener('change',applyPay);l.append(el('span',text),i);form.append(l);}
 {const l=el('label',undefined,'filter-field');const i=plainInput('pay_search');i.maxLength=128;i.value=payMember;i.placeholder='Id, phone, email or full name';i.addEventListener('change',()=>{payMember=i.value.trim();page=1;load();});l.append(el('span','Member'),i);form.append(l);}
 if(Object.keys(payFilter).length||payMember){const clear=el('button','Clear filters','quiet');clear.type='button';clear.addEventListener('click',()=>{payFilter={};payMember='';page=1;load();});form.append(clear);}
 form.addEventListener('submit',e=>{e.preventDefault();document.activeElement?.blur();});root.append(form);
 const sum=data.summary;if(sum){const chips=el('div',undefined,'pay-totals');chips.setAttribute('aria-label','Totals');
  for(const [key,label] of [['paid','Paid'],['refunded','Refunded'],['open','Pending / failed']])for(const mode of ['test','live']){const c=sum[key]?.[mode]||{count:0,amount:0};const chip=el('span',undefined,'pay-total'+(mode==='live'?' is-live':''));
   chip.append(el('span',`${label} · ${mode==='live'?'Live':'Test'}`,'pay-total-label'),countUp(el('strong'),c.count),el('span',' · '+F.money(c.amount),'pay-total-amount'));chips.append(chip);}
  root.append(chips);}
 const abuse=Object.entries(data.abuse_24h||{}).filter(([,v])=>v.events);
 root.append(el('p',abuse.length?'Last 24 hours: '+abuse.map(([k,v])=>`${human(k)} ${F.num(v.events)} (${F.num(v.members)} member${v.members===1?'':'s'})`).join(' · '):'Last 24 hours: no suspicious payment activity.','muted'));
 root.append(el('p',`${F.num((data.payments||[]).length)} result${(data.payments||[]).length===1?'':'s'}`,'result-count'));
 if(!(data.payments||[]).length){const filtered=Object.keys(payFilter).length||payMember;root.append(emptyState(filtered?'No payments match these filters. Clear them to see every payment.':'No payments yet. Test payments appear here as soon as a member pays.',filtered?{label:'Show every payment',run:()=>{payFilter={};payMember='';page=1;load();}}:null));}
 for(const p of data.payments||[]){const card=el('section',undefined,'card pay-card');card.dataset.payment=p.id;
  card.append(el('h2',`${human(p.product)} · ${rupees(p.amount)}${p.test_payment?' · Test':''}`));
  const actions=el('div',undefined,'pay-actions');card.append(actions);
  const who=el('p',undefined,'pay-who');const link=el('button',`Member ${p.member}`,'link member-link');link.type='button';link.setAttribute('aria-label','Open member '+p.member);link.addEventListener('click',()=>openMember(p.member));who.append(link);
  who.append(document.createTextNode(`${p.phone?' · '+p.phone:''} · ${plain('status',p.status)}${p.provider&&window.PaymentsAdmin?' · '+PaymentsAdmin.gateway(p.provider):''}${p.refunded_amount&&p.status==='paid'?' · '+rupees(p.refunded_amount)+' refunded':''}`));card.append(who);if(p.duplicate)card.append(el('p','Paid twice for the same step: refund one of the two payments.','refund-note pay-wide'));
  const times=el('p',`Started ${date(p.started_at||p.created_at)}${p.paid_at?' · Paid '+date(p.paid_at):''}${p.paid_until?' · paid until '+date(p.paid_until):''}${p.subscription_status?' · subscription '+p.subscription_status:''}`,'pay-times muted');card.append(times);
  if(p.receipt){const meta=el('p',undefined,'pay-meta pay-wide');meta.append(el('span',`Receipt ${p.receipt_number}`),el('span',`Payment ${p.payment_reference||'—'}`));card.append(meta);}
  if(p.refund_reason)card.append(el('p','Refund reason: '+p.refund_reason,'pay-wide'));
  const slot=el('div',undefined,'pay-wide receipt-slot');
  if(p.receipt){const view=iel('button','receipt','View receipt','quiet receipt-toggle');view.type='button';view.setAttribute('aria-expanded','false');view.setAttribute('aria-controls','receipt-'+p.id);slot.id='receipt-'+p.id;view.append(el('span',undefined,'chev'));view.addEventListener('click',()=>showReceipt(p,slot,view));actions.append(view);}
  if(window.PaymentsAdmin){const more=iel('button','info','Details','quiet details-toggle');more.type='button';more.setAttribute('aria-expanded','false');more.append(el('span',undefined,'chev'));const panel=el('div',undefined,'pay-wide');more.addEventListener('click',()=>PaymentsAdmin.showDetail(p,panel,more));actions.append(more);card.append(panel);}
  if(p.can_refund&&!p.refunded_amount){const b=iel('button','back','Refund in full','danger-outline');b.type='button';b.addEventListener('click',()=>refundConfirm(p,slot,b));actions.append(b);}
  else if(p.status==='paid'&&p.refund_note){const b=iel('button','back','Refund in full','quiet');b.type='button';b.disabled=true;b.title=p.refund_note;actions.append(b);card.append(el('p',p.refund_note,'refund-note pay-wide'));}
  card.append(slot);root.append(card);}
 exportButton('payments',payFilter);const exp=root.querySelector(':scope > .export-line');if(exp)top.append(exp);
 if(window.PaymentsAdmin)PaymentsAdmin.tabs(root);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify B6: "Reset this step" for verification stuck as outcome unknown / stalled
// (digilocker-stuck: and DigiLocker sessions that ended 'unavailable', with the reason).
function renderResets(data){const root=$('report');
 root.append(el('p','Check with the provider first that no result was produced and no charge completed. A reset only lets the member start this step again; nothing is sent to the provider.'));
 if(!(data.rows||[]).length)root.append(emptyState('No verification steps are stuck.'));
 for(const r of data.rows||[]){const card=el('div',undefined,'card');const who=el('button',`Member ${r.user_id}`,'link');who.addEventListener('click',()=>openMember(r.user_id));
  card.append(el('h2',`${r.label} · ${r.state}`));const line=el('p');line.append(who,document.createTextNode(` · ${r.provider} · ${r.age_hours===null?'—':r.age_hours+' h'} · Next: ${r.next_action||''}`));card.append(line);
  if(r.reason)card.append(el('p','Reason: '+r.reason+(r.pause_active===true?' · Signzy pause active':r.pause_active===false?' · Signzy pause resolved':'')));
  if(r.last_attempt){const a=r.last_attempt;card.append(el('p','Last attempt: '+[a.http_status?'HTTP '+a.http_status:'no HTTP answer',a.error_code||'no error code',...(a.provider_message?['“'+a.provider_message+'”']:[]),...(a.trace_id?['trace '+a.trace_id]:[])].join(' · '),'note last-attempt'));}   // dec3 (A3)
  if(r.resettable===false){card.append(el('p','Not resettable here: '+r.why_not,'muted'));root.append(card);continue;}
  const check=el('label','I checked with the provider: no result and no completed charge');const box=el('input');box.type='checkbox';check.prepend(box);
  const b=el('button','Reset this step','danger-outline');b.type='button';const holder=el('div');
  b.addEventListener('click',()=>{b.disabled=true;reasonConfirm(holder,{action:'reset',question:'Reset this step for this member? Nothing is sent to the provider.',confirmLabel:'Reset this step',
   check:()=>box.checked?null:'Tick the box to confirm you checked with the provider first.',onClose:()=>{b.disabled=false;},
   run:async(reason)=>{await api('/api/verification/reset',{method:'POST',body:JSON.stringify({user_id:r.user_id,step:r.step,reason,provider_checked:true})});await load();}});});
  card.append(check,b,holder);root.append(card);}
 table('Recent resets',(data.history||[]).map(h=>({user_id:h.user_id,step:h.step,previous_state:h.previous_state,reason:h.reason,last_attempt:h.last_attempt||'—',by:h.actor,created_at:h.created_at})));
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// full-journey: Provider status. A live check runs only when the owner presses "Check now" (5 per
// 10 minutes, audited). Results show OK or the exact problem and which setting to fix; never a key.
const providerNames={signzy:'Signzy',payu:'PayU',msg91:'MSG91',openai_text:'OpenAI · Guru (text)',openai_images:'OpenAI · Avatar (images)',firebase:'Firebase (push)',sentry:'Sentry'};
function providerResult(box,r){box.replaceChildren();const head=iel('p',r.status==='ok'?'success':r.status==='not_configured'?'todo':'warning',r.status==='ok'?'OK':r.status==='not_configured'?'Not configured':'Problem','provider-status is-'+r.status);box.append(head);
 const list=el('ul',undefined,'provider-items');for(const i of r.items||[]){const li=el('li',undefined,i.ok?'is-ok':'is-problem');li.append(iel('strong',i.ok?'check':'no',i.label));if(i.detail)li.append(el('span',' · '+i.detail));if(i.fix)li.append(el('span',' · Fix: '+i.fix,'provider-fix'));list.append(li);}
 box.append(list);if(r.latency_ms!==undefined)box.append(el('p',`${r.latency_ms} ms · checked ${date(r.checked_at||Math.floor(Date.now()/1000))}`,'muted'));}
function renderProviders(data){const root=$('report');
 root.append(el('p',`Signzy and PayU show up to 20 records each, pending first. The list refreshes locally every 15 seconds. Check now requests status for the selected transaction. Up to ${data.check_limit||20} checks per ${data.check_window_minutes||10} minutes${data.avatar_test_limit?` (the avatar test image, which costs money: ${data.avatar_test_limit})`:''}; every check is recorded in the access audit.`,'muted'));
 for(const key of data.providers){const card=el('section',undefined,'card provider-card');card.append(el('h2',providerNames[key]||key));const box=el('div',undefined,'provider-result');box.append(el('p','Not checked yet.','muted'));
  if(key==='signzy'||key==='payu'){card.append(el('p','Reload the dashboard to see transaction checks.','muted'));root.append(card);continue;}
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
// bgv-results (2 Dec): background checks for one member. Plain state and next step per check; owner
// buttons (Re-check result, Satisfied / Not satisfied / Waive) open a confirm with an optional (up to 1,000 character
// reason. The server re-checks permissions, CSRF and the reason, audits it and runs reconcile.
const BGV_ACTIONS={recheck:'Re-check result',satisfied:'Satisfied',not_satisfied:'Not satisfied',waived:'Waive'};
const BGV_TONE={verified:'ok',reviewed_satisfied:'ok',waived:'ok',outcome_unknown:'warn',needs_review:'warn',not_confirmed:'warn',history_available:'warn',employment_mismatch:'warn',record_available:'warn',reviewed_not_satisfied:'bad',unavailable:'bad'};
async function bgvPanel(uid,mount){const box=mount||el('section',undefined,'card bgv-panel');if(!mount)$('report').append(box);box.setAttribute('aria-busy','true');const sk=el('div',undefined,'panel-skeleton');sk.setAttribute('aria-hidden','true');for(const w of ['w60','w90','w75'])sk.append(el('div',undefined,'skeleton '+w));box.replaceChildren(el('h2','Background checks'),sk);
 let data;try{data=await api('/api/verification/member/'+encodeURIComponent(uid));}catch(error){box.removeAttribute('aria-busy');box.replaceChildren(el('h2','Background checks'),el('p',error.message,'error'));return box;}
 box.removeAttribute('aria-busy');box.replaceChildren();const head=el('div',undefined,'bgv-head');head.append(el('h2','Background checks'),el('span',data.overall_label,'chip bgv-overall '+(data.overall==='verified'?'ok':'warn')));box.append(head);
 const live=el('p','','bgv-live');live.setAttribute('role','status');live.setAttribute('aria-live','polite');box.append(live);
 for(const c of data.checks){const row=el('div',undefined,'bgv-row');row.dataset.check=c.check;const title=el('div',undefined,'bgv-title');title.append(el('strong',c.label),el('span',c.plain,'chip bgv-state '+(BGV_TONE[c.state]||'')));if(!c.required&&c.check==='employment')title.append(el('span','not required (not salaried)','note'));
  row.append(title,el('p','Next: '+c.next_step,'note bgv-next'));
  if(data.can_act&&c.actions.length){const acts=el('div',undefined,'bgv-actions');for(const a of c.actions){const b=el('button',BGV_ACTIONS[a],a==='not_satisfied'?'danger':a==='waived'?'quiet':'');b.type='button';b.addEventListener('click',()=>bgvConfirm(uid,c,a,row,box));acts.append(b);}row.append(acts);}
  box.append(row);}
 box.append(el('p',data.environment_note+' Provider answers and documents are never shown here.','note'));return box;}
function bgvConfirm(uid,c,action,row,box){const buttons=[...row.querySelectorAll('.bgv-actions button')];buttons.forEach(b=>{b.disabled=true;});
 const what=action==='recheck'?'Re-check this result. No paid search is repeated.':action==='waived'?'Waive this check for this member (an owner exception).':`Record "${BGV_ACTIONS[action]}" for ${c.label}.`;
 reasonConfirm(row,{action,cls:'bgv-confirm',question:what,confirmLabel:'Confirm '+BGV_ACTIONS[action].toLowerCase(),onClose:()=>buttons.forEach(b=>{b.disabled=false;}),
  run:async(text)=>{const r=action==='recheck'?await api('/api/verification/recheck',{method:'POST',body:JSON.stringify({user_id:uid,request_id:c.request_id,reason:text})}):await api('/api/verification/review',{method:'POST',body:JSON.stringify({user_id:uid,check:c.check,decision:action,reason:text})});
   const said=action==='recheck'?(r.mode==='reevaluate'?'Saved answer re-read':'Result lookup queued'):'Decision saved';toast(said);await bgvPanel(uid,box);const msg=box.querySelector('.bgv-live');if(msg)msg.textContent=`${said}. Overall: ${r.overall_label}${r.note?' '+r.note:''}`;}});}
// bgv-results: Verification & errors › member: open one member's background checks without leaving the page.
function bgvPicker(stuck){const ids=[...new Set(stuck.map(m=>m.user_id))].slice(0,30);if(!ids.length)return;const wrap=el('section',undefined,'card bgv-picker');wrap.append(el('h2','Background checks by member'),el('p','Open a member to see each check, its next step and (owner) the review buttons.','note'));
 const list=el('div',undefined,'bgv-member-list');const slot=el('div');for(const id of ids){const b=el('button',id,'quiet');b.type='button';b.setAttribute('aria-label','Open background checks for '+id);b.addEventListener('click',()=>{for(const x of list.children)x.removeAttribute('aria-current');b.setAttribute('aria-current','true');const panel=el('section',undefined,'card bgv-panel');slot.replaceChildren(panel);bgvPanel(id,panel);});list.append(b);}wrap.append(list,slot);$('report').append(wrap);}
function openMember(id){if(!canViewUsers)return;memberId=id;$('page-title').textContent='Member '+id;load();}
// 12: member detail (owner / support), read-only, masked, audited on the server.
function renderMember(data){const root=$('report');
 const a=data.account;const card=el('section',undefined,'card');card.append(el('h2',`Member ${a.user_id}`),el('p',`${a.phone} · ${a.city} · ${a.signup_flow} · journey ${plain('journey_state',a.journey_state)} · verification ${plain('bgv_status',a.bgv_status)} · login ${a.auth_enabled?'enabled':'disabled'} · last active ${date(a.last_seen_at)}${a.guru?' · Guru: '+a.guru:''}${a.push?' · Push: '+a.push:''}`));root.append(card);
 avatarWait(a.user_id,data.avatar);stuckPayment(a.user_id,data.stuck_payments);memberExtras(a.user_id);if(canOpenSection('checks'))bgvPanel(a.user_id);if(window.guruMemberAccess)window.guruMemberAccess(a.user_id);table('Sessions',data.sessions||[]);table('Verification steps',data.verification||[]);table('Payments',(data.payments||[]).map(p=>({...p,amount:rupees(p.amount)})));table('Problem reports (no message text)',data.problems||[]);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// 5: sessions: filters by member and status; owner revokes one session or all of a member's (reason required).
function renderSessions(data){const root=$('report');const owner=$('admin-role').textContent==='owner';
 const form=el('form',undefined,'card filters filter-row');const m=el('label',undefined,'filter-field');m.append(el('span','Member'));const mi=plainInput('session_member');mi.setAttribute('role','searchbox');mi.value=sessFilter.member||'';mi.placeholder='Member id';mi.maxLength=128;m.append(mi);
 const st=el('label',undefined,'filter-field');st.append(el('span','Status'));const ss=el('select');for(const o of ['',...data.statuses]){const opt=el('option',o||'All');opt.value=o;opt.selected=(sessFilter.status||'')===o;ss.append(opt);}st.append(ss);
 form.append(m,st,el('button','Apply filters'));form.addEventListener('submit',e=>{e.preventDefault();sessFilter={};if(mi.value.trim())sessFilter.member=mi.value.trim();if(ss.value)sessFilter.status=ss.value;page=1;load();});root.append(form);
 root.append(el('p',`${data.total} session${data.total===1?'':'s'}`,'result-count'));for(const n of data.notes||[])root.append(el('p',n,'muted'));
 if(owner&&sessFilter.member){const all=el('button',`Revoke all sessions for ${sessFilter.member}`,'danger');all.type='button';const allHost=el('div');all.addEventListener('click',()=>{all.disabled=true;reasonConfirm(allHost,{action:'sessions_revoke',question:`Sign ${sessFilter.member} out on every device?`,confirmLabel:'Revoke all sessions',danger:true,onClose:()=>{all.disabled=false;},run:async(reason)=>{const r=await api('/api/sessions/revoke-member',{method:'POST',body:JSON.stringify({user_id:sessFilter.member,reason})});toast(`Revoked ${r.revoked}`);await load();}});});root.append(all,allHost);}
 if(!data.rows.length){const filtered=!!(sessFilter.member||sessFilter.status);root.append(emptyState(filtered?'No sessions match these filters.':'No sessions yet.',filtered?{label:'Show every session',run:()=>{sessFilter={};page=1;load();}}:null));}
 const wrap=el('div',undefined,'table-wrap'),t=el('table');const head=el('tr');for(const h of ['Reference','Account','Type','Status','Signed in','Expires','Last active',...(owner?['']:[])])head.append(el('th',h));const thead=el('thead');thead.append(head);t.append(thead);const body=el('tbody');
 for(const r of data.rows){const tr=el('tr');const who=el('button',r.user_id,'link');who.addEventListener('click',()=>openMember(r.user_id));const acc=el('td');acc.append(who);
  tr.append(el('td',r.reference),acc,el('td',r.type),el('td',r.status),el('td',date(r.signed_in_at)),el('td',date(r.expires_at)),el('td',date(r.account_last_active_at)));
  if(owner){const td=el('td');if(r._session_id&&r.status!=='Revoked'){const b=el('button','Revoke','danger-outline');b.type='button';b.addEventListener('click',()=>{b.disabled=true;reasonConfirm(td,{action:'session_revoke',question:'Sign out this session?',confirmLabel:'Revoke',danger:true,onClose:()=>{b.disabled=false;},run:async(reason)=>{await api('/api/sessions/revoke',{method:'POST',body:JSON.stringify({session_id:r._session_id,reason})});toast('Revoked');await load();}});});td.append(b);}tr.append(td);}
  body.append(tr);}
 t.append(body);wrap.append(t);root.append(wrap);
 $('pagination').hidden=!(data.has_more||page>1);$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;$('updated').textContent='Updated '+date(data.generated_at);}
let resetsMovedOnce=false;
function render(data){const root=$('report');root.replaceChildren();ruleLine();if(memberId&&data.account){renderMember(data);return;}   // a member opened from any page (Payments, Verification…)
 // bgv-results "Verification page": members, not operations (verification-admin.js).
 if(section==='marketing'&&data.cities&&window.renderMarketingPage){renderMarketingPage(data);$('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=!data.has_more&&page<=1;$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;return;}
 if(section==='checks'&&!checkFilter&&data.rows&&window.renderVerificationPage){renderVerificationPage(data,{resetsMoved:resetsMovedOnce});resetsMovedOnce=false;return;}
 if(section==='restaurants'&&window.renderRestaurantAdmin){renderRestaurantAdmin(data);return;}
 if(section==='rules'&&window.renderRulesPage){renderRulesPage(data);return;}   // quick-fixes item 15 (rules-admin.js)
 if(section==='signzy'){renderSignzy(data);return;}
 if(section==='payments'&&receiptId&&data.receipt_number){$('report').append(receiptBox(data));$('updated').textContent='Updated '+date(data.generated_at||Date.now()/1000);$('pagination').hidden=true;return;}
 if(section==='payments'){renderPayments(data);return;}
 if(section==='resets'){renderResets(data);return;}
 if(section==='waitlist'&&data.invites){renderWaitlist(data);return;}
 if(section==='guru'){renderGuru(data);return;}
 if(section==='providers'){(window.ProvidersAdmin?ProvidersAdmin.render:renderProviders)(data);return;}if(section==='audit'&&window.AuditAdmin&&!memberId&&!detailId){AuditAdmin.render(data);return;}
  if(section==='problems'&&data.admins){renderProblems(reportId?{...data,rows:data.rows.filter(r=>r.id===reportId)}:data);return;}
 if(memberId&&data.account){renderMember(data);return;}
 if(section==='sessions'&&data.statuses){renderSessions(data);return;}
 if(section==='activities'&&data.suggestions&&!data.suggestions.length){root.append(emptyState('No activity suggestions to review. Members\' own activities appear here when someone adds one that is not on the list yet.'));$('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=page<=1;$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=true;return;}   // adithya-merge: an empty later page keeps Previous
 if(data.markets)renderMarkets(data);   // markets-admin: City readiness table (static/markets-admin.js)
 if(data.suggestions){
   root.append(el('p','Map suggestions to a curated activity. Existing canonical answers win conflicts; previous answers are archived.'));
   for(const item of data.suggestions){const card=el('div',undefined,'card');card.append(el('h2',item.name),el('p',item.state));
     const choice=el('select');for(const name of data.activity_options){const option=el('option',name);option.value=name;choice.append(option);}
     const button=el('button','Approve mapping');button.addEventListener('click',async()=>{button.disabled=true;try{await api('/api/activities/review',{method:'POST',body:JSON.stringify({name:item.name,canonical:choice.value})});await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}});
     card.append(choice,button);root.append(card);
   }
 }
 for(const c of data.launch||[])if(NAV_COUNT_WORDS[c.section]&&c.value!==null&&c.value!==undefined)setNavCount(c.section,c.value);
 if(section==='overview'&&data.open_problems!==undefined&&data.open_problems!==null)setNavCount('problems',data.open_problems);
 if(data.launch){const cards=el('div',undefined,'cards launch-cards');for(const c of data.launch){const card=el('button',undefined,'card launch-card');card.type='button';card.append(el('span',c.label,'launch-label'),countUp(el('strong',undefined,'launch-value'),c.value));card.addEventListener('click',()=>select(c.section));cards.append(card);}root.append(el('h2','Launch'),cards);}
 if(data.metrics){const cards=el('div',undefined,'cards');for(const m of data.metrics){const clickable=m.filter&&canViewUsers&&Number(m.value)>0;const number=m.value===null||m.value===undefined?el(clickable?'button':'p','Not recorded','metric'):countUp(el(clickable?'button':'p',undefined,'metric'),m.value);if(number.tagName==='BUTTON'){number.type='button';number.setAttribute('aria-label','View '+m.label);number.addEventListener('click',()=>openCohort(m.filter,m.label));}cards.append(statCard(m.label,number,m.note));}root.append(cards);}
 if(section==='overview'&&!cohort&&!memberId&&!detailId){if(data.health)renderHealth(data.health);if(data.open_problems!==undefined&&data.open_problems!==null){const c=el('p',undefined,'result-count');const b=el('button',`Open problem reports: ${data.open_problems}`,'link');b.type='button';b.addEventListener('click',()=>{problemStatus='open';select('problems');});c.append(b);if(canOpenSection('problems'))$('report').append(c);}renderFunnelCard();}
  if(data.groups)table('Journey stages',data.groups);if(data.funnel)table('Recorded signup milestones',data.funnel);
if(data.account){table('Account',data.account);if(Array.isArray(data.account)&&data.account[0]&&data.account[0].user_id){const full=el('button','Full member page (sessions, verification, payments, reports)','quiet');const id=data.account[0].user_id;full.addEventListener('click',()=>openMember(id));$('report').append(full);}}if(data.account&&data.can_lock)lockControls(root,data.account[0]);if(data.lock_history&&data.lock_history.length)table('Lock history',data.lock_history);if(data.checks)table('Recent verification records',data.checks);
  if(data.rows){userTools();if(section==='users'&&!memberId&&!detailId)exportButton('users',{q:query,cohort,sort:userSort});if(section==='users'&&query&&!memberId&&!data.rows.length)searchEmpty();else table('',data.rows);}if(data.stuck_by_step)table('Where members are in verification',data.stuck_by_step);if(data.stuck)table('Members still verifying (blocked first)',data.stuck.map(m=>({user:m.user_id,step:m.step,state:m.state,blocked_by:m.blocker||'—',waiting_days:m.days??'—'})));if(data.stuck&&section==='checks'&&!checkFilter)bgvPicker(data.stuck);if(data.pauses)table('Active provider pauses',data.pauses);if(data.errors)table('Recent application errors',data.errors);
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
 for(const c of chips||[]){const chip=el('span',undefined,'health-chip is-'+c.tone);chip.setAttribute('role','listitem');chip.dataset.chip=c.key;if(c.level_label)chip.title=c.level_label;chip.append(icon(c.tone==='green'?'success':c.tone==='red'?'no':c.tone==='blue'&&ICON_PATHS.clock?'clock':'warning'),el('strong',c.label+':'),document.createTextNode(' '+c.text));strip.append(chip);}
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
  // bgv-results "Funnel fix": cumulative counts; drop-off as "1 left (20%)" ("—" when nobody left), conversion
  // from Signed up, the biggest drop marked, bars grow and numbers count up (reduced motion: at once).
  const top=Math.max(1,...f.steps.map(s=>s.count));const list=el('ol',undefined,'funnel');
  for(const s of f.steps){const li=el('li');li.dataset.step=s.key;const name=s.clickable&&canViewUsers&&s.count>=0?el('button',s.label,'step'):el('span',s.label,'step');
   if(name.tagName==='BUTTON'){name.type='button';name.setAttribute('aria-label',`${s.label}: open members stuck before this step`);name.addEventListener('click',()=>openCohort('stuck:'+s.key,'Stuck before '+s.label));}
   const bar=el('div',undefined,'bar');bar.setAttribute('role','img');bar.setAttribute('aria-label',`${s.label}: ${F.num(s.count)} (${F.pct(s.conversion_pct)} of sign-ups)`);const fill=el('span');fill.style.width=reduceMotion()?(100*s.count/top)+'%':'0%';bar.append(fill);if(!reduceMotion())requestAnimationFrame(()=>requestAnimationFrame(()=>{fill.style.width=(100*s.count/top)+'%';}));
   const n=el('span',undefined,'drop');n.append(countUp(el('strong'),s.count));const dropped=F.dropText(s);if(dropped)n.append(document.createTextNode(' · '+dropped));
   if(s.key==='chemistry'&&f.chemistry_unknown)n.append(document.createTextNode(` · ${F.num(f.chemistry_unknown)} unknown`));
   const conv=F.conversionText(s);if(conv&&s.key!=='signed_up')n.append(el('span',conv,'conversion'));if(s.biggest_drop){li.classList.add('is-biggest');n.append(el('span','Biggest drop','chip warn biggest-drop'));}
   li.append(name,bar,n);list.append(li);}
  body.append(list);if(f.rule)body.append(el('p',f.rule,'rule-line muted'));body.append(el('p',f.chemistry_note+(f.include_tests?'':` ${f.test_accounts_left_out} test account${f.test_accounts_left_out===1?'':'s'} left out.`),'muted'));}
 catch(error){retryLine(body,error,()=>loadFunnel(body));}}
// Avatar: owner and support can lift a member's 30-day wait once. The limit of new avatars does not change.
function avatarWait(id,a){if(!a)return;const card=el('section',undefined,'card');card.setAttribute('aria-labelledby','avatar-wait-title');const h=el('h2','Avatar');h.id='avatar-wait-title';
 card.append(h,el('p',`New avatars made: ${a.used} of ${a.max}.${a.next_at?` Next one available ${date(a.next_at)}.`:''}`));
 if(!a.can_release)card.append(el('p',a.why_not,'muted'));
 else{const holder=el('div');const b=el('button','Release 30-day wait','quiet');b.type='button';
  b.addEventListener('click',()=>{b.disabled=true;reasonConfirm(holder,{action:'avatar_release',question:`Let this member make a new avatar now? The limit of ${a.max} does not change, and the 30 days start again after the next one.`,confirmLabel:'Release wait',
   onClose:()=>{b.disabled=false;},run:async(reason)=>{await api('/api/members/avatar/release',{method:'POST',body:JSON.stringify({user_id:id,reason})});toast('Avatar wait released');await load();}});});
  card.append(el('p','Use this when the member asks support for a new avatar early.','muted'),b,holder);}
 $('report').append(card);}
// Fix 3: a payment stuck at "Confirming your payment". Owner and support clear it so the member can pay again;
// the server asks PayU first (a payment that went through is credited instead, never charged twice).
function stuckPayment(id,list){if(!Array.isArray(list)||!list.length)return;const card=el('section',undefined,'card');card.setAttribute('aria-labelledby','stuck-pay-title');const h=el('h2','Payment waiting to be confirmed');h.id='stuck-pay-title';card.append(h);
 for(const p of list)card.append(el('p',`${human(p.product)} · ${rupees(p.amount)} · started ${date(p.started_at)}${p.authorized?' · authorised at PayU (check the PayU dashboard; it cannot be cleared here)':''}`));
 if(list.every(p=>p.authorized)){$('report').append(card);return;}
 const holder=el('div');const b=el('button','Clear stuck payment','quiet');b.type='button';
 b.addEventListener('click',()=>{b.disabled=true;reasonConfirm(holder,{action:'payment_clear',question:'Clear this payment so the member can start a new one? We check with PayU first: if it went through, it is credited instead and nothing is charged again.',confirmLabel:'Clear payment',
  onClose:()=>{b.disabled=false;},run:async(reason)=>{const r=await api('/api/members/payment/clear',{method:'POST',body:JSON.stringify({user_id:id,reason})});toast(r.paid?'PayU confirmed the payment: the member is paid':'Payment cleared: the member can pay again');await load();}});});
 card.append(el('p','Use this when the member is stuck on "Confirming your payment" and cannot start a new one. Unconfirmed payments also clear by themselves after 5 minutes.','muted'),b,holder);$('report').append(card);}
// B + C. member timeline (paged) and internal notes on the member page.
function memberExtras(id){const root=$('report');
 const notesCard=el('section',undefined,'card notes-panel');notesCard.setAttribute('aria-labelledby','notes-title');const nh=el('h2','Internal notes (never shown to the member)');nh.id='notes-title';notesCard.append(nh);const notesBody=el('div');notesCard.append(notesBody);
 const tl=el('section',undefined,'card');tl.setAttribute('aria-labelledby','timeline-title');const th=el('h2','Timeline');th.id='timeline-title';tl.append(th);const tlBody=el('div');tl.append(tlBody);
 root.append(notesCard,tl);loadNotes(id,notesBody);loadTimeline(id,tlBody,1);}
async function loadTimeline(id,box,p){loading(box);
 try{const t=await api(`/api/members/${encodeURIComponent(id)}/timeline?page=${p}`);box.removeAttribute('aria-busy');box.replaceChildren();
  if(!t.events.length){box.append(emptyState('Nothing recorded yet.'));return;}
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
   const edit=el('button','Edit','quiet');edit.type='button';edit.addEventListener('click',()=>{const a2=el('textarea');a2.value=n.body;a2.maxLength=max;a2.setAttribute('aria-label','Edit note');const save=el('button','Save as new version','success');save.type='button';const cancel=el('button','Cancel','quiet');cancel.type='button';
    cancel.addEventListener('click',()=>loadNotes(id,box,data));save.addEventListener('click',async()=>{save.disabled=true;try{const r=await api('/api/members/notes',{method:'POST',body:JSON.stringify({user_id:id,body:a2.value,replaces:n.id})});toast('Note saved');loadNotes(id,box,{...data,notes:r.notes});}catch(error){save.disabled=false;fail(error);}});
    item.replaceChildren(a2,save,cancel);a2.focus();});actions.append(edit);
   if(data.can_delete){const del=el('button','Delete','danger-outline');del.type='button';del.addEventListener('click',async()=>{if(!confirm('Delete this note? It is hidden here and kept in the audit record.'))return;del.disabled=true;try{const r=await api('/api/members/notes/delete',{method:'POST',body:JSON.stringify({note_id:n.id})});toast('Note deleted');loadNotes(id,box,{...data,notes:r.notes});}catch(error){del.disabled=false;fail(error);}});actions.append(del);}
   item.append(actions);box.append(item);}}
 catch(error){retryLine(box,error,()=>loadNotes(id,box));}}
// D. problem reports with Open / In progress / Resolved, an assignee and an internal reply note.
let problemStatus='';
function renderProblems(data){const root=$('report');if(!problemStatus&&!reportId)setNavCount('problems',data.rows.filter(r=>(r.triage||'open')==='open').length);
 const form=el('form',undefined,'card filters filter-row');form.setAttribute('aria-label','Filter problem reports');const l=el('label',undefined,'filter-field');l.append(el('span','Status'));const sel=el('select');sel.name='problem_status';
 for(const [v,t] of [['','All'],['open','Open'],['in_progress','In progress'],['resolved','Resolved']]){const o=el('option',t);o.value=v;o.selected=v===problemStatus;sel.append(o);}l.append(sel);form.append(l);sel.addEventListener('change',()=>{problemStatus=sel.value;load();});root.append(form);
 root.append(el('p',`${data.rows.length} report${data.rows.length===1?'':'s'}`,'result-count'));if(!data.rows.length)root.append(emptyState('No problem reports match.',problemStatus?{label:'Show all reports',run:()=>{problemStatus='';load();}}:null));
 for(const r of data.rows){const card=el('section',undefined,'card triage-row');card.dataset.report=r.id;if(!reportId){const open=el('button','Open report','link open-report');open.type='button';open.addEventListener('click',()=>openReport(r.id));card.append(open);}card.append(el('h2',`${human(r.category)} · ${plain('status',r.triage)}`),el('p',`${r.member} · ${date(r.created_at)}${r.app_version?' · app '+r.app_version:''}${r.triaged_by?' · updated by '+r.triaged_by:''}`,'muted'));
  if(r.safety){card.append(el('p',`User safety · ${human(r.safety.action)} · ${r.safety.context}: ${r.safety.context_id}`),el('p',`Reporter: ${r.safety.reporter_user_id} · Reported member: ${r.safety.target_user_id}`,'muted'),el('p','Private allegation, not a verified finding. Review evidence and any booking/refund follow-up. Resolving this report does not remove a block.'));}
  if(r.message)card.append(el('p',r.message));
  const controls=el('div',undefined,'triage-controls');const st=el('label',undefined,'filter-field');st.append(el('span','Status'));const s=el('select');s.name='triage';for(const [v,t] of [['open','Open'],['in_progress','In progress'],['resolved','Resolved']]){const o=el('option',t);o.value=v;o.selected=v===r.triage;s.append(o);}st.append(s);
  const as=el('label',undefined,'filter-field');as.append(el('span','Assignee'));const a=el('select');a.name='assignee';for(const e of ['',...(data.admins||[])]){const o=el('option',e||'Nobody');o.value=e;o.selected=e===(r.assignee||'');a.append(o);}as.append(a);
  const nl=el('label',undefined,'filter-field');nl.append(el('span','Reply note (internal)'));const note=plainInput('reply_note','text');note.maxLength=1000;note.value=r.reply_note||'';nl.append(note);
  const save=el('button','Save','success');save.type='button';save.addEventListener('click',async()=>{save.disabled=true;try{await api('/api/problems/triage',{method:'POST',body:JSON.stringify({report_id:r.id,triage:s.value,assignee:a.value,reply_note:note.value})});toast('Saved');await load();}catch(error){save.disabled=false;fail(error);}});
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
function lockControls(root,account){const locked=!!account.locked;const box=el('div',undefined,'lock-controls');const note=el('p',locked?'Locked: this member cannot sign in.':'Locking signs this member out everywhere and blocks sign-in.');const button=el('button',locked?'Unlock member':'Lock member',locked?'quiet':'danger');button.type='button';button.addEventListener('click',()=>{button.disabled=true;reasonConfirm(box,{action:locked?'unlock':'lock',question:locked?'Unlock this member? They can sign in again.':'Lock this member? They are signed out everywhere and cannot sign in.',confirmLabel:locked?'Unlock member':'Lock member',danger:!locked,onClose:()=>{button.disabled=false;},run:async(reason)=>{await api(locked?'/api/members/unlock':'/api/members/lock',{method:'POST',body:JSON.stringify({user_id:account.user_id,reason})});await load();}});});box.append(note,button);root.append(box);}
async function detail(user_id){detailId=user_id;$('page-title').textContent='User support summary';await load();}
async function api(path,opts={}){const response=await fetch(path,{credentials:'same-origin',...opts,headers:{'Content-Type':'application/json',...(opts.method?{'X-CSRF-Token':csrf}:{}),...opts.headers}});let data;try{data=await response.json();}catch{data={error:'The dashboard service could not return this report.'};}if(!response.ok){if(response.status===401&&path!=='/api/login')showLogin(data.code==='session_expired'?'expired':true);const error=new Error(data.error||'Request failed.');error.status=response.status;error.code=data.code;throw error;}return data;}
// admin-fixes item 10 + dec3 item 3: a session that ends while the workspace is open (or one the server reports as
// timed out) says so on the sign-in page. The "Signed in as" line is cleared: it only ever shows /api/session.
const SESSION_ENDED='Session ended, please sign in again.';
function showLogin(reason=false){const wasOpen=!$('workspace').hidden;const say=reason==='expired'||(!!reason&&wasOpen);$('workspace').hidden=true;$('login').hidden=false;$('report').replaceChildren();csrf='';markTab(false);setMenu(false);
 $('admin-email').textContent='';$('admin-role').textContent='';const n=$('login-notice');n.hidden=!say;n.textContent=say?SESSION_ENDED:'';}
// dec3 item 3: the admin session belongs to the tab that signed in. A successful sign-in marks this tab in
// sessionStorage (kept across a refresh, gone when the tab closes). A page that finds a live server session but no
// mark (a new tab, or the tab was closed and opened again) signs that session out and shows the sign-in page.
// No sign-out runs while the page closes or refreshes: a refresh never signs out. The server also ends a session after 30
// minutes idle and 8 hours in all; its cookies end with the browser.
const TAB_KEY='dhashu-admin.tab';
function tabSignedIn(){try{return sessionStorage.getItem(TAB_KEY)==='1';}catch{return false;}}
function markTab(on){try{if(on)sessionStorage.setItem(TAB_KEY,'1');else sessionStorage.removeItem(TAB_KEY);}catch{}}
// dec3 (CI #96 flake): a different view (section, member, detail, receipt, check filter) never shows the
// previous view's tables while it loads: the report swaps to a skeleton at once. A refresh of the same
// view keeps its content (no flash). The skeleton is marked so a test can tell it from real content.
let shownView=null;
const viewKey=()=>JSON.stringify([section,memberId||null,detailId||null,receiptId&&section==='payments'?receiptId:null,checkFilter||null]);
function reportSkeleton(){const r=$('report');const sk=el('div',undefined,'report-skeleton');sk.dataset.skeleton='report';sk.setAttribute('aria-hidden','true');
 sk.append(el('div',undefined,'skeleton sk-title w40'));const cards=el('div',undefined,'sk-cards');for(let i=0;i<3;i++){const c=el('div',undefined,'sk-card');c.append(el('div',undefined,'skeleton w60'),el('div',undefined,'skeleton sk-big w40'));cards.append(c);}sk.append(cards);
 const lines=el('div',undefined,'sk-lines');for(const w of ['w100','w90','w96','w70'])lines.append(el('div',undefined,'skeleton '+w));sk.append(lines);r.replaceChildren(sk);$('pagination').hidden=true;}
async function load(){writeURL();const requestId=++serial;busy=true;$('refresh').disabled=true;$('report-error').hidden=true;$('report').setAttribute('aria-busy','true');
 const key=viewKey();if(key!==shownView){shownView=key;reportSkeleton();}
 try{const data=receiptId&&section==='payments'?await api('/api/payments/receipt/'+encodeURIComponent(receiptId)):memberId?await api('/api/members/'+encodeURIComponent(memberId)):detailId?await api('/api/user-summary',{method:'POST',body:JSON.stringify({user_id:detailId})}):checkFilter?await api('/api/check-records?'+new URLSearchParams({...checkFilter,page})):section==='payments'&&payMember?await api('/api/payments/search',{method:'POST',body:JSON.stringify({...payFilter,q:payMember})}):section==='users'&&query?await api('/api/search/users',{method:'POST',body:JSON.stringify({q:query,page,sort:userSort,filter:cohort})}):await api('/api/reports/'+section+'?page='+page+(cohort?'&filter='+encodeURIComponent(cohort):'')+(section==='payments'?'&'+new URLSearchParams(payFilter):'')+(section==='sessions'?'&'+new URLSearchParams(sessFilter):'')+(section==='users'&&userSort?'&sort='+userSort:'')+(section==='problems'&&problemStatus?'&status='+problemStatus:'')+(section==='checks'&&window.verificationErrorsAll?'&errors=all':'')+(section==='marketing'?'&'+new URLSearchParams({days:marketingFilter.days,...(marketingFilter.city?{city:marketingFilter.city}:{})}):''));if(requestId===serial)render(data);}
 catch(error){if(requestId===serial){$('report-error').textContent=error.message;$('report-error').hidden=false;$('report').replaceChildren();$('pagination').hidden=true;}}
 finally{if(requestId===serial){busy=false;$('refresh').disabled=false;$('report').setAttribute('aria-busy','false');renderBack();if(page<=1&&$('next').disabled)$('pagination').hidden=true;if(keepScroll!==null){const y=keepScroll;keepScroll=null;requestAnimationFrame(()=>scrollTo(0,y));}if(restoreScroll!==null){const y=restoreScroll;restoreScroll=null;requestAnimationFrame(()=>{scrollTo(0,y);const h=$('page-title');h.tabIndex=-1;h.focus({preventScroll:true});});}}}
}
// admin-fixes item 7: every view has its own address (?s=users&q=…&p=2 …): refresh keeps it, Back/Forward
// work and a copied link opens it after sign-in. Only this page's own query string is read: never a URL to
// leave to. Every value is length-limited here and checked again by the server.
function stateParams(){const o={};if(section!=='overview')o.s=section;if(query)o.q=query;if(page>1)o.p=String(page);if(userSort&&section==='users')o.sort=userSort;if(cohort){o.cohort=cohort;if(cohortLabel)o.cl=cohortLabel;}
 if(memberId)o.member=memberId;if(detailId)o.detail=detailId;if(receiptId&&section==='payments')o.receipt=receiptId;if(reportId&&section==='problems')o.report=reportId;if(checkFilter){o.op=checkFilter.operation;o.env=checkFilter.environment;o.st=checkFilter.state;}
 if(section==='payments')for(const k of ['status','product','mode','provider','from','to'])if(payFilter[k])o['p'+k]=payFilter[k];if(section==='sessions'){if(sessFilter.member)o.smember=sessFilter.member;if(sessFilter.status)o.sstatus=sessFilter.status;}if(section==='problems'&&problemStatus)o.pr=problemStatus;if(section==='waitlist'&&window.WaitlistAdmin)WaitlistAdmin.params(o);if(section==='audit'&&window.AuditAdmin)AuditAdmin.params(o);if(section==='checks'&&window.verificationErrorsAll)o.errs='all';if(section==='marketing'){if(marketingFilter.days!=='all')o.mdays=marketingFilter.days;if(marketingFilter.city)o.mcity=marketingFilter.city;}
 return new URLSearchParams(o).toString();}
function writeURL(){const qs=stateParams();const want=location.pathname+(qs?'?'+qs:'');if(want===location.pathname+location.search)return;
 if(popping){history.replaceState({...(history.state||{}),admin:1},'',want);return;}
 // Admin Back: the view being left keeps its scroll; the new entry remembers where it came from.
 const fromQs=location.search.replace(/^\?/,''),fromLabel=H.labelOf(new URLSearchParams(fromQs),labels);history.replaceState(H.withScroll(history.state,scrollY),'');history.pushState(H.entry(fromQs,fromLabel),'',want);}
function readURL(){const u=new URLSearchParams(location.search);if(window.AuditAdmin)AuditAdmin.fromURL();const cut=(k,n=128)=>(u.get(k)||'').slice(0,n);let s=u.get('s')||'overview';
 // Resets merged (owner, 2 Dec): an old ?s=resets address opens Verification & errors with a one-time note.
 if(s==='resets'){s='checks';resetsMovedOnce=true;history.replaceState(history.state,'',location.pathname+'?s=checks');}
 window.verificationErrorsAll=u.get('errs')==='all';marketingFilter={days:['7','30','90'].includes(u.get('mdays'))?u.get('mdays'):'all',city:(u.get('mcity')||'').slice(0,80)};
 section=allowedSections.includes(s)?s:(allowedSections.includes('overview')?'overview':allowedSections[0]);
 query=section==='users'?cut('q'):'';page=Math.max(1,Math.min(10000,parseInt(u.get('p'),10)||1));const sort=u.get('sort')||'';userSort=['active','oldest','account','created'].includes(sort)?sort:'';
 cohort=section==='users'?cut('cohort',100):'';cohortLabel=cohort?cut('cl',100):'';memberId=cut('member')||null;detailId=cut('detail')||null;receiptId=section==='payments'?cut('receipt',64)||null:null;reportId=section==='problems'?cut('report',64)||null:null;
 checkFilter=section==='checks'&&u.get('op')?{operation:cut('op',100),environment:cut('env',100),state:cut('st',100)}:null;
 payFilter={};for(const k of ['status','product','mode','provider','from','to'])if(u.get('p'+k))payFilter[k]=cut('p'+k,40);sessFilter={};if(u.get('smember'))sessFilter.member=cut('smember');if(u.get('sstatus'))sessFilter.status=cut('sstatus',40);problemStatus=['open','in_progress','resolved'].includes(u.get('pr'))?u.get('pr'):'';if(window.WaitlistAdmin)WaitlistAdmin.read(u);}
function currentParams(){return new URLSearchParams(stateParams());}
// Admin Back (owner, 2 Dec): one control above the title on every view that is not a sidebar page.
function renderBack(){const slot=$('back-slot');if(!slot)return;const params=currentParams(),plan=H.plan(history.state,params,labels);slot.replaceChildren();slot.hidden=!plan;document.body.classList.toggle('has-back',!!plan);if(!plan)return;
 const b=el('button',undefined,'back-control');b.type='button';b.id='back-control';b.append(icon('back'),el('span','Back to '+plan.label));b.setAttribute('aria-label','Back to '+plan.label);b.addEventListener('click',goBack);slot.append(b);
 const trail=H.crumbs(params,labels);if(trail.length>1){const c=el('p',undefined,'crumbs');c.setAttribute('aria-label','You are here');trail.forEach((t,i)=>{if(i)c.append(el('span','›','sep'));c.append(el('span',t,i===trail.length-1?'here':''));});slot.append(c);}}
// An open confirm or sheet closes first (Back and Escape); it never navigates in the same press.
function closeOpenConfirm(){const open=document.querySelector('#report .refund-confirm, #report .bgv-confirm, #report [data-confirm-open]');if(!open)return false;const cancel=[...open.querySelectorAll('button')].find(b=>/^cancel$/i.test(b.textContent.trim()));if(cancel)cancel.click();else open.remove();return true;}
let restoreScroll=null;
function goBack(){if(closeOpenConfirm())return;const plan=H.plan(history.state,currentParams(),labels);if(!plan)return;if(plan.mode==='history'){history.back();return;}
 const to=new URLSearchParams(plan.params);history.pushState(H.entry(undefined),'',location.pathname+'?'+to);readURL();applyChrome();restoreScroll=0;popping=true;load();popping=false;}
function applyChrome(){$('page-title').textContent=receiptId&&section==='payments'?'Receipt':reportId&&section==='problems'?'Problem report':memberId?'Member '+memberId:detailId?'User support summary':checkFilter?checkFilter.operation+' · '+checkFilter.state:cohortLabel||labels[section];
 $('search-area').hidden=section!=='users'||!!memberId||!!detailId;$('user-search').value=query;typedSearch=false;
 for(const b of document.querySelectorAll('#navigation button[data-section]')){const on=b.dataset.section===section;b.classList.toggle('active',on);if(on)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}renderBack();}
const compactQuery=matchMedia('(max-width:1023px)');
// dec3 item 4: below 1024 px the menu is an overlay drawer over a backdrop (tap outside or Esc closes it; focus
// moves into it). From 1024 px the sidebar can fold to an icon rail; the choice is kept in localStorage.
function setMenu(open){const side=$('sidebar');if(!side)return;open=!!open&&compactQuery.matches;const was=side.classList.contains('menu-open');side.classList.toggle('menu-open',open);$('menu-toggle').setAttribute('aria-expanded',String(open));document.body.classList.toggle('drawer-open',open);
 if(open&&!was){const first=$('navigation').querySelector('button[aria-current="page"]')||$('navigation').querySelector('button');requestAnimationFrame(()=>first?.focus({preventScroll:true}));}}
const RAIL_KEY='dhashu-admin.rail';
function setRail(on,save){document.body.classList.toggle('nav-rail',on);const b=$('rail-toggle');if(b){const t=on?'Expand sidebar':'Collapse sidebar';b.setAttribute('aria-label',t);b.title=t;}if(save){try{localStorage.setItem(RAIL_KEY,on?'1':'0');}catch{}}}
// Counts beside a menu item only from answers this page already loads (Overview launch cards, Signzy pauses,
// Problem reports); never an extra request. Zero shows nothing.
const NAV_COUNT_WORDS={problems:'open',signzy:'active'},navCounts={};
function setNavCount(name,value){const n=Number(value);navCounts[name]=Number.isFinite(n)&&n>0?Math.floor(n):0;paintBadge(name);}
function paintBadge(name){const b=document.querySelector(`#navigation button[data-section="${name}"]`);if(!b)return;const n=navCounts[name]||0;let badge=b.querySelector('.nav-badge');
 if(!n){badge?.remove();b.removeAttribute('aria-label');return;}if(!badge){badge=el('span',undefined,'nav-badge');badge.setAttribute('aria-hidden','true');b.append(badge);}
 badge.dataset.count=n>99?'99+':String(n);b.setAttribute('aria-label',`${labels[name]} (${F.num(n)} ${NAV_COUNT_WORDS[name]||'waiting'})`);}
function placeBack(){const slot=$('back-slot');if(!slot)return;const want=compactQuery.matches?$('menu-toggle'):$('page-title');if(compactQuery.matches){if(slot.previousElementSibling!==want)want.after(slot);}else if(slot.nextElementSibling!==want)want.before(slot);}
function syncNavMode(){placeBack();for(const s of document.querySelectorAll('.nav-group>summary')){if(compactQuery.matches)s.removeAttribute('tabindex');else s.tabIndex=-1;}if(!compactQuery.matches){for(const d of document.querySelectorAll('.nav-group'))d.open=true;setMenu(false);}}
function buildNav(){const nav=$('navigation');nav.replaceChildren();
 for(const [title,names] of GROUPS){const items=names.filter(n=>allowedSections.includes(n));if(!items.length)continue;const group=el('details',undefined,'nav-group');group.open=true;const sum=el('summary',title);
  sum.addEventListener('click',e=>{if(!compactQuery.matches)e.preventDefault();});group.append(sum);
  for(const name of items){const b=el('button');b.type='button';b.dataset.section=name;b.title=labels[name];b.append(icon(NAV_ICONS[name]||'todo'),el('span',labels[name],'nav-label'));b.addEventListener('click',()=>{select(name);setMenu(false);});group.append(b);}
  nav.append(group);}
 for(const name of Object.keys(navCounts))paintBadge(name);syncNavMode();}
async function openWorkspace(given){const identity=given||await api('/api/session');csrf=identity.csrf;canViewUsers=identity.sections.includes('users');adminEmail=String(identity.email||'').toLowerCase();if(identity.demo)document.querySelector('header .eyebrow').textContent='LOCAL PREVIEW · SAMPLE DATA';$('admin-email').textContent=identity.email;$('admin-email').title=identity.email||'';$('admin-role').textContent=identity.role;
 allowedSections=Object.keys(labels).filter(n=>identity.sections.includes(n));buildNav();readURL();$('login').hidden=true;$('workspace').hidden=false;applyChrome();popping=true;load();popping=false;}
function openCohort(filter,label){select('users',filter,label);}
function select(name,filter='',label=''){if(name!==section)lastInvite=null;cohort=filter;cohortLabel=label;checkFilter=null;detailId=null;memberId=null;receiptId=null;reportId=null;section=name;page=1;query='';if(name!=='payments')payFilter={};if(name!=='sessions')sessFilter={};applyChrome();load();}
// admin-fixes item 10 + dec3 (owner, 3 Dec): each problem in red under its own field (icon, announced, linked by
// aria-describedby), cleared as soon as that field is edited; sign-in problems in one line above the button.
// The page always shows its own wording, chosen by the answer's code, never a bare server or browser text.
const LOGIN_COPY={email_empty:'Enter your email.',email_format:'Enter a valid email, like you@dhashu.com.',password_empty:'Enter your password.',
 code_empty:'Enter the 6-digit code from your authenticator app.',code_format:'The code is 6 digits.',
 invalid_credentials:'Email, password or code is incorrect.',
 offline:"Can't reach the server. Check your connection and try again."};
const EMAIL_SHAPE=/^[^\s@]+@[^\s@]+\.[^\s@]+$/;
function fieldError(id,text){const p=$(id+'-error'),input=$(id);p.querySelector('span').textContent=text||'';p.hidden=!text;if(text)input.setAttribute('aria-invalid','true');else input.removeAttribute('aria-invalid');}
function loginProblems(){const email=$('email').value.trim(),password=$('password').value,code=$('code').value.trim();
 return {email:!email?LOGIN_COPY.email_empty:!EMAIL_SHAPE.test(email)?LOGIN_COPY.email_format:'',password:password?'':LOGIN_COPY.password_empty,
  code:!code?LOGIN_COPY.code_empty:/^\d{6}$/.test(code)?'':LOGIN_COPY.code_format};}
function loginMessage(error){
 if(error.status===429){const m=Math.max(1,Number(error.minutes)||15);return `Too many attempts. Try again in ${m} minute${m===1?'':'s'}.`;}
 if(error.status===401)return LOGIN_COPY.invalid_credentials;                 // one message: never which part was wrong
 return LOGIN_COPY.offline;}                                   // network down, server error or an unreadable answer
for(const id of ['email','password','code'])$(id).addEventListener('input',()=>{fieldError(id,'');$('login-error').textContent='';});
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.target.querySelector('.login-submit');if(b.disabled)return;
 $('login-error').textContent='';$('login-notice').hidden=true;
 const problems=loginProblems();for(const id of ['email','password','code'])fieldError(id,problems[id]);
 const first=['email','password','code'].find(id=>problems[id]);if(first){$(first).focus();return;}
 b.disabled=true;b.setAttribute('aria-busy','true');
 try{let data;
  try{const r=await fetch('/api/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:$('email').value.trim(),password:$('password').value,code:$('code').value.trim()})});
   try{data=await r.json();}catch{data={};}
   if(!r.ok){const err=new Error('login');err.status=r.status;err.code=data.code;err.minutes=data.retry_after_minutes;throw err;}}
  catch(error){if(!error.status)error.status=0;throw error;}
  $('password').value='';$('code').value='';markTab(true);await openWorkspace();}
 catch(error){$('login-error').textContent=loginMessage(error);$('code').value='';}finally{b.disabled=false;b.removeAttribute('aria-busy');}});
$('password-toggle').addEventListener('click',()=>{const t=$('password-toggle'),show=t.getAttribute('aria-pressed')!=='true';$('password').type=show?'text':'password';t.setAttribute('aria-pressed',String(show));t.setAttribute('aria-label',show?'Hide password':'Show password');$('password').focus();});
$('logout').addEventListener('click',async()=>{try{await api('/api/logout',{method:'POST',body:'{}'});serial++;markTab(false);showLogin();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;}});
let keepScroll=null;$('refresh').addEventListener('click',()=>{if(!busy){keepScroll=scrollY;load();}});function runSearch(){const v=$('user-search').value.trim().slice(0,128);if(v===query)return;query=v;detailId=null;memberId=null;page=1;$('page-title').textContent=cohortLabel||'Users';load();}
$('search-form').addEventListener('submit',e=>{e.preventDefault();clearTimeout(searchTimer);runSearch();});
let searchTimer=null;for(const kind of ['keydown','paste','drop'])$('user-search').addEventListener(kind,()=>{typedSearch=true;});
$('user-search').addEventListener('input',()=>{const box=$('user-search');if(!typedSearch&&adminEmail&&box.value.trim().toLowerCase()===adminEmail){box.value='';return;}clearTimeout(searchTimer);const v=box.value.trim();if(v.length===1)return;searchTimer=setTimeout(runSearch,350);});
$('menu-toggle').addEventListener('click',()=>setMenu(!$('sidebar').classList.contains('menu-open')));
$('nav-backdrop').addEventListener('click',()=>{setMenu(false);$('menu-toggle').focus();});
$('rail-toggle').addEventListener('click',()=>setRail(!document.body.classList.contains('nav-rail'),true));
try{setRail(localStorage.getItem(RAIL_KEY)==='1',false);}catch{setRail(false,false);}
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.querySelector('aside.menu-open')){setMenu(false);$('menu-toggle').focus();}});
compactQuery.addEventListener('change',syncNavMode);
for(const kind of ['keydown','paste','drop'])$('member-jump').addEventListener(kind,()=>{jumpTyped=true;});
$('member-jump').addEventListener('input',()=>{const box=$('member-jump');if(!jumpTyped&&adminEmail&&box.value.trim().toLowerCase()===adminEmail){box.value='';return;}clearTimeout(jumpTimer);jumpTimer=setTimeout(jumpSearch,300);});
$('member-jump').addEventListener('keydown',e=>{if(e.key==='Escape'){$('member-jump').value='';jumpList([]);}});
$('member-jump').addEventListener('blur',()=>setTimeout(()=>jumpList([]),150));
$('header-search').addEventListener('submit',async e=>{e.preventDefault();clearTimeout(jumpTimer);if(!jumpRows.length)await jumpSearch();if(jumpRows.length)jumpTo(jumpRows[0].user_id);});
document.addEventListener('keydown',e=>{if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey)return;const t=e.target;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT'||t.isContentEditable))return;if($('workspace').hidden)return;e.preventDefault();$('member-jump').focus();});
window.addEventListener('popstate',()=>{if($('workspace').hidden||!allowedSections.length)return;closeOpenConfirm();readURL();applyChrome();restoreScroll=H.scrollOf(history.state);popping=true;load();popping=false;});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&closeOpenConfirm()){e.preventDefault();return;}if(e.altKey&&e.key==='ArrowLeft'&&!/^(INPUT|TEXTAREA|SELECT)$/.test(e.target?.tagName||'')&&H.plan(history.state,currentParams(),labels)){e.preventDefault();goBack();}});$('clear-search').addEventListener('click',()=>select('users'));$('previous').addEventListener('click',()=>{if(page>1&&!busy){page--;load();}});$('next').addEventListener('click',()=>{if(!busy){page++;load();}});
async function start(){let identity;
 try{identity=await api('/api/session');}catch(error){if(error.status!==401)showLogin();return;}   // a 401 already showed the sign-in page
 if(!tabSignedIn()){csrf=identity.csrf||'';try{await api('/api/logout',{method:'POST',body:'{}'});}catch{}showLogin();return;}
 await openWorkspace(identity);}
start().catch(()=>showLogin());
// A page restored from the browser's back/forward cache asks the server again: the "Signed in as" line and the
// workspace are never shown from a stale copy (a 401 lands on the sign-in page with the message).
addEventListener('pageshow',e=>{if(!e.persisted||$('workspace').hidden)return;api('/api/session').then(id=>{$('admin-email').textContent=id.email;$('admin-role').textContent=id.role;}).catch(()=>{});});
