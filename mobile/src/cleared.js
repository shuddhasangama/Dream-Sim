// Cleared to use the app: verified, or let through while background checks are switched off on the server
// (bgv_status 'skipped'). Only the server decides. An older server without `cleared` means verified.
export const isCleared = (user) => !!user && (typeof user.cleared === 'boolean' ? user.cleared : user.bgv_status === 'verified');
// In the app without checks: nothing to verify right now, and never called "Verified".
export const checksOff = (user) => isCleared(user) && user.bgv_status !== 'verified';
