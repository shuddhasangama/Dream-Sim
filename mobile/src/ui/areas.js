import {chipGroup} from './limitChoice.js';

export function areaChoices({places, ...props}) {
  const items = places.map(p => ({value:p.id, label:p.name, group:p.zone, zone:p.zone, hint:p.landmark}))
    .sort((a,b) => (a.group || '').localeCompare(b.group || '') || a.label.localeCompare(b.label));
  if (props.name === 's__neighbourhoods' && props.chosen?.length) {
    for (const item of items) if (props.chosen.includes(item.value)) item.group = '';
    items.sort((a,b)=>Number(props.chosen.includes(b.value))-Number(props.chosen.includes(a.value)));
  }
  return chipGroup({...props, items, max:5, extraClass:'area-picker'});
}
