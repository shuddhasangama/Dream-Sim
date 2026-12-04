// 4 Dec (owner phone test): "Failed to construct 'FormData': parameter 1 is not of type
// 'HTMLFormElement'". new FormData(x) throws when x is not a form, e.g. a querySelector that
// found nothing in this state. formValues() reads a form when there is one and is empty
// otherwise, so a missing form is never a crash. With a real form it is exactly new FormData(form).
// Where the browser has no HTMLFormElement (unit tests under Node), only a missing form
// (null / undefined) counts as "no form", so test stand-ins still reach FormData.
export function isForm(el) {
  if (el == null) return false;
  return typeof HTMLFormElement === 'undefined' || el instanceof HTMLFormElement;
}

export const formValues = (el) => (isForm(el) ? new FormData(el) : new FormData());
