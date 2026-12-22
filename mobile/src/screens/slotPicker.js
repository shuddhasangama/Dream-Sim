const meals={breakfast:'Breakfast',lunch:'Lunch',coffee:'Coffee',dinner:'Dinner'};
export const mealTimes = {breakfast:'9:00 AM', lunch:'1:00 PM', coffee:'5:00 PM', dinner:'7:30 PM'};
export function slotPicker(valid, selected, safe, disabled=false) {
 const choices=new Set(selected.map(s=>`${s.day}|${s.meal_slot}`));
 if(valid.some(s => 'restaurant_options' in s)) {
   return `<div class="chips" role="group" aria-label="Your weekend availability">${valid.map(s => `<label class="checkbox-row"><input type="checkbox" name="slot" value="${safe(s.day)}|${safe(s.meal_slot)}" ${choices.has(`${s.day}|${s.meal_slot}`)?'checked':''} ${disabled?'disabled':''}>${safe(s.day)} · ${safe(meals[s.meal_slot])} ${safe(mealTimes[s.meal_slot])}${s.recommended ? ' · Restaurant options' : ''}</label>`).join('')}</div>`;
 }
 return `<div class="weekend-grid" role="group" aria-label="Your weekend availability">
   ${valid.map(({day, meal_slot:meal}) => {
     const value = `${day}|${meal}`;
     return `<label class="slot-choice">
       <input type="checkbox" name="slot" value="${safe(value)}" aria-label="${safe(day)} ${safe(meals[meal])}" ${choices.has(value)?'checked':''} ${disabled?'disabled':''}>
       <span><i class="icon-slot" data-icon="check" aria-hidden="true"></i><b>${safe(day)}</b> ${safe(meals[meal])} <time>${safe(mealTimes[meal])}</time></span>
     </label>`;
   }).join('')}
 </div>`;
}
