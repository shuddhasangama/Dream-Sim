import {safetyForScreen, bindSafety, closeSafety} from './memberSafety.js';
import {formatWeek} from './dates.js';   // quick-fixes item 11: real dates, never "Week N"
import {normalizePhone, countryOptions} from './phoneCountry.js';
import { Capacitor, CapacitorHttp, registerPlugin } from '@capacitor/core';
import { Session, classify } from './session.js';
import { previewTransport } from './preview.js';
import { resolveApiConfig } from './apiConfig.js';
import { sameOriginTransport } from './localTransport.js';
import { startMonitoring, breadcrumb, markStep, clearStep, takeUnfinishedStep } from './monitoring.js';
import { supportLine } from './config.js';
import { installHeightSync } from './heightUnits.js';
import * as datePrefs from './datePreferences.js';
import {captureControls, restoreControls} from './ui/keepControls.js';
import {bindExplainers} from './ui/explainer.js';   // dec3 item 1a: How it works dropdowns   // dec3: busy frames keep the member's ticks
import {bindOneOpen} from './ui/oneOpen.js';
import {policyLinks, bindPolicyLinks} from './ui/policyLinks.js';   // dec3 phone fixes I4: Privacy / Terms on sign-up   // dec3 phone fixes E1: one dropdown open at a time, on every page
import {visiblePlan} from './screens/suggestions.js';
import {forgetChoice} from './screens/guruSharing.js';
import { createNav, primaryTabs, secondaryTabs, labelFor, wireKeyboardScroll, PRIMARY_TAB_KEYS } from './nav.js';
import * as homeScreen from './screens/home.js';
import * as boundariesScreen from './screens/boundaries.js';
import * as reachScreen from './screens/reach.js';
import * as weekScreen from './screens/week.js';
import * as calendarScreen from './screens/calendar.js';
import * as alignScreen from './screens/align.js';
import * as planScreen from './screens/plan.js';
import * as ceremonyScreen from './screens/ceremony.js';
import * as identityScreen from './screens/identity.js';
import * as avatarScreen from './screens/avatar.js';
import * as verificationScreen from './screens/verification.js';
import * as debriefScreen from './screens/debrief.js';
import * as gateScreen from './screens/gate.js';
import * as afterDateScreen from './screens/afterDate.js';
import * as guruScreen from './screens/guruGuide.js';
import './guruGuide.css';
import * as visionScreen from './screens/vision.js';
import * as chemistryScreen from './screens/chemistry.js';
import * as relationshipScreen from './screens/relationship.js';
import * as roadScreen from './screens/road.js';
import { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm } from './statsFields.js';
import { createSignup, needsSignup } from './signup.js';
import { howItWorks, bindHowItWorks, timetable } from './howItWorks.js';
import { renderRehearsal, progressKey } from './rehearsal.js';
import './style.css';
import './bone.css';
import './brand-review.css';
import './ui.css';
import './verify.css';   // bgv-results 6b: Verification flow
import './dec3.css';     // dec3 batch: Home rings, chips, buttons, How it works, video, motion (loaded last)
import './home.css';     // dec3 phone fixes K: Home "design A, progress rings" (overrides dec3.css's Home rules)
import './forms.css';
import {renderSplash, renderBootOffline, bootView, hideNativeSplash} from './ui/splash.js';
import * as welcome from './ui/welcome.js';
import {createToast} from './ui/toast.js';
import {confirmAction, confirmOpen, closeConfirm, PRESETS} from './ui/confirmSheet.js';
import * as success from './ui/success.js';
import {syncChoices, bindChoices} from './ui/choices.js';   // signup-pay: one selected state for every choice row
import {hydrateIcons, icon} from './icons.js';                     // owner rule: one hand-drawn SVG icon set
import * as push from './push.js';                            // push batch: Firebase Cloud Messaging (Android first)
import * as signupDraft from './ui/signupDraft.js';           // bug-setup: device-only sign-up drafts
import {createHaptics, forOutcome} from './ui/haptics.js';
import {decideBack} from './ui/back.js';
import * as deepLinks from './ui/deepLinks.js';
import {createLastGood, isOfflineError, renderBanner as offlineBanner, makeReadOnly} from './ui/offline.js';
import * as swr from './ui/swr.js';
import {wireGestures, renderPullIndicator, PULL_PX} from './ui/gestures.js';
import {bindEyes} from './ui/passwordEye.js';
import * as cropper from './ui/photoCrop.js';
import {skeleton} from './ui/skeleton.js';
import * as press from './ui/press.js';
import {chooseIndicator, renderBar, SR_STATUS} from './ui/busyIndicator.js';
import * as errors from './errors.js';
import * as settingsScreen from './screens/settings.js';
import * as reportScreen from './screens/report.js';
import * as exitScreen from './screens/exit.js';
import {deviceId} from './ui/deviceId.js';
import * as forms from './ui/forms.js';
import * as otpInput from './ui/otpInput.js';   // quick-fixes item 12: real code cells
import * as realLife from './realLife.js';               // forms C12-C14: calendar, directions, local reminders                   // forms batch: keys, Next/Done, clear, counters, checks, errors            // security: per-install id for device-bound sessions
import * as payScreen from './screens/pay.js';            // payments-verify: one pay screen for every paid step
import {isCleared, checksOff} from './cleared.js';
import * as paymentsScreen from './screens/payments.js';  // payments-verify: Settings › Payments
import * as versionCheck from './ui/versionCheck.js';
import * as permissions from './ui/permissions.js';
import {applyInlineStyles} from './ui/cspStyles.js';
import {createResumeGuard} from './resume.js';
import {createAppLock, createPrivacy, LOCK_FLAG, LOCK_CHOICE_LABELS, setActiveLock, expectExternal} from './appLock.js';
import * as accountDeletion from './accountDeletion.js';
import * as leaveGuard from './leaveGuard.js';
import {bindScreen} from './screenBind.js';
import * as keepView from './ui/keepView.js';
import {quietPaint} from './ui/quietPaint.js';   // next-fixes item 10: background refreshes patch in place
import * as lockScreen from './screens/lockScreen.js';   // quick-fixes item 13
import {markReturned as digilockerReturned} from './digilocker.js';
import {markReturned as faceReturned} from './faceMatch.js';

const native = Capacitor.isNativePlatform();
// Which server (if any) this build talks to: see apiConfig.js. Release
// builds get the origin only from VITE_API_BASE_URL (validated at build
// time by vite.config.js and again here).
const apiConfig = resolveApiConfig({dev:import.meta.env.DEV, native, mode:import.meta.env.MODE, baseUrl:import.meta.env.VITE_API_BASE_URL});
const preview = apiConfig.kind === 'preview';
const localProxy = apiConfig.kind === 'local-proxy';
// road-fixes-clock-spec.md §7.8: a build-time convenience switch, never
// the sole gate (screens still require journey.simulated_clock from the
// server too — see week.js). Preview always allows it through: it never
// talks to a real backend, so there's nothing this would protect there.
// The local backend gates it with its own DHASHU_SIMULATED_CLOCK.
const simulatedClockBuild = preview || localProxy || String(import.meta.env.DHASHU_SIMULATED_CLOCK).toLowerCase() === 'true';
const Vault = registerPlugin('SessionVault');
const API = apiConfig.baseUrl;
let temporary = null;
const vault = native ? {
  read:async () => (await Vault.read()).value,
  write:async value => Vault.write({value}),
  clear:async () => Vault.clear(),
} : {read:async()=>temporary,write:async value=>{temporary=value;},clear:async()=>{temporary=null;}};
const transport = preview ? previewTransport() : localProxy ? sameOriginTransport() : async (path,method,data,token,extra={}) => {
  if (!native || apiConfig.kind !== 'remote') throw new Error('Please use the installed DhaShu app.');
  const device = deviceId();
  breadcrumb('http', {method, path: String(path).split('?')[0]});   // signup native-crash fix
  return CapacitorHttp.request({url:API+path,method,data,headers:{'Content-Type':'application/json','X-DhaShu-Booking-Version': '2',...extra,...(device?{'X-DhaShu-Device':device}:{}),...(token?{Authorization:`Bearer ${token}`}:{})},
    // DigiLocker and the signed agreement's live check wait up to 20 s for the provider
    // on the server; the app waits longer, so it never reports a timeout for a call that then succeeds.
    connectTimeout:15000,readTimeout:path.includes('/agreement/liveness') || /\/agreements\/(relationship_entry|contact_share)\/liveness/.test(path) || /^\/api\/v1\/verification\/digilocker\/sessions/.test(path)?35000:15000,disableRedirects:true,responseType:'json'});
};
// feat-session: a bad network shows "Reconnecting…" and keeps the member signed in.
let connection='online';
const session = new Session(transport,vault,undefined,{cookieAuth:localProxy,onState:state=>{connection=state;render();}});
const root = document.querySelector('#app');
installHeightSync(root);   // client answer 6: cm and feet/inches stay in step while typing
// Sign-up with a number that already has an account: the code was right, so the same code signs in (auth.py).
let existingAccount='';
let challenge=null, phone='', busy=false, message='', journey=null, profile=null;
// Emulator dev build only: the local-harness user picker (devLogin.js). Stays
// null in every other build; Vite removes the import and all uses below.
let devLogin=null, devPicker={users:null,error:''};
let passwordSetup=false, codeLogin=false;
let authIntent='login', signupActive=false, screenDirty=false, clockPending=false;
// prd-waitlist: an invite code from the link (?invite= or /invite/CODE) or typed at sign-up.
let inviteCode=(()=>{try{const q=new URLSearchParams(location.search).get('invite');const m=location.pathname.match(/\/invite\/([A-Za-z0-9-]{5,20})/);return (q||m?.[1]||'').slice(0,20);}catch{return '';}})();
let inviteCity='';
// Signup native-crash fix (OnePlus 8 Pro / Android 11): the app closed natively on the SMS-code step. If the last
// start ended during that step, this phone gets manual code entry from now on (no SMS autofill on the field).
const OTP_MANUAL_KEY='dhashu.otpManual';
const unfinishedStep=takeUnfinishedStep();
if(unfinishedStep==='otp-code'){try{localStorage.setItem(OTP_MANUAL_KEY,'1');}catch{}}
const otpManual=(()=>{try{return localStorage.getItem(OTP_MANUAL_KEY)==='1';}catch{return unfinishedStep==='otp-code';}})();
if(inviteCode)authIntent='signup';
let signupPaused='';   // ui-ux 3: "Save and continue later" -> the step name, shown on a short screen
// signup-pay: sign-up embeds Verification (pay card, policy links, DigiLocker, face, avatar), so it
// gets the same app helpers as buildCtx(). A getter: paymentHelpers is defined further down.
const signup = createSignup({session, run, getBusy:()=>busy, safe: value=>safe(value), helpers: () => ({
  payments: paymentHelpers, platform: native ? Capacitor.getPlatform() : 'web', rerender: () => render(),
  celebrate(key) { if (success.MOMENTS[key]) { successKey = key; haptics[success.MOMENTS[key].haptic]?.(); } },
  notice(text, kind = 'info') { message = text; messageKind = kind; render(); },
  memberId: () => journey?.user?.user_id || null,   // bug-setup: per-member sign-up drafts
}), later: async(stepName)=>{signupPaused=stepName;}, finish: async()=>{
  if(profile?.stats?.signup_version===3&&!profile.stats.signup_submitted)await session.post('/api/v1/signup/complete',{});
  await load();
  if(needsSignup(journey?.user))throw new Error('Verification is still pending. Check your progress here.');
  signupActive=false; screenDirty=false; nav.resetTo('dashboard');
}});
// The currently-displayed non-dashboard screen's own data, and why it can't
// be shown when it can't (ineligible, or eligible but not on this build yet
// — §2's "api_available" distinction from §1's journey/status contract).
let screenData=null, screenBlocked=null, screenUnavailable=false;
// round3-fixes-spec.md §2/§3, then design_handoff_app_ui_pulse/README.md
// (Home's "Stats" ring): no standalone Stats screen — Home edits its own
// Stats ring inline. Non-null while that editor is open; holds
// GET /api/v1/profile/stats's own shape (plus, on a save failure,
// _saved/_error like chemistry.js).
let dashboardStats=null;
// Loaded alongside journey+profile — Home's Stats ring reads it directly.
let statsSummary=null;
// GET /api/v1/week's last response, loaded alongside journey+profile so
// Home's "Next up" card has a real source (design_handoff_app_ui_pulse/
// README.md) rather than inventing one. Read-only (§2.2) — never triggers
// week/prepare; only actually opening the Week tab does that.
let weekSummary=null;
// round4-fixes-spec.md §2: Vision and Chemistry's own data — eagerly
// loaded (see load() below) so Home's Vision/Chemistry rings have a real
// percentage the moment the screen first paints, not only once a person
// taps a ring open. `open` is purely the "is the edit flow expanded on
// Home right now" flag; `data`/`error` are this fold's own last GET.
const FOLDS=['vision','chemistry'];
const newFolds=()=>Object.fromEntries(FOLDS.map(k=>[k,{open:false,data:null,error:null}]));
let folds=newFolds();
// design_handoff_app_ui_pulse/README.md: the avatar (top-right of Home)
// opens a profile/settings sheet — Sign out lives there now, plus any
// stage-gated surface (Verify/Relationship/Journey) the floating tab bar
// has no room for. A plain UI overlay, not server state.
let avatarSheetOpen=false;
let deleteFlow=null;      // feat-delete: Settings -> Delete account (null = closed)
// cq-applock: optional biometric lock (off by default) and privacy blur, native only.
let appLock=null, privacy=null, lockAvailable=false, screenCaptureAllowed=false;   // false = screenshots blocked (safe default)
let appLocked=(()=>{try{return native&&localStorage.getItem(LOCK_FLAG)==='1';}catch{return false;}})();
let lockEpisode=1;   // quick-fixes item 13: a new episode each time DhaShu locks (auto-prompt once per episode)   // locked on open
if(native){
  import('@capgo/capacitor-native-biometric').then(({NativeBiometric})=>{appLock=createAppLock({biometric:NativeBiometric,store:localStorage});setActiveLock(appLock);return appLock.isAvailable();})
    .then(ok=>{lockAvailable=ok;if(!ok)appLocked=false;render();}).catch(()=>{appLocked=false;render();});
  import('@capacitor/privacy-screen').then(({PrivacyScreen})=>{privacy=createPrivacy({plugin:PrivacyScreen,platform:Capacitor.getPlatform()});render();}).catch(()=>{});
}
let prefsFlow=null;       // client answer 3: date preferences prompt (null = closed)
let resumeCovered=false;   // feat-resume: private screens hidden while backgrounded / until the session is re-checked
// ── ui-ux batch ─────────────────────────────────────────────────────────
const BOOT_WAIT_MS=6000, VERSION_WAIT_MS=2500, BOOT_SLOW='Your connection is slow. We keep trying and open where you left off as soon as DhaShu answers.';   // Fix 5
let bootSlow=false;                        // Fix 5: start-up still running in the background after BOOT_WAIT_MS
let booting=true, bootError='';            // 1: splash until restore + first load finish; offline start keeps the session
let welcomeOpen=!welcome.seen(globalThis.localStorage), welcomeIndex=0;   // 2: first launch only
if(inviteCode)welcomeOpen=false;           // arrived from an invite link: straight to sign-up
let successKey=null;                       // 9: a big-step moment (server-confirmed change)
let messageKind='info', retryAction=null;  // 7: info -> toast; error -> in-screen alert with Retry for loads
let lastError=null;                        // e2e-flow 4: the error behind the in-screen alert (catalogue entry)
let bindFailedKey=null;                    // 4 Dec: the screen whose bind() threw (its message is shown once)
// ── e2e-flow batch ──────────────────────────────────────────────────────
const AppSettingsPlugin = native ? registerPlugin('AppSettings') : null;   // 10: open this app's phone Settings
let appInfo={version:import.meta.env.VITE_APP_VERSION||'1.0.0', build:import.meta.env.VITE_BUILD_NUMBER||'dev'};   // 15
let appConfig=null, updateRequired=false;  // 11: public app config; "Update DhaShu" when too old
let accountBlock=null;                     // 12: 'account_locked' | 'session_revoked' -> a clear screen with support

