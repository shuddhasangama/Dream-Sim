// next-fixes item 8 (owner, 2 Dec): the diet stored as "Everything" means non-vegetarian, and members look for
// "Non-vegetarian". Only the WORDS change: the stored value stays "Everything" (no data migration; matching, REACH
// and restaurant rules read the stored value). Mirrors diet_labels.py on the server.
export const DIET_LABELS = {Everything: 'Non-vegetarian'};
const BY_KEY = {diet: DIET_LABELS};

// Stored value -> the words a member reads.
export function dietLabel(value) { return DIET_LABELS[value] || value; }
// The words -> the stored value (a label typed or picked anywhere maps back).
export function dietValue(label) {
  const hit = Object.entries(DIET_LABELS).find(([, words]) => words.toLowerCase() === String(label ?? '').trim().toLowerCase());
  return hit ? hit[0] : label;
}
// Any choice field: the display words for a stored value (unknown keys and values pass through unchanged).
export function optionLabel(key, value) {
  if (Array.isArray(value)) return value.map((v) => optionLabel(key, v));
  return BY_KEY[key]?.[value] ?? value;
}