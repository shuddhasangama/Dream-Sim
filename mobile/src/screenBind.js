// The screen router's bind step (main.js bindChrome). One screen's bind() that throws must
// not stop the rest of the app: the error goes to onError (Sentry and the normal error
// message) and the router carries on. Returns the error, or null when bind() finished.
// ctx may be a function: it is then built only for a screen that has a bind(), inside the
// same try (building it can fail too).
export function bindScreen(screen, root, ctx, onError) {
  try {
    if (typeof screen?.bind === 'function') screen.bind(root, typeof ctx === 'function' ? ctx() : ctx);
    return null;
  } catch (error) {
    onError(error);
    return error;
  }
}
