export const greetingLabel = value => value ? value[0].toUpperCase()+value.slice(1).replaceAll('-', ' ') : 'Ask me first';

export function greetingSelect(options, value, safe, profile, optional=false) {
  if (!options?.length) return '';
  const forDate = profile !== undefined;
  const choices = [...(forDate ? [['profile', 'Use profile · '+greetingLabel(profile)]] : []),
    ['', 'Ask me first'], ...options.map(v=>[v,greetingLabel(v)])];
  return `<label>Personal boundary · greeting${optional?' (optional)':''}
    <select name="boundary">${choices.map(([v,text])=>`<option value="${safe(v)}" ${(value??'profile')===v?'selected':''}>${safe(text)}</option>`).join('')}</select>
    </label><p class="hint">${forDate?'Only for this date.':'Shared with your match once paired.'} Always ask first. Preferences aren’t consent.</p>`;
}
