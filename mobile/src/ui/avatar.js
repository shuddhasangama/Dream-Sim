// speed-verify add-on 2: one avatar look everywhere. A member's photo when there is one;
// otherwise a brand placeholder (their initial on terracotta, or a simple silhouette when
// there is no name). No external images. The member's OWN avatar also offers a short line,
// "Please upload your profile picture", which opens the existing avatar upload + crop flow;
// the line disappears once a picture exists.
const SILHOUETTE = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="9" r="4"/><path d="M4.5 20.5c1.4-3.8 4.3-5.7 7.5-5.7s6.1 1.9 7.5 5.7"/></svg>';

export function initialOf(name) {
  const ch = String(name || '').trim()[0];
  return ch && /\p{L}/u.test(ch) ? ch.toUpperCase() : '';
}

// size: 'sm' (40) | 'md' (64) | 'lg' (96). photo: an image URL from the server (escaped by safe).
export function avatarMarkup({photo, name, size = 'md', alt = 'Profile picture'}, safe) {
  if (photo) return `<span class="ui-avatar is-${size}"><img src="${safe(photo)}" alt="${safe(alt)}"></span>`;
  const initial = initialOf(name);
  return `<span class="ui-avatar is-${size} is-placeholder" role="img" aria-label="${safe(initial ? `${alt}: not uploaded yet` : 'No profile picture yet')}">${initial ? safe(initial) : SILHOUETTE}</span>`;
}

// Shown only for the member's own avatar, and only while there is no picture.
export function uploadPrompt(hasPhoto, safe, id = 'avatar-upload-prompt') {
  if (hasPhoto) return '';
  return `<button type="button" class="ui-avatar-prompt" id="${safe(id)}" data-open-avatar>Please upload your profile picture <i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></button>`;
}
