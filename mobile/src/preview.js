import {missingForPlan} from './signupVision.js';
// Local browser development only; imported into a separate module for
// testing. Mutable preview state below exists so widen/ignore/prepare/match
// actions actually change what a later GET returns, the same way the real
// API's per-user state does — not just fixed fixtures.
export function previewTransport() {
  let active = false;
  let deletionDue = null;   // feat-delete: mirrors /api/v1/account/deletion
  const workCategories=['Salaried','Self-employed','Business owner','Other'];
  let workPreferences={categories:[],include_undisclosed:true,verified_only:false,max_age_days:0};
  let workIgnored=false;
  let exitState=null;
  let notificationPrefs={matches:true,dates:true,partner:true,verification:true,guru_billing:true,news:true}, reportsSent=0;

  let reach = {
    counts: { mutual_open: 1, fits_user_filters: 6, no_realistic_matches: false },
    counting_unverified: false,
    deltas: [],
    // Every lever/dealbreaker matching.py's IGNORABLE covers, so "More
    // filters" (road-fixes-clock-spec.md §5) has the full set to prove out
    // against — reach.js discovers this list from the response, it never
    // hardcodes it, so what's here is what shows up.
    sliders: [
      // round3-fixes-spec.md §4.1: track 21-80, self_value 38 — the
      // spec's own test fixture, so the marker's on-track position is
      // directly checkable in preview/e2e.
      { key: 'age', label: 'Age', unit: 'yrs', min: 21, max: 80, step: 1, current: [27, 42], suggested: [32, 44], self_value: 38, ignored: false, delta_if_ignored: 2, basic: true, sensitive: false },
      { key: 'distance_km', label: 'Distance', unit: 'km', min: 0, max: 1600, step: 10, current: [0, 40], suggested: null, self_value: null, ignored: false, delta_if_ignored: 4, basic: true, sensitive: false },
      { key: 'height_cm', label: 'Height', unit: 'cm', min: 140, max: 210, step: 1, current: [160, 185], suggested: [158, 182], self_value: 169, ignored: false, delta_if_ignored: 1, basic: false, sensitive: false },
      { key: 'weight_kg', label: 'Weight', unit: 'kg', min: 40, max: 150, step: 1, current: [55, 80], suggested: [58, 78], self_value: 66, ignored: false, delta_if_ignored: 1, basic: false, sensitive: false },
      { key: 'waist_in', label: 'Waist', unit: 'in', min: 20, max: 55, step: 1, current: [26, 36], suggested: [27, 34], self_value: 31, ignored: false, delta_if_ignored: 0, basic: false, sensitive: false },
    ],
    filters: [
      { name: 'veg_only', label: 'Diet', on_label: 'Vegetarian only', kind: 'dealbreaker', basic: true, control: 'choice', ignored: false, value: true, delta_if_ignored: 3, sensitive: false, blurb: '', opposite: null },
      // round3-fixes-spec.md §4.3: education as a real REACH filter.
      { name: 'education', label: 'Education', on_label: 'As set', kind: 'lever', basic: true, control: 'choice', ignored: false, value: ["Bachelor's", "Master's", 'Doctorate'], delta_if_ignored: 1, sensitive: false, blurb: '', opposite: null },
      // round3-fixes-spec.md §4.2: two answers to one question — see
      // matching.py's _OPPOSITES and its `opposite` field on each row.
      // round4-fixes-spec.md §5: children a candidate ALREADY has (a stat) —
      // its own pair, separate from the Kids pillar above.
      { name: 'no_existing_children', label: 'Has no children', on_label: "Don’t have kids", kind: 'dealbreaker', basic: true, control: 'choice', ignored: true, value: false, delta_if_ignored: 0, sensitive: false, blurb: '', opposite: 'has_existing_children' },
      { name: 'has_existing_children', label: 'Has children', on_label: 'Have kids', kind: 'dealbreaker', basic: true, control: 'choice', ignored: true, value: false, delta_if_ignored: 0, sensitive: false, blurb: '', opposite: 'no_existing_children' },
      { name: 'nationality', label: 'Nationality', on_label: 'IN, NRI', kind: 'lever', basic: false, control: 'choice', ignored: false, value: ['IN', 'NRI'], delta_if_ignored: 1, sensitive: true, blurb: '', opposite: null },
      { name: 'religion', label: 'Religion', on_label: 'As set', kind: 'lever', basic: false, control: 'choice', ignored: false, value: 'Hindu', delta_if_ignored: 1, sensitive: true, blurb: '', opposite: null },
      { name: 'non_smoker', label: 'Non-smoker', on_label: 'Never or quitting', kind: 'dealbreaker', basic: false, control: 'choice', ignored: true, value: false, delta_if_ignored: 0, sensitive: false, blurb: '', opposite: null },
      { name: 'non_drinker', label: 'Non-drinker', on_label: 'Rarely or never', kind: 'dealbreaker', basic: false, control: 'choice', ignored: true, value: false, delta_if_ignored: 0, sensitive: false, blurb: '', opposite: null },
    ],
  };
  function reachIgnoredSummary() {
    const switched = [...reach.sliders.filter((s) => s.ignored), ...reach.filters.filter((f) => f.ignored)];
    const all = [...reach.sliders, ...reach.filters];
    return { ignored_count: switched.length, all_ignored: all.length > 0 && all.every((f) => f.ignored) };
  }
  // round3-fixes-spec.md §4.3: every real lever is already unlocked in
  // this fixture (a slider or filter entry exists for all seven), so
  // there is nothing to list here — matches the real API always
  // including the key, empty or not.
  // quick-fixes item 16: like the server, the counts follow the distance range (unchanged at the fixture's 0-40 km),
  // set-range clamps to the track and snaps to its step, and preview-range counts a range without saving it.
  function distanceBonus(dist) { if (!dist) return 0; if (dist.ignored) return dist.delta_if_ignored || 0; const hi = dist.current[1]; return hi <= 40 ? 0 : hi <= 50 ? 1 : hi <= 100 ? 3 : 4; }
  function countsFor(dist) { const bonus = distanceBonus(dist); return { ...reach.counts, mutual_open: reach.counts.mutual_open + bonus, fits_user_filters: reach.counts.fits_user_filters + bonus }; }
  function cleanRange(slider, lo, hi) { const stops = [0, 10, 25, 50, 100, 200, 500, 1000, 1600]; const snap = (v) => { const c = Math.min(slider.max, Math.max(slider.min, v)); if (slider.key === 'distance_km' && stops.includes(c)) return c; return Math.min(slider.max, Math.max(slider.min, slider.min + Math.floor((v - slider.min) / slider.step + 0.5) * slider.step)); }; const [a, b] = [Math.min(lo, hi), Math.max(lo, hi)]; return [snap(a), snap(b)]; }
  function reachState() { return { ...reach, counts: countsFor(reach.sliders.find((x) => x.key === 'distance_km')), work_verification_filter:{categories:workCategories,preferences:workPreferences,ignored:workIgnored}, locked_levers: globalThis.__previewLockedLevers || [] /* tests may set the filters a member has not unlocked */, ...reachIgnoredSummary() }; }

  // "The week" grid, mirroring week_map.py's own algorithm (BANDS/MOMENTS)
  // against a fixed clock — a faithful preview fixture, not a second copy
  // of production logic (the real grid always comes from the server).
  const WM_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const WM_BANDS = [['morn', 'MORN', 0, 12], ['aft', 'AFT', 12, 17], ['eve', 'EVE', 17, 19], ['night', 'NIGHT', 19, 24]];
  const WM_MOMENTS = [
    { key: 'match_1', at: ['Mon', 12], label: 'Match 1', tone: 'match', kind: 'Matches', means: 'Match 1 is revealed. You have until Tuesday midday.' },
    { key: 'rc_ends', at: ['Mon', 11], label: 'RC Closes', tone: 'reality', kind: 'Reality Check', means: "Last week's Reality Check closes, just before the new week opens." },
    { key: 'match_1_closes', at: ['Tue', 11], label: 'M1 closes', full_label: 'Match 1 closes', tone: 'match', kind: 'Matches', means: "Match 1's window closes at midday, and Match 2 is revealed." },
    { key: 'match_2_closes', at: ['Wed', 11], label: 'M2 closes', full_label: 'Match 2 closes', tone: 'match', kind: 'Matches', means: "Match 2's window closes at midday, and Match 3 is revealed." },
    { key: 'match_3_closes', at: ['Wed', 18], label: 'M3 closes', full_label: 'Match 3 closes', tone: 'match', kind: 'Matches', means: "Match 3's window closes in the evening — the last of the week." },
    { key: 'rank', at: ['Tue', 11], label: 'Rank', tone: 'muted', kind: 'Matches', means: 'Keenness from Match 1 is counted before Match 2 is drawn.' },
    { key: 'match_2', at: ['Tue', 12], label: 'Match 2', tone: 'match', kind: 'Matches', means: "Match 1's window closes and Match 2 is revealed." },
    { key: 'match_3', at: ['Wed', 12], label: 'Match 3', tone: 'match', kind: 'Matches', means: "Match 2's window closes and Match 3 is revealed — the last of the week." },
    { key: 'slots', at: ['Wed', 18], label: 'Slots', tone: 'calendar', kind: 'Calendar', means: 'Match 3 closes and the calendar opens. Offer the weekend slots that suit you.' },
    { key: 'calendar_closes', at: ['Thu', 12], label: 'Publish', tone: 'publish', kind: 'Calendar', means: 'The calendar closes and the overlap is published to you both.' },
    { key: 'sign', at: ['Thu', 18], label: 'Sign', tone: 'publish', kind: 'Agreement', means: 'The date agreement opens. It needs both signatures; one on its own confirms nothing.' },
    { key: 'date_fri', at: ['Fri', 21], label: 'Dinner', tone: 'date', kind: 'Dates' },
    { key: 'date_sat_e', at: ['Sat', 19], label: 'Dinner', tone: 'date', kind: 'Dates' },
    { key: 'date_sun_a', at: ['Sun', 13], label: 'Lunch', tone: 'date', kind: 'Dates' },
    { key: 'debrief', at: ['Sat', 21], label: 'Debrief', tone: 'debrief', kind: 'After', means: 'The debrief opens an hour after a date, not before it.' },
    { key: 'feedback', at: ['Sun', 21], label: 'RC Opens', tone: 'reality', kind: 'Reality Check', means: 'Feedback closes the week, and next week’s Reality Check is drawn from it.' },
  ];
  // round3-fixes-spec.md §5.2/§5.3: mirrors dateplan.debrief_opens_hour()
  // so the preview's own "replace in place" personalization is computed
  // the same way the real server does, not a second set of numbers.
  const WM_MEAL_SLOT_TIMES = { breakfast: [9, 0], lunch: [13, 0], coffee: [17, 0], dinner: [19, 30] };
  function debriefOpensHour(mealSlot) {
    const [hour, minute] = WM_MEAL_SLOT_TIMES[mealSlot] || [21, 0];
    return Math.min(23, Math.ceil((hour * 60 + minute + 60) / 60));
  }
  function personalDebriefMoment(plan) {
    if (!plan?.datetime) return null;
    const [datePart] = plan.datetime.split('T');
    const dayIndex = (new Date(datePart + 'T00:00:00Z').getUTCDay() + 6) % 7; // Mon=0
    return { key: 'debrief', at: [WM_DAYS[dayIndex], debriefOpensHour(plan.meal)], label: 'Debrief',
      tone: 'debrief', kind: 'After', means: "Opens an hour after your actual date — this date's real time, not a fixed slot." };
  }
  function poolReturnMoment(released) {
    if (!released) return null;
    const feedback = WM_MOMENTS.find((m) => m.key === 'feedback');
    return { ...feedback, means: "You're back in the pool — Reality Check for the coming week applies to you." };
  }
  function weekMapGrid(now, { personalDebrief = null, personalPoolReturn = null } = {}) {
    const today = now?.day ?? null;
    const bandFor = (hour) => (WM_BANDS.find(([, , s, e]) => hour >= s && hour < e) || WM_BANDS[WM_BANDS.length - 1])[0];
    let moments = WM_MOMENTS;
    if (personalDebrief) moments = moments.filter((m) => m.key !== 'debrief').concat({ ...personalDebrief, personal: true });
    if (personalPoolReturn) moments = moments.filter((m) => m.key !== 'feedback').concat({ ...personalPoolReturn, personal: true });
    const cells = {};
    for (const m of moments) {
      const [day, hour] = m.at;
      const band = bandFor(hour);
      const past = now ? (WM_DAYS.indexOf(day) < WM_DAYS.indexOf(now.day) || (day === now.day && hour < now.hour)) : false;
      (cells[band + '|' + day] ??= []).push({ ...m, hour, day, past, time: String(hour).padStart(2, '0') + ':00' });
    }
    return {
      days: WM_DAYS.map((d) => ({ day: d, is_today: d === today })),
      rows: WM_BANDS.map(([key, label]) => ({ key, label, days: WM_DAYS.map((d) => ({ day: d, is_today: d === today, moments: cells[key + '|' + d] || [] })) })),
      midday_after: 'morn', midday_label: 'MIDDAY (12:00)',
    };
  }
  function weekMapLegend() {
    const seen = new Map();
    for (const m of WM_MOMENTS) if (!seen.has(m.kind)) seen.set(m.kind, { kind: m.kind, tone: m.tone });
    return [...seen.values()];
  }

  // Mirrors clock.py's own checkpoint-based phase() against the same
  // §1 timeline WM_MOMENTS already encodes, so stepping the preview clock
  // moves the phase the same way the real server would.
  function weekPhase(c) {
    const key = (day, hour) => WM_DAYS.indexOf(day) * 24 + hour;
    const k = key(c.day, c.hour);
    if (k < key('Mon', 12)) return 'before_week_start';
    if (k < key('Tue', 12)) return 'match_1_open';
    if (k < key('Wed', 12)) return 'match_2_open';
    if (k < key('Wed', 18)) return 'match_3_open';
    if (k < key('Thu', 12)) return 'calendar_open';
    if (k < key('Thu', 18)) return 'calendar_closed';
    if (k < key('Sun', 21)) return 'dates_live';
    return 'feedback_open';
  }

  // "Replace in place", the same personalization the real server applies
  // — only wired for personalDebrief here, since this preview fixture
  // has no release-tracking state to drive personalPoolReturn from.
  // Reads the FULLER `plan` object (declared further down, holds `meal`
  // and the ceremony's own status writes), not the compact `week.date_plan`
  // summary — the two are separate mock objects and only `plan` has both
  // the meal slot and the real post-ceremony 'confirmed' status.
  function personalizedGrid(now) {
    const personalDebrief = plan?.status === 'confirmed' ? personalDebriefMoment(plan) : null;
    return weekMapGrid(now, { personalDebrief });
  }

  function advanceClock(hours) {
    const c = week.clock;
    const weekLen = 24 * 7;
    let total = WM_DAYS.indexOf(c.day) * 24 + c.hour + hours;
    const weekDelta = Math.floor(total / weekLen);
    total = ((total % weekLen) + weekLen) % weekLen;
    week.clock = { mode: 'simulation', week: c.week + weekDelta, day: WM_DAYS[Math.floor(total / 24)], hour: total % 24 };
    week.phase = weekPhase(week.clock);
    week.schedule = { grid: personalizedGrid(week.clock), legend: weekMapLegend() };
    // A new week starts UNprepared (MatchBatch is per week): the real API's
    // GET then carries a prepare_request until the client runs it.
    if (weekDelta > 0 && week.mode === 'dating') { week.prepared = false; week.matches = []; }
  }

  let preparePosts = 0;   // how many times the client actually ran week/prepare
  window.__previewPrepareCount = () => preparePosts;
  function freshMatches(weekNo) {
    return [
      { id: `match-1-w${weekNo}`, week: weekNo, slot: 1, revealed_at: 'Mon:12', window_closes_at: 'Tue:12', action: 'none', status: 'not_yet_revealed', candidate: null, their_interest: false, allowed_actions: [] },
      { id: `match-2-w${weekNo}`, week: weekNo, slot: 2, revealed_at: 'Tue:12', window_closes_at: 'Wed:12', action: 'none', status: 'not_yet_revealed', candidate: null, their_interest: false, allowed_actions: [] },
    ];
  }

  let week = {
    clock: { mode: 'simulation', week: 1, day: 'Mon', hour: 12 },
    phase: 'match_1_open', mode: 'dating', prepared: true,
    prepare_request: null,
    schedule: { grid: weekMapGrid({ day: 'Mon', hour: 12 }), legend: weekMapLegend() },
    lock_in: null, date_plan: null,
    matches: [
      { id: 'match-1', week: 1, slot: 1, revealed_at: 'Mon:12', window_closes_at: 'Tue:12', action: 'none', status: 'open',
        candidate: { display_name: 'Priya Sharma', city: 'Bangalore', bgv_status: 'verified', employment_category:'Self-employed', verification_summary:{shared:true,sandbox:true,checks:[{key:'court',label:'Criminal court',status:'verified',status_label:'Verified',checked_on:'2026-11-03'},{key:'fir',label:'FIR',status:'verified',status_label:'Verified',checked_on:'2026-11-03'}]}, visions: [{ key: 'Intimacy', stance: ['Emotional'] }], stats: { age: 29, height_cm: 162, profession: 'Design', income_band: '₹₹', education: "Master's", diet: 'Vegetarian', nationality: 'IN' } },
        their_interest: false, allowed_actions: ['interest', 'pass'] },
      { id: 'match-2', week: 1, slot: 2, revealed_at: 'Tue:12', window_closes_at: 'Wed:12', action: 'none', status: 'not_yet_revealed',
        candidate: null, their_interest: false, allowed_actions: [] },
    ],
  };

  let calendar = null; // built once locked in, see ensureLockedInState()
  let plan = null;
  let boundary = '';
  const greetingOptions = ['namaste','bow','handshake','side-hug','hug','cheek-kiss'];
  let agreement = null;
  let debrief = null;

  // road-fixes-clock-spec.md §1: advance into Relationship stage once both
  // partners' post-date decision is 'relationship' — mirrors how a real
  // mutual gate resolves, simplified to fire on this one preview user's
  // own decision (there's no second simulated party in this fixture).
  let userJourneyState = 'dating';
  let couple = null;
  let road = null;
  function ensureCouple() {
    if (couple) return;
    couple = { id: 'couple-preview', stage: 'relationship', stage_week_index: 0, start_date: '2026-01-12' };
    road = {
      couple_id: couple.id, week_start: '2026-01-12',
      my_routine: [],
      my_obligations: [],
      partner_shared_obligations: [
        { type: 'travel', travel_mode: 'partner_solo', starts_at: '2026-01-20', ends_at: '2026-01-22', title: "Sister's wedding" },
      ],
      // Simplified derived availability (the real algorithm is routine
      // minus dated obligations, computed server-side) — a fixed evenings-
      // free baseline is enough to prove out sharing/overlap in preview.
      my_availability: { Mon: [], Tue: [], Wed: [], Thu: [], Fri: [{ day: 'Fri', start: '19:00', end: '22:00' }], Sat: [{ day: 'Sat', start: '10:00', end: '22:00' }], Sun: [{ day: 'Sun', start: '10:00', end: '20:00' }] },
      my_shared_slots: [],
      partner_shared_slots: [{ day: 'Sat', start: '10:00', end: '22:00' }],
      overlap: [],
      availability_mode: 'simulation_week',
      obligation_rule: 'Dated obligations remove the entire inclusive day from availability.',
    };
  }
  function recomputeOverlap() {
    const key = (s) => s.day + '|' + s.start + '|' + s.end;
    const partnerKeys = new Set(road.partner_shared_slots.map(key));
    road.overlap = road.my_shared_slots.filter((s) => partnerKeys.has(key(s)));
  }

  // round3-fixes-spec.md §7: mirrors vision.py's PILLAR_OPTIONS/validate_pillars()/
  // rc_open() so the preview enforces the same rules the server does.
  let visionGoals = [{ key: 'Intimacy', stance: ['Emotional', 'Physical'] }, { key: 'Cohabitate', stance: ['Chores split'] }, { key: 'Travel together', stance: null }];
  const PILLAR_OPTIONS = { Intimacy: ['Emotional', 'Physical'], 'Travel together': [], Kids: ['Naturally', 'Surrogacy', 'Adoption'], Cohabitate: ['Chores split', 'Expenses sharing'] };
  // Mirrors vision_plans.DETAIL_OPTIONS: only items with detail can be added to or changed.
  const DETAIL_OPTIONS = {Intimacy:['Emotional','Physical'],Kids:[],Cohabitate:[],'Travel together':[]};
  const visionElementKeys = ['Intimacy', 'Kids', 'Cohabitate', 'Travel together'];
  const VISION_EXPLANATION = 'Family, 2together and Travel together have fixed pillars. Choose Custom together to edit them.';
  let visionEntries = [];
  let visionChanges = [];
  const visionRcOpen = () => { const c = week.clock; return (c.day === 'Sun' && c.hour >= 21) || (c.day === 'Mon' && c.hour < 11); };
  const signupPlans = [{"key": "grow", "label": "Family", "description": "", "choices": {"Intimacy": ["Emotional", "Physical"], "Kids": [], "Cohabitate": [], "Travel together": []}, "kids_intent": "want"}, {"key": "two", "label": "2together", "description": "", "choices": {"Intimacy": ["Emotional", "Physical"], "Cohabitate": [], "Travel together": []}, "kids_intent": "no"}, {"key": "explore", "label": "Travel together", "description": "", "choices": {"Intimacy": ["Emotional"], "Travel together": []}, "kids_intent": "undecided"}, {"key": "custom", "label": "Custom together", "description": "", "choices": null, "kids_intent": "undecided"}];
  const signupOptions = {"Intimacy": ["Emotional", "Physical"], "Kids": [], "Cohabitate": ["Chores split", "Expenses sharing", "Extended family", "Pets"], "Travel together": []};
  let visionSchemaVersion=1;
  const templates = [{"key": "grow", "label": "Family", "description": "Build a shared life with children in the picture.", "choices": {"Intimacy": ["Emotional", "Physical"], "Kids": ["Naturally"], "Cohabitate": ["Chores split", "Expenses sharing"], "Travel together": []}, "kids_intent": "want"}, {"key": "two", "label": "Together", "description": "Build a shared life without having children.", "choices": {"Intimacy": ["Emotional", "Physical"], "Cohabitate": ["Chores split", "Expenses sharing"], "Travel together": []}, "kids_intent": "no"}, {"key": "explore", "label": "Travel together", "description": "Connection and travel; children and cohabitation remain undecided.", "choices": {"Intimacy": ["Emotional"], "Travel together": []}, "kids_intent": "undecided"}, {"key": "custom", "label": "Custom", "description": "Choose your own pillars and preferences.", "choices": null, "kids_intent": "undecided"}];
  let selectedTemplate="custom", kidsIntent="undecided";
  let personalProfile={health:{},openness:{},categories:{"mobility": "Mobility disability / wheelchair use", "physical": "Other physical disability", "sensory": "Sensory disability", "non_visible": "Non-visible disability", "diabetes": "Diabetes", "cancer": "Cancer / cancer history", "trauma": "Trauma / mental health history", "other": "Other health or accessibility needs"},ethnicity:[],ethnicity_options:["South Asian","East Asian","Mixed","Other"],photo:null};
  let customPillars = [];
  const visionRead = () => ({ custom_pillars: customPillars, max_custom_pillars: 4, goals: visionGoals, presets: templates, signup_presets:signupPlans, signup_pillar_options:signupOptions, schema_version:visionSchemaVersion, template_key:selectedTemplate, template_label:(visionSchemaVersion===2?signupPlans:templates).find(t=>t.key===selectedTemplate).label, kids_intent:kidsIntent, element_keys: visionElementKeys, pillar_options: DETAIL_OPTIONS, detail_explanation: VISION_EXPLANATION, rc_open: visionRcOpen(), entries: visionEntries, changes: visionChanges });
  function visionValidate(map, template = selectedTemplate) {
    if (template !== 'custom' && !(map.Intimacy || []).includes('Emotional')) return 'Emotional intimacy is required.';
    if (template === 'custom' && 'Intimacy' in map && !map.Intimacy.length) return 'Choose Emotional or Physical intimacy, or leave Intimacy out.';
    const others = [];
    for (const k of ['Kids', 'Cohabitate', 'Travel together']) {
      if (!(k in map)) continue;
      if (k === 'Kids' && map[k].includes('Naturally') && !(map.Intimacy || []).includes('Physical')) return 'Having kids naturally needs Physical intimacy selected too. Add it, or choose surrogacy or adoption instead.';
      others.push(k);
    }
    return others.length ? null : 'Pick at least one more pillar alongside Intimacy — Travel together, Kids, or Cohabitate.';
  }
  const visionMap = () => Object.fromEntries(visionGoals.map((g) => [g.key, Array.isArray(g.stance) ? [...g.stance] : []]));
  const visionCommit = (map) => { visionGoals = visionElementKeys.filter((k) => k in map).map((k) => ({ key: k, stance: map[k].length ? [...map[k]].sort() : null })); };

  const chemistryBuckets = [['good', 'star', 'Already good at it'], ['improve', 'improve', 'Want to improve'], ['maybe', 'maybe', 'Never considered, so maybe'], ['no', 'no', 'Not my cup of tea']];
  const chemistryActivities = ['Cooking', 'Hiking', 'Salsa', 'Tennis', 'Yoga', 'Photography', 'Board games', 'Live gigs', 'Cycling', 'Pottery', 'Stand-up', 'Scuba diving'];
  let chemistryCustom=[],chemistryPartnerAny=[];
  let chemistryPicks = { Cooking: 'good', Hiking: 'good', Salsa: 'improve', Tennis: 'improve', Yoga: 'no', Photography: 'maybe' };

  let statsData = { age: 30, height_cm: 169, weight_kg: 66, waist_in: 31, income_band: '₹₹₹ · 25L–50L', education: "Master's", nationality: 'IN', profession: 'Engineering',
    diet: 'Everything', religion: 'Hindu', smoking: 'Never', drinking: 'Socially', fitness_routine: 'Gym 3x/week', marital_history: 'Never married', has_children: 'No', ethnicity: ['South Asian'], languages: ['English', 'Hindi'], cuisine: ['North Indian', 'Italian'], budget: ['₹2,500–4,000'] };
  // round3-fixes-spec.md §3: all five start actually verified, matching
  // the "Verified" pill this fixture's user already shows — editing one
  // reopens it (see the PATCH handler below), same as the real API.
  // Profession is self-declared while employment screening is off (stats_edit.checked_fields): no verified tick.
  let statsChecks = { age: 'verified', education: 'verified', nationality: 'verified', income_band: 'verified' };
  const statChanges = [];
  const STAT_OPTIONS = { employment_category:workCategories,share_verification_summary:['Yes','No'], education: ["Bachelor's", "Master's", 'PhD'], nationality: ['IN', 'NRI'], profession: ['Engineering', 'Design', 'Medicine', 'Law'], diet: ['Vegetarian', 'Vegan', 'Everything'], smoking: ['Never', 'Occasionally', 'Regularly'], drinking: ['Never', 'Socially', 'Regularly'], fitness_routine: ['Sedentary', 'Occasional', 'Gym 3x/week', 'Athlete'], marital_history: ['Never married', 'Divorced', 'Widowed'], has_children: ['No', 'Yes'], ethnicity: ['South Asian', 'East Asian', 'Mixed', 'Other'], religion: ['Hindu', 'Muslim', 'Christian', 'Other'], languages: ['English', 'Hindi', 'Tamil', 'Bengali'], cuisine: ['North Indian', 'South Indian', 'Italian', 'Cafe', 'Any'], income_band: ['₹₹ · 10L–25L', '₹₹₹ · 25L–50L', '₹₹₹₹ · 50L+'], budget: ['₹1,500–2,500', '₹2,500–4,000', '₹4,000+', 'Any'] };
  const STAT_RANGES = { age: [21, 75], height_cm: [140, 210], weight_kg: [40, 150], waist_in: [20, 55], children_count: [1, 10] };
  const VERIFIED_KEYS = ['age', 'education', 'nationality', 'income_band'];
  const VERIFIED_EDIT_WARNING = 'Editing a verified field re-opens its BGV check.';
  function statsRows() {
    const editable = ['employment_category','share_verification_summary','height_cm', 'weight_kg', 'waist_in', 'diet', 'religion', 'has_children', 'children_count', 'smoking', 'drinking', 'fitness_routine', 'marital_history', 'ethnicity', 'languages', 'cuisine', 'budget', 'profession'];
    return [
      ...editable.map((key) => ({ key, value: statsData[key] ?? null, editable: true, why: 'open', reason: null, warning: null, check: null, group: 'declared' })),
      ...VERIFIED_KEYS.map((key) => {
        const verifiedNow = statsChecks[key] === 'verified';
        return { key, value: statsData[key] ?? null, editable: true,
          why: verifiedNow ? 'verified_editable' : 'open', reason: null,
          warning: verifiedNow ? VERIFIED_EDIT_WARNING : null, check: statsChecks[key] || null, group: 'verified' };
      }),
    ];
  }

  function ensureLockedInState() {
    if (calendar) return;
    calendar = {
      lock_in_id: week.lock_in.id, clock_mode: 'simulation',
      valid_slots: ['Fri', 'Sat', 'Sun'].flatMap((day) => ['breakfast', 'lunch', 'coffee', 'dinner'].filter((m) => !(day === 'Fri' && ['breakfast', 'lunch'].includes(m))).map((meal_slot) => ({ day, meal_slot }))),
      my_slots: [], partner_submitted: false, overlap: [],
      alignment: { mine: { budget: null, diet: null, cuisine: null }, my_missing: ['budget', 'diet', 'cuisine'], partner_missing: ['budget', 'diet', 'cuisine'],
        options: { budget: ['₹1,500–2,500', '₹2,500–4,000', '₹4,000+', 'Any'], diet: ['No preference', 'Vegetarian', 'Vegan'], cuisine: ['North Indian', 'Italian', 'Cafe', 'Any'] } },
      current_plan_id: null, editable: true,
      payment: { purpose: 'date_plan', scope_id: week.lock_in.id, satisfied: true, enforced: false, amount_inr: 0, provider_mode: 'simulation', api_payment_available: false },
      cycle: 1,
    };
  }

  const ok = (data, status=200) => ({status, data:{data,error:null}});
  const err = (message, status) => ({status, data:{error:{message},data:null}});

  const modernState={next_step:0,values:{}};   // bug-setup: the modern sign-up's server copy (preview)
  let avatarPreview={enabled:true,state:'not_started',can_capture:true,can_generate:false,consent_version:'selfie-avatar-v1',consent_text:'Preview only: send only the latest selfie for two avatars. No real provider call in local preview.',options:[],selected:null,avatar:{},message:'Capture your latest selfie. Two choices, one run.'};
  return async (path, method, body, _token, extra) => {
    // signup-pay: the real server answers the Verification summary in one request. Preview says
    // "not here" so the app uses the per-part requests, which preview specs override one by one.
    if (path === '/api/v1/verification/summary') return err('Not found.', 404);
    if (path === '/api/v1/profile/face-match' || path === '/api/v1/profile/liveness') return ok({enabled:true,state:'not_started',reference_ready:false,selfie_ready:false,can_request:false,liveness:'not_checked',consent_text:'Compare the original selfie with Aadhaar using Signzy.',consent_version:'selfie-aadhaar-face-match-v1',message:'Face comparison has not been requested.'});
    if(path==='/api/v1/invites/check'||path==='/api/v1/invites/redeem'){   // prd-waitlist: one synthetic preview code
      const code=String(body?.code||'').replace(/[\s-]/g,'').toUpperCase();
      return code==='ABCDE23456'?ok(path.endsWith('check')?{valid:true,city:'Bengaluru',expires_at:4102444800}:{linked:true,city:'Bengaluru'}):{status:404,data:{data:null,error:{code:'invite_invalid',message:'This invite code is not valid or has expired.'}}};
    }
    // bug-setup / vis-about: real members get the MODERN sign-up (About you). Preview keeps the older
    // form by default (existing specs) and switches to the modern one with ?modern=1 or
    // window.__previewModernSignup, so the screens members actually see are tested too.
    const modernSignup=globalThis.__previewModernSignup||(typeof location!=='undefined'&&/[?&]modern=1\b/.test(location.search));
    if(modernSignup&&(path==='/api/v1/signup/state'||path==='/api/v1/signup/state/lite'))return ok({modern:true,version:3,verification_required:!globalThis.__previewChecksOff,next_step:modernState.next_step,values:modernState.values,identity_confirmed:false,submitted:false});
    if(path==='/api/v1/signup/state'||path==='/api/v1/signup/state/lite')return ok({modern:false,version:3,next_step:0});
    if(modernSignup&&path==='/api/v1/profile/vision/template'&&method==='PUT')modernState.next_step=Math.max(modernState.next_step,1);
    if(modernSignup&&path==='/api/v1/signup/stats'&&method==='PUT'){
      if(!Number.isInteger(body?.age)||body.age<18||body.age>120)return {status:400,data:{data:null,error:{code:'validation_error',message:'Enter your age as a whole number from 18 to 120.'}}};
      if(!body?.gender||!body?.city)return {status:400,data:{data:null,error:{code:'validation_error',message:'Choose your gender and city.'}}};
      boundary=body.boundary??boundary;
      modernState.values={...(body.fields||{}),boundary,age:body.age,gender:body.gender,city:body.city};
      modernState.next_step=Math.max(modernState.next_step,2);
      return ok({modern:true,version:3,verification_required:!globalThis.__previewChecksOff,next_step:modernState.next_step,values:modernState.values});
    }
    if(path.startsWith('/api/v1/catalog/')){   // perf-static: public lists, ETag-revalidated like the server
      const lists={'signup-options':{boundary_options:greetingOptions,cities:[{code:'BLR',name:'Bangalore',aliases:['Bengaluru'],enabled:true}],gender:['Woman','Man'],fields:STAT_OPTIONS,ranges:{height_cm:[140,210],weight_kg:[40,150],waist_in:[20,70]},neighbourhoods_by_city:{Bangalore:[{id:'indiranagar',name:'Indiranagar'},{id:'koramangala',name:'Koramangala'},{id:'whitefield',name:'Whitefield'}]},health:{}},
        'profile-choices':{chemistry_buckets:[],activity_options:[],min_activities:4},'booking-markets':{enabled:false,markets:[]},
        // e2e-flow 11/8: public app config (globalThis.__previewMinVersion lets tests force an update)
        'app-config':{min_version:globalThis.__previewMinVersion||null,latest_version:null,store_url_android:'https://play.google.com/store/apps/details?id=com.dhashu.app',store_url_ios:null,privacy_url:null,terms_url:null,support_email:'hello@dhashu.com',delete_account_url:'/delete-account'}};
      const name=path.slice('/api/v1/catalog/'.length);if(!lists[name])return err('Unknown list.',404);
      const etag='"preview-'+name+'-1'+(name==='app-config'?'-'+(globalThis.__previewMinVersion||''):'')+'"';
      if(extra?.['If-None-Match']===etag)return {status:304,data:null,headers:{ETag:etag}};
      return {...ok(lists[name]),headers:{ETag:etag}};
    }
    // payments-verify: preview payments (no gateway). window.__payPreview[product] sets the state a
    // test wants to see; an order opens nothing real. Prices mirror billing_catalog.py.
    if(path.startsWith('/api/v1/payments/')){
      const prices={verification:199900,date_mechanics:99900,relationship_entry:99900,engagement_marriage:199900,guru:19900,late_cancellation:99900};
      const labels={late_cancellation:'Late cancellation fee',verification:'Verification',date_mechanics:'Date mechanics',relationship_entry:'Relationship entry',engagement_marriage:'Engagement + Marriage',guru:'Guru'};
      const store=globalThis.__payPreview||(globalThis.__payPreview={});
      const offer=(product,extra={})=>({product,label:labels[product],amount:prices[product],currency:'INR',recurring:product==='guru',period:product==='guru'?'month':null,
        both_pay:['date_mechanics','relationship_entry','engagement_marriage'].includes(product),test_payment:true,mode:'test',
        unlocks:'Preview only: opens this step once confirmed.',links:{refund_policy:'/refund-policy'},state:store[product]||'not_paid',purchase_id:'a'.repeat(32),partner_paid:false,...extra});
      const m=path.match(/^\/api\/v1\/payments\/offer\/([a-z_]+)/);
      if(m&&method==='GET')return prices[m[1]]?ok(offer(m[1])):err('Unknown product.',400);
      if(path==='/api/v1/payments/orders'&&method==='POST'){
        if(!prices[body?.product])return err('Unknown product.',400);
        if(['paid','already_paid'].includes(store[body.product]))return ok(offer(body.product,{state:'already_paid'}));
        return ok(offer(body.product,{state:'checkout',checkout_path:'/pay/checkout/preview-token-'+'b'.repeat(24),provider:'payu',checkout:{provider:'payu',description:labels[body.product]}}));
      }
      if(/\/refresh$|\/outcome$/.test(path)){const product=Object.keys(store).find(k=>store[k])||'verification';return ok(offer(product));}
      if(path==='/api/v1/payments/history')return ok({payments:(globalThis.__payHistory||[]),due:(globalThis.__payDue||[]),guru:globalThis.__guruAccess||{required:false,state:'open',locked:false},links:{refund_policy:'/refund-policy'}});
      if(path.startsWith('/api/v1/payments/receipts/'))return ok({receipt_number:'DS-AAAAAAAAAA',label:'Verification',amount:199900,currency:'INR',paid_at:1796000000,status:'paid',status_label:'Paid',payment_reference:'pay_preview',test_payment:true,tax_invoice:false,note:'Payment receipt. Not a tax invoice.',links:{refund_policy:'/refund-policy'}});
      if(path==='/api/v1/payments/guru/cancel'){globalThis.__guruAccess={...(globalThis.__guruAccess||{}),state:'cancelled_active',cancel_requested:true};return ok(globalThis.__guruAccess);}
      if(path==='/api/v1/payments/guru')return ok(globalThis.__guruAccess||{required:false,state:'open',locked:false});
      return err('Not found.',404);
    }
    if(path==='/api/v1/verification/payment')return ok({required:false,enabled:false,can_begin:true});
    // dec3 (Settings: make a new avatar). Tests opt in with window.__previewAvatarAccepted: the member already has
    // an avatar. Regenerate queues; the next read returns two options; Save (accept) or Cancel (keep). No provider call.
    if (globalThis.__previewAvatarAccepted && !avatarPreview._seeded) {
      const pic=(c)=>'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect width="200" height="200" fill="${c}"/></svg>`);
      avatarPreview={...avatarPreview,_seeded:true,_pics:[pic('#d9b87c'),pic('#9E4F35')],state:'accepted',can_capture:false,can_generate:false,options:[],selected:0,
        avatar:{photo:pic('#F3DFD5'),avatar:true,avatar_status:'AI avatar'},regenerating:false,can_manage_avatar:true,avatar_revision:'preview-1',can_regenerate:globalThis.__previewAvatarAccepted!=='limited',
        regenerations_used:1,regenerations_left:4,regenerations_max:5,can_request_support:globalThis.__previewAvatarAccepted==='limited',support_email:'hello@dhashu.com',
        regenerate_after:globalThis.__previewAvatarAccepted==='limited'?'2026-12-04T09:30:00+00:00':null,regenerate_consent_version:'avatar-regenerate-v2',
        regenerate_consent_text:'Preview only: your current avatar is used for two new options. No real provider call in local preview.'};
    }
    if (path === '/api/v1/profile/avatar/regenerate') {if(!body.consent||body.consent_version!=='avatar-regenerate-v2')return err('Confirm avatar consent first.',400);if(!avatarPreview.can_regenerate)return err('You can make a new avatar once every 30 days.',429);avatarPreview={...avatarPreview,state:'queued',regenerating:true,regenerations_used:2,regenerations_left:3,regenerate_after:new Date(Date.now()+30*86400000).toISOString(),can_regenerate:false,options:[]};return ok(avatarPreview);}
    if (path === '/api/v1/profile/avatar/backup') {
      const restore=body.action==='restore';
      avatarPreview={...avatarPreview,backup_photo:restore?avatarPreview.avatar.photo:null,avatar:{...avatarPreview.avatar,photo:restore?avatarPreview.backup_photo:avatarPreview.avatar.photo}};
      return ok(avatarPreview);
    }
    if (path === '/api/v1/profile/avatar/keep') {avatarPreview={...avatarPreview,state:'accepted',regenerating:false,can_request_support:true,options:[]};return ok(avatarPreview);}
    if (path === '/api/v1/profile/avatar/accept' && avatarPreview._seeded) {const i=body.index;if(avatarPreview.state!=='ready'||![0,1].includes(i))return err('Avatar options are not available.',409);avatarPreview={...avatarPreview,state:'accepted',regenerating:false,can_request_support:true,selected:i,backup_photo:avatarPreview.avatar.photo,avatar:{...avatarPreview.avatar,photo:avatarPreview.options[i]},options:[]};return ok(avatarPreview);}
    if (path === '/api/v1/profile/avatar' && method==='GET' && avatarPreview._seeded && avatarPreview.state==='queued') {const ready={...avatarPreview,state:'ready',options:avatarPreview._pics};avatarPreview=ready;return ok({...ready,state:'submitting',options:[]});}
    if (path === '/api/v1/profile/avatar') {if(method==='DELETE')avatarPreview={...avatarPreview,state:'deleted',can_capture:false,options:[],avatar:{}};return ok(avatarPreview);}
    if (path === '/api/v1/profile/avatar/selfie') {if(!avatarPreview.can_capture)return err('One run only.',409);avatarPreview={...avatarPreview,state:'draft',can_generate:true};return ok(avatarPreview);}
    if (path === '/api/v1/profile/avatar/generate') {if(!body.consent||!avatarPreview.can_generate)return err('Consent and selfie required.',400);avatarPreview={...avatarPreview,state:'queued',can_capture:false,can_generate:false,message:'Preview only: generation queued. No image provider is called.'};return ok(avatarPreview);}
    if (path === '/api/v1/verification/plan') return ok({assigned:false});
    if (path === '/api/v1/verification/liveness') return ok({enabled:false,state:'setup_required',reference_photo_available:false,message:'Liveness is not connected in preview.'});
    // Preview never creates real identity-provider sessions.
    if (path === '/api/v1/verification/digilocker') return ok({enabled:false});
    if (path === '/api/v1/verification') return ok({enabled:false,checks:{},results:[],overall_approval:'Verification is unavailable in local preview.'});
    if ((path.endsWith('/auth/request')||path.endsWith('/auth/signup/request'))) return ok({challenge_id:'local-preview'},202);
    // Refresh-token rotation, like the server: a signed-in preview member gets new tokens.
    if (path.endsWith('/auth/refresh')) return active ? ok({access_token:'preview-access',refresh_token:'preview-refresh',expires_in:900}) : {status:401,data:{data:null,error:{code:'authentication_required',message:'Sign in to continue.'}}};
    if (path.endsWith('/auth/verify')) {
      // Sign-up with a number that already has an account (auth.py): the same code, sent again, signs in.
      if (globalThis.__previewAccountExists) { globalThis.__previewAccountExists=false; return {status:409,data:{error:{code:'account_exists',message:'You already have a DhaShu account with this number. Sign in to continue where you left off.'},data:null}}; }
      if (body.code !== '123456') return {status:401,data:{error:{code:'invalid_code',message:'Preview code is 123456.'},data:null}};   // same code as the real server (auth.py)
      active=true;
      return ok({access_token:'preview-access',refresh_token:'preview-refresh',expires_in:900});
    }
    if(path.endsWith('/auth/password/login')){active=true;return ok({access_token:'preview-access',refresh_token:'preview-refresh',expires_in:900});}
    if(path.endsWith('/auth/password/status'))return ok({password_set:true,can_set:true,phone:'+15550001111'});
    if(path.endsWith('/auth/password/set'))return ok({access_token:'preview-access',refresh_token:'preview-refresh',expires_in:900});
    // e2e-flow A.3: relationship exit (same shapes and order rules as relationship_service.py).
    if (active && path.includes('/exits')) {
      const now = Math.floor(Date.now() / 1000);
      // feat-exit: the starter's view of a one-sided exit. globalThis.__exitWindowPassed ends the
      // partner's 72-hour window (what real time does), which starts the 14-day cool-off.
      if (method === 'POST' && path.endsWith('/exits')) exitState = exitState || {id: 'couple-preview:exit', status: 'interview', stage_at_exit: body?.stage || 'relationship', cooloff_ends: null,
        my_feedback: null, my_interview_complete: true, my_reentry_complete: false, started_by_me: true, input_open: true, partner_hours: 72,
        partner_deadline: new Date((now + 72 * 3600) * 1000).toISOString(), my_reason: body?.reason || null, my_reason_label: body?.reason ? 'The timing is not right for me' : null, reasons: []};
      else if (!exitState) return err('Exit not found.', 404);
      else if (path.endsWith('/feedback')) { if (exitState.status !== 'feedback') return {status: 409, data: {data: null, error: {code: 'exit_state', message: 'Both interview acknowledgements are required first.'}}}; exitState = {...exitState, my_feedback: body?.declined ? '' : String(body?.text || '')}; }
      else if (path.endsWith('/reentry')) return {status: 409, data: {data: null, error: {code: 'cooloff_active', message: 'Wait until the recorded cool-off ends.'}}};
      if (globalThis.__exitWindowPassed && ['interview', 'feedback'].includes(exitState.status)) exitState = {...exitState, status: 'cooloff', input_open: false, cooloff_ends: new Date((now + 14 * 86400) * 1000).toISOString().slice(0, 10)};
      return ok(exitState);
    }
    if (path.endsWith('/auth/logout') || path.endsWith('/auth/logout-all')) { active=false; return ok({logged_out:true}); }
    // e2e-flow 8/16: notification choices and problem reports (server-confirmed shapes).
    if (active && path.endsWith('/settings/notifications')) {
      if (method === 'PUT') notificationPrefs = {...notificationPrefs, ...(body?.preferences || {})};
      return ok({preferences: notificationPrefs, push_enabled: false});
    }
    if (active && path.endsWith('/support/reports') && method === 'POST') {
      if (String(body?.message || '').trim().length < 10) return err('Tell us a little more (at least 10 characters).', 400);
      reportsSent += 1;
      if (reportsSent > 5) return {status: 429, data: {data: null, error: {code: 'rate_limited', message: 'Please wait 60 minutes before sending another report.'}}};
      return ok({received: true, id: 'preview-report-' + reportsSent});
    }
    if (active && path.endsWith('/account/deletion/code')) return ok({challenge_id:'local-delete'});
    if (active && path.endsWith('/account/deletion/cancel')) { deletionDue=null; return ok({scheduled:false,due_at:null,grace_days:30}); }
    if (active && path.endsWith('/account/deletion') && method === 'GET') return ok({scheduled:!!deletionDue,due_at:deletionDue,grace_days:30});
    if (active && path.endsWith('/account/deletion')) {
      const okPassword = typeof body.password === 'string' && body.password.length > 0;
      const okCode = body.challenge_id === 'local-delete' && body.code === '123456';
      if (!okPassword && !okCode) return {status:400,data:{error:{message:'That password was not accepted.'},data:null}};
      deletionDue = Math.floor(Date.now() / 1000) + 30 * 86400; active = false;   // every session revoked
      return ok({scheduled:true,due_at:deletionDue,grace_days:30});
    }
    if (!active) return {status:401,data:{error:{message:'Sign in again.'},data:null}};

    if (path.endsWith('/journey/status')) return ok({
      ...(deletionDue ? {account_deletion:{due_at:deletionDue}} : {}),
      user:{user_id:'preview-user',display_name:'Preview profile',journey_state:userJourneyState,...(globalThis.__previewChecksOff?{bgv_status:'skipped',cleared:true}:{bgv_status:'verified'})},
      stage_indicator:{show:true,current:userJourneyState,label:userJourneyState==='dating'?'Dating':'Relationship',stages:[
        {key:'dating',label:'Dating',state:userJourneyState==='dating'?'current':'done'},{key:'relationship',label:'Relationship',state:userJourneyState==='relationship'?'current':'todo'},
        {key:'engaged',label:'Engaged',state:'todo'},{key:'married',label:'Married',state:'todo'}]},
      milestones:['registered','verified'],
      contact_verification:{required:true,satisfied:true,verified_phone:true},
      clock:week.clock,
      // Preview is a dev/testing build — the stepping controls it proves
      // out (§7.6) are exactly what a real testing build would report.
      simulated_clock:true,
      current_lock_in:week.lock_in,current_date_plan:week.date_plan,current_couple:couple,
      surfaces:[
        {key:'dashboard',eligible:true,blocked_reason:null,api_available:true,request:null},
        {key:'reach',eligible:!week.lock_in,blocked_reason:week.lock_in?'REACH is closed while you are locked in or past Dating.':null,api_available:true,request:week.lock_in?null:{method:'GET',path:'/api/v1/reach'}},
        {key:'week',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/week'}},
        {key:'guru',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/guidance'}},
        {key:'vision',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/profile/vision'}},
        {key:'chemistry',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/profile/chemistry'}},
        {key:'stats',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/profile/stats'}},
        {key:'calendar',eligible:!!week.lock_in,blocked_reason:week.lock_in?null:'This opens once you and someone have locked each other in.',api_available:!!week.lock_in,request:week.lock_in?{method:'GET',path:'/api/v1/lock-ins/'+week.lock_in.id+'/calendar'}:null},
        {key:'plan',eligible:!!week.date_plan,blocked_reason:week.date_plan?null:'This opens once a date is actually set.',api_available:!!week.date_plan,request:week.date_plan?{method:'GET',path:'/api/v1/date-plans/'+week.date_plan.id}:null},
        {key:'debrief',eligible:!!week.date_plan,blocked_reason:week.date_plan?null:'This opens once a date is actually set.',api_available:!!week.date_plan,request:week.date_plan?{method:'GET',path:'/api/v1/date-plans/'+week.date_plan.id+'/debrief'}:null},
        {key:'verify',eligible:false,blocked_reason:'You are already verified.',api_available:false,request:null},
        {key:'relationship',eligible:!!couple,blocked_reason:couple?null:'This opens once you have both agreed to be exclusive.',api_available:!!couple,request:couple?{method:'GET',path:'/api/v1/couples/'+couple.id}:null},
        {key:'journey',eligible:!!couple,blocked_reason:couple?null:'This opens once you have both agreed to be exclusive.',api_available:!!couple,request:couple?{method:'GET',path:'/api/v1/couples/'+couple.id}:null},
      ],
      next_action:{headline:'Your next chapter starts here',body:'Take a moment to review your profile before meeting someone new.',cta:'See this week',
        destination:{key:'week',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/week'}}},
    });

    if (path.endsWith('/couples/'+encodeURIComponent(couple?.id||'')) && method === 'GET') {
      return ok({ couple: { id: couple.id, stage: couple.stage, stage_week_index: couple.stage_week_index, start_date: couple.start_date } });
    }
    if (path.endsWith('/couples/'+encodeURIComponent(couple?.id||'')+'/road') && method === 'GET') return ok(road);
    if (path.endsWith('/road/routine') && method === 'POST') {
      road.my_routine.push({ id: 'routine-'+(road.my_routine.length+1), category: body.category, days: body.days, label: body.label, start: body.start, end: body.end });
      return ok(road);
    }
    if (path.includes('/road/routine/') && method === 'DELETE') {
      const rid = path.split('/road/routine/')[1];
      road.my_routine = road.my_routine.filter((b) => b.id !== rid);
      return ok(road);
    }
    if (path.endsWith('/road/obligations') && method === 'POST') {
      road.my_obligations.push({ id: 'obligation-'+(road.my_obligations.length+1), type: body.type, travel_mode: body.travel_mode ?? null, starts_at: body.start_date, ends_at: body.end_date, title: body.title, shared: !!body.shared });
      return ok(road);
    }
    if (path.includes('/road/obligations/') && method === 'DELETE') {
      const rid = path.split('/road/obligations/')[1];
      road.my_obligations = road.my_obligations.filter((b) => b.id !== rid);
      return ok(road);
    }
    if (path.endsWith('/road/sharing') && method === 'PUT') {
      road.my_shared_slots = body.slots;
      recomputeOverlap();
      return ok(road);
    }
    // Reads straight off statsData/statsChecks rather than a fixed
    // snapshot, so a Dashboard/REACH stats save (round3-fixes-spec.md
    // §2/§3) actually shows up here on the next GET, the same way the
    // real API's per-user state does.
    if (path.endsWith('/profile')) return ok({stats:{...statsData,city:'Bangalore'},visions:[{key:'Intimacy',stance:['Emotional']},{key:'Cohabitate',stance:['Chores split']} ]});

    // round3-fixes-spec.md §6.1/§6.2/§6.3: mirrors guru_dating.dating_context()/
    // pre_date_briefing() and journey_api.guidance()'s `also_open` — real
    // server content, not invented copy, so the mobile screen has something
    // faithful to render in preview.
    if (path === '/api/v1/guru/state') return ok({enabled:false});
    if (path.endsWith('/guidance')) return ok({headline:'Your next chapter starts here',body:'Take a moment to review your profile before meeting someone new.',cta:'See this week',
      destination:{key:'week',eligible:true,blocked_reason:null,api_available:true,request:{method:'GET',path:'/api/v1/week'}},
      also_open: [
        {code:'VB', title:'Vibes', subtitle:'What keeps this alive', destination:{key:'vibes',eligible:false,blocked_reason:"This isn't available right now.",api_available:false,request:null}},
      ],
      dating_context: {
        consent: "Every yes here is a real yes. Nothing moves forward unless both of you choose it, and the other person only ever sees that something didn't happen, never that you said no.",
        consent_points: [
          'Declining anything is always free. It carries no penalty and is never shown to the other person as a rejection.',
          'Contact details are exchanged in-app, when both of you choose — they are never asked for in person.',
          'The greeting or physical-boundary preference each person states is shown before you meet, and it is expected to be respected.',
        ],
        playbook: [
          'Matches are drawn for you through the week — there is no searching or swiping.',
          "Interest is private until it's mutual. A pass is never shown to the other person.",
          'Once you lock in with someone, you stop appearing to anyone else, and REACH closes for you.',
          'A date is confirmed once both of you sign the same agreement — one signature holds nothing.',
        ],
        date_prep: {
          courtesies: ['Arrive on time; message through the app if delayed', 'Be present — phone away, genuine attention', 'Basic table courtesy, and politeness to venue staff', 'Honour the agreed bill split gracefully — no scene over payment', 'End the date respectfully regardless of romantic outcome'],
          safety: ['Meet at the confirmed public venue', 'Share date details with a trusted contact outside the platform', 'In-app reporting is available at any time'],
          boundaries: ["The other person's stated greeting preference is shown before you meet — respect it", 'No recording or photographing without consent', 'Contact exchange happens in-app, by mutual choice'],
          partner_greeting: week.lock_in ? 'handshake' : null,
          note: 'Contact details are exchanged in-app when both are ready — never asked for in person.',
        },
      },
    });

    if(path.endsWith('/identity-capture')) return ok({enabled:false,status:'not_captured',verified:false});
    if(path.endsWith('/profile/bio/withdraw')) {personalProfile.health={consent:false,categories:[],note:''};return ok(personalProfile);}
    if(path.endsWith('/profile/bio')) {personalProfile={...personalProfile,ethnicity:body.ethnicity,health:{consent:body.share_health,categories:body.categories,note:body.note}};return ok(personalProfile);}
    if(path.endsWith('/profile/personal')) {
      if(method==='PUT') personalProfile={...personalProfile,ethnicity:body.ethnicity,health:{consent:body.share_health,categories:body.categories,note:body.note},openness:{mode:body.openness,categories:body.open_categories,include_undisclosed:body.include_undisclosed}};
      return ok(personalProfile);
    }
    if(path.endsWith('/profile/vision/template')) {
      const modern=body.schema_version===2;
      const item=(modern?signupPlans:templates).find(t=>t.key===body.template);if(!item)return err('Unknown template',400);
      const map=structuredClone(modern?body.pillars:item.choices||body.pillars);
      if(!modern&&['grow','two'].includes(item.key)&&body.travel)map['Travel together']=[];
      if(modern){
        if((body.custom_pillars||[]).length&&body.template!=='custom')return err('Pillars of your own belong to the Custom plan.',400);
        if(body.template!=='custom'&&missingForPlan({plan:body.template,pillars:map}))return err('Your Together plan must match your selected pillars.',400);
        if(Object.entries(map).some(([k,values])=>!signupOptions[k]||!Array.isArray(values)||values.some(v=>!signupOptions[k].includes(v))))return err('Choose listed options only.',400);
      }
      const bad=visionValidate(map,item.key);if(bad)return err(bad,400);
      visionSchemaVersion=modern?2:1;selectedTemplate=item.key;customPillars=modern&&item.key==='custom'?[...(body.custom_pillars||[])]:[];kidsIntent=modern?('Kids' in map?'want':item.key==='two'?'no':'undecided'):item.choices?item.kids_intent:body.kids_intent;visionCommit(map);return ok(visionRead());
    }
    if (path.endsWith('/profile/vision') && method === 'GET') return ok(visionRead());
    if (visionSchemaVersion===2 && selectedTemplate!=='custom' && ['/profile/vision/details','/profile/vision/changes','/profile/vision/presets'].some(route=>path.endsWith(route))) {
      return err('Choose Custom together to edit your pillars.',400);
    }
    if (path.endsWith('/profile/vision/presets')) {
      if (body.preset !== 'marriage') return err('Unknown preset.',400);
      const map = visionMap();
      for (const [pillar, options] of Object.entries(PILLAR_OPTIONS)) {
        map[pillar] = [...new Set([...(map[pillar] || []), ...options.filter(x=>!['Adoption','Surrogacy'].includes(x))])];
      }
      const bad = visionValidate(map);
      if (bad) return err(bad,400);
      visionCommit(map);
      return ok({id:'marriage-preview'});
    }
    if (path.endsWith('/profile/vision/details')) {
      const map = visionMap();
      const { pillar, sub_selection: sub } = body;
      if (!(DETAIL_OPTIONS[pillar] || []).length) return err(`${pillar} has no detailed choices to add.`, 400);
      if (!(pillar in PILLAR_OPTIONS) || (sub && !PILLAR_OPTIONS[pillar].includes(sub))) return err('Unknown pillar or sub-selection.', 400);
      if (pillar in map && (!sub || map[pillar].includes(sub))) return err('That is already part of your Vision.', 400);
      map[pillar] = [...(map[pillar] || []), ...(sub ? [sub] : [])];
      const bad = visionValidate(map);
      if (bad) return err(bad, 400);
      visionCommit(map);
      const row = { id: 'vision-entry-' + (visionEntries.length + 1), user_id: 'preview-user', element_key: pillar, detail_text: sub || pillar, added_at: 'Mon:12', parent_id: null };
      visionEntries = [...visionEntries, row];
      return ok(row);
    }
    if (path.endsWith('/profile/vision/changes')) {
      if (body.disclosed_to_partner !== true) return err('A change must be disclosed to your partner — it cannot be declared silently.', 409);
      if (!visionRcOpen()) return err('This is only editable while Reality Check is open.', 409);
      const map = visionMap();
      const { pillar } = body; const add = body.add || [], remove = body.remove || [];
      if (!(DETAIL_OPTIONS[pillar] || []).length) return err(`${pillar} has no detailed choices to change.`, 400);
      if (!(pillar in map)) return err('You have not set this pillar yet — use Add Detail instead.', 400);
      if (!add.length && !remove.length) return err('Nothing to change.', 400);
      const before = [...map[pillar]];
      const after = [...new Set([...before, ...add])].filter((x) => !remove.includes(x)).sort();
      if (after.length) map[pillar] = after; else if (pillar === 'Intimacy' && selectedTemplate !== 'custom') map[pillar] = []; else delete map[pillar];
      const bad = visionValidate(map);
      if (bad) return err(bad, 400);
      visionCommit(map);
      const row = { id: 'vision-change-' + (visionChanges.length + 1), user_id: 'preview-user', element_key: pillar, from_value: before.join(', ') || '(none)', to_value: after.join(', ') || '(none)', declared_at: 'Mon:12', disclosed_to_partner: 1, guru_conversation_id: null };
      visionChanges = [...visionChanges, row];
      return ok(row);
    }

    if (path.endsWith('/profile/chemistry') && method === 'GET') return ok({ activities: chemistryPicks, custom_activities:chemistryCustom,partner_any:chemistryPartnerAny,max_custom_activities:4, activity_options: chemistryActivities, buckets: chemistryBuckets });
    if (path.endsWith('/profile/chemistry/activities')) {
      // Mirrors onboarding.MIN_SORTED=4 (validate_activities) so the
      // below-minimum path is actually reachable in preview.
      const count = Object.keys(body.activities || {}).length;
      if (count < 4) return err(`Sort at least 4 activities (${count}/4 so far).`, 400);
      if((body.custom_activities||[]).length>4)return err('Add up to four custom activities.',400);
      if((body.custom_activities||[]).some(a=>!body.activities[a]))return err('Choose your own answer for each custom activity.',400);
      chemistryPicks = { ...body.activities };chemistryCustom=[...(body.custom_activities||[])];chemistryPartnerAny=[...(body.partner_any||[])];
      return ok({ activities: chemistryPicks, custom_activities:chemistryCustom,partner_any:chemistryPartnerAny,max_custom_activities:4, activity_options: chemistryActivities, buckets: chemistryBuckets });
    }

    if (path.endsWith('/profile/stats') && method === 'GET') return ok({ boundary, boundary_options:greetingOptions, rows: statsRows(), options: STAT_OPTIONS, ranges: STAT_RANGES, changes: statChanges });
    if (path.endsWith('/profile/stats') && method === 'PATCH') {
      const reopened = [];
      // Mirror evolution_service.save_stats' strict typing: a numeric stat
      // must arrive as a real whole number, never the string a form gives.
      for (const [key, value] of Object.entries(body.fields || {})) {
        if (STAT_RANGES[key] && value !== null && (typeof value !== 'number' || !Number.isInteger(value))) return err(`${key} must be a whole number or null.`, 400);
        if (STAT_RANGES[key] && value !== null && (value < STAT_RANGES[key][0] || value > STAT_RANGES[key][1])) return err(`${key} has to be between ${STAT_RANGES[key][0]} and ${STAT_RANGES[key][1]}.`, 400);
      }
      // Mirror save_stats' children rule: a count only alongside "Yes".
      const f = body.fields || {};
      for (const key of ['budget','cuisine']) if (f[key]?.includes('Any') && f[key].length > 1) return err('Choose Any on its own.', 400);
      for (const k of ['religion', 'ethnicity']) if (Array.isArray(f[k]) && f[k].length > 2) return err(`${k === 'religion' ? 'Religion' : 'Ethnicity'}: choose up to two.`, 400);
      const finalHas = 'has_children' in f ? f.has_children : statsData.has_children;
      if (finalHas !== 'Yes' && f.children_count != null) return err('Number of children only applies if you already have children.', 400);
      if ('has_children' in f && f.has_children !== 'Yes') delete statsData.children_count;
      for (const [key, value] of Object.entries(body.fields || {})) {
        const before = statsData[key] ?? null;
        const after = value === '' || value == null ? null : value;
        const changed = JSON.stringify(before) !== JSON.stringify(after);
        if (changed && VERIFIED_KEYS.includes(key) && statsChecks[key] === 'verified') {
          statsChecks[key] = 'in_review';
          reopened.push(key);
        }
        statsData[key] = after;
      }
      if (statsData.marital_history === 'Never married') { statsData.has_children = 'No'; delete statsData.children_count; }   // dec3: as the server
      if ('boundary' in body) {
        boundary = body.boundary;
        if (plan?.boundaries) {
          plan.boundaries.default = boundary;
          plan.boundaries.mine = plan.boundaries.override ?? boundary;
        }
      }
      if(body.health)personalProfile.health={categories:body.health.categories,note:body.health.note,consent:body.health.share_health};
      return ok({ saved: Object.keys(body.fields || {}), reopened });
    }
    if (path.endsWith('/profile/stats/reverification')) return ok({ status: 'in_review', provider_mode: 'manual_review_required', verification_granted: false });

    if (path.endsWith('/reach') && method === 'GET') return ok(reachState());
    if(path.endsWith('/reach/work-verification')){workPreferences={...body};workIgnored=false;return ok(reachState());}
    if (path.endsWith('/reach/widen')) {
      const slider = reach.sliders.find((s) => s.key === body.lever);
      if (slider) slider.current = [Math.max(slider.min, slider.current[0] - 2), Math.min(slider.max, slider.current[1] + 2)];
      return ok(reachState());
    }
    if (path.endsWith('/reach/set-range')) {
      const slider = reach.sliders.find((s) => s.key === body.lever);
      if (slider) slider.current = cleanRange(slider, body.min, body.max);
      return ok(reachState());
    }
    if (path.endsWith('/reach/preview-range')) {
      const slider = reach.sliders.find((s) => s.key === body.lever);
      if (!slider) return {status: 400, data: {data: null, error: {code: 'validation_error', message: 'That filter is not available for your profile.'}}};
      const [lo, hi] = cleanRange(slider, body.min, body.max);
      return ok({ lever: body.lever, min: lo, max: hi, counts: countsFor({ ...slider, ignored: false, current: [lo, hi] }) });
    }
    if (path.endsWith('/reach/ignore')) {
      const target = reach.sliders.find((s) => s.key === body.filter) || reach.filters.find((f) => f.name === body.filter);
      if (target) {
        target.ignored = !!body.ignore;
        // Mirrors matching.set_ignored(): turning a dealbreaker ON
        // clears its opposite (wanting kids and not wanting them can't
        // both be held at once).
        if (!body.ignore && target.opposite) {
          const opp = reach.filters.find((f) => f.name === target.opposite);
          if (opp) opp.ignored = true;
        }
      }
      return ok(reachState());
    }
    if (path.endsWith('/reach/show-all')) {
      workIgnored=!!body.ignore;
      [...reach.sliders, ...reach.filters].forEach((f) => { f.ignored = !!body.ignore; });
      return ok(reachState());
    }

    if (path.endsWith('/simulated-clock')) {
      if (typeof body.advance_hours === 'number') advanceClock(body.advance_hours);
      else if (body.week && body.day && body.hour != null) { week.clock = { mode: 'simulation', week: body.week, day: body.day, hour: body.hour }; week.phase = weekPhase(week.clock); week.schedule = { grid: personalizedGrid(week.clock), legend: weekMapLegend() }; }
      else return err('Provide either advance_hours or week+day+hour, not both.', 400);
      return ok({}); // caller reloads journey/status + week itself
    }
    if (path.endsWith('/week/prepare')) {
      preparePosts += 1;
      if (week.mode !== 'dating') return err('You are already locked in.', 409);
      if (!week.prepared) { week.prepared = true; week.matches = freshMatches(week.clock.week); }
      return ok({ ...week, prepare_request: null });
    }
    // Recomputed fresh on every read, same as the real _api_week_state()
    // — a cached week.schedule would go stale the moment date_plan's own
    // status changes (e.g. the ceremony completing) without the clock
    // itself moving.
    if (path.endsWith('/week')) return ok({ ...week, prepare_request: week.mode === 'dating' && !week.prepared ? { method: 'POST', path: '/api/v1/week/prepare', body: {} } : null, schedule: { grid: personalizedGrid(week.clock), legend: weekMapLegend() } });
    if (path.includes('/matches/') && path.endsWith('/actions')) {
      const id = path.split('/matches/')[1].split('/')[0];
      const match = week.matches.find((m) => m.id === id);
      if (!match) return err('Match not found.', 404);
      if (match.status !== 'open') return ok({ match_id: id, action: match.action, replayed: true });
      match.action = body.action;
      match.status = 'acted';
      if (body.action === 'interest') {
        // Mutual interest with the preview's one open candidate locks you in.
        week.lock_in = { id: 'lockin-preview', status: 'active', week: week.clock.week, dates_completed: 0 };
        week.mode = 'locked_in';
        ensureLockedInState();
      }
      return ok({ match_id: id, action: body.action, replayed: false });
    }

    if (path.endsWith('/calendar') && method === 'GET') return ok(calendar);
    if (path.endsWith('/alignment')) {
      calendar.alignment.mine = { budget: body.budget, diet: body.diet, cuisine: body.cuisine };
      calendar.alignment.my_missing = [];
      return ok(calendar);
    }
    if (path.endsWith('/availability')) {
      calendar.my_slots = body.slots;
      // Preview partner mirrors your first two picks, so overlap has something to confirm.
      calendar.partner_submitted = true;
      calendar.overlap = body.slots.slice(0, 2);
      return ok(calendar);
    }
    if (path.endsWith('/date-plan') && method === 'POST') {
      const id = 'plan-preview';
      calendar.current_plan_id = id;
      // Match the server's dateplan.slot_start, including half-hour slots.
      const time = {breakfast:'09:00', lunch:'13:00', coffee:'17:00', dinner:'19:30'}[body.meal_slot];
      const day = String(['Fri', 'Sat', 'Sun'].indexOf(body.day) + 9).padStart(2,'0');
      week.date_plan = { id, status: 'pending_signatures', datetime: `2026-01-${day}T${time}` };
      plan = {
        boundaries:{mine:boundary,partner:'namaste',default:boundary,override:null,options:greetingOptions},
        id, lockin_id: week.lock_in.id, datetime: week.date_plan.datetime, meal: body.meal_slot, venue: 'Cafe Noir', cuisine: (calendar.alignment.mine.cuisine || [])[0] || null,
        budget_estimate: (calendar.alignment.mine.budget || [])[0] || null, bill_split: 'pay-your-own', status: 'pending_signatures',
        cancel_notice_hrs: 24, cancel_fee: 0, my_selections: { greeting: null, dietary: null, dress: null }, my_signed: false, partner_signed: false,
        payment: calendar.payment, face_mode: 'simulation', face_simulation_available: true,
      };
      agreement = {
        plan_id: id, step: 'playbook', complete: false, my_signed_name: null, my_signed_at: null,
        acknowledgements: [
          { key: 'ack_conduct', label: 'I will treat my match with respect.', term: 'Standard conduct expectations apply throughout the date.' },
          { key: 'ack_cancellation', label: 'I understand the cancellation terms.', term: '24 hours notice avoids the cancellation fee.' },
          { key: 'ack_not_a_relationship', label: 'I understand this is not a relationship yet.', term: 'Exclusivity is a separate, later step.' },
          { key: 'ack_liability', label: 'I accept the platform is not liable for what happens on the date.', term: 'DhaShu facilitates introductions only.' },
        ],
        clauses: [{ text: 'Meet in a public place for the first date.' }, { text: 'Either of you may leave at any time.' }],
        face_mode: 'simulation', face_simulation_available: true, payment: calendar.payment,
      };
      debrief = {
        plan_id: id, status: 'pending_signatures', clock_mode: 'simulation', opens_at: 'Sun:21', feedback_open: true, cancellable: true,
        cancellation: { late: false, hours_notice: 48, fee_inr: 0, compliance_event: null, reason: '' },
        my_feedback: { green_flags: [], red_flags: [], decision: null, reason: null, photo_consent: { together_photo: false, bill_photo: false }, no_show_reported: false },
        partner_submitted: false, mutual_photo_consent: { together_photo: false, bill_photo: false }, resolution: 'pending', no_show_is_confirmed: false,
        green_flag_options: ['Actually listened', 'On time', 'Asked good questions', 'Kind to staff', 'Made me laugh'],
        red_flag_options: ['Talked over me', 'Showed up late', 'Phone face-up the whole time'],
        decision_options: ['continue', 'relationship', 'pass'],
      };
      return ok(plan);
    }

    if (plan && path.endsWith('/date-plans/'+plan.id+'/boundary') && method === 'PUT') {
      plan.boundaries.override = body.value;
      plan.boundaries.mine = body.value ?? boundary;
      return ok(plan);
    }
    if (path.endsWith('/selections')) { plan.my_selections = { ...plan.my_selections, dietary: body.dietary, dress: body.dress }; return ok(plan); }
    if (plan && path.endsWith('/date-plans/' + encodeURIComponent(plan.id)) && method === 'GET') return ok(plan);
    if (path.includes('/date-plans/') && path.endsWith('/agreement') && method === 'GET') return ok(agreement);
    if (path.endsWith('/agreement/steps')) {
      if (body.step === 'playbook' && agreement.step === 'playbook') agreement.step = 'sign';
      else if (body.step === 'sign' && agreement.step === 'sign') {
        agreement.my_signed_name = body.signed_name; agreement.my_signed_at = 'Fri:19'; agreement.step = 'face'; plan.my_signed = true;
      } else if (body.step === 'face' && agreement.step === 'face') { agreement.step = 'done'; agreement.complete = true; plan.status = 'confirmed'; }
      return ok(agreement);
    }
    if (path.endsWith('/debrief')) return ok(debrief);
    if (path.endsWith('/feedback/flags')) {
      debrief.my_feedback.green_flags = body.green_flags; debrief.my_feedback.red_flags = body.red_flags;
      debrief.my_feedback.photo_consent = { together_photo: !!body.together_photo, bill_photo: !!body.bill_photo };
      return ok(debrief);
    }
    if (path.endsWith('/feedback/decision')) {
      debrief.my_feedback.decision = body.decision; debrief.my_feedback.reason = body.reason;
      debrief.resolution = body.decision === 'pass' ? 'rejected' : body.decision === 'relationship' ? 'both_relationship' : 'keep_dating';
      if (body.decision === 'relationship') { userJourneyState = 'relationship'; ensureCouple(); }
      return ok(debrief);
    }

    throw new Error('Unsupported preview request: '+method+' '+path);
  };
}