let offlineKey=null;                       // 13: screen showing its last good copy, read-only
let verifiedMomentDue=false;              // dec3 (P0): the "You are verified" moment waits for the avatar step
let pendingLink=null;                      // 6: a deep link waiting for sign-in (memory only)
let formDirty=false;                       // 10: typed edits not yet saved (asks before leaving)
let navDirection='fade', lastScreenKey=null, focusAfterRender=null, contentFadePending=false, autofocusPending=false, revealPending=false;   // 15: transitions, focus
let lastPress=null, lastPressAt=0;         // 12: the last pressed button
let runPress=null, pullRefreshing=false;   // one-loader: what started the running action (button / pull)
const scrollMemo=new Map();                // F: scroll position kept per screen when going back
let pendingScroll=null;
const lastGood=createLastGood();
// signup-pay (owner, 1 Dec): REACH never shows counts or zero reasons from old data. Any saved change
// to Stats, preferences/filters, Vision, Chemistry or verification drops the REACH copy, so the
// next REACH open (or the one on screen) loads fresh numbers at once instead of a stale copy.
const REACH_INPUTS = /^\/api\/v1\/(profile|preferences|reach|verification|signup|filters)/;
for (const verb of ['post', 'put', 'patch', 'delete']) {
  const send = session[verb].bind(session);
  session[verb] = async (path, ...rest) => {
    const out = await send(path, ...rest);
    if (REACH_INPUTS.test(String(path))) lastGood.remember('reach', null);
    return out;
  };
}
const toast=createToast(document);
const haptics=createHaptics({native,available:()=>{try{return Capacitor.isPluginAvailable('Haptics');}catch{return false;}},before:kind=>breadcrumb('haptics',{kind})});   // signup native-crash fix
leaveGuard.onError((error) => errors.reportCrash(error, 'leave-guard'));   // 4 Dec: a throwing guard is reported, never blocks a tap
forms.onInvalid(() => haptics.error());   // dec3 phone fixes: a form that fails validation gets one short error haptic
bindOneOpen(document);   // dec3 phone fixes E1
const reducedMotion=()=>!!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
press.trackPresses(document,sig=>{lastPress=sig;lastPressAt=Date.now();});
bindChoices(document, () => {});   // item 7 extra: choosing a row is not a finished action, so no haptic
// signup-pay: never fail silently. A button whose handler throws outside run() (e.g. a missing
// helper) shows the catalogue sentence with one action (Retry = do it again), not nothing.
// Only errors right after a press count, so background work never pops up messages.
function tapFailed(error) {
  if (!journey || busy || Date.now() - lastPressAt > 1500) return;
  errors.report(error); lastError = error; message = errors.sentence(error); messageKind = 'error';
  const again = lastPress; retryAction = again ? () => { press.find(root, again)?.click?.(); } : null;
  haptics.error();   // dec3 phone fixes (owner, 3 Dec): a failed tap gets one short error haptic
  render();
}
globalThis.addEventListener?.('error', (e) => tapFailed(e.error || new Error('tap failed')));
globalThis.addEventListener?.('unhandledrejection', (e) => tapFailed(e.reason || new Error('tap failed')));
const safe = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Bundled up for Home's Stats ring, which reuses this module's editor
// exactly as the old Dashboard/REACH inline editors already did.
const statsFields = { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm };

const busyBar = (() => { const host = document.createElement('div'); host.innerHTML = renderBar(); const el = host.firstElementChild; document.body.appendChild(el); return el; })();
let firstPlan=null;
let lastVisit;
const nav = createNav(()=>{
  if(lastVisit && lastVisit!==nav.current){
    forgetChoice(lastVisit.params);
    if(firstPlan && !(lastVisit===firstPlan.from && nav.current.key==='plan'))firstPlan=null;
  }
  lastVisit=nav.current;
  render();
});
const identityDraft = identityScreen.createDraft();

// ── screen registry (§1) ───────────────────────────────────────────────
// Unimplemented surfaces show an honest availability message, never raw API data. Bespoke screens are
// pure functions of ctx (below) — no import of main.js, so no import cycle.
const screens = {
  verify: verificationScreen,
  avatar: avatarScreen,
  gate: gateScreen,
  after_date: afterDateScreen,
  escalations: afterDateScreen,
  next_level: afterDateScreen,
  expectations: boundariesScreen,
  dashboard: homeScreen,
  reach: reachScreen,
  week: weekScreen,
  calendar: calendarScreen,
  align: alignScreen,
  boundaries: boundariesScreen,
  plan: planScreen,
  ceremony: ceremonyScreen,
  identity: identityScreen,
  debrief: debriefScreen,
  guru: guruScreen,
  vision: visionScreen,
  chemistry: chemistryScreen,
  relationship: relationshipScreen,
  journey: relationshipScreen,
  road: roadScreen,
  settings: settingsScreen,   // e2e-flow 8
  report: reportScreen,       // e2e-flow 16
  exit: exitScreen,           // e2e-flow A.3: end a relationship (was API-only)
  pay: payScreen,
  payments: paymentsScreen,
};
// design_handoff_app_ui_pulse/README.md: Vision, Stats and Chemistry are
// Home's three rings, not screens or tabs of their own any more — a link
// to any of them (Guru's next-action, a stale bookmark) lands on Home with
// that ring selected and its editor expanded. See openHomeRing() below.
const DASHBOARD_RING_KEYS = ['vision', 'chemistry', 'stats'];

// What every screen module receives. `data` is this screen's own GET result
// (or null for dashboard, which uses journey/profile directly); `patch`
// lets a screen update its own local copy of `data` after a mutation
// without a full reload (e.g. optimistic-ish but still server-confirmed —
// every screen actually assigns the server's own response, never a guess).
function buildCtx() {
  const visit = nav.current;
  const member = journey?.user?.user_id;
  return {
    isCurrent: () => !!journey && visit===nav.current && member===journey.user?.user_id,
    session, journey, profile, data: screenData, busy, safe, identityDraft,
    params: nav.current.params, simulatedClockBuild, navDepth: nav.depth, platform: native ? Capacitor.getPlatform() : 'web', realLife,
    celebrate(key) { if (success.MOMENTS[key]) { successKey = key; haptics[success.MOMENTS[key].haptic]?.(); } },
    run, navigateTo, goBack, payments: paymentHelpers,
    visit,
    currentPlan:()=>screenData,
    showNewPlan(plan) {
      if(visit===nav.current && member)firstPlan={plan,member,from:visit};
    },
    showDetails(result) {
      if(visit!==nav.current || member!==journey?.user?.user_id || !screenData?.id || screenData.id!==this.data?.id || nav.current.key!=='plan')return;
      if(busy){
        // Let the current vote finish. Merge only if the same visit and plan remain active.
        setTimeout(()=>{if(visit===nav.current && screenData?.id===this.data?.id)this.showDetails(result);},150);
        return;
      }
      // Only copy the live display fields. A slow response cannot undo a vote.
      const enriched=visiblePlan({id:screenData.id,restaurant:result},screenData);
      if(result.details_unavailable)enriched.restaurant.details_unavailable=true;
      if(JSON.stringify(enriched)===JSON.stringify(screenData))return;
      const note=root.querySelector('#booking-note')?.value;
      screenData=enriched;
      render();
      const input=root.querySelector('#booking-note');
      if(input && note)input.value=note;
    },
    afterPayment(key) {
      if (visit!==nav.current || busy || nav.current.key!=='pay')return;
      paymentHelpers.browser.close();
      if(nav.peekBelow()?.key===key)goBack();
      else navigateTo(key);
    },
    // Wait for the agreement action to finish before navigating.
    returnToPlan() { pendingLink = {kind:'date-verified'}; },
    patch(next) { screenData = next; if(['verify','plan','calendar','align','ceremony','identity','gate'].includes(nav.current.key))screenDirty=false; },
    // For a mutation that can change eligibility/tabs (e.g. mutual interest
    // creating a lock-in, which closes REACH) — refetches journey/status
    // without touching this screen's own already-patched data.
    async refreshJourney() { journey = await session.get('/api/v1/journey/status'); },
    // Home-only extras (harmless on every other screen — nothing else
    // reads them). `folds`/`screens` are the SAME live objects main.js
    // itself holds, not copies, so a screen module's own patch() (e.g.
    // vision.js/chemistry.js's own bind()) mutating folds[key].data is
    // visible on the very next render without any extra plumbing here.
    folds, dashboardStats, statsSummary, weekSummary, screens, statsFields,
    openAvatarSheet() { avatarSheetOpen = true; render(); },
    openDatePrefs() { errorAction('go:prefs'); },   // bug-setup: Home's "Set up later" reminder
    toggleFold(key, open) { if (folds[key]) folds[key].open = open; },
    setDashboardStats(next) { dashboardStats = next; },
    getDashboardStats() { return dashboardStats; },
    // e2e-flow 8/16: Settings actions run here (one place for confirm sheets and sign-out).
    appVersion: appInfo.version,
    rerender: () => render(),
    startPush: () => startPush(),   // push 6d: a screen may offer notifications at its own moment
    settings: {
      version: appInfo.version, build: appInfo.build, config: appConfig, support: errors.SUPPORT_EMAIL,
      avatarPhoto: journey?.own_avatar?.photo || null, displayName: journey?.user?.display_name || '',
      verified: journey?.user?.bgv_status === 'verified',   // dec3: Settings shows the Verified badge
      cleared: isCleared(journey?.user), checksOff: checksOff(journey?.user),
      lockAvailable: !!(lockAvailable && appLock), lockEnabled: !!appLock?.isEnabled?.(), lockAfter: appLock?.lockAfter?.() || 'immediately',
      setLockAfter: (choice) => { if (appLock?.setLockAfter(choice)) { message = 'Lock DhaShu: ' + (LOCK_CHOICE_LABELS[choice] || '').toLowerCase() + '.'; messageKind = 'info'; render(); } },   // quick-fixes item 14
      pushAvailable: pushOs === 'granted' && !!pushServer.enabled,
      push: push.settingsState({serverEnabled: !!pushServer.enabled, osState: native ? pushOs : 'unavailable', failed: pushFailed}),
      openPushSettings: () => permissions.openAppSettings(AppSettingsPlugin),
      enablePush: () => { pushStarted = false; try { localStorage.removeItem('dhashu.push.asked'); } catch { /* storage blocked */ } startPush({fromSettings: true}); },
      changePassword: () => changePassword(),
      signOut: () => signOut(false),
      signOutAll: () => signOut(true),
      setLock: (on) => setAppLock(on),
      deleteAccount: () => startDeletion(),
      deleteGuruData: () => deleteGuruData(),
    },
    async refreshProfile() {
      profile = await session.get('/api/v1/profile');
      try { statsSummary = await session.get('/api/v1/profile/stats'); } catch { /* Home shows what it already has. */ }
    },
  };
}

