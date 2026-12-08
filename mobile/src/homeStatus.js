// Compact Home copy only: destinations and eligibility remain server-owned.
export const STATUS_COPY = {
 'Get verified':['Verification needed','Complete your identity checks.'],
 'Waiting for a match':['Finding your match','We’ll let you know when a match is ready.'],
 'Like saved':['Interest sent','Waiting for mutual interest.'],
 'Review your matches':['Matches ready','Review your matches and choose Like or Pass.'],
 'Date preferences':['Date preferences','Check your location, food and budget choices.'],
 'Confirm Date':['Choose your availability','Select the times that work for you.'],
 'Availability saved':['Availability saved','Waiting for your partner’s times.'],
 'Find a shared time':['No shared time yet','Update your availability.'],
 'Choose your date':['Choose a date time','Select one of your shared slots.'],
 'Review your agreement':['Date agreement','Review and sign your agreement.'],
 'Choose your greeting':['Choose your greeting','Share what feels comfortable.'],
 'Your date is confirmed':['Date confirmed','View your date plan.'],
 'Date Debrief':['How was your date?','Share your green flags and concerns.'],
 'Simulated date finished':['Test date finished','Complete your date debrief.'],
 'Decide what happens next':['Choose your next step','Choose another date, a relationship or an end.'],
 'Choose your next step':['Choose your next step','Review your partner’s choice with Guru.'],
 'Your relationship':['Your relationship','Explore your shared routines and next steps.'],
 'Nothing needs you':['You’re up to date','Your next step will appear here.'],
};
export function compactStatus(action={}) {
 const title=action.headline||'';
 if(STATUS_COPY[title])return STATUS_COPY[title];
 if(/^Match \d+ is available$/.test(title))return ['Match ready','Take a look and choose Like or Pass.'];
 if(title==='Waiting for your partner')return ['Waiting for your partner',action.body?.includes('agreement')?'Your partner needs to sign the agreement.':'Your choice is saved; their response is pending.'];
 if(title==='The next stage is on the table'||title.endsWith('has raised the next stage'))return ['Explore the next stage',action.body?.startsWith('Choose')?'Choose topics to discuss with Guru.':action.body?.startsWith('Answer')?'Answer your open questions with Guru.':'Review your reflection and next step.'];
 return ['Your next step','Open to view the details.'];
}
