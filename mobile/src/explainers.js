// dec3 batch item 1a: the "How it works" text for each page, in ONE place, written from each page's real rules
// (sources noted per entry). Rendered with the shared ui/explainer.js component.
import {explainer} from './ui/explainer.js';
import {minimumFor} from './screens/chemistry.js';

const PAGES = {
  // week.js nextStepText + howItWorks.js TEST_TIMETABLE (Mon–Wed 12:00 reveals, Wed 18:00 slots, Thu plan & sign).
  week: () => ({title: 'How your week works', chip: 'Weekly', steps: [
    ['Matches arrive', 'One match opens at 12:00 on Monday, Tuesday and Wednesday.'],
    ['Your choice', 'Interested or Pass for each. Nothing is chosen for you.'],
    ['Both interested', 'You become a pair and share the weekend times that suit you.'],
    ['Thursday', 'You agree a time and place from your shared slots, then both sign the plan.'],
    ['Your date and Debrief', 'Meet at the weekend, then share how it went in the Debrief.'],
  ]}),
  // reach.js + app.reach_pool: counts are reciprocal, Stats-only filters, verified-only once you are verified.
  reach: ({unverified, checksOff}) => ({title: 'How REACH counts', chip: 'Live', steps: [
    ['Your filters', 'REACH uses your Stats filters only.'],
    ['Both ways', 'Someone is counted only when you fit what they are looking for too.'],
    ['Who is counted', checksOff ? 'Every member you could be matched with.' : unverified ? 'Before you are verified, unverified members are included so you can see who is around.' : 'Only verified members are counted.'],
    ['Not a booking', 'It shows potential matches, not a reserved date. People who join Wednesday to Sunday join matching the next week.'],
  ]}),
  // chemistry.js minimumFor / chemistry_choices.validate.
  chemistry: ({data}) => ({title: 'How Chemistry works', steps: [
    ['Sort activities', `Sort at least ${minimumFor(data)} activities, from the list or your own.`],
    ['Your partner', 'Mark the ones where your partner’s answer does not matter to you.'],
    ['Saved for matching', 'Your answers are one of the three parts used to choose your weekly matches.'],
  ]}),
  // vision.validate_pillars + vision.js (changes only during Reality Check, disclosed).
  vision: () => ({title: 'How Vision works', steps: [
    ['Choose a plan', 'Pick a preset Twogether plan. Each offers a different mix of kids, intimacy, living together and travelling together.'],
    ['Make it your own', 'Only Custom together lets you change the pillars. Pick at least one of Kids, Cohabitate or Travel. Intimacy is optional.'],
    ['Changing it later', 'Change your plan during Reality Check, Sunday 9pm to Monday 11am. While matched, you can only view your plan.'],
  ]}),
  // home.js statsCompletion, stats_edit.VERIFIED (the checked group) + REACH (filters use Stats).
  stats: () => ({title: 'How Stats work', steps: [
    ['Checked details', 'Age, education, nationality and income band are checked during verification. Employment category is self-declared.'],
    ['Your details', 'Everything else is self-declared. The count shows how many are answered.'],
    ['Used by REACH', 'REACH starts with your profile areas. Change them for matching without editing your profile.'],
  ]}),
  // verification.js steps(): payment → DigiLocker → live face → avatar → background checks.
  verify: () => ({title: 'How verification works', steps: [
    ['Payment', 'One verification payment, with a receipt.'],
    ['DigiLocker', 'Share your Aadhaar details and photo on DigiLocker. If the app doesn’t reopen, return here to continue.'],
    ['Live face check', 'A short live selfie, compared with your DigiLocker photo.'],
    ['Avatar', 'Choose the avatar shown on your profile.'],
    ['Background checks', 'These can run while you finish the other steps, once you share Aadhaar and consent.'],
  ]}),
  // Launch guide.
  guru: () => ({startClosed:true, title: 'How Guru works', steps: [
    ['Pick a question', 'Read a short, prewritten answer. Guru is free and has no live chat.'],
    ['Start a conversation', 'Try a question about a shared interest. Nothing is sent to your match.'],
    ['After a date', 'Choose flags in Date Debrief and decide what you want next. Guru shares the green and red flags you submit with your match.'],
  ]}),
  // payments.js.
  payments: () => ({title: 'How payments work', steps: [
    ['Pay in the app', 'Verification and date plans are paid in a secure window run by our payment partner.'],
    ['Receipts', 'Every payment appears in History with a receipt you can open or share.'],
    ['Refunds', 'See the refund and cancellation policy below.'],
  ]}),
};
export function pageExplainer(key, safe, ctx = {}) {
  const make = PAGES[key];
  // dec3 phone fixes C: on Verification the explainer's numbered steps are the same five steps as "Your steps"
  // right below, so it starts closed there (one step list on screen); Stats also keeps the questions in view on first use.
  return make ? explainer({id: `how-${key}`, startClosed: key === 'verify' || key === 'stats', ...make(ctx)}, safe) : '';
}
export const EXPLAINER_PAGES = Object.keys(PAGES);