// forms A1/A3: a re-render replaces the screen's HTML; the field the member was in (or that
// auto-focus chose) gets its focus and caret back, so typing is never interrupted.
// forms A1: the screens that ARE a form get the cursor in their first empty required field.
const AUTOFOCUS_KEYS = new Set(['signin-code', 'password', 'signup', 'report', 'exit']);
let focusMemo = null;
function rememberFocus() {
  const el = document.activeElement;
  if (!el || el === document.body || !root.contains(el) || !el.matches?.('input,textarea,select')) { focusMemo = null; return; }
  focusMemo = {id: el.id, name: el.name, form: el.form?.id || '', start: el.selectionStart ?? null, end: el.selectionEnd ?? null};
}
function restoreFocus() {
  const m = focusMemo; focusMemo = null;
  if (!m || (document.activeElement && document.activeElement !== document.body)) return false;
  const el = (m.id && root.querySelector('#' + CSS.escape(m.id))) || (m.name && root.querySelector(`${m.form ? '#' + CSS.escape(m.form) + ' ' : ''}[name="${CSS.escape(m.name)}"]`));
  if (!el) return false;
  el.focus({preventScroll: true});
  try { if (m.start != null) el.setSelectionRange(m.start, m.end); } catch { /* not a text field */ }
  return true;
}
// bgv-results "Scroll jump": >0 while a background refresh (poll, resume) is rendering. Such a render
// keeps the scroll anchor and every open/closed section of the SAME screen (ui/keepView.js); it
// never moves focus or scrolls to a result. A skeleton frame reuses the last real snapshot.
let backgroundDepth = 0, lastKeep = null, coverKeep = null;
// next-fixes item 10: the last full shell painted (per screen) and how many paints changed the DOM (the poll backs off
// while this stays the same).
let lastPaint = {key: null, html: null}, paintCount = 0;
// A quiet paint skips the screen's bind(); the one thing bind() must still do after a refresh is keep the Verification
// status poll going (it re-arms itself from bind, with backoff while nothing changes).
function afterQuietPaint(current) {
  if (!signupActive && current.key === 'verify' && screenData) verificationScreen.schedulePoll(screenData);
}
function render() {
  rememberFocus();
  const keepFrom = lastScreenKey;
  const keep = backgroundDepth > 0 ? (root.querySelector('[data-skeleton]') && lastKeep ? lastKeep : keepView.snapshot(root)) : null;
  lastKeep = keep;
  busyBar.hidden = true;   // one-loader: afterRender shows it again only when nothing else indicates busy
  const signedIn = !!journey;
  // The privacy cover destroys the DOM. Keep an unsaved photo only for this
  // signed-in visit, outside screenData and the last-good response cache.
  identityDraft.visit(signedIn ? nav.current : null, journey?.user?.user_id);
  // Admin switch "Block screenshots & screen recording" (journey/status screen_protection, default on): read at
  // launch and on every resume (onResumed reloads journey). Only an explicit false from the server allows capture;
  // no answer yet, an error or an older server keeps the block. The last answer still applies after sign-out.
  if (journey) screenCaptureAllowed = journey.screen_protection === false;
  privacy?.setPrivate(signedIn, {allowCapture: screenCaptureAllowed});   // Android FLAG_SECURE only while signed in; iOS blur always
  // ui-ux 1: splash while start-up checks run; sign-in only after a real refusal.
  const view = bootSlow ? 'offline' : bootView({booting, bootError, signedIn});
  if (view === 'splash') { root.innerHTML = renderSplash(); return; }
  if (view === 'offline') {
    root.innerHTML = bootSlow ? renderBootOffline(BOOT_SLOW, safe, 'Still connecting…') : renderBootOffline(bootError, safe);
    root.querySelector('#boot-retry')?.addEventListener('click', () => boot());
    return;
  }
  // e2e-flow 11: this build is older than the server's minimum -> "Update DhaShu".
  if (updateRequired) {
    root.innerHTML = versionCheck.renderUpdate({storeUrl: appConfig?.store_url_android || appConfig?.store_url_ios, safe, support: errors.SUPPORT_EMAIL});
    root.querySelector('#update-open')?.addEventListener('click', openStore);
    return;
  }
  // e2e-flow 12: a locked or revoked account gets a clear screen with the support contact.
  if (accountBlock && !signedIn) {
    const d = errors.describe({code: accountBlock, status: 403});
    root.innerHTML = `<main class="app-splash account-block"><div class="app-splash-inner">
      <h1 class="app-splash-title" id="account-block-title" tabindex="-1">${safe(d.title)}</h1>
      <p class="app-splash-text" role="alert">${safe(d.message)}</p>
      <a class="primary button-link" href="mailto:${safe(errors.SUPPORT_EMAIL)}">Contact support</a>
      <p class="hint">${safe(errors.SUPPORT_EMAIL)}</p>
      <button type="button" id="account-block-back" class="secondary">Back to sign in</button></div></main>`;
    root.querySelector('#account-block-back')?.addEventListener('click', () => { accountBlock = null; message = ''; lastError = null; render(); });
    return;
  }
  if (appLocked && signedIn) {
    // quick-fixes item 13: the premium lock screen (screens/lockScreen.js). Same unlock as before: appLock.verify(),
    // then appLock.unlocked() and reloadCurrent(); first name only on screen.
    root.innerHTML = lockScreen.render({name: journey?.user?.display_name, safe, episode: lockEpisode});
    lockScreen.bind(root, {episode: lockEpisode, reducedMotion, haptic: () => haptics.tap(),
      verify: async () => !!(await appLock?.verify()), isAvailable: async () => !!(await appLock?.isAvailable?.()),
      onUnlocked: async () => { appLock?.unlocked(); appLocked = false; render(); await reloadCurrent?.(); },
      signOut: () => signOutFromLock()});
    return;
  }
  if (resumeCovered && signedIn) { root.innerHTML = renderSplash(); return; }
  // ui-ux 2: welcome slides before sign-in / sign-up, first launch only.
  if (!signedIn && welcomeOpen && !challenge && !passwordSetup) {
    root.innerHTML = welcome.render(welcomeIndex, safe, {checksOff: appConfig?.verification_required === false});
    welcome.bind(root, {index: welcomeIndex,
      onIndex: (i) => { welcomeIndex = i; focusAfterRender = '#welcome-title'; render(); },
      onDone: () => { welcome.markSeen(globalThis.localStorage); welcomeOpen = false; welcomeIndex = 0; render(); }});
    afterRender(signedIn);
    return;
  }
  // ui-ux 9: a big-step moment, with one next action.
  if (signedIn && successKey) {
    root.innerHTML = success.render(successKey, safe);
    root.querySelector('#success-next')?.addEventListener('click', (e) => {
      const dest = e.currentTarget.dataset.successNav; successKey = null;
      if (signupActive || !dest) { render(); return; }
      if (dest === 'dashboard') { nav.resetTo('dashboard'); render(); return; }
      navigateTo(dest);
    });
    focusAfterRender = '#success-title';
    afterRender(signedIn);
    return;
  }
  const current = nav.current;
  const tabs = signedIn ? primaryTabs(journey.surfaces) : [];
  const shellHtml = `<header class="brandbar">
      ${signedIn&&!signupActive&&!passwordSetup?'<button type="button" id="profile-settings" class="text-button" aria-label="Profile and settings">Settings</button>':''}<span class="brandmark"><img class="brand-wordmark" src="/brand/dhashu-wordmark-20261209.png" alt="DhaShu" width="856" height="210"></span>
      ${signedIn&&!signupActive&&!passwordSetup ? verifyBadge('brand-verify', 'Not verified') : ''}
    </header>
    ${connection==='reconnecting'&&signedIn?'<p class="reconnecting" role="status" aria-live="polite">Reconnecting… You are still signed in.</p>':''}
    ${message&&messageKind==='error'?(lastError?errors.render(lastError,safe,{retry:!!retryAction,hide:signedIn?[]:['signin']}):`<div id="notice" role="alert" class="notice is-error" tabindex="-1"><span class="error-message">${safe(message)}</span></div>`):''}
    ${apiConfig.badge?`<aside class="preview" data-api-mode="${safe(apiConfig.kind)}">${safe(apiConfig.badge)}${localProxy&&!signedIn?' · <a href="/pool">sign in at /pool</a>':''}</aside>`:''}
    ${passwordSetup ? `<main class="container"><section class="card"><h1>Set your password</h1><p>Next time, sign in with your phone number and this password.</p><form id="password-form"><label>Password<input name="password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required></label><label>Confirm password<input name="confirmation" type="password" autocomplete="new-password" minlength="12" maxlength="128" required></label><p class="hint">Use 12 or more characters. A memorable passphrase works well.</p><button class="primary" ${busy?'disabled':''}>Save password and continue</button><button type="button" id="password-new-code" class="text-button">Request a new verification code</button></form></section></main>` : signedIn ? journey.account_deletion ? accountDeletion.renderScheduled(journey.account_deletion, safe) : deleteFlow ? accountDeletion.renderConfirm(deleteFlow, safe) : prefsFlow ? datePrefs.render(prefsFlow, safe) : signupActive ? (signupPaused ? renderSignupPaused() : `<main class="container">${signup.render()}</main>`) : renderChrome(current, tabs) : `<main class="container">${import.meta.env.MODE==='emulator'&&devLogin?devLogin.pickerHtml(devPicker,safe):''}${signin()}</main>`}
    ${signedIn ? '' : '<footer>Connection. Clarity. Together.</footer>'}`;   // signup-pay: no tagline under sign-up (it only added empty space)
  // next-fixes item 10: a background render of the SAME screen never rebuilds it. Unchanged HTML touches nothing;
  // changed text/attributes are patched on the same nodes (listeners, focus, scroll, open sections and typed text
  // stay). Only a structural change falls back to the full paint below, which keepView then holds in place.
  const paintKey = `${signupActive ? 'signup' : current.key}:${JSON.stringify(current.params || null)}`;
  if (keep && lastPaint.key === paintKey && !busy) {
    const result = quietPaint(root, shellHtml, lastPaint.html, {reducedMotion: reducedMotion()});
    if (result !== 'full') {
      lastPaint.html = shellHtml;
      if (result === 'patched') { paintCount += 1; applyInlineStyles(root); hydrateIcons(root); bindExplainers(root); }
      afterQuietPaint(current);
      return;
    }
  }
  // dec3: a busy frame of the same screen keeps what the member just ticked/typed (see ui/keepControls.js).
  const keptControls = busy && lastPaint.key === paintKey ? captureControls(root) : null;
  root.innerHTML = shellHtml;
  if (keptControls) restoreControls(root, keptControls);
  lastPaint = {key: paintKey, html: shellHtml};
  paintCount += 1;
  root.querySelector('#password-form')?.addEventListener('submit',e=>{
    e.preventDefault();const f=new FormData(e.target),password=String(f.get('password')||'');
    if(password!==f.get('confirmation')){message='Passwords do not match.';messageKind='error';render();return;}
    run(async()=>{await session.setPassword(password);passwordSetup=false;await load();await resumeSignup();message='Password saved. You are signed in.';});
  });
  root.querySelector('#use-code')?.addEventListener('click',()=>{codeLogin=true;message='Use a code to set or reset your password.';render();});
  root.querySelector('#password-new-code')?.addEventListener('click',()=>{passwordSetup=false;codeLogin=true;challenge=null;journey=null;profile=null;message='Enter your phone number for a fresh code.';render();});
  if(import.meta.env.MODE==='emulator'&&devLogin&&!signedIn)devLogin.bindPicker(root,{
    onPick:id=>run(async()=>{await devLogin.loginAs(session,id);screenDirty=false;await load();await resumeSignup();}),
    onRetry:()=>run(loadDevUsers),
  });
  if(import.meta.env.MODE==='emulator'&&devLogin&&!signedIn&&devPicker.users===null&&!devPicker.error&&!busy)setTimeout(()=>run(loadDevUsers));
  const form=root.querySelector('#signin-form');
  // forms A2: the code field takes any pasted text, keeps digits only and submits itself at 6 digits.
  const codeField=challenge?form?.querySelector('input[name="code"]'):null;
  codeField?.addEventListener('input',()=>{const digits=codeField.value.replace(/\D/g,'').slice(0,6);if(digits!==codeField.value)codeField.value=digits;codeField.closest('form')?.querySelector('[role="alert"]')?.remove();if(digits)clearStep();if(digits.length===6&&!busy)form.requestSubmit();});
  form?.addEventListener('submit', e=>{
    e.preventDefault(); if(busy)return;
    const fields=new FormData(form);
    if(challenge) {
      const code=String(fields.get('code')||'').trim();
      run(async()=>{
        const signingUp=authIntent==='signup';
        try{await session.verify(challenge,code);}
        catch(error){if(error?.code!=='account_exists')throw error;existingAccount=code;clearStep();return;}
        challenge=null;screenDirty=false;
        if(signingUp&&inviteCode){   // link the new account to its waitlist place; never blocks sign-up
          try{await session.redeemInvite(inviteCode);message='Your invite is linked to your account.';inviteCode='';}
          catch(error){message=error.message+' You can keep signing up.';}
        }
        await load();
        passwordSetup=true;
        if(preview&&!new URLSearchParams(location.search).has('passwordFlow')){passwordSetup=false;await resumeSignup();}
      });
    } else {
      try { phone=normalizePhone(fields.get('phone'), String(fields.get('country')||'IN')); }
      catch(error) { message=error.message; render(); return; }
      if(authIntent==='login'&&!codeLogin){const password=String(fields.get('password')||'');run(async()=>{await session.passwordLogin(phone,password);await load();await resumeSignup();});}
      else run(async()=>{
        // Signup native-crash fix: kept until the code screen has been up a while (or a digit is typed), so a
        // native close on this step is known at the next start (-> manual code entry).
        markStep('otp-code');
        try{
          if(authIntent==='signup'){
            inviteCode=String(fields.get('invite')||'').trim();
            if(inviteCode){const ok=await session.checkInvite(inviteCode);inviteCity=ok.city||'';}   // an invalid code stops here, with its message
          }
          const result=authIntent==='signup'?await session.requestCode(phone,true):await session.recoveryCode(phone);challenge=result.challenge_id;message='If delivery is available for this contact, a code will arrive shortly.'+(inviteCity?` Invite accepted for ${inviteCity}.`:'');
        }catch(error){clearStep();throw error;}
        breadcrumb('otp-field',{autofill:!otpManual});   // next: the code field is focused (keyboard + SMS autofill)
        setTimeout(clearStep,10000);});
    }
  });
  root.querySelector('#change')?.addEventListener('click',()=>{challenge=null;existingAccount='';message='';render();});
  root.querySelector('#existing-signin')?.addEventListener('click',()=>run(async()=>{
    const code=existingAccount;
    try{await session.verify(challenge,code);}
    catch(error){if(error?.status&&error.status<500&&error.status!==429){existingAccount='';challenge=null;authIntent='login';}throw error;}   // used or expired: the log-in screen
    existingAccount='';challenge=null;screenDirty=false;authIntent='login';await load();await resumeSignup();
  }));
  root.querySelectorAll('[data-auth-intent]').forEach(button=>button.addEventListener('click',()=>{
    phone = root.querySelector('input[name="phone"]')?.value || phone;
    authIntent=button.dataset.authIntent;codeLogin=false; message=''; render();
  }));
  root.querySelector('#profile-settings')?.addEventListener('click',()=>{avatarSheetOpen=true;render();});
  bindHowItWorks(root);
  if (!signedIn) bindPolicyLinks(root, (url) => paymentHelpers.openLink(url));   // dec3 phone fixes I4
  if (signedIn && signupActive && signupPaused) {
    root.querySelector('#signup-resume')?.addEventListener('click', () => { signupPaused=''; render(); });
    root.querySelector('#signup-paused-signout')?.addEventListener('click', async () => {
      if (!(await confirmAction(PRESETS.signOut))) return;
      run(async () => { signupPaused=''; journey=null; profile=null; challenge=null; signupActive=false; authIntent='login'; nav.resetTo('dashboard'); lastGood.clear(); await session.logout(); message='Your progress is saved. Sign in any time to continue.'; });
    });
  }
  else if (signedIn && signupActive) signup.bind(root);
  else if (signedIn) bindChrome(current);
  if(signedIn && !signupActive) root.querySelectorAll('main form').forEach(form=>{
    form.addEventListener('input',()=>{screenDirty=true;formDirty=true;});
    form.addEventListener('change',()=>{screenDirty=true;formDirty=true;});
    form.addEventListener('click',e=>{if(e.target.closest('button[type="button"]'))screenDirty=true;});
  });
  syncChoices(root);
  otpInput.bind(root);   // quick-fixes item 12: paint the code cells, keep digits only
  hydrateIcons(root);
  bindExplainers(root);
  afterRender(signedIn, !!keep);
  if (keep && lastScreenKey === keepFrom) keepView.restore(root, keep);
}

// ui-ux: everything that runs after any full render (eyes, busy button, transitions,
// offline read-only, toast, focus and scroll).
function afterRender(signedIn, background = false) {
  applyInlineStyles(root);                                            // F: release CSP drops style="" attributes
  bindEyes(root);                                                     // 18
  forms.enhance(root);                                                // forms A3/A6/B7-B11
  // one-loader: exactly ONE visible busy indicator (pull > skeleton > pressed button > top bar),
  // plus one visually hidden role=status for screen readers (the skeleton carries its own).
  const hasSkeleton = !!root.querySelector('[data-skeleton]');
  const hasInline = !!root.querySelector('[data-busy-inline]');
  const buttonEl = busy && !pullRefreshing && !hasSkeleton && !hasInline && runPress ? press.markBusy(root, runPress) : null;
  const indicator = chooseIndicator({busy, pullRefreshing, skeleton: hasSkeleton, inline: hasInline, buttonFound: !!buttonEl});
  busyBar.hidden = indicator !== 'bar';
  root.dataset.busyIndicator = indicator;
  if (busy && !hasSkeleton) root.insertAdjacentHTML('beforeend', SR_STATUS);
  root.querySelector('#notice-action')?.addEventListener('click', (e) => errorAction(e.currentTarget.dataset.errorAction));
  if (message && messageKind !== 'error') toast.sync(message); else toast.clear();   // 7
  toast.lifted(!!root.querySelector('.p-tabbar'));
  const key = !signedIn ? (welcomeOpen ? 'welcome' : passwordSetup ? 'password' : challenge ? 'signin-code' : 'signin') : successKey ? 'success' : signupActive ? 'signup' : nav.current.key;
  // 15: animate only when the screen changes (slide for push/back, fade for tabs); when
  // its content arrives after a skeleton, the content fades in once.
  const main = root.querySelector('main');
  if (key !== lastScreenKey) {
    if (main && lastScreenKey !== null && !reducedMotion()) main.classList.add(navDirection === 'push' ? 'screen-push' : navDirection === 'pop' ? 'screen-pop' : 'screen-fade');
    contentFadePending = lastScreenKey !== null ? (busy ? 'loading' : 'waiting') : false;
    autofocusPending = lastScreenKey !== null && !booting;          // forms A1: never on the first app open
    lastScreenKey = key; navDirection = 'fade';
  } else if (contentFadePending) {
    if (busy) contentFadePending = 'loading';
    else if (contentFadePending === 'loading') {
      if (main && !reducedMotion()) main.classList.add('screen-fade');
      contentFadePending = false;
    }
  }
  if (signedIn && offlineKey && offlineKey === nav.current.key && !busy) {   // 13
    makeReadOnly(root.querySelector('main'));
    root.querySelector('#offline-retry')?.addEventListener('click', () => run(reloadCurrent, {retry: true}));
  }
  if (restoreFocus() && !busy) { revealPending = false; autofocusPending = false; return; }
  if (busy || background) return;
  if (pendingScroll !== null) { const y = pendingScroll; pendingScroll = null; globalThis.scrollTo?.(0, y); }
  if (focusAfterRender) { const el = root.querySelector(focusAfterRender); focusAfterRender = null; el?.focus?.({preventScroll: false}); autofocusPending = false; return; }
  // forms A4: bring the result into view, unless the screen already moved focus to a field (its own error jump).
  const inField = document.activeElement && root.contains(document.activeElement) && document.activeElement.matches?.('input,textarea,select');
  if (revealPending) { revealPending = false; if (!inField && forms.revealResult(root)) { autofocusPending = false; return; } }
  // Wait for the screen's form (a self-loading screen first shows its loading card).
  if (autofocusPending && !AUTOFOCUS_KEYS.has(key) && !root.querySelector('form[data-autofocus]')) autofocusPending = false;   // tabs never pop the keyboard
  if (autofocusPending && !root.querySelector('[data-skeleton]') && root.querySelector('main form')) { autofocusPending = false; if (forms.autofocus(root, {dialogOpen: confirmOpen()})) return; }
  const notice = root.querySelector('#notice.is-error');                // F: show the error, never off screen
  if (notice && (!document.activeElement || document.activeElement === document.body)) { notice.scrollIntoView?.({block: 'center'}); notice.focus?.({preventScroll: true}); }
}


// design_handoff_app_ui_pulse/README.md ("Global changes"): the old text
// nav + stage-chip row are gone from every screen's own chrome — the
// floating tab bar and Home's own stepper (homeScreen.render) are what's
// left. What stays here, unchanged, is the toolbar's "← Back" (still only
// for a screen actually PUSHED on top of a tab — see navigateTo()'s
// resetTo-vs-push split below, which is what keeps depth at 1 for the four
// primary tabs) and the rehearsal/accelerated-test banners.
function renderChrome(current, tabs) {
  const screen = screens[current.key];
  const ctx = buildCtx();
  // ui-ux 11: a skeleton (brand clay) while a screen's first load runs.
  const loading = busy && !screenData && !screenBlocked && !screenUnavailable && current.key !== 'dashboard' && !!screen;
  const body = screenBlocked ? blockedScreen(current.key)
    : screenUnavailable ? unavailableScreen(current.key)
    : loading ? skeleton(current.key)
    : screen ? safeRender(screen, ctx, current.key)
    : genericScreen(current.key);
  return `<main class="container ${tabs.length ? 'has-tabbar' : ''}">
      ${renderRehearsal(journey.async_rehearsal, safe, journey.clock)}
      ${journey.accelerated_test?.enabled ? `<aside class="card accelerated-banner"><strong>Accelerated test · shared clock</strong><p>${safe(journey.clock.day)} ${String(journey.clock.hour).padStart(2,'0')}:00 · ${safe(formatWeek(journey.clock.week,{current:journey.clock.week}))} · ${journey.accelerated_test.finished?'30-minute run complete': '3 real minutes per checkpoint'}</p><p class="hint">${clockPending?'Your journey has changed. Your unsaved screen is preserved. Save your edits, then refresh.':'Make your own choices at each step. Both partners must respond.'}</p><button id="refresh-clock" class="secondary" type="button">Refresh current step</button><details><summary>Testing timetable</summary>${timetable(safe)}</details></aside>` : ''}
      <div class="toolbar">
        ${nav.depth>1?'<button id="back" type="button" class="text-button" aria-label="Back to the previous screen"><i class="icon-slot" data-icon="back" aria-hidden="true"></i> Back</button>':'<span></span>'}
      </div>
      ${offlineKey===current.key&&!busy?offlineBanner(safe):''}
      ${body}
      ${!screenBlocked && !screenUnavailable && !loading ? safetyForScreen(current.key, ctx) : ''}
    </main>
    ${tabs.length ? renderTabBar(current, tabs) : ''}
    ${renderAvatarSheet()}`;
}

// speed-verify (bug found): a screen that throws while drawing (e.g. unexpected data) used
// to leave the app frozen on its busy state. Now it shows the error card with Retry, and
// only the error code goes to Sentry.
function safeRender(screen, ctx, key) {
  try { return screen.render(ctx); }
  catch (error) {
    errors.report({code: 'unknown', status: 0});
    if (import.meta.env.DEV) console.error('[render]', key, error);
    return `<section class="card empty-state screen-error" role="alert"><h2>This screen could not be shown</h2><p>Something went wrong on our side. Please try again.</p><button type="button" class="primary" id="screen-retry" data-key="${safe(key)}">Retry</button></section>`;
  }
}
function renderTabBar(current, tabs) {
  // Dec (one icon set): the tab bar uses the shared icons; the current tab's icon is the filled variant.
  const TAB_ICON={dashboard:'home',reach:'reach',week:'calendar',guru:'guru'};
  // guru-batch G: a small dot on Guru when there is a new next step or shared message; it clears when Guru opens.
  const guruBadge = current.key !== 'guru' && guruScreen.hasBadge(journey, lastGood.get('guru')?.navigator);
  return `<nav class="p-tabbar" aria-label="Sections">${tabs.map(t=>`<button type="button" class="p-tab ${t.key===current.key?'is-active':''}" data-nav="${safe(t.key)}" ${t.key===current.key?'aria-current="page"':''}>${TAB_ICON[t.key]?icon(TAB_ICON[t.key],{size:22,className:'p-nav-icon',filled:t.key===current.key}):''}${safe(t.label)}${t.key==='guru'&&guruBadge?'<span class="p-tab-badge" aria-hidden="true"></span><span class="sr-only"> (new)</span>':''}</button>`).join('')}</nav>`;
}

// dec3 phone fixes L/L2 (owner, 3 Dec): ONE Verified badge / Verify button (the Home header chip's look) in the top
// bar, the Settings sheet and the Settings page. Its status comes from the journey already in memory, so it is right
// the moment the sheet opens (no flash of the old button). A tap closes the sheet and opens Verification directly
// (its steps and the receipt); there is no popup in between.
function verifyBadge(id, pending = 'Verify') {
  if (checksOff(journey?.user)) return '';   // background checks are switched off: nothing to verify, and no badge either
  const verified = journey?.user?.bgv_status === 'verified';
  // dec3 phone fixes (CI #106): the button is the 44 px tap target itself (a transparent hit box); the 28 px pill
  // is drawn by the span inside it, so the header keeps its small chip and every visible button is >= 44 px tall.
  const state = verified ? 'is-verified' : 'is-pending';
  return `<button type="button" id="${id}" class="verify-hit ${state}" data-go-verify aria-label="${verified ? 'Verified. Open your verification and receipt' : `${pending}. Open verification`}"><span class="verify-pill ${state}"><i class="icon-slot" data-icon="${verified ? 'check' : 'unverified'}" aria-hidden="true"></i>${verified ? 'Verified' : pending}</span></button>`;
}
function renderAvatarSheet() {
  if (!avatarSheetOpen) return '';
  const extra = secondaryTabs(journey.surfaces);
  return `<div class="p-sheet-backdrop" data-close-avatar></div>
    <div class="p-sheet" role="dialog" aria-modal="true" aria-label="Profile and settings">
      <div class="p-sheet-handle" aria-hidden="true"></div>
      <button type="button" class="p-sheet-close" id="sheet-close" aria-label="Close settings"><i class="icon-slot" data-icon="close" aria-hidden="true"></i></button>
      <div class="p-sheet-name-row"><div class="p-sheet-name">${safe(journey.user.display_name || 'Your profile')}</div>${verifyBadge('sheet-verify')}</div>
      <div class="p-sheet-head"><span class="p-sheet-stage">${safe(String(journey.user.journey_state||'').replaceAll('_',' '))}${journey.clock?.week!=null?` · ${safe(formatWeek(journey.clock.week,{current:journey.clock.week}))}`:''}</span><button type="button" id="open-settings" class="text-button">All settings <i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></button></div>
      ${extra.length ? `<div class="p-sheet-links">${extra.map(t=>`<button type="button" class="p-sheet-link" data-nav="${safe(t.key)}">${safe(t.label)}</button>`).join('')}</div>` : ''}
      ${lockAvailable&&appLock?`<label class="check-row"><input type="checkbox" id="app-lock" ${appLock.isEnabled()?'checked':''}> Lock DhaShu with fingerprint, face or device PIN</label>`:''}
      <button type="button" id="set-member-password" class="secondary">Set / reset login password</button>
      <button type="button" id="logout" class="secondary" ${busy?'disabled':''}>Sign out</button>
      <button type="button" id="delete-account" class="text-button">Delete account</button>
      ${supportLine()}
    </div>`;
}

function bindChrome(current) {
  root.querySelector('#rehearsal-slots')?.addEventListener('submit',(event)=>{
    event.preventDefault();
    const slots=new FormData(event.target).getAll('slot').map(value=>{
      const [day,meal_slot]=value.split('|'); return {day,meal_slot};
    });
    const path=journey?.async_rehearsal?.draft_availability?.path;
    if (!path) return;
    run(async()=>{await session.put(path,{slots});screenDirty=false;await reloadCurrent();message='Weekend availability saved.';});
  });
  root.querySelector('#rehearsal-ready')?.addEventListener('click',()=>{
    if (screenDirty) { message='Save your edits before advancing the test journey.'; render(); return; }
    const action=journey?.async_rehearsal?.request;
    if (!action || busy) return;
    run(async()=>{await session.post(action.path,action.body);await reloadCurrent();});
  });
  root.querySelector('#refresh-clock')?.addEventListener('click',async()=>{
    if(screenDirty && !(await confirmAction(PRESETS.refresh))) return;   // ui-ux 8
    run(async()=>{await reloadCurrent();screenDirty=false;clockPending=false;});
  });
  root.querySelector('#back')?.addEventListener('click', goBack);
  root.querySelectorAll('[data-close-avatar], #sheet-close').forEach(el=>el.addEventListener('click', () => { avatarSheetOpen=false; render(); }));
  root.querySelector('#app-lock')?.addEventListener('change', (e) => setAppLock(e.target.checked));
  root.querySelector('#open-settings')?.addEventListener('click', () => navigateTo('settings'));
  root.querySelectorAll('[data-go-verify]').forEach((b) => b.addEventListener('click', () => { avatarSheetOpen = false; navigateTo('verify'); }));   // dec3 phone fixes L
  root.querySelector('#set-member-password')?.addEventListener('click', () => changePassword());
  // feat-delete
  root.querySelector('#delete-account')?.addEventListener('click', () => startDeletion());
  root.querySelector('#delete-back')?.addEventListener('click',()=>{deleteFlow=null;render();});
  root.querySelector('#date-prefs-city')?.addEventListener('change',e=>{
    const city=e.target.value,values={...prefsFlow.values,...datePrefs.bodyFrom(root.querySelector('#date-prefs-form'),prefsFlow),neighbourhoods:[]};
    prefsFlow={...prefsFlow,city,values,options:{...prefsFlow.options,neighbourhoods:prefsFlow.neighbourhoods_by_city?.[city]||[]}};render();
  });
  root.querySelector('#date-prefs-close')?.addEventListener('click',()=>{prefsFlow=null;render();});
  { const f=root.querySelector('#date-prefs-form'); if(f) datePrefs.bindLimits(f); }   // dec3: up to three, with the count
  root.querySelector('#date-prefs-form')?.addEventListener('submit',e=>{e.preventDefault();const body=datePrefs.bodyFrom(e.target,prefsFlow);
    run(async()=>{let saved;try{saved=await session.put('/api/v1/profile/date-preferences',body);}catch(err){prefsFlow={...prefsFlow,_error:err.message};return;}
      if(saved.missing?.length){prefsFlow={...prefsFlow,...saved,_error:'Still needed: '+datePrefs.stillNeeded(saved).join(', ')+'.'};return;}
      prefsFlow=null;message='Date preferences saved.';try{profile=await session.get('/api/v1/profile');await reloadCurrent();}catch{}});});
  root.querySelector('#delete-use-code')?.addEventListener('click',()=>run(async()=>{
    try{deleteFlow={...deleteFlow,...await session.post('/api/v1/account/deletion/code',{}),_error:null};}catch(e){deleteFlow={...deleteFlow,_error:e.message};}
  }));
  const deleted=async(body)=>{
    try{await accountDeletion.confirm(session,body);}catch(e){deleteFlow={...deleteFlow,_error:e.message};return;}
    deleteFlow=null;journey=null;profile=null;avatarSheetOpen=false;nav.resetTo('dashboard');lastGood.clear();offlineKey=null;clearLocalReminders();signupDraft.clearAll();
    try { localStorage.removeItem(guruScreen.BADGE_FLAG); } catch { /* storage blocked */ }
    await session.logout();
    message='Deletion requested. You have been signed out everywhere. To cancel, sign in within the grace period and tap Cancel deletion.';
  };
  root.querySelector('#delete-password-form')?.addEventListener('submit',e=>{e.preventDefault();const f=new FormData(e.target);run(()=>deleted({password:String(f.get('password')||'')}));});
  root.querySelector('#delete-code-form')?.addEventListener('submit',e=>{e.preventDefault();const f=new FormData(e.target);run(()=>deleted({challenge_id:deleteFlow.challenge_id,code:String(f.get('code')||'')}));});
  root.querySelector('#delete-cancel')?.addEventListener('click',()=>run(async()=>{await session.post('/api/v1/account/deletion/cancel',{});await load();}));
  root.querySelector('#logout')?.addEventListener('click', () => signOut(false));
  root.querySelectorAll('[data-nav]').forEach(btn=>btn.addEventListener('click',()=>navigateTo(btn.dataset.nav)));
  // Dashboard binds off journey/profile, not screenData, so it's always
  // ready. Screens with no journey/status surface of their own (e.g.
  // ceremony) load via screen.load and still need binding even though
  // screenData tracks the generic-surface path only. Every other screen's
  // bind() assumes real data (its own render() shows "Loading…" and offers
  // no interactive elements otherwise), so it must wait for screenData to
  // actually be populated.
  const screen = screens[current.key];
  const ready = current.key === 'dashboard' || screenData || screen?.load;
  root.querySelector('#screen-retry')?.addEventListener('click', () => { screenData = null; run(() => loadScreen(current.key, current.params), {retry: true}); });
  if (!screenBlocked && !screenUnavailable && ready && !root.querySelector('.screen-error')) {
    // 4 Dec FormData fix: a bind() that throws is reported with its stack and shown with the
    // normal error message, once per screen (the re-render binds again; no loop).
    const failed = bindScreen(screen, root, buildCtx, (error) => {
      errors.reportCrash(error, 'bind:' + current.key);
      if (import.meta.env.DEV) console.error('[bind]', current.key, error);
    });
    bindSafety(root, buildCtx());
    if (!failed) bindFailedKey = null;
    else if (bindFailedKey !== current.key) {
      bindFailedKey = current.key;
      lastError = {code: 'unknown', status: 0}; message = errors.sentence(lastError); messageKind = 'error'; retryAction = null;
      setTimeout(render);
    }
  }
}

// ── e2e-flow 8: account actions shared by the sheet and the Settings screen ──
// push batch: ask once with our explainer, then keep the token current. Native app only; never blocks.
// push 6d (2 Dec root cause): this used to run only after load() reached a finished member's Home; a
// member still in sign-up / verification returned earlier, so the app never asked, never called
// register() and never sent a token ("Your phone is not registered yet"). It now runs for EVERY
// signed-in member on every app start: right away on Home, a few seconds in when sign-up is open so
// the screen has settled. Also on the screen ctx as ctx.startPush() (a no-op once started).
let pushStarted = false, pushOs = 'unavailable', pushServer = {enabled: false}, pushFailed = false;
const pushReported = new Set();   // a refusal is reported to the server once per app start
// Push crash fix (Dec 2026): on Android, push.setup() asks the native PushGuard first and never calls
// register() without a ready Firebase, so turning notifications on (Settings) can no longer close the app.
// Any failure leaves the app fully usable: Settings says "unavailable, try again later" with a retry button.
const PushGuardPlugin = native && Capacitor.getPlatform() === 'android' ? registerPlugin('PushGuard') : null;
function startPush({fromSettings = false} = {}) {
  if (!native || pushStarted) return;
  pushStarted = true;
  setTimeout(async () => {
    let result = {enabled: false, reason: 'error'};
    try {
      result = await push.setup({env:{VITE_PUSH_ENABLED:import.meta.env.VITE_PUSH_ENABLED},load: () => import('@capacitor/push-notifications'), guard: PushGuardPlugin, session, ask: confirmAction, reported: pushReported, retry: fromSettings,
        toast: (text) => { message = text; messageKind = 'info'; render(); }, openLink: (url) => openLink(url), interactive: true});
    } catch { /* setup never throws; kept so push can never break the app */ }
    pushFailed = ['unavailable', 'error'].includes(result.reason);
    pushOs = result.enabled ? 'granted' : result.reason === 'denied' ? 'denied' : pushOs;
    if (pushFailed) pushStarted = false;   // a later "Turn on notifications" may try again
    try { pushServer = await session.get('/api/v1/push/devices/status'); } catch { /* Settings shows the saved choices either way */ }
    if (fromSettings) {
      if (pushFailed) { message = 'Notifications are unavailable right now. Please try again later.'; messageKind = 'info'; }
      else if (result.reason === 'not_configured') { message = 'Notifications are not available in this version of the app.'; messageKind = 'info'; }
      try { render(); } catch { /* the next render shows the new state */ }
    }
  }, fromSettings ? 0 : (signupActive || needsSignup(journey?.user)) ? 4000 : 1200);
}
// quick-fixes item 13: from the lock screen, Sign out asks first, then ends the lock too (so the next sign-in is not locked).
async function signOutFromLock() {
  if (!(await confirmAction(PRESETS.signOut))) return false;
  appLocked = false;
  await signOut(false, {confirmed: true});
  return true;
}
async function signOut(everywhere, {confirmed = false} = {}) {
  if (!confirmed && !(await confirmAction(everywhere ? PRESETS.signOutAll : PRESETS.signOut))) return;   // ui-ux 8
  run(async () => {
    journey=null;profile=null;challenge=null;existingAccount='';phone='';passwordSetup=false;codeLogin=false;signupActive=false;authIntent='login';screenDirty=false;formDirty=false;folds=newFolds();weekSummary=null;avatarSheetOpen=false;nav.resetTo('dashboard');
    lastGood.clear();offlineKey=null;pendingLink=null;screenData=null;
    clearLocalReminders();   // forms C14: no reminders for a signed-out member
    signupDraft.clearAll();   // bug-setup: unsaved sign-up answers never outlive the session on this phone
    try { localStorage.removeItem(guruScreen.BADGE_FLAG); } catch { /* storage blocked */ }   // derived from this member's next step
    await push.forget(session); pushStarted = false;   // push batch: this phone stops getting this member's pushes
    const revoked = await session.logout({everywhere});
    message = revoked ? (everywhere ? 'You have signed out on all devices.' : 'You have signed out.')
      : 'Signed out on this device. The server could not be reached to revoke the session; it will expire automatically.';
  });
}
function changePassword() {
  run(async () => {
    const status=await session.get('/api/v1/auth/password/status');
    if(status.can_set){passwordSetup=true;avatarSheetOpen=false;return;}
    const result=await session.recoveryCode(status.phone);
    challenge=result.challenge_id;phone=status.phone;codeLogin=true;authIntent='login';journey=null;profile=null;avatarSheetOpen=false;
    message='Enter the SMS code to set or reset your password.';
  });
}
// guru-batch Part 2.9: the same "Delete all my Guru data" as in Guru, from Settings › Privacy.
async function deleteGuruData() {
  if (!(await confirmAction({title: 'Delete all your Guru data?', body: 'Your private chat, saved notes, checklist ticks and ratings are deleted. Shared conversations are not affected. This cannot be undone.', confirm: 'Delete everything', cancel: 'Keep it', danger: true}))) return;
  run(async () => {
    await session.post('/api/v1/guru/private', {action: 'delete_private'});
    lastGood.remember('guru', null);
    message = 'Your Guru data has been deleted.';
  });
}
async function startDeletion() {
  if(!(await confirmAction(PRESETS.deleteAccount)))return;   // ui-ux 8: asked before the deletion flow opens
  run(async()=>{avatarSheetOpen=false;deleteFlow={...await session.get('/api/v1/account/deletion')};});
}
// e2e-flow 10: explain before asking for biometrics; no fingerprint/face set up -> phone Settings.
async function setAppLock(on) {
  if (on && !(await permissions.explainBiometrics())) { render(); return; }
  run(async () => {
    const changed = await appLock.setEnabled(on);
    if (!changed && on) { message = 'App lock was not changed.'; setTimeout(() => permissions.biometricsMissing({openSettings: () => permissions.openAppSettings(AppSettingsPlugin)})); return; }
    message = changed ? (on ? 'App lock is on.' : 'App lock is off.') : 'App lock was not changed.';
  });
}
// payments-verify: what every paid step needs from the app shell. The hosted checkout and the
// refund policy open on OUR server in the in-app browser (Custom Tabs / SFSafariViewController).
const apiOrigin = () => API || globalThis.location?.origin || '';
let browserModule = null;
// Kept inside an object: awaiting a Capacitor plugin proxy directly would call proxy.then().
const loadBrowser = () => browserModule || (browserModule = import('@capacitor/browser').then((m) => ({plugin: m.Browser})));
const paymentHelpers = {
  apiOrigin: API || '',
  browser: {
    open: async (opts) => { expectExternal('browser'); return (await loadBrowser()).plugin.open(opts); },   // quick-fixes item 14
    close: async () => { try { await (await loadBrowser()).plugin.close(); } catch { /* already closed */ } },
    addListener: async (name, fn) => (await loadBrowser()).plugin.addListener(name, fn),
  },
  haptic: (kind) => (kind === 'success' ? haptics.tap() : kind === 'error' ? haptics.error() : undefined),   // dec3 phone fixes: error haptic too
  toast: (text) => { message = text; messageKind = 'info'; render(); },
  openPolicy: () => paymentHelpers.browser.open({url: apiOrigin() + '/refund-policy'}).catch(() => { location.href = apiOrigin() + '/refund-policy'; }),
  // signup-pay: Terms / Privacy in the in-app browser. Relative links resolve on our server.
  openLink: (url) => { const href = new URL(url, apiOrigin() || location.origin).href; return paymentHelpers.browser.open({url: href}).catch(() => { location.href = href; }); },
};
function openStore() {
  const url = (Capacitor.getPlatform() === 'ios' ? appConfig?.store_url_ios : appConfig?.store_url_android) || appConfig?.store_url_android;
  if (!url) return;
  expectExternal('browser');   // quick-fixes item 14
  import('@capacitor/browser').then(({Browser}) => Browser.open({url})).catch(() => { location.href = url; });
}
async function resumeSignup() {
  if(signupActive)return;
  if(authIntent==='signup'||journey.user.signup_version===3&&!journey.user.signup_submitted){
    if(preview||journey.user.journey_state==='onboarding'){signupActive=true;await signup.begin();}
    else {authIntent='login';message='Your account already exists. Your profile is available from Home.';}
  }
}
function renderSignupPaused() {
  return `<main class="container"><section class="card signup-paused"><h1 id="signup-paused-title" tabindex="-1">Your progress is saved</h1>
    <p>Next time you sign in, you will continue at <strong>${safe(signupPaused)}</strong>.</p>
    <button type="button" id="signup-resume" class="primary">Continue now</button>
    <button type="button" id="signup-paused-signout" class="secondary">Sign out for now</button></section></main>`;
}
function signin() {
  if(challenge&&existingAccount)return `<section class="intro auth-hero"><span class="eyebrow">WELCOME BACK</span><h1>You already have an account</h1><p>This number is already registered with DhaShu, so a second account cannot be created.</p></section>
    <section class="card" id="existing-account" role="status"><p>Sign in to continue where you left off. Your profile, matches and payments are all there.</p>
    <button type="button" id="existing-signin" class="primary" ${busy?'disabled':''}>Sign in to my account <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>
    <button type="button" id="change" class="secondary" ${busy?'disabled':''}>Use a different number</button></section>`;
  const passwordLogin=authIntent==='login'&&!codeLogin&&!challenge;
  // dec3 phone fixes E3 (owner, 3 Dec): the welcome screen breathes: heading first, the Log in / Sign up switch, the
  // form card with its one primary button, then the ONE "How it works" fold below (it used to sit on top).
  return `<section class="intro auth-hero"><span class="eyebrow">A LITTLE CLOSER</span><h1>${challenge?'Check your messages':'Welcome to<br>DhaShu.'}</h1><p>${challenge?'Enter your verification code.':authIntent==='signup'?'Start with your own phone number.':'Sign in with your password.'}</p></section>
    ${!challenge?`<div class="auth-options" role="group" aria-label="Choose how to enter"><button type="button" class="${authIntent==='login'?'primary':'secondary'}" data-auth-intent="login">Log in</button><button type="button" class="${authIntent==='signup'?'primary':'secondary'}" data-auth-intent="signup">Sign up</button></div>`:''}
    <form id="signin-form" class="card">${!challenge?`<label for="phone-country">Country code</label><select id="phone-country" name="country">${countryOptions()}</select>`:''}<label for="credential">${challenge?'Verification code':authIntent==='signup'?'Phone number':'Phone number'}</label>
    ${challenge?otpInput.render({id:'credential',describedBy:'otp-hint',error:!!(message&&messageKind==='error'),autofill:!otpManual})+'<p class="hint" id="otp-hint">Enter the 6-digit code from the SMS.'+(otpManual?'':' It fills in by itself when your phone offers it.')+'</p>':`<input id="credential" name="phone" type="tel" autocomplete="username" maxlength="32" inputmode="tel" required placeholder="10-digit mobile number" value="${safe(phone.startsWith('+91')?phone.slice(3):phone)}">`}
    ${passwordLogin?'<label>Password<input name="password" type="password" autocomplete="current-password" maxlength="128" required></label>':''}
    ${!challenge&&authIntent==='signup'?`<label for="invite-code">Invite code (optional)</label><input id="invite-code" name="invite" type="text" autocomplete="off" autocapitalize="characters" maxlength="20" placeholder="ABCDE-23456" value="${safe(inviteCode)}"><p class="hint">From your waitlist invite. Leave it empty if you don’t have one.</p>`:''}
    <button class="primary" ${busy?'disabled':''}>${challenge||passwordLogin?'Sign in':authIntent==='signup'?'Send SMS code':'Send recovery code'} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>
    ${challenge?'<p class="hint">No SMS after 2 minutes? Check your number and request a new code. Recovery only works for an existing, enabled account. If it still does not arrive, contact support to check your account; this screen does not confirm that an SMS was sent.</p><button type="button" id="change" class="secondary">Change contact / request a new code</button>':passwordLogin?'<button type="button" id="use-code" class="text-button">First password / forgot password? Use a code</button>':'<p class="hint">India (+91) is currently supported. Enter your 10-digit mobile number.</p>'}</form>
    ${!challenge?policyLinks(appConfig,safe,{mode:authIntent==='signup'?'signup':'login'}):''}
    <div class="auth-explainer">${howItWorks(safe)}</div>`;
}

// ── generic fallback (§1: never a blank screen) ───────────────────────────
function blockedScreen(key) {
  return `<section class="intro"><h1>${safe(labelFor(key))}</h1></section><section class="card"><p>${safe(screenBlocked)}</p></section>`;
}
function unavailableScreen(key) {
  return `<section class="intro"><h1>${safe(labelFor(key))}</h1></section><section class="card"><p>This isn't part of this beta build yet.</p></section>`;
}
function genericScreen(key) {
  return `<section class="intro"><h1>${safe(labelFor(key))}</h1></section><section class="card"><p>This activity does not yet have a mobile screen. Your progress is saved. Return Home or open Guru for available next steps.</p></section>`;
}

