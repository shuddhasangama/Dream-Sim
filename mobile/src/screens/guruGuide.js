// Launch Guru has no composer, voice, provider, chat history or payment path.
// The server supplies preset activity IDs and explicitly shared debrief flags.
import {SUPPORT_EMAIL} from '../config.js';
import {pageExplainer} from '../explainers.js';
import {markSeen, supportCard} from './guruCommon.js';
import {skeleton} from '../ui/skeleton.js';
export {BADGE_FLAG, hasBadge} from './guruCommon.js';

const interests = new Map([
  ['Cooking', 'What dish reminds you of home, and who makes it best?'],
  ['Hiking', 'What view would make an early morning hike worth it for you?'],
  ['Salsa', 'What song makes you want to get up and dance?'],
  ['Tennis', 'Would you rather play a friendly rally or keep score?'],
  ['Yoga', 'What helps you slow down after a busy day?'],
  ['Photography', 'If you could capture one ordinary moment from this week, what would it be?'],
  ['Board games', 'Which board game brings out your competitive side?'],
  ['Live gigs', 'Who would you love to see play live in a small venue?'],
  ['Cycling', 'What would be your ideal stop on a Sunday bike ride?'],
  ['Pottery', 'If we tried pottery, what would you want to make first?'],
  ['Stand-up', 'What kind of joke makes you laugh every time?'],
  ['Scuba diving', 'What would you most like to spot underwater?'],
  ['Running', 'Do you like running with music, a friend, or just your thoughts?'],
  ['Swimming', 'Would you pick a quiet pool or a day at the beach?'],
  ['Badminton', 'What would make a game of doubles fun for you?'],
  ['Football', 'What is a football moment you still remember?'],
  ['Cricket', 'What would your ideal match day look like?'],
  ['Basketball', 'Would you rather shoot hoops or watch a close game?'],
  ['Fitness training', 'What makes a workout feel fun for you?'],
  ['Reading', 'Which book would you love to read again for the first time?'],
  ['Movies', 'Which film could you happily watch again tonight?'],
  ['Music', 'What song would you put first on a weekend playlist?'],
  ['Painting', 'What place would you love to paint?'],
  ['Gardening', 'What would you grow if you had a sunny balcony?'],
  ['Travel', 'Where would you go for a day trip with no itinerary?'],
  ['Volunteering', 'Which local cause would you like to spend a Saturday helping?'],
  ['Gaming', 'What game would you teach someone who has never played?'],
  ['Walking', 'What do you like to notice when you explore a new neighbourhood?'],
]);
const general = [
  'What was the best small moment of your week?',
  'What does a perfect slow Sunday look like to you?',
  'What is something you would love to learn this year?',
];
export function starters(activities) {
  const shared = Array.isArray(activities) ? [...new Set(activities)].filter(a => interests.has(a)) : [];
  return [...shared.map(a => [`Chemistry · ${a}`, interests.get(a)]), ...general.map(q => ['Conversation starter', q])];
}

const questions = [
  ['How does matching work?', 'DhaShu considers both people’s preferences. Open Week to review a match. You can like or pass. A pair forms only when you both show interest.'],
  ['What matters most to me in a partner?', 'Think of a time you felt understood. What did the other person do? Pick two things you want to see regularly, like listening well or keeping plans.'],
  ['How do I describe my ideal week together?', 'Try “I like a quick call after work and a relaxed weekend plan. I also like an evening to myself. What rhythm works for you?”'],
  ['How do we plan a first date?', 'Compare your availability, budget and food preferences. Agree on a public place and a time you both feel comfortable with. Check the plan before you sign.'],
  ['What if we want different next steps?', 'You can take time. Ask “What would another date help us understand?” Reviewing options here does not accept a date. Return to Date Debrief to decide. Either person can end the pairing.'],
  ['Do I need to share my contact details?', 'No. You can decline a request. Agreeing to a date doesn’t mean agreeing to share a phone number or social account.'],
  ['What can Guru do?', 'Guru offers free, prewritten answers, conversation starters and Date Debrief. Only you decide what to say to your match and how to proceed.'],
];

export async function load(session) {
  return session.get('/api/v1/guidance');
}

