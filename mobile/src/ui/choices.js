// signup-pay (owner, real phone, 1 Dec): one shared selected state for every choice row (a label
// holding a checkbox or radio): Stats, date preferences, Chemistry, REACH, Settings... The row gets
// .is-selected (filled brand background + bold label) and the native box shows the filled check
// icon in the brand colour, so the state is never colour alone; the input itself keeps
// aria-checked semantics. This replaces CSS :has(), which older Android WebViews (the app supports
// Android 7+) do not understand, so selected options looked unselected there.
// Option rows only (never switches like REACH's "Any", or Chemistry's answer pills, which keep
// their own look and only get .is-selected).
const ROW = 'label';
const OPTION = 'label.checkbox-row, .signup-stats-multi label, label.chemistry-partner-any';
const BOX = 'input[type="checkbox"],input[type="radio"]';

export function syncChoices(root) {
  root?.querySelectorAll?.(BOX).forEach((input) => {
    const row = input.closest(ROW);
    if (!row) return;
    if (row.matches(OPTION)) row.classList.add('choice-row');
    row.classList.toggle('is-selected', !!input.checked);
    if (input.type === 'radio' && input.name) {
      root.querySelectorAll(`input[type="radio"][name="${CSS.escape(input.name)}"]`).forEach((other) => other.closest(ROW)?.classList.toggle('is-selected', !!other.checked));
    }
  });
}

// One document listener: any change re-marks the rows of that form (radios clear their siblings).
export function bindChoices(doc = document, onTap = () => {}) {
  doc.addEventListener('change', (e) => {
    if (!e.target?.matches?.(BOX)) return;
    syncChoices(e.target.form || e.target.closest('fieldset') || doc);
    onTap();
  });
}