// ── navigation + loading ───────────────────────────────────────────────
// design_handoff_app_ui_pulse/README.md: tab switching is instant and never
// grows a back-stack ("Tab switch: instant, preserving each tab's scroll
// position") — a primary tab reached with no extra params resets the whole
// stack onto it, exactly like tapping it fresh; a screen reached WITH
// params (or one that isn't a primary tab at all — calendar, plan, road…)
// still pushes/pops normally, so "← Back" keeps meaning something there.
// ui-ux 10: ask before leaving typed-but-unsaved edits (a screen's own guard first).
async function okToLeave() {
  if (leaveGuard.dirty()) return await leaveGuard.confirmLeave();
  if (formDirty && !(await confirmAction(PRESETS.discard))) return false;
  return true;
}
async function navigateTo(key, params) {
  if (busy) return;
  if (key === 'pay' && params?.product === 'guru') return navigateTo('guru');
  if (!(await okToLeave())) return;   // vis-chem + ui-ux 10: unsaved changes
  leaveGuard.disarm();
  screenDirty=false;clockPending=false;formDirty=false;
  if (DASHBOARD_RING_KEYS.includes(key)) { openHomeRing(key,params?.focusKey); return; }
  // signup-pay (dead-button audit): opening the screen that is already showing (a deep link, a
  // notification, a second tap) refreshes it instead of stacking a duplicate, which made
  // "← Back" land on the same screen and look dead.
  if (nav.current.key === key && JSON.stringify(nav.current.params ?? null) === JSON.stringify(params ?? null)) {
    globalThis.scrollTo?.({top: 0, behavior: 'smooth'});                         // tapping the current tab: back to the top
    if (key !== 'dashboard') refreshQuietly(key, params); else render(); return;   // quiet: never blocks the next tap
  }
  screenData=null; screenBlocked=null; screenUnavailable=false; dashboardStats=null; avatarSheetOpen=false; offlineKey=null;
  scrollMemo.set(nav.depth+':'+nav.current.key, globalThis.scrollY||0);
  const tab = !params && PRIMARY_TAB_KEYS.includes(key);
  navDirection = tab ? 'fade' : 'push';
  const copy = key === 'dashboard' ? journey : lastGood.get(cacheKey(key, params));
  const plan = swr.openPlan({key, hasCopy: !!copy});
  if (plan.showCopy && key !== 'dashboard') screenData = copy;  // speed-verify: shown at once, no skeleton
  if (tab) nav.resetTo(key);
  else nav.push(key, params);
  pendingScroll = tab ? (scrollMemo.get('1:'+key) || 0) : 0;
  if (plan.quiet) refreshQuietly(key, params);
  else run(() => loadScreen(key, params), {retry:true});
}
function openHomeRing(key,focusKey) {
  function focusEditor(){
    if(!focusKey)return;
    requestAnimationFrame(()=>{
      const panel=root.querySelector(`[data-editor-body="${key}"]`);
      if(!panel)return;
      const field=panel.querySelector(`#dashboard-stats-form-${CSS.escape(focusKey)},[data-fact="${CSS.escape(focusKey)}"]`)
        ||panel.querySelector('input:not([type=hidden]),select,button')||panel;
      for(let p=field.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;
      if(!field.matches('input,select,button,textarea'))field.tabIndex=-1;
      field.focus({preventScroll:true});
      field.scrollIntoView({block:'center'});
    });
  }
  screenData=null; screenBlocked=null; screenUnavailable=false; avatarSheetOpen=false;
  if (nav.current.key !== 'dashboard') nav.resetTo('dashboard');
  homeScreen.selectRing(key);
  if (key === 'stats') { dashboardStats=null; run(async () => { dashboardStats = await homeScreen.loadStatsReview(session); }).then(focusEditor); return; }
  folds[key].open = true;
  run(loadOpenFolds).then(focusEditor);
}
async function loadFold(key) {
  const f = folds[key], surface = journey?.surfaces?.find(s=>s.key===key);
  f.error = null;
  if (!surface || !surface.eligible || !surface.request) { f.data = null; return; }
  try { f.data = await session.get(surface.request.path); }
  catch (e) { f.data = null; f.error = classify(e).message; }
}
const loadOpenFolds = () => Promise.all(FOLDS.filter(k=>folds[k].open).map(loadFold));
async function goBack() {
  if (busy) return;
  if (!(await okToLeave())) return;
  leaveGuard.disarm();
  formDirty=false;
  screenData=null; screenBlocked=null; screenUnavailable=false; dashboardStats=null; offlineKey=null;
  navDirection='pop';
  if (nav.depth > 1) {
    const prev = nav.peekBelow();
    if(['pay','boundaries','expectations'].includes(nav.current.key)) lastGood.remember(cacheKey(prev.key,prev.params),null);
    const copy = prev.key === 'dashboard' ? journey : lastGood.get(cacheKey(prev.key, prev.params));
    const plan = swr.openPlan({key: prev.key, hasCopy: !!copy});
    if (plan.showCopy && prev.key !== 'dashboard') screenData = copy;
    nav.pop();
    pendingScroll = scrollMemo.get(nav.depth+':'+nav.current.key) || 0;   // F: back keeps the scroll position
    if (plan.quiet) refreshQuietly(nav.current.key, nav.current.params);
    else run(() => loadScreen(nav.current.key, nav.current.params), {retry:true});
  }
}

// speed-verify: refresh a screen that is already showing its last copy, quietly — no
// skeleton, no spinner, no bar. The new data is applied only if the member is still on
// that screen and has not started editing; a network failure keeps the copy and shows the
// offline banner; a refused session signs out as usual.
let quietSeq = 0;
async function refreshQuietly(key, params) {
  const seq = ++quietSeq;
  const same = () => seq === quietSeq && nav.current.key === key && JSON.stringify(nav.current.params) === JSON.stringify(params);
  try {
    if (key === 'dashboard') {
      const before = {journey, week: weekSummary};
      await load();
      if (!swr.applyQuiet({stillHere: same(), busy, editing: false})) return;
      const moment = success.detect(before, {journey, week: weekSummary});
      if (moment) successKey = moment;
    } else {
      const fresh = await fetchScreen(key, params);
      if (!fresh || !swr.applyQuiet({stillHere: same(), busy, editing: formDirty || leaveGuard.dirty() || avatarSheetOpen})) return;
      if(key==='plan')fresh.data=visiblePlan(screenData,fresh.data);
      else if(!['gate','boundaries','expectations','ceremony','pay'].includes(key))lastGood.remember(cacheKey(key, params), fresh.data);
      screenData = fresh.data; screenBlocked = fresh.blocked; screenUnavailable = fresh.unavailable;
    }
    offlineKey = null;
    render();
  } catch (e) {
    const next = swr.quietFailure({stillHere: same(), kind: classify(e).kind, code: e?.code, offline: isOfflineError(e)});
    if (next === 'signout') { run(() => Promise.reject(e)); return; }
    if (next === 'offline') { offlineKey = key; render(); }
  }
}
// The same data loadScreenFresh() fetches, returned instead of assigned (for quiet refresh and prefetch).
async function fetchScreen(key, params, {readOnly = false} = {}) {
  const screen = screens[key];
  if (['calendar','align'].includes(key) && journey?.current_date_plan?.id && journey?.surfaces?.some(s => s.key === 'plan' && s.eligible && s.request)) {
    return {data:{current_plan_id:journey.current_date_plan.id, editable:false}, blocked:null, unavailable:false};
  }
  if (screen?.load) return {data: await screen.load(session, params), blocked: null, unavailable: false};
  const surface = journey?.surfaces?.find(s=>s.key===key);
  if (!surface || !surface.eligible) return {data: null, blocked: surface?.blocked_reason || "This isn't available right now.", unavailable: false};
  if (!surface.request) return {data: null, blocked: null, unavailable: true};
  let data = await session.get(surface.request.path);
  if (key === 'reach' && data.discovery?.prepare_request) { if (readOnly) return null; data = {...data, discovery: await session.post('/api/v1/discovery/prepare', {})}; }
  if (key === 'week') { if (readOnly && data?.prepare_request) return null; data = await weekScreen.ensurePrepared(session, data); }
  return {data, blocked: null, unavailable: false};
}

// speed-verify: after a screen has settled, fetch the other tabs' data in the background
// (reads only — a tab that needs a one-time setup step is left for its first real visit).
let prefetchTimer = null;
function schedulePrefetch() {
  clearTimeout(prefetchTimer);
  prefetchTimer = setTimeout(async () => {
    const targets = swr.prefetchTargets({tabs: journey ? primaryTabs(journey.surfaces).map((x) => x.key) : [], has: (k) => !!lastGood.get(k),
      current: nav.current.key, busy, signup: signupActive, signedIn: !!journey});
    for (const t of targets) {
      if (lastGood.get(t) || busy || nav.current.key === t) continue;
      try { const fresh = await fetchScreen(t, undefined, {readOnly: true}); if (fresh?.data) lastGood.remember(t, fresh.data); } catch { /* prefetch is best effort */ }
    }
  }, swr.PREFETCH_IDLE_MS);
}
// ui-ux 13: a load that fails on the network shows the last good copy (memory only),
// read-only, under the offline banner. Anything else is a real error.
const cacheKey = (key, params) => key + (params ? ':' + JSON.stringify(params) : '');
async function loadScreen(key, params, {quiet = false} = {}) {
  offlineKey = null;
  try {
    await loadScreenFresh(key, params, {quiet});
    if (!['dashboard','plan','gate','boundaries','expectations','ceremony','pay'].includes(key) && screenData) lastGood.remember(cacheKey(key, params), screenData);
  } catch (e) {
    const cached = key === 'dashboard' ? journey : lastGood.get(cacheKey(key, params));
    if (!isOfflineError(e) || !cached) throw e;
    if (key !== 'dashboard') { screenData = cached; screenBlocked = null; screenUnavailable = false; }
    offlineKey = key;
  }
}
async function loadScreenFresh(key, params, {quiet = false} = {}) {
  // next-fixes item 10: a quiet (background) reload keeps the current screen data until the new data has arrived,
  // so no render in between can show a skeleton.
  const priorPlan=key==='plan'?screenData:null;
  if (!quiet) { screenBlocked=null; screenUnavailable=false; screenData=null; }
  if (key === 'dashboard') { await load(); return; }
  // A screen reached with its own params (e.g. ceremony, which has no
  // journey/status surface entry of its own — its real path always needs a
  // specific plan id) supplies its own loader instead of the generic
  // surface lookup below.
  // A screen may finish loading with a one-off setup step (Week: prepare, REACH:
  // discovery prepare). Done here — on navigation — never from render(). See fetchScreen().
  const fresh = await fetchScreen(key, params);
  if(key==='plan'){
    const initial=firstPlan;
    firstPlan=null;
    const previous=initial && initial.member===journey?.user?.user_id?initial.plan:priorPlan;
    fresh.data=visiblePlan(previous,fresh.data);
  }
  screenData = fresh.data; screenBlocked = fresh.blocked; screenUnavailable = fresh.unavailable;
}
async function reloadCurrent({quiet = false} = {}) {
  offlineKey = null;
  try { await load(); }
  catch (e) {
    if (!isOfflineError(e) || !journey) throw e;
    const key = nav.current.key, cached = key === 'dashboard' ? journey : lastGood.get(cacheKey(key, nav.current.params));
    if (!cached) throw e;
    if (key !== 'dashboard') screenData = cached;
    offlineKey = key;
    return;
  }
  if (nav.current.key !== 'dashboard') await loadScreen(nav.current.key, nav.current.params, {quiet});
}
async function load() {
  const [nextJourney,nextProfile]=await Promise.all([session.get('/api/v1/journey/status'),session.get('/api/v1/profile')]);
  journey=nextJourney;profile=nextProfile;
  startPush();   // push 6d: every signed-in member, also while sign-up / verification is open
  // speed-verify Part B: verified on the server (poller, resume or another device) -> leave signup for Home.
  // dec3 (P0): approved on the server while the avatar is still being made / waiting for a pick: stay on
  // Verification (nothing says Verified yet). Home opens once, right after, with the success moment.
  if(signupActive&&!needsSignup(journey?.user)&&signup.holdHome()){verifiedMomentDue=true;return;}
  if(signupActive&&!needsSignup(journey?.user)){signupActive=false;screenDirty=false;nav.resetTo('dashboard');
    if(verifiedMomentDue){verifiedMomentDue=false;successKey='verified';haptics[success.MOMENTS.verified.haptic]?.();}}
  if(needsSignup(journey?.user)){
    if(!signupActive){await signup.begin();signupActive=true;avatarSheetOpen=false;}
    return;
  }
  if (journey?.async_rehearsal?.start_request) {
    const req=journey.async_rehearsal.start_request;
    await session.post(req.path,req.body);
    journey=await session.get('/api/v1/journey/status');
  }
  startPush();
  // speed-verify: Home's Stats ring, Vision/Chemistry rings and "Next up" (read-only week,
  // never week/prepare) are independent: one parallel round instead of three in a row.
  await Promise.all([
    session.get('/api/v1/profile/stats').then((v) => { statsSummary = v; }, () => { statsSummary = null; }),
    ...FOLDS.map(loadFold),
    session.get('/api/v1/week').then((v) => { weekSummary = v; }, () => { weekSummary = null; }),
  ]);
  scheduleReminders();   // forms C14: never blocks the load
}

// forms C14: local reminders (no Firebase). Date: the day before and one hour before a
// confirmed date; Guru: 2 days before renewal, and when a renewal fails (grace). Each type
// follows Settings › Notifications. Asked once, with the shared explainer, only when there
// is something to remind about. Cleared at sign-out and account deletion.
let notificationsPlugin = null, reminderAsked = false, reminderTapWired = false;
// adithya-merge (found in review): never RETURN a Capacitor plugin proxy from an async function.
// Awaiting it makes the engine call proxy.then(), which Capacitor answers with an unhandled
// "LocalNotifications.then() is not implemented" rejection (a console error on every Home load).
// The plugin travels inside a plain holder object instead: {plugin}.
async function localNotifications() {
  if (!native) return {plugin: null};
  if (!notificationsPlugin) notificationsPlugin = import('@capacitor/local-notifications').then((m) => ({plugin: m.LocalNotifications})).catch(() => ({plugin: null}));
  return notificationsPlugin;
}
async function scheduleReminders() {
  try {
    const {plugin} = await localNotifications();
    if (!plugin || !journey) return;
    const [prefs, guru] = await Promise.all([
      session.get('/api/v1/settings/notifications').then((v) => v.preferences || {}, () => ({})),
      session.get('/api/v1/payments/guru').catch(() => null),
    ]);
    const plan = realLife.reminderPlan({date: weekSummary?.date_plan || null, guru}, prefs);
    if (plan.length || journey?.clock?.held && (prefs.dates || prefs.matches)) {
      let state = (await plugin.checkPermissions()).display;
      if (permissions.nextStep(state) === 'explain' && !reminderAsked) {
        reminderAsked = true;
        if (await confirmAction(permissions.EXPLAIN.notifications)) { expectExternal('permission'); state = (await plugin.requestPermissions()).display; }
      }
      if (state !== 'granted') return;
    }
    await realLife.syncReminders(plugin, plan);
    if (!reminderTapWired) { reminderTapWired = true; plugin.addListener?.('localNotificationActionPerformed', (e) => openLink(e?.notification?.extra?.kind==='week' ? 'dhashu://week' : String(e?.notification?.extra?.kind || '').startsWith('date') ? 'dhashu://plan' : 'dhashu://settings')); }
  } catch { /* reminders are best effort; the app never fails because of them */ }
}
async function clearLocalReminders() { try { const {plugin} = await localNotifications(); await realLife.clearReminders(plugin); } catch { /* none set */ } }
// True when the open screen/editor holds a server-confirmed save (screens set _saved
// only after the server's own read-back matches; see statsFields / chemistry).
function savedFlag() {
  return !!(screenData?._saved || dashboardStats?._saved || prefsFlow?._saved || FOLDS.some(k => folds[k]?.data?._saved));
}
// e2e-flow 4: the one action an error offers (Retry / Fix it / Go to X / Contact support…).
function errorAction(action) {
  const again = retryAction; retryAction = null;
  if (action === 'retry') { if (again) again(); else run(reloadCurrent, {retry: true}); return; }
  if (action === 'refresh') { run(reloadCurrent, {retry: true}); return; }
  if (action === 'support') { expectExternal('mail'); location.href = `mailto:${errors.SUPPORT_EMAIL}`; return; }
  if (action === 'update') { openStore(); return; }
  if (action === 'back') { message=''; lastError=null; if (nav.depth > 1) goBack(); else render(); return; }
  if (action === 'signin') { message=''; lastError=null; render(); root.querySelector('#credential')?.focus(); return; }
  if (action === 'fix') {
    const field = root.querySelector('[aria-invalid="true"], main form input:not([type=hidden]), main form select');
    field?.scrollIntoView?.({block: 'center'}); field?.focus?.(); return;
  }
  if (action === 'go:prefs') { run(async () => { prefsFlow = {...await session.get('/api/v1/profile/date-preferences')}; }); return; }
  if (action?.startsWith('go:')) { message=''; lastError=null; navigateTo(action.slice(3)); return; }
  message=''; lastError=null; render();
}
async function run(action, {retry=false}={}) {
  if(busy)return;busy=true;message='';messageKind='info';retryAction=null;lastError=null;
  runPress = Date.now() - lastPressAt < 400 ? lastPress : null;    // one-loader: only a press that just started this action
  render();
  const before = {journey, week: weekSummary};
  const savedBefore = savedFlag();
  let failed = false;
  try {
    await action();
    formDirty = ['boundaries','expectations'].includes(nav.current.key) && !!Object.keys(screenData?._drafts||{}).length;
    if(['boundaries','expectations'].includes(nav.current.key))screenDirty=formDirty;
    // 7 + 16: a screen whose own save was just confirmed by the server ("Saved." by its
    // button) also gets the short "Saved ✓" toast and a light tap.
    const savedNow = !savedBefore && savedFlag();
    if (savedNow && !message) message = 'Saved';
    const h = savedNow ? 'tap' : forOutcome({message}); if (h) haptics[h]();   // 16
  }
  catch(e) {
    failed = true;
    const c = classify(e);
    lastError = e; errors.report(e);                       // e2e-flow 4/5: catalogue words; code-only to Sentry
    message = errors.sentence(e); messageKind = 'error';
    if (retry && c.kind === 'network') retryAction = () => run(action, {retry:true});   // loads only, never a mutation
    haptics.error();   // dec3 phone fixes (owner, 3 Dec; deliberately changed): one short error haptic with the calm message
    if (datePrefs.isPrompt(e)) {          // client answer 3: ask for them right here, then retry
      try { prefsFlow = {...await session.get('/api/v1/profile/date-preferences'), _prompt: e.message}; message = ''; }
      catch { /* keep the server's message on screen */ }
    }
    // e2e-flow 12: an expired session goes to sign-in and comes back to the same screen
    // afterwards (kept in memory only); a locked/revoked account gets its own screen.
    const blocked = ['account_locked', 'session_revoked'].includes(e?.code);
    if (c.kind === 'auth' || blocked) {
      if (journey && !signupActive && nav.current.key !== 'dashboard' && !blocked) pendingLink = {kind:'screen', key:nav.current.key, params:nav.current.params};
      if (blocked) { accountBlock = e.code; message = ''; lastError = null; }
      journey=null;profile=null;signupActive=false;avatarSheetOpen=false;nav.resetTo('dashboard');lastGood.clear();offlineKey=null;
    }
    else if (c.kind === 'conflict') { try { await reloadCurrent(); } catch {} }
  }
  finally {
    busy=false;runPress=null;revealPending=true;   // forms A4: bring the result into view
    // ui-ux 9: a moment only for a change the server has confirmed (never on start-up).
    let moment = !failed && !booting ? success.detect(before, {journey, week: weekSummary}) : null;
    // dec3 (P0): never "You are verified" over a running avatar step; load() shows it once on the way Home.
    if (moment === 'verified' && signupActive) { verifiedMomentDue = true; moment = null; }
    if (moment) { successKey = moment; haptics[success.MOMENTS[moment].haptic]?.(); }
    render();
    openPendingLink();
    if (!failed && journey) schedulePrefetch();
  }
}

wireKeyboardScroll();
// Poll server time on both native platforms. Never advance time from a device,
// overwrite an edited form, or interrupt a playing walkthrough.
async function refreshAcceleratedClock() {
  if (busy || !journey || document.hidden) return false;
  const before = paintCount;
  backgroundDepth += 1;
  try { await backgroundRefresh(); } finally { backgroundDepth -= 1; }
  return paintCount !== before;
}
async function backgroundRefresh() {
  if(signupActive){
    try{
      const changed=await signup.refreshStatus();
      // speed-verify Part B: the server marked the member verified -> straight to Home (with the success moment).
      if(signupActive&&!busy&&await signup.handoff()==='home'){await run(async()=>{await load();});return;}
      if(changed&&signupActive&&!busy)render();
    }catch{}
    return;
  }
  // A newly captured private selfie is unsaved screen memory. App-resume or
  // clock polling must not replace its preview while the person reviews it.
  if (nav.current.key==='avatar' && screenData?._stagedSelfie) return;
  if (identityDraft.pending()) return;
  try {
    if(nav.current.key==='verify' && verificationScreen.canAutoRefresh(screenData) && !document.querySelector('#avatar-consent:checked') && !screenDirty && !document.activeElement?.closest?.('form')) {
      const nextVerification=await verificationScreen.load(session);
      if(nav.current.key==='verify' && !busy && !screenDirty && !document.activeElement?.closest?.('form') && JSON.stringify(nextVerification)!==JSON.stringify(screenData)) {screenData={...nextVerification,_verificationFolds:[...root.querySelectorAll('.verification-fold[open]')].map(e=>e.id)};render();}
    }
    const next = await session.get('/api/v1/journey/status');
    if (progressKey(next) === progressKey(journey)) return;
    if (nav.current.key==='reach' && !next.surfaces?.find(s=>s.key==='reach')?.eligible) {
      journey=next;screenDirty=false;clockPending=false;
      message='REACH is now paused for match review or your date. Unsaved filters were not applied.';
      nav.resetTo('dashboard');render();return;
    }
    if (screenDirty || root.querySelector('video') && [...root.querySelectorAll('video')].some(v=>!v.paused)) {
      clockPending=true;
      const hint=root.querySelector('.accelerated-banner .hint, .rehearsal-banner .hint');
      if(hint) hint.textContent='Your journey has changed. Your unsaved screen is preserved. Save your edits, then refresh.';
      return;
    }
    // next-fixes item 10: was run(reloadCurrent), which showed the busy state and cleared the screen data (a skeleton)
    // before the same content came back. A quiet reload keeps the screen until the new data has arrived.
    const previous = journey;
    await reloadCurrent({quiet: true});clockPending=false;render();
    if (native && journey?.clock?.held && !document.hidden && previous?.next_action &&
        (previous.next_action.headline!==journey.next_action?.headline || previous.next_action.body!==journey.next_action?.body)) {
      const {plugin}=await localNotifications();
      if (!plugin || (await plugin.checkPermissions()).display!=='granted') return;
      const {preferences}=await session.get('/api/v1/settings/notifications');
      const alert=realLife.milestoneAlert(previous, journey, preferences);
      if (alert && !document.hidden) await plugin.schedule({notifications:[alert]}).catch(()=>{});
    }
  } catch {
    if(nav.current.key==='verify'&&screenData&&!busy){screenData={...screenData,_statusError:'Status updates paused. Check your connection.'};render();}
  }
}
// next-fixes item 10: one self-scheduling poll instead of a fixed interval. 15 s while things change, doubling to
// 60 s while nothing does; nothing at all while the app is hidden or the screen is off (document.hidden); after a
// resume it starts again at 15 s (the resume itself did one quiet refresh).
const POLL_GAPS_MS = [15000, 30000, 60000];
let pollTimer = null, quietPolls = 0;
function schedulePoll(gap = POLL_GAPS_MS[Math.min(quietPolls, POLL_GAPS_MS.length - 1)]) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    if (document.hidden) { pollTimer = null; return; }          // paused; onForeground restarts it
    let changed = false;
    try { changed = await refreshAcceleratedClock(); } catch { changed = false; }
    quietPolls = changed ? 0 : quietPolls + 1;
    schedulePoll();
  }, gap);
}
schedulePoll();
// bgv-results 6b: while a provider step runs, the Verification screen asks for a refresh every 5 s
// (verification.schedulePoll: only while something is running and the app is visible). It is a
// background refresh: the scroll, focus and open sections stay where the member left them.
window.addEventListener('dhashu:verify-poll', () => { refreshAcceleratedClock(); });
const resumeGuard=createResumeGuard({
  session,
  isSignedIn:()=>!!journey,
  // bgv-results "Scroll jump": the privacy cover replaces the page while the app is away; the member's
  // place (scroll anchor + open sections) is put back when it lifts.
  setCovered:value=>{if(resumeCovered!==value){const keep=value?keepView.snapshot(root):null;if(keep)coverKeep=keep;resumeCovered=value;render();if(!value&&coverKeep){keepView.restore(root,coverKeep);coverKeep=null;}}},
  onResumed:async()=>{
    backgroundDepth+=1;
    try{
      if(busy)return;
      if(!signupActive && nav.current.key==='ceremony' && screenData?.step==='face' && screenData.identity?.live_check?.session_id){
        const ctx=buildCtx();
        await run(()=>ceremonyScreen.checkLive(ctx,true));
      }else if(!signupActive && nav.current.key==='pay' && screenData?.purchase_id){
        const ctx=buildCtx();
        await run(()=>payScreen.onReturn(ctx));
      }else if(!['boundaries','expectations'].includes(nav.current.key)||!formDirty){
        await reloadCurrent({quiet:true});render();
      }
    }catch{}finally{backgroundDepth-=1;}
  },   // next-fixes item 10: one quiet refresh   // reloadCurrent() loads journey + the current screen; bgv-results: a resume keeps the scroll and open sections
  onSignedOut:async()=>{journey=null;profile=null;screenData=null;message='Your session ended. Please sign in again.';render();},
  appLock:()=>appLock,
  onLocked:async()=>{appLocked=true;lockEpisode+=1;},
});
function onForeground(active){
  // next-fixes item 10: onResumed already reloaded quietly; a second refresh here made every resume load twice.
  resumeGuard.handle(active).then(state=>{if(active&&state==='resumed'){quietPolls=0;schedulePoll();}}).catch(()=>{});
  if(!active){clearTimeout(pollTimer);pollTimer=null;}
}
document.addEventListener('visibilitychange',()=>{if(!native)onForeground(!document.hidden);});
if(native) import('@capacitor/app').then(({App})=>App.addListener('appStateChange',({isActive})=>onForeground(isActive)));
// ── ui-ux 5: Android hardware back ──────────────────────────────────────
// Closes whatever is on top first; on Home (or sign-in) it asks before exiting.
async function handleBack() {
  if (closeSafety()) return 'close-safety';
  const action = decideBack({
    fullscreen: !!document.fullscreenElement,
    confirmOpen: confirmOpen(), cropperOpen: cropper.isOpen(), successOpen: !!(journey && successKey),
    sheetOpen: avatarSheetOpen, flowOpen: !!(journey && (deleteFlow || prefsFlow)),
    editorOpen: !!(journey && !signupActive && root.querySelector('#p-close-editor')),
    otpOpen: !journey && !!challenge,
    welcomeIndex: !journey && welcomeOpen ? welcomeIndex : 0,
    signupStep: journey && signupActive ? signup.currentStep() : 0,
    depth: nav.depth, signedIn: !!journey && !signupActive, currentKey: nav.current.key,
  });
  switch (action) {
    case 'exit-fullscreen': document.exitFullscreen?.().catch?.(() => {}); return action;   // the player stays inline
    case 'close-confirm': closeConfirm(); return action;
    case 'close-cropper': cropper.cancel(); return action;
    case 'close-success': successKey = null; render(); return action;
    case 'close-sheet': avatarSheetOpen = false; render(); return action;
    case 'close-flow': deleteFlow = null; prefsFlow = null; render(); return action;
    case 'close-editor': root.querySelector('#p-close-editor')?.click(); return action;
    case 'close-otp': challenge = null; existingAccount = ''; message = ''; render(); return action;
    case 'welcome-prev': welcomeIndex -= 1; render(); return action;
    case 'signup-prev': (root.querySelector('#signup-pay-back') || root.querySelector('#signup-reach-back') || root.querySelector('#signup-back'))?.click(); return action;
    case 'pop': await goBack(); return action;
    case 'home-tab': await navigateTo('dashboard'); return action;
    default:
      if (await confirmAction(PRESETS.exit)) import('@capacitor/app').then(({App}) => App.exitApp()).catch(() => {});
      return 'exit';
  }
}
if (native) import('@capacitor/app').then(({App}) => App.addListener('backButton', () => { handleBack(); })).catch(() => {});

