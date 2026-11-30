// guru-batch extra D: voice input for the Guru message box, using the phone's own speech
// service through @capacitor-community/speech-recognition (pinned 7.0.1). The words go into
// the message box for the member to read and edit; nothing is ever sent automatically.
// Privacy: the phone's speech service (Google on Android) processes the audio; DhaShu never
// receives or stores audio. Hidden on the web preview and when the phone has no recogniser.
import {Capacitor, registerPlugin} from '@capacitor/core';
import {confirmAction} from './confirmSheet.js';
import {EXPLAIN, DENIED, nextStep, openAppSettings} from './permissions.js';

let plugin = null;
const load = async () => {
  if (!Capacitor.isNativePlatform()) return null;
  if (!plugin) plugin = (await import('@capacitor-community/speech-recognition')).SpeechRecognition;
  return plugin;
};
export function _setPluginForTest(p) { plugin = p; }

export async function available(get = load) {
  try { const p = await get(); return !!(p && (await p.available()).available); } catch { return false; }
}

// Explains first, asks the system, then listens once. Returns the words, or '' (cancelled,
// denied, nothing heard). Denied for good -> offers the phone's Settings.
export async function listen({get = load, ask = confirmAction, openSettings = () => openAppSettings(registerPlugin('AppSettings'))} = {}) {
  try {
    const p = await get();
    if (!p) return '';
    let state = (await p.checkPermissions()).speechRecognition;
    if (nextStep(state) === 'explain') {
      if (!(await ask(EXPLAIN.microphone))) return '';
      state = (await p.requestPermissions()).speechRecognition;
    }
    if (nextStep(state) !== 'go') { if (await ask(DENIED.microphone)) await openSettings(); return ''; }
    const result = await p.start({language: 'en-IN', maxResults: 1, partialResults: false, popup: true, prompt: 'Speak your message'});
    return String(result?.matches?.[0] || '').trim();
  } catch {
    return '';
  }
}
