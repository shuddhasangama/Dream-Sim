const meals={breakfast:'Breakfast',lunch:'Lunch',coffee:'Coffee',dinner:'Dinner'};
export function slotPicker(valid, selected, safe, disabled=false) {
 const choices=new Set(selected.map(s=>`${s.day}|${s.meal_slot}`));
 if(valid.some(s => 'restaurant_options' in s)) {
   return `<div class="chips" role="group" aria-label="Your weekend availability">${valid.map(s => `<label class="checkbox-row"><input type="checkbox" name="slot" value="${safe(s.day)}|${safe(s.meal_slot)}" ${choices.has(`${s.day}|${s.meal_slot}`)?'checked':''} ${disabled?'disabled':''}>${safe(s.day)} · ${safe(meals[s.meal_slot])}${s.recommended ? ' · Restaurant options' : ''}</label>`).join('')}</div>`;
 }
 const allowed=new Set(valid.map(s=>`${s.day}|${s.meal_slot}`));
 return `<div class="weekend-grid" role="group" aria-label="Your weekend availability"><span></span>${['Fri','Sat','Sun'].map(d=>`<strong>${d}</strong>`).join('')}${Object.entries(meals).map(([m,label])=>`<strong>${label}</strong>${['Fri','Sat','Sun'].map(d=>allowed.has(`${d}|${m}`)?`<label class="slot-choice"><input type="checkbox" name="slot" value="${safe(d)}|${safe(m)}" aria-label="${d} ${label}" ${choices.has(`${d}|${m}`)?'checked':''} ${disabled?'disabled':''}><span><i class="icon-slot" data-icon="check" aria-hidden="true"></i></span></label>`:'<span class="slot-unavailable" aria-label="Not available">—</span>').join('')}`).join('')}</div>`;
}