// ── ui-ux 5 + 14: edge swipe-back on inner screens, pull-to-refresh on Home/Reach/Week ──
function hidePull() { pullEl.style.opacity = '0'; pullEl.classList.remove('is-refreshing'); }
const pullEl = (() => { const host = document.createElement('div'); host.innerHTML = renderPullIndicator(); const el = host.firstElementChild; document.body.appendChild(el); return el; })();
wireGestures(document, {
  canSwipeBack: () => !!journey && !busy && !signupActive && !avatarSheetOpen && nav.depth > 1,
  onSwipeBack: () => { goBack(); },
  canPull: () => !!journey && !busy && !signupActive && !avatarSheetOpen && !successKey && !deleteFlow && !prefsFlow && ['dashboard', 'reach', 'week'].includes(nav.current.key),
  // one-loader: the pull indicator stays (spinning) until the refresh has really finished.
  onPull: () => { pullRefreshing = true; lastPressAt = 0; run(reloadCurrent, {retry: true}).finally(() => { pullRefreshing = false; hidePull(); }); },
  indicator: (distance, refreshing) => {
    pullEl.classList.toggle('is-refreshing', refreshing);
    pullEl.style.opacity = refreshing ? '1' : String(Math.min(1, distance / PULL_PX));
    pullEl.style.transform = `translateY(${refreshing ? 0 : distance - 40}px) rotate(${distance * 4}deg)`;
  },
});

