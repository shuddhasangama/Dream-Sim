// guru-batch extra D: voice input for the Guru message box, using the phone's own speech
// service through @capacitor-community/speech-recognition (pinned 7.0.1). The words go into
// the message box for the member to read and edit; nothing is ever sent automatically.
// Privacy: the phone's speech service (Google on Android) processes the audio; DhaShu never
// receives or stores audio, only the final words the member chooses to send.
//
// quick-fixes bug 4 (owner, phone 2 Dec: red "…not implemented" error on the mic): the plugin proxy was
// RETURNED from an async function, so awaiting it made the engine call proxy.then(), which Capacitor
// answers with an unhandled "SpeechRecognition.then() is not implemented on android" rejection; the app
// showed that as a red error and the recogniser never started (same trap as LocalNotifications, main.js).
// The plugin now always travels inside a plain holder {plugin}. Listening shows live partial words in the
// box, stops on a second tap or on silence, and never sends. Web: the browser's Web Speech where it exists.
// Not available or not allowed: a calm line (UNAVAILABLE), never a red error.
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {Capacitor, registerPlugin} from '@capacitor/core';
import {confirmAction} from './confirmSheet.js';
import {EXPLAIN, DENIED, nextStep, openAppSettings} from './permissions.js';

export const UNAVAILABLE = "Voice input isn't available on this phone. You can type instead.";
export const LANGUAGE = 'en-IN';

let holder = null;
// Never returns the proxy itself from an async function: always {plugin}.
const load = async () => {
  if (!Capacitor.isNativePlatform()) return {plugin: null};
  if (!holder) holder = import('@capacitor-community/speech-recognition').then((m) => ({plugin: m.SpeechRecognition})).catch(() => ({plugin: null}));
  return holder;
};
// Tests (and older callers) may hand back the plugin object directly; a holder has a "plugin" key.
const unwrap = (value) => (value && typeof value === 'object' && 'plugin' in value ? value.plugin : value) || null;
const webSpeech = (win = globalThis) => win.SpeechRecognition || win.webkitSpeechRecognition || null;

export async function available(get = load, win = globalThis) {
  try { const p = unwrap(await get()); if (p) return !!(await p.available()).available; } catch { /* fall through to the web */ }
  try { return !Capacitor.isNativePlatform() && !!webSpeech(win); } catch { return false; }
}

// Explains first, asks the system, then listens. onPartial(words) gets the live words; the promise
// resolves with the final words, or '' (cancelled, denied, nothing heard, not available).
// controller.stop() ends listening early (the member taps the mic again).
// reason(code): 'unavailable' | 'denied' when nothing could be heard for that reason (for the calm line).
export async function listen({get = load, ask = confirmAction, openSettings = () => openAppSettings(registerPlugin('AppSettings')),
  onPartial = () => {}, onState = () => {}, controller = {}, reason = () => {}, win = globalThis} = {}) {
  let p = null;
  try { p = unwrap(await get()); } catch { p = null; }
  if (!p) return listenWeb({onPartial, onState, controller, reason, win});
  try {
    if (!(await p.available()).available) { reason('unavailable'); return ''; }
    let state = (await p.checkPermissions()).speechRecognition;
    if (nextStep(state) === 'explain') {
      if (!(await ask(EXPLAIN.microphone))) return '';
      expectExternal('permission');
      state = (await p.requestPermissions()).speechRecognition;
    }
    if (nextStep(state) !== 'go') { reason('denied'); if (await ask(DENIED.microphone)) await openSettings(); return ''; }
    if (typeof p.addListener !== 'function') {                       // a plugin without events: one result
      const result = await p.start({language: LANGUAGE, maxResults: 1, partialResults: false, popup: true, prompt: 'Speak your message'});
      return String(result?.matches?.[0] || '').trim();
    }
    return await new Promise((resolve) => {
      let words = '', finished = false;
      const handles = [];
      const finish = async () => {
        if (finished) return; finished = true;
        onState('stopped');
        for (const h of handles) { try { await h?.remove?.(); } catch { /* already removed */ } }
        resolve(words.trim());
      };
      controller.stop = async () => { try { await p.stop(); } catch { /* already stopped */ } finish(); };
      (async () => {
        handles.push(await p.addListener('partialResults', (data) => { words = String(data?.matches?.[0] || words); onPartial(words); }));
        handles.push(await p.addListener('listeningState', (data) => { if (data?.status === 'stopped') finish(); }));
        onState('listening');
        await p.start({language: LANGUAGE, maxResults: 1, partialResults: true, popup: false});
      })().catch(() => { reason('unavailable'); finish(); });
    });
  } catch {
    reason('unavailable');
    return '';
  }
}

// Browser preview / web: Web Speech where the browser has it.
function listenWeb({onPartial, onState, controller, reason, win}) {
  const Recognition = webSpeech(win);
  if (!Recognition) { reason('unavailable'); return Promise.resolve(''); }
  return new Promise((resolve) => {
    let words = '', finished = false;
    const finish = () => { if (finished) return; finished = true; onState('stopped'); resolve(words.trim()); };
    let r;
    try { r = new Recognition(); } catch { reason('unavailable'); finish(); return; }
    r.lang = LANGUAGE; r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
    r.onresult = (e) => { words = [...e.results].map((x) => x[0]?.transcript || '').join(' ').replace(/\s+/g, ' '); onPartial(words.trim()); };
    r.onerror = (e) => { reason(['not-allowed', 'service-not-allowed'].includes(e?.error) ? 'denied' : 'unavailable'); finish(); };
    r.onend = finish;
    controller.stop = () => { try { r.stop(); } catch { /* already stopped */ } finish(); };
    try { onState('listening'); r.start(); } catch { reason('unavailable'); finish(); }
  });
}
