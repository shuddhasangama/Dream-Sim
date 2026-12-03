// dec3 batch (labels, badges and chips): ONE status chip for the whole app. Same height, radius,
// padding and weight everywhere; colour never carries meaning alone (each kind has its own icon).
//   done       green #E6F4EC / #1F6B45 with a tick  ("Verified", "Done", "Saved")
//   progress   coral                                ("In progress", "3 of 5")
//   attention  amber                                ("Needs attention")
//   todo       neutral clay                         ("Not started", "Not verified")
//   error      red                                  ("Failed")
// Wording is passed in, but the common words are fixed here so they read the same on every screen.
export const WORDS = Object.freeze({verified: 'Verified', notVerified: 'Not verified', done: 'Done', progress: 'In progress',
  attention: 'Needs attention', todo: 'Not started', error: 'Something went wrong'});
const ICON = {done: 'check', progress: 'progress', attention: 'warning', todo: 'todo', error: 'close', unverified: 'unverified', verified: 'verified'};
export const KINDS = Object.freeze(['done', 'progress', 'attention', 'todo', 'error']);
export function statusChip(kind, label, safe, {icon, id = '', className = ''} = {}) {
  const k = KINDS.includes(kind) ? kind : 'todo';
  const glyph = icon || ICON[k];
  return `<span class="status-chip is-${k}${className ? ' ' + className : ''}"${id ? ` id="${safe(id)}"` : ''}><i class="icon-slot" data-icon="${safe(glyph)}" aria-hidden="true"></i><span>${safe(label)}</span></span>`;
}