// ── ui-ux 6: dhashu:// deep links ───────────────────────────────────────
function openRoute(route) {
  navigateTo(route.key, route.params);
}
function openLink(url) {
  const route = deepLinks.parse(url);
  if (!route) return;
  if (route.kind === 'agreement-return') {
    faceReturned();
    paymentHelpers.browser.close();
    if (busy || booting || !journey) { pendingLink=route; return; }
    if (!signupActive && nav.current.key==='ceremony' && (nav.current.params?.planId || ['contact_share','relationship_entry'].includes(nav.current.params?.kind))) {
      const ctx=buildCtx();
      run(()=>ceremonyScreen.checkLive(ctx,true));
    } else if (!signupActive) {
      // Cold launch. Only the signed-in member's current plan and the server's
      // existing live session can be resumed. The return URL carries no proof.
      const plan = journey.current_date_plan;
      if (plan?.id && plan.status==='pending_signatures' && !plan.venue_step) {
        const ctx=buildCtx(), params={planId:plan.id};
        run(async () => {
          const fresh=await ceremonyScreen.checkLive({...ctx, params, patch() {}},true);
          if (fresh && !pendingLink) pendingLink=fresh.step==='face'
            ? {kind:'screen',key:'ceremony',params} : {kind:'screen',key:'plan'};
        });
      } else if(journey.current_lock_in?.id || journey.next_action?.sharing_pair_id){
        const ctx=buildCtx(), lockInId=journey.current_lock_in?.id || journey.next_action.sharing_pair_id;
        run(async()=>{
          for(const kind of journey.current_lock_in ? ['relationship_entry','contact_share'] : ['contact_share']){
            const params={lockInId,kind,returnTo:kind==='relationship_entry'?'gate':'guru'};
            let existing;
            try { existing=await ceremonyScreen.load(session,params); }
            catch(e){if(e.status===401)throw e;continue;}
            if(!ctx.isCurrent())return;
            if(existing.step!=='face'||!existing.identity?.live_check?.session_id)continue;
            await ceremonyScreen.checkLive({...ctx,params,patch(){}},true);
            if(!pendingLink)pendingLink={kind:'screen',key:'ceremony',params};
            return;
          }
          if(!pendingLink)pendingLink={kind:'screen',key:plan?.id?'plan':'week'};
        });
      } else navigateTo(plan?.id ? 'plan' : 'week');
    }
    return;
  }
  // payments-verify: back from the hosted checkout or from DigiLocker. Close the in-app
  // browser and ask the server for the result; the link itself proves nothing.
  if (route.kind === 'pay-return' || route.kind === 'digilocker-return' || route.kind === 'face-return') {
    // bgv-results 6c: the return link wins over the browser-closed listener (handled once, not twice).
    if (route.kind === 'digilocker-return') digilockerReturned();
    if (route.kind === 'face-return') faceReturned();
    paymentHelpers.browser.close();
    const params = route.kind === 'face-return' ? {faceReturn: true} : {digilockerReturn: true};
    if (booting || !journey) { pendingLink = route.kind !== 'pay-return' ? {kind: 'screen', key: 'verify', params} : route; return; }   // the app was closed while paying: show where the payment stands
    if (route.kind === 'pay-return') {
      if (signupActive) { signup.onPayReturn().then(() => render()).catch((e) => { message = errors.sentence(e); messageKind = 'error'; render(); }); return; }
      if(busy){pendingLink=route;return;}
      const ctx=buildCtx();
      if (nav.current.key === 'pay' && (!route.purchase || !screenData?.purchase_id || route.purchase===screenData.purchase_id))
        run(()=>payScreen.onReturn(ctx));
      else run(async()=>{
        const key=await payScreen.resumeTarget(session,journey.current_lock_in?.id,route.purchase);
        if(ctx.isCurrent()&&!pendingLink)pendingLink={kind:'screen',key};
      });
      return;
    }
    // signup-pay: back from DigiLocker (or the live face check) during sign-up: stay in sign-up, step 4.
    if (signupActive) { run(() => signup.onDigilockerReturn(params)); return; }
    if (nav.current.key === 'verify') {
      const previous=screenData;
      screenData = {...(screenData || {}), _returning: params.faceReturn ? 'face' : 'digilocker'};
      render();
      run(async()=>{screenData=await verificationScreen.load(session,{...params,previous});}); }
    else navigateTo('verify', params);
    return;
  }
  if (booting || bootSlow) { pendingLink = route; return; }                 // decided once start-up knows who is signed in
  const what = deepLinks.decide(route, !!journey && !signupActive);
  if (what === 'open') openRoute(route);
  else if (what === 'defer') { pendingLink = route; if (journey && signupActive) return; message = 'Sign in to continue.'; messageKind = 'info'; render(); }
  else if (what === 'signup') { inviteCode = route.code; authIntent = 'signup'; welcomeOpen = false; codeLogin = false; render(); }
  else if (what === 'already-member') { message = 'You already have an account, so this invite is not needed.'; messageKind = 'info'; render(); }
}
function openPendingLink() {
  if (!pendingLink || busy || booting || bootSlow) return;
  const route = pendingLink;
  if (route.kind==='date-verified') {
    pendingLink=null;
    if (journey && !signupActive) {
      if (nav.current.key==='ceremony' && nav.depth>1 && nav.peekBelow()?.key==='plan') goBack();
      else navigateTo('plan');
    }
    return;
  }
  if(route.kind==='pay-return' && journey){
    pendingLink=null;
    openLink('dhashu://pay/return?purchase='+(route.purchase||''));
    return;
  }
  if (route.kind==='agreement-return' && journey && !signupActive) {
    pendingLink=null;
    openLink('dhashu://agreement/face');
    return;
  }
  if (route.kind === 'invite') { pendingLink = null; openLink('dhashu://invite/' + route.code); return; }
  // dec3 (P0): the app was CLOSED while the member was in DigiLocker / the live face check, and the
  // return link started it during sign-up. This used to wait forever (sign-up is not "signed in" for
  // deep links), leaving the step "in progress". Sign-up's own Verification step fetches the result.
  const back = route.kind === 'screen' && route.key === 'verify' && (route.params?.digilockerReturn || route.params?.faceReturn);
  if (back && journey && signupActive) { pendingLink = null; run(() => signup.onDigilockerReturn(route.params)); return; }
  if (!journey || signupActive) return;                           // still waiting for sign-in
  pendingLink = null;
  setTimeout(() => openRoute(route));
}
if (native) import('@capacitor/app').then(async ({App}) => {
  App.addListener('appUrlOpen', ({url}) => openLink(url));
  try { const launch = await App.getLaunchUrl(); if (launch?.url) openLink(launch.url); } catch { /* no launch link */ }
}).catch(() => {});
// Browser preview / dev only: tests and designers can fire a link without a phone.
if (preview || import.meta.env.DEV) window.addEventListener('dhashu:link', (e) => openLink(e.detail));
if (preview || import.meta.env.DEV) window.__dhashuBack = handleBack;

