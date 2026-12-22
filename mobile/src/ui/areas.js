import {chipGroup} from './limitChoice.js';

export function areaChoices({places, ...props}) {
  const items = places.map(p => ({value:p.id, label:p.name, group:p.zone, zone:p.zone, hint:p.landmark}))
    .sort((a,b) => (a.group || '').localeCompare(b.group || '') || a.label.localeCompare(b.label));
  const profile = props.name === 's__neighbourhoods' || props.name === 'neighbourhoods';
  if (profile && items.length) items.unshift({value:'Any', label:'Any'});
  return chipGroup({...props, items, max:5, extraClass:'area-picker'});
}
