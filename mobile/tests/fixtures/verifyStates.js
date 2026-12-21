// verify-screen-reorg: the five Verification states the brief asks for, as the data render() receives.
// Shared by tests/verifyReorg.test.js (string checks) and e2e/verification-layout.spec.js (375 px screenshots).
// Plain data only: no timers, sockets or files, so there is nothing to close.
const identity = {name: 'Test Member', age: 31, dob: '1995-01-01', document_address: 'Test address'};
const paid = {required: true, can_begin: true, state: 'paid'};
const bundle = {enabled: true, consented: true, pan_state: 'received', employment_identifier_available: true, consent_text: 'Consent', declared_age: 31};
const dl = {enabled: true, session: {state: 'complete', identity, field_verifications: {}}};
const faceDone = {enabled: true, operation: 'liveness_secure', state: 'matched'};
const env = 'preproduction';
const res = (operation, state) => ({operation, environment: env, state});
// These states model a server with employment screening switched ON (DHASHU_EMPLOYMENT_CHECK_ENABLED): the
// employment row, PAN lines and wording only show when the server sends employment_check_enabled: true.
const on = {employment_check_enabled: true};
// the server's own rule (bgv_repair.member_status): done = every required check done; running = some check is running
const checks = (court, fir, employment) => ({verified: false, checks_done: [court, fir, employment].every((s) => s === 'done'),
  checks_running: [court, fir, employment].some((s) => s === 'running'),
  checks: [{check: 'court', state: court}, {check: 'fir', state: fir}, {check: 'employment', state: employment}]});

export const states = {
  // nothing paid yet: the Payment step is the only open card
  fresh: {enabled: true, payment: {required: true, can_begin: false, flow: 'checkout', state: 'not_paid', amount: 199900, currency: 'INR', label: 'Verification', unlocks: 'Opens DigiLocker', links: {refund_policy: '/refund-policy'}}, results: []},
  // DigiLocker done, live face check is the member's turn
  midFlow: {...on, enabled: true, environment: env, payment: paid, bundle, digilocker: dl, face: {enabled: true, operation: 'liveness_secure', state: 'not_started', consent_version: 'v1'}, avatar: {enabled: true, state: 'not_started'}, results: []},
  // every step but the background checks is done and the checks are running
  checksRunning: {...on, enabled: true, environment: env, payment: paid, bundle, digilocker: dl, face: faceDone, avatar: {enabled: true, state: 'accepted'},
    results: [res('individual_search', 'queued'), res('fir_search', 'queued'), res('current_employer', 'processing')], status: checks('running', 'running', 'running')},
  // one check needs the member
  needsAttention: {...on, enabled: true, environment: env, payment: paid, bundle, digilocker: dl, face: faceDone, avatar: {enabled: true, state: 'accepted'},
    results: [res('individual_result', 'reviewed_not_satisfied'), res('fir_result', 'verified'), res('current_employer', 'verified')], status: checks('attention', 'done', 'done')},
  verified: {...on, enabled: true, environment: env, payment: paid, bundle, digilocker: dl, face: faceDone, avatar: {enabled: true, state: 'accepted'},
    results: [res('individual_result', 'verified'), res('fir_result', 'verified'), res('current_employer', 'verified')],
    status: {...checks('done', 'done', 'done'), verified: true, verified_at: '2026-12-02T06:05:31Z'}, verified: true, verified_at: '2026-12-02T06:05:31Z'},
};
export {checks};
