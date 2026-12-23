import {pageExplainer} from './explainers.js';
import * as verification from './screens/verification.js';
import * as reach from './screens/reach.js';
import * as vision from './signupVision.js';
import * as chemistry from './screens/chemistry.js';
import * as signupStats from './signupStats.js';
import * as payScreen from './screens/pay.js';
import {skeleton} from './ui/skeleton.js';
import {confirmAction, PRESETS} from './ui/confirmSheet.js';
import { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm } from './statsFields.js';
import { optionLabel } from './choiceLabels.js';   // next-fixes item 8
import {isCleared} from './cleared.js';

export const needsSignup = user => !!user && ['onboarding','dating'].includes(user.journey_state) && !isCleared(user);

export const SIGNUP_STEPS = ['Vision', 'Stats', 'Chemistry', 'Verification'];
// Fix 1: the line shown when Verification is opened before a step is saved (the server sends the same words).
export const UNFINISHED = ['Finish Vision — choose your plan and save it.', 'Finish Stats — save your details.', 'Finish Chemistry — pick at least 4 activities.'];

// signup-pay: every helper the screens embedded in sign-up read from their ctx. Sign-up's ctx
// must provide all of them (tests/signupCtx.test.js), so a missing helper is caught by a test,
// not by a member tapping a button that does nothing.
export const CTX_HELPERS = {
  mainOnly: ['openDatePrefs'], // REACH location editor is hidden during signup.
  verification: ['session', 'run', 'patch', 'data', 'busy', 'navigateTo', 'payments'],
  payCard: ['navigateTo', 'payments'],
  pay: ['session', 'run', 'data', 'patch', 'rerender', 'goBack', 'navigateTo', 'payments', 'params', 'navDepth'],
  payments: ['browser', 'apiOrigin', 'openPolicy', 'openLink', 'haptic', 'toast'],
  reach: ['session', 'run', 'safe', 'data', 'patch', 'navigateTo'],
  chemistry: ['session', 'run', 'safe', 'data', 'patch'],
  vision: ['data', 'run', 'patch'],
  stats: ['session', 'run', 'patch', 'data', 'safe', 'onSaved'],
};
// A pay result that ends the payment attempt: sign-up returns to its Verification step.
const PAY_RESULTS = ['paid', 'already_paid', 'failed', 'cancelled'];

// Signup presentation for authenticated onboarding accounts.
// Initial persistence still uses the existing protected profile APIs.
import * as signupDraft from './ui/signupDraft.js';

// dec3 phone fixes C3: the unsaved answers of a step, by field NAME (boxes by name + value).
export function snapshotDraft(inputs) {
  return inputs.filter((el) => el.name).map((el) => ({name: el.name, type: el.type, value: el.value, checked: !!el.checked}));
}
export function restoreDraft(inputs, draft) {
  const used = new Map();
  for (const el of inputs) {
    if (!el.name) continue;
    const same = draft.filter((d) => d.name === el.name);
    if (!same.length) continue;
    if (el.type === 'checkbox' || el.type === 'radio') { el.checked = same.some((d) => d.value === el.value && d.checked); continue; }
    const i = used.get(el.name) || 0; used.set(el.name, i + 1);
    if (same[i] && !el.readOnly && !el.disabled) el.value = same[i].value;
  }
}

