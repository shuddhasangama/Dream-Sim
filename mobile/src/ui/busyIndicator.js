// One visible busy indicator at a time (phone test: the button spinner and the old
// "Please wait…" line showed together). Priority:
//   pull      pull-to-refresh started it -> the pull indicator
//   skeleton  a screen's first load      -> the skeleton
//   inline    the screen shows its own progress (Guru's "thinking…" dots) -> that, alone
//   button    the member pressed a button -> the spinner inside that button
//   bar       anything else (background refresh, a link or a screen change that keeps the
//             current content) -> a thin progress bar at the top
// Screen readers always get one visually hidden role=status "Loading…" instead.
export function chooseIndicator({busy, pullRefreshing, skeleton, inline, buttonFound}) {
  if (!busy) return 'none';
  if (pullRefreshing) return 'pull';
  if (skeleton) return 'skeleton';
  if (inline) return 'inline';
  if (buttonFound) return 'button';
  return 'bar';
}

export function renderBar() {
  return '<div class="busy-bar" aria-hidden="true" hidden><span></span></div>';
}

export const SR_STATUS = '<p class="sr-only busy-status" role="status">Loading…</p>';
