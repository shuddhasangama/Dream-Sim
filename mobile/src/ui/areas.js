import {chipGroup} from './limitChoice.js';

export function areaChoices({places, ...props}) {
  const items = places.map(p => ({value:p.id, label:p.name, group:p.zone, hint:p.landmark}))
    .sort((a,b) => (a.group || '').localeCompare(b.group || '') || a.label.localeCompare(b.label));
  return chipGroup({...props, items, max:3, extraClass:'area-picker'});
}