export function createSignup({session, run, safe, finish, getBusy=()=>false, later=()=>{}, helpers=()=>({})}) {
  // Background checks switched off on the server: sign-up is Vision, Stats, Chemistry, then straight into the app.
  let checks = true;
  const steps = () => checks ? SIGNUP_STEPS : SIGNUP_STEPS.slice(0, 3);
  let step = 0, data = null, dirty = false, error = '', draft = [], goTurn = false;
  let visionDraft = null, modern=false, reachData=null, showingReach=false, pausedNote='', submitRetryAt=0;
  // signup-pay: the pay screen runs INSIDE sign-up (the member never sees Home or the tab bar).
  // reached = the furthest step opened, for the tappable progress numbers.
  let paying = null, lastPayState = '', reached = 0, stepNote = '';
  let revealContinue = false;   // dec3: set by a Chemistry save, used by the next settled render
  const STEP_KEYS = {vision: 0, stats: 1, chemistry: 2, verify: 3};
  const h = () => helpers() || {};
  const member = () => h().memberId?.() || 'member';   // bug-setup: drafts are per member
  const key = () => SIGNUP_STEPS[step].toLowerCase();
  const waitingForAvatar = () => step===3 && !data?.verification_paused && data?.avatar?.state!=='accepted';
  // Fix 1: Verification, its payment and DigiLocker open only once Vision, Stats and Chemistry are saved. Every
  // way in (the step numbers, "Go to identity & background checks", Continue, the pay screen, coming back from
  // PayU or DigiLocker) asks the server first and sends the member to the first unsaved step, with one clear line.
  // Offline, the server still refuses payment and DigiLocker, and the Verification screen shows the same line.
  async function unfinishedStep() {
    if (!checks) return null;
    let st;
    try { st = await session.get('/api/v1/signup/state/lite'); }
    catch (e) { if (e?.status === 401) throw e; return null; }
    if (!st?.modern || st.submitted) return null;
    if (st.unfinished && Number.isInteger(st.unfinished.step)) return st.unfinished;
    return Number.isInteger(st.next_step) && st.next_step < 3 ? {step: st.next_step, message: UNFINISHED[st.next_step]} : null;
  }
  async function sendBack(missing) {
    paying = null; showingReach = false;
    const previous = step; step = missing.step; reached = missing.step;
    try { await load(); } catch (e) { step = previous; throw e; }
    stepNote = missing.message || UNFINISHED[missing.step] || 'Finish this step first.';
    h().rerender?.();
  }
  // Resolves false when the member was sent to an unfinished step instead.
  async function openStep(target, params) {
    paying = null; showingReach = false; stepNote = '';
    if (target === 3) { const missing = await unfinishedStep(); if (missing) { await sendBack(missing); return false; } }
    const previous = step; step = target;
    try { await load(params); } catch (e) { step = previous; throw e; }
    return true;
  }
  // navigateTo/goBack as the embedded screens expect them, scoped to sign-up: 'pay' opens the pay
  // screen here; 'verify' and every pay Continue/Back return to step 4, never to Home.
  function navigateTo(key, params) {
    return run(async () => {
      if (key === 'pay') { const missing = await unfinishedStep(); if (missing) { await sendBack(missing); return; } paying = {params: {...(params || {}), returnTo: 'verify'}, data: await payScreen.load(session, params || {})}; stepNote = ''; return; }
      if (key in STEP_KEYS) { await openStep(Math.min(STEP_KEYS[key], steps().length - 1)); return; }
      if (key === 'payments') { h().notice?.('Your receipt is saved. You can see it in Settings › Payments once sign-up is finished.'); return; }
      if (paying) { await openStep(3); return; }
      throw new Error('Finish creating your profile first. This opens after sign-up.');
    });
  }
  const goBack = () => run(async () => { await openStep(3); });
  // The checkout finished (return link, browser closed, or already paid): back to step 4 with the
  // server's result shown there. A failed or cancelled try keeps its status on the pay card.
  const withPay = d => (d?.payment && ['failed', 'cancelled'].includes(lastPayState) && !d.payment.can_begin && [undefined, 'not_paid'].includes(d.payment.state)) ? {...d, payment: {...d.payment, state: lastPayState}} : d;
  async function exitPay(state) {
    paying = null; lastPayState = state; stepNote = '';
    const missing = await unfinishedStep();
    if (missing) {
      await sendBack(missing);
      if (state === 'paid' || state === 'already_paid') h().notice?.('Payment confirmed');
      return;
    }
    step = 3; reached = Math.max(reached, 3);
    try { data = withPay(await verification.load(session)); } catch (e) { if (e?.status === 401) throw e; error = 'Could not refresh your verification. Pull down to try again.'; }
    if (state === 'paid' || state === 'already_paid') h().notice?.('Payment confirmed'); else h().rerender?.();
  }
  function payCtx() {
    const x = h();
    return {session, run, safe, busy: getBusy(), data: paying.data, params: paying.params, navDepth: 2, rerender: x.rerender, goBack, navigateTo,
      payments: x.payments, celebrate: x.celebrate, platform: x.platform,
      patch(next) {
        if (!paying) return;
        const was = paying.data?.state;
        paying.data = next;
        if (PAY_RESULTS.includes(next.state) && (['checkout', 'pending'].includes(was) || next.state === 'already_paid')) exitPay(next.state).catch(() => {});
      }};
  }
  // signup-pay (owner, 1 Dec): Verification opens at once. While the member is on Chemistry its
  // data is fetched in the background (one summary request); step 4 then shows it immediately and
  // the usual status poller refreshes it. Without a fresh copy, the Verification skeleton shows
  // at once (the one-loader rule: a skeleton, no second spinner).
  let prefetched = null;
  const PREFETCH_MS = 60000;
  function prefetchVerification() {
    if (prefetched && Date.now() - prefetched.at < PREFETCH_MS) return;
    const at = Date.now();
    prefetched = {at, promise: verification.load(session).then(d => (prefetched?.at === at ? (prefetched.data = d) : d)).catch(() => { if (prefetched?.at === at) prefetched = null; return null; })};
  }
  async function load(params) {
    reached = Math.max(reached, step);
    if (step === 3 && !params?.digilockerReturn) {
      const copy = prefetched && Date.now() - prefetched.at < PREFETCH_MS ? prefetched : null;
      prefetched = null;
      if (copy?.data) { data = withPay(copy.data); dirty = false; error = ''; draft = []; return; }
      if (copy) { const got = await copy.promise; if (got) { data = withPay(got); dirty = false; error = ''; draft = []; return; } }
      data = null; h().rerender?.();                                   // skeleton now, data next
    }
    data = step===3 ? withPay(await verification.load(session, params)) : step===1&&modern?{...await session.get('/api/v1/signup/state/lite'),options:await session.catalog('signup-options')}:await session.get(`/api/v1/profile/${key()}`);
    if(step===0){
      if(modern&&!visionDraft&&data.schema_version===2&&Array.isArray(data.goals)&&data.goals.length)visionDraft=vision.savedDraft(data);
      data={...data,_signupVision:visionDraft||vision.empty()};
    }
    dirty = false; error = ''; draft = [];
    if(step===0&&!visionDraft){const kept=signupDraft.load(member(),0);if(kept?.vision){visionDraft=kept.vision;data={...data,_signupVision:kept.vision};dirty=true;stepNote='Restored the answers you had not saved yet.';}}
    if (step === 2 && checks) prefetchVerification();                           // the step before Verification
  }
  function ctx() {
    const x = h();
    return {session, run, safe, data, busy:getBusy(), onboarding:true, onSaved: async()=>{signupDraft.clear(member(),1);step=2;await load();},
      navigateTo, goBack, payments: x.payments, celebrate: x.celebrate, platform: x.platform, rerender: x.rerender,
      params: {}, navDepth: 1, refreshJourney: async () => {}, patch(next) {
      data = next;
      if(step===0&&next._signupVision){visionDraft=next._signupVision;dirty=!!next._signupDirty;draft=[];if(dirty)signupDraft.save(member(),0,{vision:visionDraft});}
      if(step===2){dirty=!next._saved;draft=[];if(next._saved)revealContinue=true;}   // dec3: after Save, show the way on
      if (next._saved) { dirty = false; error = ''; draft = []; signupDraft.clear(member(), step); }
    }};
  }
  // signup-pay owner request: the progress numbers are buttons. A reached step opens with its
  // saved answers; the current one is marked (aria-current) and does nothing; a step not reached
  // yet is locked (aria-disabled) and says "Finish this step first".
  function header() {
    const at = paying ? 3 : step;
    const item = (label, i) => {
      const current = i === at, locked = i > reached;
      const state = current ? 'Current step' : locked ? 'Locked. Finish this step first' : i < step ? 'Done, open to review' : 'Open';
      return `<li class="${i<at?'is-complete':''}${locked?' is-locked':''}"><button type="button" class="signup-step-btn" data-signup-go="${i}" ${current?'aria-current="step"':''} ${locked?'aria-disabled="true"':''} aria-label="Step ${i+1}, ${label}. ${state}"><span class="signup-step-number">${i<at?'<i class="icon-slot" data-icon="check" aria-hidden="true"></i>':i+1}</span><span>${label}</span></button></li>`;
    };
    return `<section class="card signup-intro" data-signup-step="${at}"><span class="eyebrow">CREATE YOUR PROFILE</span>
        <h2>Step ${at + 1} of ${steps().length} · ${SIGNUP_STEPS[at]}</h2>
        ${at===1||at===3?'':`<p>Choose what matters to you, then complete your details${checks?' and verification':''}.</p>`}
        <div class="signup-meter" role="progressbar" aria-label="Profile setup progress" aria-valuemin="1" aria-valuemax="${steps().length}" aria-valuenow="${at + 1}" aria-valuetext="Step ${at + 1} of ${steps().length}, ${SIGNUP_STEPS[at]}"><span class="w${at}"></span></div>
        <ol class="signup-progress${checks?'':' is-three'}">${steps().map(item).join('')}</ol>
        <p class="hint signup-step-note" role="status" aria-live="polite">${stepNote?safe(stepNote):''}</p></section>`;
  }
  async function goToStep(target, root) {
    const at = paying ? 3 : step;
    if (target === at && !paying) return;
    if (target > reached) { stepNote = 'Finish this step first.'; h().rerender?.(); root?.querySelector?.(`[data-signup-go="${target}"]`)?.focus?.(); return; }
    if (dirty && !(await confirmAction(PRESETS.discard))) return;
    dirty = false; draft = [];
    run(async () => { await openStep(target); });
  }
  return {
    goToStep, reachedStep: () => reached,
    // ui-ux 5: hardware back on signup steps (0 = first step, nothing to go back to).
    currentStep() { return showingReach ? 1 : paying ? 3 : step; },
    ctx, payCtx: () => paying ? payCtx() : null, isPaying: () => !!paying,
    // dhashu://pay/return during sign-up: read the result from the server (the link proves nothing).
    async onPayReturn() {
      if (paying) {
        const was = paying.data?.state;
        const next = await payScreen.load(session, paying.params);
        if (was === 'checkout' && next.state === 'not_paid') next.state = 'cancelled';
        if (PAY_RESULTS.includes(next.state)) { await exitPay(next.state); return; }
        paying.data = next; return;
      }
      if (step === 3) data = withPay(await verification.load(session));
    },
    // dhashu://verify/digilocker during sign-up: stay in sign-up on step 4 and fetch the result.
    async onDigilockerReturn(params = {digilockerReturn: true}) { await openStep(3, params); },   // bgv-results 6c: DigiLocker or live face
    async begin() { showingReach=false;reachData=null;step=0;data=null;visionDraft=null;paying=null;reached=0;stepNote='';lastPayState='';const status=await session.get('/api/v1/signup/state/lite');modern=!!status.modern;checks=status.verification_required!==false;if(modern)step=Math.min(status.next_step,steps().length-1);await load(); },
    // speed-verify Part B: the automatic signup -> Home handoff. On the Verification step the
    // poller asks the server (which re-checks every requirement itself) whether the member is
    // admitted. Once identity is confirmed it submits the signup the member already filled in,
    // exactly as "Check approval and continue" does; nothing is decided on the device.
    async handoff(now = Date.now()) {
      if(showingReach||step!==3)return 'stay';
      if(this.holdHome())return 'stay';   // dec3 (P0): never leave while the avatar (or face / DigiLocker) is still running
      const st=await session.get('/api/v1/signup/state/lite');
      if(st.admitted)return 'home';
      if(!st.verification_paused&&st.modern&&st.next_step>=3&&st.identity_confirmed&&!st.submitted&&now>=submitRetryAt){
        submitRetryAt=now+60000;   // a refused submit (e.g. payment not confirmed yet) is retried once a minute at most
        try{const after=await session.post('/api/v1/signup/complete',{});if(after?.admitted)return 'home';}catch(error){if(error?.status===401)throw error;}
      }
      return 'stay';
    },
    // dec3 (P0): true while the member is still part of a running step on Verification (see verification.holdsHome).
    holdHome() { return !showingReach && !paying && step === 3 && verification.holdsHome(data); },
    async refreshStatus() {
      if(showingReach||step!==3||!verification.canAutoRefresh(data)||document.activeElement?.closest?.('form')||document.querySelector('#avatar-consent:checked'))return false;
      const folds=[...document.querySelectorAll('.verification-fold[open]')].map(e=>e.id);
      try{const next=await verification.load(session);
      if(showingReach||step!==3||!verification.canAutoRefresh(data))return false;
      if(!data.digilocker?.session?.identity&&next.digilocker?.session?.identity&&next.avatar?.can_capture&&!folds.includes('verification-avatar'))folds.push('verification-avatar');
      data={...next,_verificationFolds:folds};return true;}catch(error){if(error?.status===401)throw error;data={...data,_statusError:'Status updates paused. Check your connection.'};return step===3;}
    },
    render() {
      if(paying)return `${header()}<button id="signup-pay-back" class="secondary" type="button"><i class="icon-slot" data-icon="back" aria-hidden="true"></i> Back to verification</button>${payScreen.render({data:paying.data,safe,busy:getBusy()})}`;
      // dec3 phone fixes F (owner, 3 Dec): the bare "Continue setup" button gave no idea where it went. One next-step
      // card: what Continue does, then the charcoal button that names the destination (the sign-up step the member
      // opened REACH from; their saved answers are there).
      if(showingReach)return `<section class="card next-step-card" aria-labelledby="reach-next-title"><p class="eyebrow">Next step</p>
        <h2 id="reach-next-title">${safe(SIGNUP_STEPS[step])}</h2>
        <p class="next-step-text">Continue takes you back to your ${safe(SIGNUP_STEPS[step])} step, where you left off. Your saved answers are kept. REACH stays here to explore again any time.</p>
        <button id="signup-reach-back" class="primary" type="button">Continue to ${safe(SIGNUP_STEPS[step])} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button></section>${reach.render({data:reachData,safe,onboarding:true,signupStep:step})}`;
      const body = !data ? (step === 3 ? skeleton('verify') : step === 2 ? skeleton('chemistry') : '<p>Loading your profile…</p>')
        : step === 0 ? vision.render(ctx())
        : step === 2 ? chemistry.render(ctx())
        : step === 3 ? verification.render(ctx())
        : modern ? signupStats.render(ctx())
        : `<section class="card"><h1>Your Stats</h1><p>Tell us about yourself. Save your details to continue.</p>
          ${editableFieldsForm(data, safe, 'signup-stats')}
          ${(data.rows || []).filter(r=>!r.editable).map(r=>`<p class="hint">${safe(r.key.replaceAll('_',' '))}: ${safe(optionLabel(r.key,r.value))} · locked by your current journey</p>`).join('')}
          </section>`;   // bug-reach: "Saved." and errors show by the Save button (editableFieldsForm)
      return `${header()}
        ${step===0||step===1?pageExplainer(step===0?'vision':'stats',safe):''}
        ${body}${error ? `<p class="warn" role="alert">${safe(error)}</p>` : ''}
        <div class="signup-actions${step===3?' verification-actions':''}">
          ${step>1?'<button id="signup-reach" type="button" class="secondary">Explore REACH</button>':''}
          ${step ? '<button id="signup-back" class="secondary" type="button">Previous step</button>' : ''}
          ${waitingForAvatar()||(step===1&&modern)||(step===3&&data?.verification_paused&&data.signup_submitted)?'':`<button id="signup-next" class="primary" type="button">${step===3?(data?.verification_paused?'Submit profile':verification.settledVerified(data)?'Go to Home':'Check approval and continue'):step===steps().length-1?'Finish and open DhaShu':'Continue to '+SIGNUP_STEPS[step+1]}</button>`}
          ${!checks?'':step<3?'<button id="signup-verification" class="secondary" type="button">Go to identity &amp; background checks</button>':''}
          ${step>0&&step<3?'<button id="signup-reload" class="text-button" type="button">Discard unsaved edits and reload this step</button>':''}
          <button id="signup-later" class="text-button" type="button">Save and continue later</button>
        </div>`;
    },
    bind(root) {
      // dec3 (Chemistry): after Save the page moves to "Continue to Verification" and highlights it once.
      const next = root.querySelector('#signup-next');
      if (revealContinue && next && !getBusy() && step === 2) {
        revealContinue = false;
        const still = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
        next.classList.add('is-next-highlight');
        globalThis.requestAnimationFrame?.(() => next.scrollIntoView?.({behavior: still ? 'auto' : 'smooth', block: 'center'}));
      }
      root.querySelectorAll('[data-signup-go]').forEach(b=>b.addEventListener('click',()=>goToStep(Number(b.dataset.signupGo),root)));
      if(paying){
        payScreen.bind(root,payCtx());
        root.querySelector('#signup-pay-back')?.addEventListener('click',goBack);
        return;
      }
      if(showingReach){
        // REACH inside sign-up: its "Finish verification"/"Complete profile" fixes open the sign-up step.
        reach.bind(root,{session,run,safe,data:reachData,onboarding:true,navigateTo,patch:next=>{reachData=next;}});
        root.querySelector('#signup-reach-back')?.addEventListener('click',()=>run(async()=>{showingReach=false;}));
        return;
      }
      root.querySelector('#signup-reach')?.addEventListener('click',()=>run(async()=>{
        if(dirty){error='Save your edits before opening REACH.';return;}
        reachData=await session.get('/api/v1/reach');if(reachData.discovery?.prepare_request)reachData={...reachData,discovery:await session.post('/api/v1/discovery/prepare',{})};showingReach=true;
      }));
      const inputs = ()=>[...root.querySelectorAll('form input, form select, form textarea')];
      // dec3 phone fixes C3 (owner, 3 Dec): "Previous step" > Save showed "Choose listed budget options;
      // religion and ethnicity allow up to two". Root cause: unsaved answers were put back after a re-render
      // BY POSITION (the n-th input got the n-th saved value), and a checkbox's VALUE was overwritten too.
      // The neighbourhood list is rebuilt for the city on the form, so its length differs between renders;
      // every later input shifted, budget boxes took other fields' values and religion boxes got extra ticks.
      // Now answers are captured and put back BY NAME (boxes by name + value; a box's value is never changed).
      if (dirty && draft.length) restoreDraft(inputs(), draft);
      // bug-setup: unsaved answers also go to a device-only draft, so an app close, a crash or a
      // network drop never loses them; they come back on this step and leave when it saves.
      const draftForm = ()=>root.querySelector('form:not(#digilocker-start):not(#digilocker-complete):not(#signup-vision-form)');
      if ((step===1||step===2) && !dirty && draftForm()) {
        const kept = signupDraft.load(member(), step);
        if (kept && signupDraft.apply(draftForm(), kept)) {
          dirty = true;
          draft = snapshotDraft(inputs());
          draftForm().insertAdjacentHTML('afterbegin', '<p class="hint draft-note" role="status">Restored the answers you had not saved yet.</p>');
          draftForm().dispatchEvent(new Event('change', {bubbles: true}));
        }
      }
      const remember = ()=>{
        dirty = true;
        draft = snapshotDraft(inputs());
        if (draftForm()) signupDraft.save(member(), step, signupDraft.capture(draftForm()));
      };
      if(step===1||step===2)root.querySelectorAll('form:not(#digilocker-start):not(#digilocker-complete):not(#signup-vision-form)').forEach(form=>{
        form.addEventListener('input', remember);
        form.addEventListener('change', remember);
      });
      if (step === 0) {
        vision.bind(root, ctx());
      }
      if(step===1&&modern){signupStats.bind(root,ctx());if(dirty&&draft.length){restoreDraft(inputs(),draft);signupStats.refresh?.(root);}}   // C3: the meet list was rebuilt
      if (step === 2) chemistry.bind(root, ctx());
      if (step === 3) verification.bind(root, ctx());
      if (step === 3 && goTurn && data) { goTurn = false; verification.goToTurn(root, ctx().data); }   // dec3 phone fixes C
      bindStatsForm(root.querySelector('#signup-stats'));   // dec3 phone fixes D: chips, steppers, never married, counts
      root.querySelector('#signup-stats')?.addEventListener('submit', e=>{
        e.preventDefault();
        const form = e.target;
        run(async()=>{
          const {fields, errors, entered} = changedFields(form, data);
          if (errors) { data = {...withSubmittedValues(data, entered), _fieldErrors: errors, _saved:false}; return; }
          try {
            if (Object.keys(fields).length) await session.patch('/api/v1/profile/stats', {fields});
            const confirmed = await session.get('/api/v1/profile/stats');
            const values = Object.fromEntries(confirmed.rows.map(r=>[r.key,r.value]));
            if (!Object.keys(fields).every(k=>fieldsEqual(values[k],fields[k]))) throw new Error('Could not confirm your saved values. Reload and check.');
            data = {...confirmed, _saved:true}; dirty = false; error = ''; draft = []; signupDraft.clear(member(), step);
          } catch (e) {
            const parsed = fieldErrorsFromServer(e.message, data);
            data = {...withSubmittedValues(data, entered), _saved:false, _fieldErrors:parsed.byField, _error:parsed.general || e.message};
          }
        });
      });
      async function move(delta) {
        if (delta>0 && waitingForAvatar()) return;
        if(step===0&&delta===1){
          try{await vision.save(session,data);dirty=false;draft=[];error='';signupDraft.clear(member(),0);}
          catch(e){data={...data,_error:e.message};return;}
        }
        if (dirty) { error = 'Save your edits before continuing, or discard them using the link below.'; return; }
        if (step + delta === 4 && data?.verification_paused) {
          const saved = await session.post('/api/v1/signup/complete', {});
          data = {...data, signup_submitted: saved.submitted};
          return;
        }
        if (step + delta === steps().length) {
          // Checks off: submitting the profile is the last step. The server refuses it while anything is missing.
          if (!checks && modern) await session.post('/api/v1/signup/complete', {});
          await finish(); return;
        }
        if (step + delta === 3) { await openStep(3); return; }   // Fix 1: Verification only after the three steps are saved
        const previous = step;
        step += delta;
        try { await load(); } catch (e) { step = previous; throw e; }
      }
      // dec3 phone fixes C (owner, 3 Dec): "Go to identity & background checks" looked dead. Root cause: with any unsaved
      // answer (including answers restored from the phone's draft, which mark the step edited on render) it only set an
      // error line at the bottom of the screen, out of view, and stayed. Now it asks once (the edits stay on this phone
      // and come back), then opens Verification at the step that is the member's turn.
      root.querySelector('#signup-verification')?.addEventListener('click', async ()=>{
        if(dirty&&step!==0&&!(await confirmAction({title:'Open verification now?',body:'Edits on this step that you have not saved stay on this phone and come back when you return here.',confirm:'Open verification',cancel:'Keep editing'})))return;
        run(async()=>{
          dirty=false;draft=[];error='';
          if(await openStep(3))goTurn=true;   // Fix 1: or the first unsaved step, with its line
        });
      });
      root.querySelector('#signup-next')?.addEventListener('click', ()=>run(()=>move(1)));
      root.querySelector('#signup-back')?.addEventListener('click', ()=>run(()=>move(-1)));
      // dead-button audit: with nothing to discard the reload looked like nothing happened; say so.
      // CI (3 Dec): "Discard" must drop the in-memory draft too. Since C3 restores drafts by field name, a kept draft
      // brought the discarded value (age 200) straight back after the reload.
      root.querySelector('#signup-reload')?.addEventListener('click', ()=>run(async()=>{signupDraft.clear(member(),step);if(step===0)visionDraft=null;draft=[];dirty=false;error='';await load();stepNote='Reloaded your saved answers.';}));
      // ui-ux 3: "Save and continue later". Vision is saved here; Stats and Chemistry are
      // saved by their own Save buttons (unsaved typing is never silently dropped: the
      // member is asked first). The server remembers the step (signup/state next_step),
      // so the next sign-in opens this same step.
      root.querySelector('#signup-later')?.addEventListener('click', async ()=>{
        if(step!==0&&dirty&&!(await confirmAction({title:'Leave with unsaved edits?',body:'Your saved answers are kept. Edits on this step that you have not saved yet stay on this phone and come back when you return here.',confirm:'Leave for now',cancel:'Keep editing'})))return;
        run(async()=>{
          // Vision: save a chosen plan; with nothing chosen yet there is nothing to keep.
          if(step===0&&data?._signupVision?.plan){
            try{await vision.save(session,data);}
            catch(e){data={...data,_error:e.message};return;}
          }
          dirty=false;draft=[];error='';
          await later(SIGNUP_STEPS[step]);
        });
      });
    },
  };
}
