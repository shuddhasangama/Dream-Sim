const clean = value => (value || '').toLowerCase().trim().replace(/[\s-]+/g, ' ');

// Exact zone names take priority so "South" never also selects "South East".
export function areaFilter(query, places) {
  const terms = query.split(',').map(clean).filter(Boolean);
  const zones = new Set(places.map(p => clean(p.zone)));
  return place => {
    if (!terms.length) return true;
    const zone = clean(place.zone);
    const label = clean(place.label);
    const landmark = clean(place.landmark);
    return terms.some(term => zones.has(term) ? zone === term :
      zone.startsWith(term) || label.includes(term) || landmark.includes(term));
  };
}
