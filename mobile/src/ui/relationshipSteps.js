import {icon} from '../icons.js';
// Use the same progress band as signup. These labels describe progress only.
export function relationshipSteps(at) {
 const labels=['Discuss','Review','Agreement','Together'];
 return `<section class="card signup-intro" data-signup-step="${at}">
   <h2>Step ${at+1} of 4 · ${labels[at]}</h2>
   <div class="signup-meter" aria-hidden="true"><span style="width:${25*(at+1)}%"></span></div>
   <ol class="signup-progress">${labels.map((label,i)=>`<li class="${i<at?'is-complete':''}">
    <span class="signup-step-btn" ${i===at?'aria-current="step"':''}><span class="signup-step-number">${i<at?icon('check',{size:16}):i+1}</span>${label}</span></li>`).join('')}</ol>
 </section>`;
}