function debrief(data, journey, safe) {
  const date = data.date_context;
  const phase = date?.phase || data.topic_stage;
  const review = phase === 'next_step_agreement';
  const ready = journey?.surfaces?.some(s => s.key === 'debrief' && s.eligible && s.request);
  const open = ready && (review || phase === 'debrief');
  const shared = date?.shared_feedback;
  const flags = [['Green flags',shared?.green_flags],['Red flags',shared?.red_flags]]
    .filter(([,items])=>Array.isArray(items) && items.length)
    .map(([label,items])=>`<h4>${label}</h4><ul>${items.map(f=>`<li>${safe(f)}</li>`).join('')}</ul>`).join('');
  const copy = review ? 'You can take time or end the pairing. Another date needs two yeses.'
    : open ? 'Pick what went well, note any concerns and choose your next step. Your match will see the green and red flags you submit.'
    : phase === 'post_debrief' ? 'Check Week for the latest on your date and next steps.'
    : 'After a confirmed date, come back here to reflect and choose what happens next.';
  return `<section class="card guide-debrief">
    <h2>Date Debrief</h2><p>${copy}</p>
    ${open ? `<button class="primary" type="button" data-nav="debrief">${review ? 'Review next steps' : 'Open Date Debrief'}</button>` : ''}
    ${flags.length ? `<h3>Flags from your match</h3>${flags}` : ''}
  </section>`;
}

export function render({data, safe, journey}) {
  if (!data) return skeleton('guru');
  const options = starters(data.date_context?.shared_activities);
  const [topic, question] = options[0];
  const review = (data.date_context?.phase || data.topic_stage) === 'next_step_agreement';
  return `<div class="guru-guide">
    <section class="p-guru-header guru-head">
      <div class="guru-avatar guru-orb" aria-hidden="true">G</div>
      <div class="guru-head-text"><h1 class="guru-name">Guru</h1><span class="p-guru-role">Free dating guide</span></div>
      <button type="button" class="text-button guru-help-link" aria-controls="guru-support" aria-expanded="false">Need help?</button>
    </section>
    ${pageExplainer('guru', safe)}
    ${debrief(data, journey, safe)}
    <section class="card guide-starter" aria-label="Conversation starter">
      <div aria-live="polite" aria-atomic="true"><span class="eyebrow">${safe(topic)}</span>
      <p>“${safe(question)}”</p></div>
      <button type="button" class="secondary" data-another>Another question</button>
    </section>
    <section class="card guide-faq"><h2>Pick a question</h2>
      ${questions.map(([q, a], i) => `<details name="guide" ${review && i === 4 ? 'open' : ''}><summary>${safe(q)}</summary><p>${safe(a)}</p></details>`).join('')}
    </section>
    <p class="guide-contact">Something else? Email <a href="mailto:${SUPPORT_EMAIL}">${SUPPORT_EMAIL}</a></p>
  </div>`;
}

export function bind(root, {data, journey, navigateTo, safe}) {
  const guide = root.querySelector('.guru-guide');
  if (!guide) return;
  markSeen(journey, null);
  const options = starters(data.date_context?.shared_activities);
  let index = 0;
  guide.querySelector('[data-another]').addEventListener('click', () => {
    index = (index + 1) % options.length;
    const [label, prompt] = options[index];
    guide.querySelector('.guide-starter .eyebrow').textContent = label;
    guide.querySelector('.guide-starter p').textContent = `“${prompt}”`;
  });
  const help = guide.querySelector('.guru-help-link');
  const close = () => {
    guide.querySelector('#guru-support')?.remove();
    help.setAttribute('aria-expanded', 'false');
    help.focus();
  };
  help.addEventListener('click', () => {
    if (guide.querySelector('#guru-support')) return close();
    guide.querySelector('.guru-head').insertAdjacentHTML('afterend', supportCard(safe));
    help.setAttribute('aria-expanded', 'true');
    const card = guide.querySelector('#guru-support');
    card.querySelector('[data-support="report"]').addEventListener('click', () => navigateTo('report'));
    card.querySelector('[data-support="close"]').addEventListener('click', close);
    card.focus();
  });
}
