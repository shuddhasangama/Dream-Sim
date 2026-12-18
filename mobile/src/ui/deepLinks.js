// ui-ux 6: dhashu:// deep links (docs/DEEP_LINKS.md). Only a fixed list of
// destinations is accepted; anything else is ignored. Member screens still need
// sign-in: a link that arrives while signed out is remembered (in memory only) and
// opened right after sign-in.
export const SCHEME = 'dhashu:';
export const ROUTES = {
  home: 'dashboard', dashboard: 'dashboard', reach: 'reach', week: 'week', guru: 'guru',
  verify: 'verify', verification: 'verify', settings: 'settings',
  vision: 'vision', stats: 'stats', chemistry: 'chemistry',
  plan: 'plan',   // forms C14: a date reminder opens the date plan
};
const CODE = /^[A-Za-z0-9-]{5,20}$/;

// -> {kind:'screen', key} | {kind:'invite', code} | null
export function parse(url) {
  let u;
  try { u = new URL(String(url)); } catch { return null; }
  if (u.protocol !== SCHEME) return null;
  // dhashu://reach -> host 'reach'; dhashu:///reach or dhashu:reach -> pathname.
  const parts = [u.host, ...u.pathname.split('/')].map((p) => decodeURIComponent(p || '').trim()).filter(Boolean);
  const [first, second] = parts;
  if (!first) return {kind: 'screen', key: 'dashboard'};
  if (first.toLowerCase() === 'invite') return second && CODE.test(second) ? {kind: 'invite', code: second.toUpperCase()} : null;
  // payments-verify: dhashu://pay/return?purchase=<id> (back from the hosted checkout) and
  // dhashu://verify/digilocker (back from DigiLocker). Only the fixed shapes are accepted;
  // the purchase id is a 32-hex value, and nothing in the link is trusted as a result.
  if (first.toLowerCase() === 'pay') {
    if (second !== 'return') return null;
    const purchase = u.searchParams.get('purchase') || '';
    return {kind: 'pay-return', purchase: /^[a-f0-9]{32}$/.test(purchase) ? purchase : null};
  }
  if (['verify', 'verification'].includes(first.toLowerCase()) && second === 'digilocker') return {kind: 'digilocker-return'};
  // bgv-results 6c: dhashu://verify/face, back from the Signzy live face check (its redirectUrl page).
  if (['verify', 'verification'].includes(first.toLowerCase()) && second === 'face') return {kind: 'face-return'};
  if (first === 'agreement' && second === 'face' && parts.length === 2) return {kind:'agreement-return'};
  const key = ROUTES[first.toLowerCase()];
  return key ? {kind: 'screen', key} : null;
}

// What to do with a parsed link right now.
//   signed out + screen  -> remember it, show sign-in ('defer')
//   signed out + invite  -> open sign-up with the code ('signup')
//   signed in  + screen  -> open it ('open')
//   signed in  + invite  -> nothing to redeem: tell the member ('already-member')
export function decide(route, signedIn) {
  if (!route) return 'ignore';
  if (['pay-return', 'digilocker-return', 'face-return'].includes(route.kind)) return signedIn ? 'return' : 'defer';
  if (route.kind === 'invite') return signedIn ? 'already-member' : 'signup';
  return signedIn ? 'open' : 'defer';
}