render();
hideNativeSplash();   // ui-ux 1: the in-app splash is on screen now
// mon-sentry: crash reporting only when the build sets VITE_SENTRY_DSN (no-op otherwise).
if(import.meta.env.VITE_SENTRY_DSN)startMonitoring().then(()=>{if(unfinishedStep)errors.reportCrash(new Error('App closed during native step: '+unfinishedStep),'native:'+unfinishedStep);}).catch(()=>{});
// Emulator dev build only (see devLogin.js); removed from all other builds.
async function loadDevUsers(){
  if(import.meta.env.MODE!=='emulator'||!devLogin)return;
  try{devPicker={users:await devLogin.loadUsers(session),error:''};}
  catch(e){devPicker={users:null,error:(e?.message||'Local users unavailable.')+' Is the backend running with DHASHU_LOCAL_HARNESS=1?'};}
}
// ui-ux 1: start-up. The splash stays until the saved session is checked and the first
// load has finished. Sign-in appears only after a real refusal; a bad network keeps the
// saved login and shows "Can't reach DhaShu" with Retry instead.
// Fix 5 ("Checking your session" for 1–5 minutes): on a slow network the splash waited for the version check
// (a read with retries), then the token refresh (up to 4 tries of 15 s plus back-off) and then the first load,
// one after another. Now the version check gets VERSION_WAIT_MS (its answer still applies when it comes), and
// after BOOT_WAIT_MS the splash gives way to "Still connecting" with Retry while start-up carries on in the
// background and opens where the member left off as soon as DhaShu answers. Only a real refusal (401 / revoked)
// leads to sign-in; nothing waits on the network with the UI blocked.
let bootRun=0;
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function boot(){
  booting=true;bootSlow=false;bootError='';busy=true;message='';
  const run_=++bootRun;
  render();
  const work=bootWork(run_);
  const slow=await Promise.race([work.then(()=>false,()=>false),pause(BOOT_WAIT_MS).then(()=>true)]);
  if(slow&&run_===bootRun&&booting){
    booting=false;busy=false;bootSlow=true;render();   // never a frozen splash; Retry starts again
    await work.catch(()=>{});
  }
  if(run_!==bootRun)return;   // Retry started a newer start-up; it finishes the screen
  bootSlow=false;booting=false;busy=false;render();openPendingLink();
}
async function bootWork(run_){
  let restored=false;
  // e2e-flow 11/15: the installed version (native app info) and the public minimum version.
  const versionChecked=(async()=>{
    appInfo=await versionCheck.installedVersion({native,getInfo:native?async()=>(await import('@capacitor/app')).App.getInfo():null,fallback:appInfo});
    const result=await versionCheck.check({session,current:appInfo.version});
    appConfig=result.config;updateRequired=result.update;
    if(updateRequired&&!booting&&run_===bootRun)render();   // a late answer still shows "Update DhaShu"
  })().catch(()=>{});
  try{
    if(import.meta.env.MODE==='emulator'){devLogin=await import('./devLogin.js');devLogin.enableHarnessSession(session);}
    // speed-verify: the version check and the session restore run side by side.
    const restoring=session.restore().then(value=>({value}),error=>({error}));
    await Promise.race([versionChecked,pause(VERSION_WAIT_MS)]);   // Fix 5: never wait long on the version check
    if(updateRequired)return;
    const outcome=await restoring;
    if(outcome.error){if(import.meta.env.MODE!=='emulator')throw outcome.error;}  // emulator: a stale local token just shows the picker
    else restored=outcome.value;
    if(import.meta.env.MODE==='emulator'&&!restored)await loadDevUsers();
    const needsPasswordStatus=!preview&&!localProxy&&import.meta.env.MODE!=='emulator';
    // speed-verify: Home's data and the password status load together, not one after the other.
    if(restored){const [,status]=await Promise.all([load(),needsPasswordStatus?session.get('/api/v1/auth/password/status'):null]);if(needsPasswordStatus){if(!status.password_set){if(status.can_set)passwordSetup=true;else{phone=status.phone;codeLogin=true;journey=null;profile=null;message='Set your login password: request a fresh code once.';}return;}}if(!signupActive&&profile?.stats?.signup_version===3&&!profile.stats.signup_submitted){await signup.begin();signupActive=true;}}
  }catch(e){
    if(run_!==bootRun)return;   // a newer start-up (Retry) owns the screen
    const c=classify(e);
    if(c.kind!=='auth'&&isOfflineError(e)&&(restored||session.tokens)){journey=null;profile=null;bootError=c.message;}   // still signed in
    else{if(c.kind==='auth'){journey=null;profile=null;signupActive=false;}bootError='';message=c.message;messageKind='error';}
  }
}
boot();
