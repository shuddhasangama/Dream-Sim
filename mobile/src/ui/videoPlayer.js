// dec3 batch item 2: one themed, lazy video player for every video in the app.
// Root causes found for "the video doesn't play / looks broken":
//  - Android WebView shows its own grey placeholder for a <video> with no poster (the Week explainer had none),
//    and the native controls differ per platform (tiny targets, no captions button on Android).
//  - The Week video carried src + preload="metadata" as soon as the fold opened; the welcome video only set its
//    poster on toggle. Nothing paused a playing video when the page went to the background.
//  - The files themselves are fine: H.264 High@4.0, moov first (faststart), served same-origin as video/mp4.
// Now: a poster (image, or a branded one when none exists) with a large terracotta play button; NOTHING is
// downloaded until the member taps play; custom controls (play/pause, seek, time, mute, fullscreen, captions when
// a track exists) that auto-hide while playing; replay at the end; "Video couldn't load. Try again"; pauses when
// hidden or backgrounded; 44 px targets, labels and keyboard (Space/K, arrows, M, F).
import {hydrateIcons} from '../icons.js';
const fmt = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
export function videoPlayer({id, src, poster = '', captions = '', title, label = title, videoClass = ''}, safe) {
  return `<figure class="vp" data-vp="${safe(id)}" data-src="${safe(src)}"${captions ? ` data-captions="${safe(captions)}"` : ''} data-state="idle">
    <div class="vp-stage">
      <video class="vp-video${videoClass ? ' ' + videoClass : ''}" playsinline preload="none" aria-label="${safe(label)}"></video>
      <div class="vp-poster${poster ? '' : ' is-branded'}" aria-hidden="true">${poster ? `<img src="${safe(poster)}" alt="" loading="lazy">` : `<span class="vp-poster-title">${safe(title)}</span>`}</div>
      <span class="vp-sk sk" aria-hidden="true"></span>
      <button type="button" class="vp-big" data-vp-play aria-label="Play video: ${safe(label)}"><i class="icon-slot" data-icon="play" aria-hidden="true"></i></button>
      <div class="vp-end" hidden><button type="button" class="vp-big" data-vp-replay aria-label="Replay video"><i class="icon-slot" data-icon="replay" aria-hidden="true"></i></button></div>
      <div class="vp-error" role="alert" hidden><p>Video couldn't load.</p><button type="button" class="secondary" data-vp-retry>Try again</button></div>
      <div class="vp-controls" role="group" aria-label="Video controls">
        <button type="button" class="vp-btn" data-vp-toggle aria-label="Play"><i class="icon-slot" data-icon="play" aria-hidden="true"></i></button>
        <input type="range" class="vp-seek" min="0" max="1000" value="0" step="1" aria-label="Seek" aria-valuetext="0:00">
        <span class="vp-time" aria-hidden="true">0:00 / 0:00</span>
        <button type="button" class="vp-btn" data-vp-mute aria-label="Mute" aria-pressed="false"><i class="icon-slot" data-icon="volume" aria-hidden="true"></i></button>
        ${captions ? '<button type="button" class="vp-btn" data-vp-cc aria-label="Captions" aria-pressed="true"><i class="icon-slot" data-icon="captions" aria-hidden="true"></i></button>' : ''}
        <button type="button" class="vp-btn" data-vp-full aria-label="Full screen"><i class="icon-slot" data-icon="fullscreen" aria-hidden="true"></i></button>
      </div>
    </div>
  </figure>`;
}
const players = new Set();
let wired = false;
function pauseAll() { players.forEach((v) => { if (v.isConnected && !v.paused) v.pause(); }); }
// dec3 phone fixes E4: a video whose screen was replaced (navigation, a re-render) is detached but would keep playing
// its audio unseen. Detached players are paused and forgotten.
export function pauseDetached() { players.forEach((v) => { if (!v.isConnected) { if (!v.paused) v.pause(); players.delete(v); } }); }
function wireGlobal() {
  if (wired) return; wired = true;
  if (globalThis.MutationObserver && document.body) new MutationObserver(pauseDetached).observe(document.body, {childList: true, subtree: true});
  // Full screen: the button says what it will do; leaving full screen (Back, Esc, the system gesture) keeps the
  // video inline in the same state.
  document.addEventListener('fullscreenchange', () => {
    const on = !!document.fullscreenElement;
    document.querySelectorAll('[data-vp] [data-vp-full]').forEach((b) => b.setAttribute('aria-label', on && b.closest('.vp-stage') === document.fullscreenElement ? 'Exit full screen' : 'Full screen'));
    document.querySelectorAll('[data-vp]').forEach((fig) => fig.classList.toggle('is-fullscreen', !!on && fig.contains(document.fullscreenElement)));
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pauseAll(); });
  globalThis.addEventListener?.('pagehide', pauseAll);
  // Capacitor: the app going to the background.
  import('@capacitor/app').then(({App}) => App.addListener?.('pause', pauseAll)).catch(() => {});
}
export function bindVideoPlayers(root) {
  root.querySelectorAll('[data-vp]').forEach((fig) => {
    if (fig.dataset.bound) return; fig.dataset.bound = '1'; wireGlobal();
    const v = fig.querySelector('video'), seek = fig.querySelector('.vp-seek'), time = fig.querySelector('.vp-time');
    const toggle = fig.querySelector('[data-vp-toggle]'), mute = fig.querySelector('[data-vp-mute]'), cc = fig.querySelector('[data-vp-cc]');
    players.add(v);
    const set = (state) => { fig.dataset.state = state; fig.querySelector('.vp-end').hidden = state !== 'ended'; fig.querySelector('.vp-error').hidden = state !== 'error'; };
    const icon = (btn, name) => { const i = btn.querySelector('[data-icon], svg'); if (i) i.outerHTML = `<i class="icon-slot" data-icon="${name}" aria-hidden="true"></i>`; hydrateIcons(btn); };
    let hideTimer = null;
    const wake = () => { fig.classList.add('show-controls'); clearTimeout(hideTimer); if (!v.paused) hideTimer = setTimeout(() => fig.classList.remove('show-controls'), 2500); };
    const load = () => {
      if (v.getAttribute('src')) return;
      v.src = fig.dataset.src;
      if (fig.dataset.captions) { const t = document.createElement('track'); Object.assign(t, {kind: 'captions', src: fig.dataset.captions, srclang: 'en', label: 'English', default: true}); v.append(t); }
    };
    const play = () => { load(); set('loading'); const p = v.play(); p?.catch?.(() => { if (fig.dataset.state === 'loading') set(v.error ? 'error' : 'paused'); }); };
    fig.querySelector('[data-vp-play]').addEventListener('click', play);
    fig.querySelector('[data-vp-replay]').addEventListener('click', () => { v.currentTime = 0; play(); });
    fig.querySelector('[data-vp-retry]').addEventListener('click', () => { v.removeAttribute('src'); v.querySelectorAll('track').forEach((t) => t.remove()); v.load(); play(); });
    toggle.addEventListener('click', () => (v.paused ? play() : v.pause()));
    v.addEventListener('click', () => (v.paused ? play() : v.pause()));
    v.addEventListener('playing', () => { set('playing'); toggle.setAttribute('aria-label', 'Pause'); icon(toggle, 'pause'); wake(); });
    v.addEventListener('waiting', () => { if (!v.paused) set('loading'); });
    v.addEventListener('pause', () => { if (fig.dataset.state !== 'ended' && fig.dataset.state !== 'error') set('paused'); toggle.setAttribute('aria-label', 'Play'); icon(toggle, 'play'); wake(); });
    v.addEventListener('ended', () => { set('ended'); toggle.setAttribute('aria-label', 'Play'); icon(toggle, 'play'); });
    v.addEventListener('error', () => { if (v.getAttribute('src')) set('error'); });
    v.addEventListener('timeupdate', () => { const d = v.duration || 0; if (d) seek.value = String(Math.round((v.currentTime / d) * 1000)); seek.setAttribute('aria-valuetext', fmt(v.currentTime)); time.textContent = `${fmt(v.currentTime)} / ${fmt(d)}`; });
    v.addEventListener('loadedmetadata', () => { time.textContent = `0:00 / ${fmt(v.duration)}`; });
    seek.addEventListener('input', () => { if (v.duration) v.currentTime = (Number(seek.value) / 1000) * v.duration; wake(); });
    mute.addEventListener('click', () => { v.muted = !v.muted; mute.setAttribute('aria-pressed', String(v.muted)); mute.setAttribute('aria-label', v.muted ? 'Unmute' : 'Mute'); icon(mute, v.muted ? 'mute' : 'volume'); });
    cc?.addEventListener('click', () => { const on = cc.getAttribute('aria-pressed') !== 'true'; cc.setAttribute('aria-pressed', String(on)); [...v.textTracks].forEach((t) => { t.mode = on ? 'showing' : 'hidden'; }); });
    fig.querySelector('[data-vp-full]').addEventListener('click', () => {
      const el = fig.querySelector('.vp-stage');
      if (document.fullscreenElement) document.exitFullscreen?.();
      else if (el.requestFullscreen) el.requestFullscreen().catch(() => v.webkitEnterFullscreen?.());
      else v.webkitEnterFullscreen?.();   // iOS: the video element itself
    });
    fig.addEventListener('pointermove', wake); fig.addEventListener('focusin', wake);
    fig.addEventListener('keydown', (e) => {
      if (e.target.matches('input')) return;
      if (e.key === ' ' || e.key === 'k') { if (e.target.matches('button')) return; e.preventDefault(); v.paused ? play() : v.pause(); }
      else if (e.key === 'ArrowRight' && v.duration) v.currentTime = Math.min(v.duration, v.currentTime + 5);
      else if (e.key === 'ArrowLeft') v.currentTime = Math.max(0, v.currentTime - 5);
      else if (e.key === 'm') mute.click(); else if (e.key === 'f') fig.querySelector('[data-vp-full]').click();
    });
    // Lazy: the source is attached only once the player is in view (its fold opened, or scrolled on screen),
    // with preload="metadata" so a missing file is known before a tap. Nothing at all is fetched before that.
    const inView = () => { if (v.getAttribute('src')) return; v.preload = 'metadata'; load(); };
    const fold = fig.closest('details');
    if (fold) {
      if (fold.open) inView();
      // CI #98: the details "toggle" event is queued (fires a task later), so a closed fold kept playing for a
      // moment. Closing by the summary (tap, Enter or Space all fire click) now pauses at once, before the fold
      // closes; "toggle" still covers a fold closed any other way (code, find-in-page).
      fold.querySelector(':scope > summary')?.addEventListener('click', () => { if (fold.open) v.pause(); });
      fold.addEventListener('toggle', () => { if (fold.open) inView(); else v.pause(); });
    }
    else if (globalThis.IntersectionObserver) { const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); inView(); } }); io.observe(fig); }
    else inView();
  });
}
