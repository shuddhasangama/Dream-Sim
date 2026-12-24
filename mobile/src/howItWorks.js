export const TEST_TIMETABLE = [
  ['0', 'Monday 10:00', 'REACH / Reality Check'],
  ['3', 'Monday 12:00', 'Match 1 opens'],
  ['6', 'Tuesday 12:00', 'M1 closes · Match 2 opens'],
  ['9', 'Wednesday 12:00', 'M2 closes · Match 3 opens'],
  ['12', 'Wednesday 18:00', 'M3 closes · share weekend Slots'],
  ['15', 'Thursday 12:00', 'Calendar closes · overlap / plan selection'],
  ['18', 'Thursday 18:00', 'Review and sign the agreement'],
  ['21', 'Selected date start*', 'Meet · time rounded up if needed'],
  ['24', 'Date’s Debrief opening*', 'Share flags and your decision'],
  ['27', 'Sunday 21:00', 'Reality Check, if your lock-in has ended'],
  ['30', 'Next Monday 12:00', 'Cross RC close at 11:00 · next cycle'],
];

export function timetable(safe) {
  return `<div class="timetable-scroll"><table class="test-timetable"><caption>Accelerated testing timetable · real elapsed minutes</caption>
    <thead><tr><th>Minutes</th><th>Jump to</th><th>What to do</th></tr></thead>
    <tbody>${TEST_TIMETABLE.map(row=>`<tr>${row.map(v=>`<td>${safe(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <p class="hint">*The shared test clock uses the latest saved weekend date across the test environment, so all partners stay on the same clock. Without a plan, these two checkpoints remain at Thursday 18:00. Debrief opens only for an eligible date.</p>
    <p class="hint">The timetable runs only when your test administrator enables it. It stops at the next Monday. Your choices, consent and signatures are never automated.</p>`;
}

import {videoPlayer, bindVideoPlayers} from './ui/videoPlayer.js';
// dec3 items 1a/2: the shared fold look (explainer-fold) and the one themed player. The source is attached only
// when the fold is opened (in view); the poster image is the bundled frame.
export function howItWorks(safe) {
  return `<details class="card how-it-works explainer-fold has-chevron"><summary><span class="explainer-icon" aria-hidden="true"><i class="icon-slot" data-icon="play" aria-hidden="true"></i></span><strong>How it works · watch the walkthrough</strong><span class="explainer-chevron" aria-hidden="true"><i class="icon-slot" data-icon="expand" aria-hidden="true"></i></span></summary>
    <p>Sign up with your invited number, review your profile, then follow REACH → Week → Calendar → Agreement → Debrief.</p>
    ${videoPlayer({id: 'walkthrough', src: '/media/how-it-works.mp4', poster: '/media/how-it-works-poster.jpg', title: 'How DhaShu works', label: 'DhaShu how it works walkthrough'}, safe)}
    <h3>Your week · India Standard Time (IST)</h3>
    <dl>
      <dt>Monday, Tuesday and Wednesday · 12 PM</dt><dd>Review each new introduction as it opens.</dd>
      <dt>Wednesday · 6 PM</dt><dd>Share your weekend availability.</dd>
      <dt>Thursday · 12 PM</dt><dd>Agree on a time and restaurant together.</dd>
      <dt>Before Friday · 12 AM (midnight)</dt><dd>Both members must finish the first-date agreement by the end of Thursday.</dd>
      <dt>After your date</dt><dd>Complete your debrief and choose what happens next.</dd>
    </dl></details>`;
}

export function bindHowItWorks(root) {
  root.querySelectorAll('.how-it-works').forEach((fold) => bindVideoPlayers(fold));
}
