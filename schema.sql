-- Rebuilt 2026-09-10 from schema_postgres.sql, its exact parallel.
-- The two files differ only in identifier quoting, and SQLite accepts
-- the quoted spelling as well — it is case-insensitive, so "Ceremony"
-- and Ceremony name the same table. test_schema_postgres.py's parity
-- tests accept either, and verify the two files declare the same
-- tables, columns and indexes.
-- DREAM simulation harness  consolidated data model.
-- Source: docs/dream-full-journey-build-brief.pdf, section 7 ("Full data model (consolidated)").
--
-- Naming rule (docs/CLAUDE.md): never use the word "contract" in identifiers or copy.
-- Use "playbook" / "plan" / "agreement of understanding" instead.
--
-- No appearance or skin-tone fields anywhere in this schema (docs/CLAUDE.md,
-- brief cross-cutting rules, guardrail DTD-XCT-001). test_db.py asserts this
-- by scanning the live schema, not just by inspection of this file.
--
-- Couple-scoped stage columns (Couple.stage, Playbook.stage, GuruTopic.stage,
-- WeeklyReport.stage, Exit.stage_at_exit) are constrained to the three stages
-- that use a Couple record  'relationship' | 'engaged' | 'married'. Dating is
-- a separate spec per the brief ("Stages after Dating share one Couple
-- record; stage is a field, not a new table") and is out of scope here.
--
-- User.journey_state uses the full top-level JourneyState enum from section 1,
-- since a single user occupies it before a Couple record exists.
--
-- roadProfileRef / playbookRef / calendarRef from the brief's Couple struct are
-- intentionally not columns here: RoadProfile, Playbook and CalendarEntry all
-- carry couple_id back-references instead, which is the correct, non-redundant
-- way to model a one-to-one/one-to-many link in SQL (a forward pointer column
-- would just be a second, driftable copy of the same relationship).
--
-- Nested/variable-shape fields from the brief (User.stats/vision/skills,
-- Playbook's three tiers, WeeklyReport's list fields) are stored as JSON text
-- columns  read/write them with db.py's json_field helpers, not raw SQL.


--  User 
-- { id, journeyState, verification:{ bgvStatus, consentVersion }, stats, vision, skills }
-- preferences_json is not in the brief's 7 struct verbatim, but every user
-- needs it to drive REACH (docs/agent-1-reach.pdf 3: preferences.fixed /
-- preferences.adjustable)  added here rather than left DB-less.
CREATE TABLE IF NOT EXISTS "User" (
    active_bgv_case_id TEXT,
    id                TEXT PRIMARY KEY,
    journey_state     TEXT NOT NULL CHECK (journey_state IN (
                          'onboarding', 'dating', 'relationship', 'engaged', 'married',
                          'exiting', 'cooloff', 're-entry'
                      )),
    bgv_status        TEXT NOT NULL DEFAULT 'declared' CHECK (bgv_status IN (
                          'declared', 'pending', 'verified', 'partially_verified', 'unverifiable', 'skipped'
                      )),
    consent_version   TEXT,
    stats_json        TEXT NOT NULL DEFAULT '{}',
    vision_json       TEXT NOT NULL DEFAULT '{}',
    skills_json       TEXT NOT NULL DEFAULT '{}',
    preferences_json  TEXT NOT NULL DEFAULT '{}'
);

-- Persist empty weekly batches as well as non-empty ones; generation is once per week.
CREATE TABLE IF NOT EXISTS "MatchBatch" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    week INTEGER NOT NULL,
    generated_at TEXT NOT NULL,
    UNIQUE (user_id, week)
);

--  Couple 
-- { id, partnerA_id, partnerB_id, stage, enteredVia, startDate, stageWeekIndex,
--   exclusivityAckA/B, consentBlock, road/playbook/calendar refs }
CREATE TABLE IF NOT EXISTS "Couple" (
    id                   TEXT PRIMARY KEY,
    partner_a_id         TEXT NOT NULL REFERENCES "User"(id),
    partner_b_id         TEXT NOT NULL REFERENCES "User"(id),
    stage                TEXT NOT NULL CHECK (stage IN ('relationship', 'engaged', 'married')),
    entered_via          TEXT NOT NULL CHECK (entered_via IN ('progression', 'lateral')),
    start_date           TEXT NOT NULL,
    stage_week_index     INTEGER NOT NULL DEFAULT 0,
    exclusivity_ack_a    INTEGER NOT NULL DEFAULT 0 CHECK (exclusivity_ack_a IN (0, 1)),
    exclusivity_ack_b    INTEGER NOT NULL DEFAULT 0 CHECK (exclusivity_ack_b IN (0, 1)),
    -- consentBlock: { signedA, signedB, biometricA, biometricB, version, stageTaken }
    consent_signed_a     INTEGER NOT NULL DEFAULT 0 CHECK (consent_signed_a IN (0, 1)),
    consent_signed_b     INTEGER NOT NULL DEFAULT 0 CHECK (consent_signed_b IN (0, 1)),
    consent_biometric_a  INTEGER NOT NULL DEFAULT 0 CHECK (consent_biometric_a IN (0, 1)),
    consent_biometric_b  INTEGER NOT NULL DEFAULT 0 CHECK (consent_biometric_b IN (0, 1)),
    consent_version      TEXT,
    consent_stage_taken  TEXT CHECK (
                            consent_stage_taken IS NULL
                            OR consent_stage_taken IN ('relationship', 'engaged', 'married')
                          ),
    -- (2026-08-28, relationship-stage-spec.md Part E / D1 "open Partnership
    -- Vision")  set once by journey.enter_relationship(); the couple's
    -- shared Vision doesn't have its own table (VisionEntry is per-user,
    -- below), so this is just an opaque id journey.py mints at entry.
    partnership_vision_id TEXT,
    CHECK (partner_a_id <> partner_b_id)
);
CREATE INDEX IF NOT EXISTS idx_couple_partner_a ON "Couple" (partner_a_id);
CREATE INDEX IF NOT EXISTS idx_couple_partner_b ON "Couple" (partner_b_id);

--  RoadProfile 
-- { user_id, couple_id, routine:{work,fitness} }  the R and A of ROAD.
-- O/D (one-time Obligation/Date/travel exceptions) live in CalendarEntry.
-- Keep light: no belief-system fields (docs/dream-full-journey-build-brief.pdf 2).
--
-- routine_json: one merged weekly-recurring list  work and fitness blocks
-- together, each tagged with a category so they can still be told apart:
-- [{"id","category":"work"|"fitness","days":["Mon","Wed"],"label":"Office",
-- "start":"09:00","end":"18:00"}, ...]. Was two separate routine_work/
-- routine_fitness lists; merged into one so the ROAD flow captures a
-- single combined weekly picture instead of two disconnected ones.
--
-- availability_json: the SUBSET of this person's derived free time
-- (whatever routine_json's gaps leave open  computed in app.py, never
-- stored redundantly) that they've explicitly chosen to expose to their
-- partner: [{"id","days","start","end"}, ...]. Everything else about a
-- person's availability stays private by default (brief 8: "Consent-gated
-- sharing at the data layer  availability... default private").
CREATE TABLE IF NOT EXISTS "RoadProfile" (
    id                 TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL REFERENCES "User"(id),
    couple_id          TEXT NOT NULL REFERENCES "Couple"(id),
    routine_json       TEXT NOT NULL DEFAULT '[]',
    availability_json  TEXT NOT NULL DEFAULT '[]',
    UNIQUE (user_id, couple_id)
);

--  CalendarEntry 
-- { id, couple_id, owner_id, type, travelMode, start, end, title, shared }
-- start/end renamed starts_at/ends_at to sidestep the SQL keyword END.
CREATE TABLE IF NOT EXISTS "CalendarEntry" (
    id          TEXT PRIMARY KEY,
    couple_id   TEXT NOT NULL REFERENCES "Couple"(id),
    owner_id    TEXT NOT NULL REFERENCES "User"(id),
    type        TEXT NOT NULL CHECK (type IN ('availability', 'obligation', 'date', 'travel')),
    travel_mode TEXT CHECK (
                    travel_mode IS NULL OR travel_mode IN ('solo', 'partner_solo', 'together')
                  ),
    starts_at   TEXT NOT NULL,
    ends_at     TEXT NOT NULL,
    title       TEXT,
    shared      INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0, 1)),
    -- travel_mode only makes sense for type='travel', and is required there
    CHECK (
        (type = 'travel' AND travel_mode IS NOT NULL)
        OR (type <> 'travel' AND travel_mode IS NULL)
    )
);

--  Playbook 
-- { couple_id, stage, tierGeneric[], tierVision[], tierCustom[], consentBlock }
-- One row per couple per stage  reaffirmed/extended, never rewritten from scratch.
CREATE TABLE IF NOT EXISTS "Playbook" (
    id                TEXT PRIMARY KEY,
    couple_id         TEXT NOT NULL REFERENCES "Couple"(id),
    stage             TEXT NOT NULL CHECK (stage IN ('relationship', 'engaged', 'married')),
    tier_generic_json TEXT NOT NULL DEFAULT '[]',
    tier_vision_json  TEXT NOT NULL DEFAULT '[]',
    tier_custom_json  TEXT NOT NULL DEFAULT '[]',
    consent_signed_a  INTEGER NOT NULL DEFAULT 0 CHECK (consent_signed_a IN (0, 1)),
    consent_signed_b  INTEGER NOT NULL DEFAULT 0 CHECK (consent_signed_b IN (0, 1)),
    consent_version   TEXT,
    UNIQUE (couple_id, stage)
);

--  Difference 
-- { id, couple_id, raisedBy, text, tag, status, consentToShare, weekRaised }
-- status mirrors WeeklyReport's own sorted[]/open[] buckets: a difference
-- starts 'open' and moves to 'sorted' once a weekly report resolves it.
CREATE TABLE IF NOT EXISTS "Difference" (
    id               TEXT PRIMARY KEY,
    couple_id        TEXT NOT NULL REFERENCES "Couple"(id),
    raised_by        TEXT NOT NULL REFERENCES "User"(id),
    text             TEXT NOT NULL,
    tag              TEXT,
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'sorted')),
    consent_to_share INTEGER NOT NULL DEFAULT 0 CHECK (consent_to_share IN (0, 1)),
    week_raised      INTEGER NOT NULL
);

--  GuruTopic 
-- { couple_id, stage, kind: 'pillar' | 'stage_topic', key: ... }
-- topic_key is deliberately unconstrained (open-ended per the brief's design
-- principle: "no rigid belief-system matrices... keep it open to evolve").
CREATE TABLE IF NOT EXISTS "GuruTopic" (
    id         TEXT PRIMARY KEY,
    couple_id  TEXT NOT NULL REFERENCES "Couple"(id),
    stage      TEXT NOT NULL CHECK (stage IN ('relationship', 'engaged', 'married')),
    kind       TEXT NOT NULL CHECK (kind IN ('pillar', 'stage_topic')),
    topic_key  TEXT NOT NULL,
    UNIQUE (couple_id, stage, topic_key)
);

--  WeeklyReport 
-- { id, couple_id, stage, weekIndex, appreciations[], sorted[], open[],
--   views:{ownA,guruOnA,ownB,guruOnB,combined,guruOnPair}, gapNotes[],
--   romanceNotes, expenseCompliant, optInResources[] }
CREATE TABLE IF NOT EXISTS "WeeklyReport" (
    id                    TEXT PRIMARY KEY,
    couple_id             TEXT NOT NULL REFERENCES "Couple"(id),
    stage                 TEXT NOT NULL CHECK (stage IN ('relationship', 'engaged', 'married')),
    week_index            INTEGER NOT NULL,
    appreciations_json    TEXT NOT NULL DEFAULT '[]',
    sorted_json           TEXT NOT NULL DEFAULT '[]',
    open_json             TEXT NOT NULL DEFAULT '[]',
    view_own_a            TEXT,
    view_guru_on_a        TEXT,
    view_own_b            TEXT,
    view_guru_on_b        TEXT,
    view_combined         TEXT,
    view_guru_on_pair     TEXT,
    gap_notes_json        TEXT NOT NULL DEFAULT '[]',
    romance_notes         TEXT,
    expense_compliant     INTEGER NOT NULL DEFAULT 1 CHECK (expense_compliant IN (0, 1)),
    opt_in_resources_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (couple_id, week_index)
);

--  Exit 
-- { couple_id, initiatedBy, stageAtExit, status, exitInterviewDone,
--   feedbackA_raw, feedbackB_raw, guruSynthesisForA, guruSynthesisForB, cooloffEnds }
-- Raw feedback is private per-partner input; only the Guru-synthesized columns
-- are ever meant to be shown to the other partner (docs/CLAUDE.md, brief 5/8).
CREATE TABLE IF NOT EXISTS "JourneyAction" (
    id TEXT PRIMARY KEY,
    couple_id TEXT NOT NULL REFERENCES "Couple"(id),
    user_id TEXT NOT NULL REFERENCES "User"(id),
    scope TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "Exit" (
    id                   TEXT PRIMARY KEY,
    couple_id            TEXT NOT NULL REFERENCES "Couple"(id),
    initiated_by         TEXT NOT NULL REFERENCES "User"(id),
    stage_at_exit        TEXT NOT NULL CHECK (stage_at_exit IN ('relationship', 'engaged', 'married')),
    status               TEXT NOT NULL DEFAULT 'interview' CHECK (
                            status IN ('interview', 'feedback', 'cooloff', 'complete')
                          ),
    exit_interview_done  INTEGER NOT NULL DEFAULT 0 CHECK (exit_interview_done IN (0, 1)),
    feedback_a_raw       TEXT,
    feedback_b_raw       TEXT,
    guru_synthesis_for_a TEXT,
    guru_synthesis_for_b TEXT,
    cooloff_ends         TEXT,
    partner_deadline     TEXT,
    reason_a             TEXT,
    reason_b             TEXT
);

--  Dating stage (docs/dating-stage-spec.md 10) 
-- Authoritative Dating-stage data model  supersedes the earlier
-- WeeklyInteraction stand-in (removed). revealed_at/window_closes_at/
-- created_at are simulation-clock stamps ("Day:Hour", e.g. "Mon:12" 
-- see clock.py's SimulationClock); the enclosing week number lives in its
-- own column alongside them so the string doesn't have to repeat it.
-- DatePlan.datetime is a real calendar date+time (app.py derives it from
-- the confirmed week/day/meal-slot via the existing WEEK_ONE_MONDAY epoch),
-- since a DatePlan represents an actual upcoming appointment, not just a
-- position in the simulated week.

-- { id, user_id, candidate_id, week, slot(1|2|3), revealed_at,
--   window_closes_at, action(interest|pass|none), pass_reason }
CREATE TABLE IF NOT EXISTS "Match" (
    id                 TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL REFERENCES "User"(id),
    candidate_id       TEXT NOT NULL REFERENCES "User"(id),
    week               INTEGER NOT NULL,
    slot               INTEGER NOT NULL CHECK (slot IN (1, 2, 3)),
    revealed_at        TEXT NOT NULL,
    window_closes_at   TEXT NOT NULL,
    action             TEXT NOT NULL DEFAULT 'none' CHECK (action IN ('interest', 'pass', 'none')),
    pass_reason        TEXT,
    meeting_area       TEXT,
    UNIQUE (user_id, week, slot),
    CHECK (user_id <> candidate_id)
);
CREATE INDEX IF NOT EXISTS idx_match_candidate_week ON "Match" (candidate_id, week);

-- Retain allocations after other weekly cards disappear on mutual interest.
CREATE TABLE IF NOT EXISTS "WeeklyIntroduction" (
    id TEXT PRIMARY KEY,
    user_a TEXT NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    user_b TEXT NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
    week INTEGER NOT NULL,
    UNIQUE (user_a, user_b, week),
    CHECK (user_a <> user_b)
);
CREATE INDEX IF NOT EXISTS idx_intro_b_week ON "WeeklyIntroduction" (user_b, week);
CREATE INDEX IF NOT EXISTS idx_intro_a_week ON "WeeklyIntroduction" (user_a, week);

-- { id, user_a, user_b, week, created_at, status }
-- release_reason isn't in the spec's own 10 column list but 4 explicitly
-- asks for "the reason recorded" when a lock-in returns its pair to the
-- pool  added here rather than left nowhere to put it.
-- dates_completed (2026-08-28, relationship-stage-spec.md A1): a running
-- count of full date-cycles this LockIn has been through feedback for 
-- incremented once per date, only once BOTH partners' feedback decision
-- is in (lockin.increment_dates_completed()). Feeds
-- escalations.unlocks_available()'s "completed_dates >= 2 and
-- feedback_complete_both" check with a single field, since it can only
-- ever increment once both halves of that condition are true.
CREATE TABLE IF NOT EXISTS "LockIn" (
    id                TEXT PRIMARY KEY,
    user_a            TEXT NOT NULL REFERENCES "User"(id),
    user_b            TEXT NOT NULL REFERENCES "User"(id),
    week              INTEGER NOT NULL,
    created_at        TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'released', 'completed')),
    release_reason    TEXT,
    meeting_area      TEXT,
    time_proposal_json TEXT,
    dates_completed   INTEGER NOT NULL DEFAULT 0,
    CHECK (user_a <> user_b)
);
CREATE INDEX IF NOT EXISTS idx_lockin_user_a ON "LockIn" (user_a);
CREATE INDEX IF NOT EXISTS idx_lockin_user_b ON "LockIn" (user_b);
CREATE INDEX IF NOT EXISTS idx_lockin_status ON "LockIn" (status);

-- { id, lockin_id, user_id, day, meal_slot }  fixed slots per 5, not the
-- free-form time ranges RoadProfile/CalendarEntry use for Relationship-stage
-- availability. Friday has no breakfast/lunch (working day, 5's table).
CREATE TABLE IF NOT EXISTS "Availability" (
    id          TEXT PRIMARY KEY,
    lockin_id   TEXT NOT NULL REFERENCES "LockIn"(id),
    user_id     TEXT NOT NULL REFERENCES "User"(id),
    day         TEXT NOT NULL CHECK (day IN ('Fri', 'Sat', 'Sun')),
    meal_slot   TEXT NOT NULL CHECK (meal_slot IN ('breakfast', 'lunch', 'coffee', 'dinner')),
    UNIQUE (lockin_id, user_id, day, meal_slot),
    CHECK (NOT (day = 'Fri' AND meal_slot IN ('breakfast', 'lunch')))
);

-- { id, lockin_id, datetime, meal, venue, cuisine, bill_split, fee,
--   cancel_notice_hrs, cancel_fee, status }
-- selections_a_json/selections_b_json ({"greeting","dietary","dress"}) hold
-- 6's "both partners' selections appear in the signed plan" requirement 
-- not in the spec's bare column list, added as JSON columns (this schema's
-- existing convention for nested/variable-shape fields) since they're a
-- small per-partner bundle, not worth three more scalar columns each.
CREATE TABLE IF NOT EXISTS "DatePlan" (
    id                  TEXT PRIMARY KEY,
    lockin_id           TEXT NOT NULL REFERENCES "LockIn"(id),
    datetime            TEXT NOT NULL,
    meal                TEXT NOT NULL CHECK (meal IN ('breakfast', 'lunch', 'coffee', 'dinner')),
    venue               TEXT,
    cuisine             TEXT,
    budget_estimate     TEXT,
    -- 2026-08-28: only two bill-split options  no 50/50, host-pays, or
    -- alternate-treats.
    bill_split          TEXT NOT NULL CHECK (bill_split IN ('pay-your-own', 'one-third-two-thirds')),
    fee                 REAL NOT NULL DEFAULT 0,
    cancel_notice_hrs   INTEGER NOT NULL DEFAULT 24,
    cancel_fee          REAL NOT NULL DEFAULT 0,
    status              TEXT NOT NULL DEFAULT 'pending_signatures' CHECK (
                            status IN ('pending_signatures', 'confirmed', 'cancelled', 'completed')
                        ),
    selections_a_json   TEXT NOT NULL DEFAULT '{}',
    manual_votes_json   TEXT,
    boundary_a          TEXT,
    boundary_b          TEXT,
    selections_b_json   TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_dateplan_lockin ON "DatePlan" (lockin_id);

-- { id, dateplan_id, user_id, signed_at, face_verified }
-- A row only exists once actually signed (no "unsigned" placeholder row),
-- so signed_at is always set; is_confirmed() in dateplan.py checks for
-- both partners' rows existing with every ack true, per 6 step 4.
CREATE TABLE IF NOT EXISTS "Signature" (
    id                       TEXT PRIMARY KEY,
    dateplan_id              TEXT NOT NULL REFERENCES "DatePlan"(id),
    user_id                  TEXT NOT NULL REFERENCES "User"(id),
    signed_at                TEXT NOT NULL,
    face_verified            INTEGER NOT NULL CHECK (face_verified IN (0, 1)),
    ack_conduct              INTEGER NOT NULL DEFAULT 0 CHECK (ack_conduct IN (0, 1)),
    ack_cancellation         INTEGER NOT NULL DEFAULT 0 CHECK (ack_cancellation IN (0, 1)),
    ack_not_a_relationship   INTEGER NOT NULL DEFAULT 0 CHECK (ack_not_a_relationship IN (0, 1)),
    ack_liability            INTEGER NOT NULL DEFAULT 0 CHECK (ack_liability IN (0, 1)),
    UNIQUE (dateplan_id, user_id)
);

-- { id, dateplan_id, happened, together_photo, bill_photo, a_decision,
--   b_decision, a_reason, b_reason }  together_photo/bill_photo are
-- consent-gated booleans (12: "default off"), never scored or inferred
-- from (9: "never enters any scoring or inference").
--
-- Three-way per-partner decision (2026-08-28, user's explicit rule):
-- 'continue' = accept, keep dating (repeat the date cycle, same LockIn);
-- 'relationship' = accept, advance to Relationship stage  only when BOTH
-- partners pick this exact value (journey.advance_stage()'s own mutual
-- opt-in rule, unchanged); 'pass' = reject, back to the pool/REACH;
-- 'ghosted' = no response by close, never a person's own choice. See
-- outcomes.py's resolution()/apply_resolution() for what each combination
-- of a_decision/b_decision leads to.
-- a_green_flags_json/a_red_flags_json (and the b_ equivalents): each
-- partner's post-date flag feedback (guru_dating.GREEN_FLAGS/RED_FLAGS),
-- collected BEFORE the accept/reject decision below and required
-- regardless of which way that decision goes  "a journey of improvement"
-- (2026-08-28, user's explicit rule), not just feedback on a rejection.
CREATE TABLE IF NOT EXISTS "DateOutcome" (
    id                  TEXT PRIMARY KEY,
    dateplan_id         TEXT NOT NULL REFERENCES "DatePlan"(id),
    happened            INTEGER NOT NULL CHECK (happened IN (0, 1)),
    together_photo      INTEGER NOT NULL DEFAULT 0 CHECK (together_photo IN (0, 1)),
    bill_photo          INTEGER NOT NULL DEFAULT 0 CHECK (bill_photo IN (0, 1)),
    a_green_flags_json  TEXT NOT NULL DEFAULT '[]',
    a_red_flags_json    TEXT NOT NULL DEFAULT '[]',
    b_green_flags_json  TEXT NOT NULL DEFAULT '[]',
    b_red_flags_json    TEXT NOT NULL DEFAULT '[]',
    a_decision          TEXT CHECK (a_decision IS NULL OR a_decision IN ('continue', 'relationship', 'pass', 'ghosted')),
    b_decision          TEXT CHECK (b_decision IS NULL OR b_decision IN ('continue', 'relationship', 'pass', 'ghosted')),
    a_reason            TEXT,
    b_reason            TEXT,
    UNIQUE (dateplan_id)
);

-- { id, user_id, type(rating|no_show|late_cancel|report|violation), value,
--   week, notes }  value stays TEXT (a rating score, or just a label for
-- the non-numeric event types) since the spec doesn't give it a fixed
-- shape; compliance_status() in outcomes.py is what interprets it per type.
CREATE TABLE IF NOT EXISTS "ComplianceEvent" (
    id       TEXT PRIMARY KEY,
    user_id  TEXT NOT NULL REFERENCES "User"(id),
    type     TEXT NOT NULL CHECK (type IN ('rating', 'no_show', 'late_cancel', 'report', 'violation')),
    value    TEXT,
    week     INTEGER NOT NULL,
    notes    TEXT
);

--  Progressive disclosure during Dating (docs/relationship-stage-spec.md
-- Part A) 
-- pair_id is a LockIn.id, not a Couple.id  contact exchange unlocks
-- after a Week-2 lock-in + feedback cycle while a pair is still in Dating
-- (a Couple record doesn't exist until Relationship entry, the same
-- invariant the Dating-stage tables above already rely on). See
-- escalations.py. (HomeInvite, A3's original simpler table, was defined
-- here too until its 2026-08-28 rebuild per
-- docs/intimacy-expectations-spec.md Part C  see that table's own
-- definition further down, near invite_home.py.)

-- { id, pair_id, requester_id, channel, status, requested_at, responded_at }
-- week isn't in the spec's own field list but is needed to enforce its
-- "rate-limit to one request per channel per week" rule (A2) 
-- escalations.request_contact() checks it against existing rows.
CREATE TABLE IF NOT EXISTS "GuruExchange" (
    id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL REFERENCES "LockIn"(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    sealed TEXT NOT NULL,
    UNIQUE (pair_id, channel)
);

CREATE TABLE IF NOT EXISTS "ContactRequest" (
    id            TEXT PRIMARY KEY,
    pair_id       TEXT NOT NULL REFERENCES "LockIn"(id),
    requester_id  TEXT NOT NULL REFERENCES "User"(id),
    channel       TEXT NOT NULL CHECK (channel IN ('phone', 'whatsapp', 'instagram', 'linkedin', 'facebook', 'snapchat')),
    week          INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined', 'ignored')),
    requested_at  TEXT NOT NULL,
    responded_at  TEXT,
    shared_contact TEXT
);

--  Dating exit / Relationship entry gate (docs/relationship-stage-spec.md
-- Part B) 
-- pair_id is a LockIn.id, same invariant as ContactRequest/HomeInvite
-- above  the gate opens from Dating ("after a pattern of sustained
-- lock-ins"), before any Couple record exists. See stage_gate.py.

-- { id, pair_id, trigger, opened_at, status, resolved_at }. The six
-- confirm_*/exclusivity_ack_*/consent_*/biometric_* flags aren't in the
-- spec's own Part E field list  they're where B2's steps 4/6/7 (mutual
-- confirm, exclusivity ack, consent signature) accumulate per-partner
-- state WHILE the gate is open, since a Couple record (which is where
-- exclusivity_ack/consent normally live post-entry) doesn't exist yet.
-- Defaulted/added by app.py at insert time, not by stage_gate.open_gate()
-- itself  same split as every other table's `id` column here.
CREATE TABLE IF NOT EXISTS "StageGate" (
    id                    TEXT PRIMARY KEY,
    pair_id               TEXT NOT NULL REFERENCES "LockIn"(id),
    trigger               TEXT NOT NULL CHECK (trigger IN ('guru_checkin', 'exclusivity_raised')),
    status                TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'must_resolve', 'progressed', 'declined')),
    opened_at             TEXT NOT NULL,
    resolved_at           TEXT,
    confirm_a             INTEGER NOT NULL DEFAULT 0 CHECK (confirm_a IN (0, 1)),
    confirm_b             INTEGER NOT NULL DEFAULT 0 CHECK (confirm_b IN (0, 1)),
    exclusivity_ack_a     INTEGER NOT NULL DEFAULT 0 CHECK (exclusivity_ack_a IN (0, 1)),
    exclusivity_ack_b     INTEGER NOT NULL DEFAULT 0 CHECK (exclusivity_ack_b IN (0, 1)),
    consent_a             INTEGER NOT NULL DEFAULT 0 CHECK (consent_a IN (0, 1)),
    consent_b             INTEGER NOT NULL DEFAULT 0 CHECK (consent_b IN (0, 1)),
    biometric_a           INTEGER NOT NULL DEFAULT 0 CHECK (biometric_a IN (0, 1)),
    biometric_b           INTEGER NOT NULL DEFAULT 0 CHECK (biometric_b IN (0, 1)),
    -- 2026-09-04: the exchange runs in rounds, and answers_closed_at
    -- starts the mandatory pause before anyone can commit. Nulling it
    -- (a new round) restarts the pause, which is the point.
    round_no              INTEGER NOT NULL DEFAULT 1,
    answers_closed_at     INTEGER,
    reflection_ready_a    INTEGER NOT NULL DEFAULT 0,
    reflection_ready_b    INTEGER NOT NULL DEFAULT 0,
    -- 2026-09-04, user's rule: "If one of them expressed moving to next
    -- stage it should be visible or first thing someone wants to see."
    -- Guru cannot put the right name on that sentence without knowing
    -- who moved first, so the gate records it. Nullable: gates opened
    -- before this column existed simply do not know.
    raised_by             TEXT
);

-- { id, pair_id, user_id, question_key, answer_text, readiness_scale } 
-- question_key/readiness_scale are validated in code
-- (stage_gate.STAGE_GATE_QUESTIONS), not duplicated into a CHECK here.
-- ── GateAsk: what one person chose to put to the pair, per round ──
-- 2026-09-04: the gate is a Guru-brokered exchange, not a form. You pick
-- what you want to know; BOTH of you then answer it. asked_by is stored
-- for the record only — it is never shown to the other person, because
-- attributing a question turns it into an accusation.
CREATE TABLE IF NOT EXISTS "GateAsk" (
    id            TEXT PRIMARY KEY,
    pair_id       TEXT NOT NULL REFERENCES "LockIn"(id),
    round_no      INTEGER NOT NULL DEFAULT 1,
    asked_by      TEXT NOT NULL REFERENCES "User"(id),
    question_key  TEXT NOT NULL,
    asked_at      TEXT NOT NULL,
    custom_question TEXT,
    also_asked_by TEXT,
    UNIQUE (pair_id, round_no, question_key)
);
CREATE INDEX IF NOT EXISTS idx_gateask_pair ON "GateAsk" (pair_id, round_no);

CREATE TABLE IF NOT EXISTS "GateResponse" (
    id               TEXT PRIMARY KEY,
    pair_id          TEXT NOT NULL REFERENCES "LockIn"(id),
    user_id          TEXT NOT NULL REFERENCES "User"(id),
    question_key     TEXT NOT NULL,
    answer_text      TEXT,
    readiness_scale  TEXT,
    share_with_partner INTEGER NOT NULL DEFAULT 0 CHECK (share_with_partner IN (0, 1)),
    UNIQUE (pair_id, user_id, question_key)
);

-- { id, pair_id, divergences_json, must_resolve_json, guru_prompts_json }
--  stage_gate.analyze_gate()'s output, persisted verbatim. Never holds
-- raw answer_text  only question_key/category-level notes (B4).
CREATE TABLE IF NOT EXISTS "GateAnalysis" (
    id                 TEXT PRIMARY KEY,
    pair_id            TEXT NOT NULL REFERENCES "LockIn"(id),
    divergences_json   TEXT NOT NULL DEFAULT '[]',
    must_resolve_json  TEXT NOT NULL DEFAULT '[]',
    guru_prompts_json  TEXT NOT NULL DEFAULT '[]'
);

--  Vision / Chemistry at Relationship entry (docs/relationship-stage-spec.md
-- Part C) 

-- { id, user_id, element_key, detail_text, added_at, parent_id } 
-- additive-only: vision.py defines no delete/edit-in-place function.
CREATE TABLE IF NOT EXISTS "VisionEntry" (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES "User"(id),
    element_key  TEXT NOT NULL,
    detail_text  TEXT NOT NULL,
    added_at     TEXT NOT NULL,
    parent_id    TEXT REFERENCES "VisionEntry"(id)
);

-- { id, user_id, element_key, from_value, to_value, declared_at,
--   disclosed_to_partner, guru_conversation_id }  the only path to a
-- material Vision reversal (vision.declare_vision_change()), which
-- itself refuses to build a row with disclosed_to_partner=False; the
-- CHECK below is defense-in-depth against a row constructed some other
-- way (Part F: "reversals require an explicit, partner-disclosed
-- declaration"  enforced in code AND schema, not just one or the other).
CREATE TABLE IF NOT EXISTS "VisionChange" (
    id                    TEXT PRIMARY KEY,
    user_id               TEXT NOT NULL REFERENCES "User"(id),
    element_key           TEXT NOT NULL,
    from_value            TEXT NOT NULL,
    to_value               TEXT NOT NULL,
    declared_at           TEXT NOT NULL,
    disclosed_to_partner  INTEGER NOT NULL CHECK (disclosed_to_partner = 1),
    guru_conversation_id  TEXT
);

-- 2026-09-09: a stat changed INSIDE a relationship, always disclosed to
-- the partner. Modelled on VisionChange above, including its rule that
-- there is no undisclosed variant  while dating the stats are frozen
-- instead (see stats_edit.py), so this only ever holds relationship-stage
-- changes.
CREATE TABLE IF NOT EXISTS "StatChange" (
    id                    TEXT PRIMARY KEY,
    user_id               TEXT NOT NULL REFERENCES "User"(id),
    field                 TEXT NOT NULL,
    from_value            TEXT NOT NULL,
    to_value              TEXT NOT NULL,
    declared_at           TEXT NOT NULL,
    disclosed_to_partner  INTEGER NOT NULL CHECK (disclosed_to_partner = 1)
);

-- { id, user_id, key, value, updated_at }  freely editable
-- (chemistry.py upserts by (user_id, key)), unlike Vision above.
CREATE TABLE IF NOT EXISTS "ChemistryEntry" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES "User"(id),
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    -- 2026-09-09: updated_at is "Mon:12" with no week in it, so it
    -- cannot measure a delay that crosses a week boundary. This is the
    -- same flat hour count StageGate.answers_closed_at uses, written
    -- alongside it rather than replacing it — updated_at is what the
    -- screens display, this is what the pacing arithmetic reads.
    updated_at_hours INTEGER,
    UNIQUE (user_id, key)
);

--  The "Next Level" conversation (docs/intimacy-expectations-spec.md
-- Part B) 
-- pair_id is a LockIn.id, same invariant as the tables above. One row per
-- (pair_id, question_key)  reciprocal unlock (see next_level.py's
-- submit_answer()) happens per-question, not once for the whole set.
-- opened_at isn't in the spec's own field list but every other
-- caller-facing "when did this open" table in this schema has one, added
-- here for the same reason ContactRequest's `week` was.
-- reluctance_flagged_to is application-private: only
-- next_level.visible_answers() ever exposes it, and only to the flagged
-- side (Part F: "never to their partner")  nothing at the schema layer
-- restricts which row a query can read, same as every other table here.
CREATE TABLE IF NOT EXISTS "NextLevelThread" (
    id                    TEXT PRIMARY KEY,
    pair_id               TEXT NOT NULL REFERENCES "LockIn"(id),
    opened_by             TEXT NOT NULL CHECK (opened_by IN ('user', 'guru_offer')),
    question_key          TEXT NOT NULL,
    opened_at             TEXT NOT NULL,
    answer_a              TEXT,
    answer_b              TEXT,
    declined_a            INTEGER NOT NULL DEFAULT 0 CHECK (declined_a IN (0, 1)),
    declined_b            INTEGER NOT NULL DEFAULT 0 CHECK (declined_b IN (0, 1)),
    answered_at_a         TEXT,
    answered_at_b         TEXT,
    revealed_at           TEXT,
    reluctance_flagged_to TEXT CHECK (reluctance_flagged_to IS NULL OR reluctance_flagged_to IN ('a', 'b')),
    UNIQUE (pair_id, question_key)
);

--  Invite home, with honest expectation disclosure
-- (docs/intimacy-expectations-spec.md Part C)  REBUILD of the simpler
-- HomeInvite from docs/relationship-stage-spec.md A3 (Pass 1); this is
-- the table's second, superseding definition. No address field, by
-- design (Part E note). See invite_home.py.
CREATE TABLE IF NOT EXISTS "HomeInvite" (
    id                           TEXT PRIMARY KEY,
    pair_id                      TEXT NOT NULL REFERENCES "LockIn"(id),
    requester_id                 TEXT NOT NULL REFERENCES "User"(id),
    proposed_datetime            TEXT NOT NULL,
    expectation_flag             TEXT NOT NULL CHECK (expectation_flag IN ('social_only', 'open_ended', 'intimacy_expected')),
    flag_seen_by_recipient_at    TEXT,
    status                       TEXT NOT NULL DEFAULT 'pending' CHECK (
                                    status IN ('pending', 'accepted', 'declined', 'ignored', 'revoked', 'completed')
                                  ),
    guidance_shown_a             INTEGER NOT NULL DEFAULT 0 CHECK (guidance_shown_a IN (0, 1)),
    guidance_shown_b             INTEGER NOT NULL DEFAULT 0 CHECK (guidance_shown_b IN (0, 1)),
    ack_signed_a                 INTEGER NOT NULL DEFAULT 0 CHECK (ack_signed_a IN (0, 1)),
    ack_signed_b                 INTEGER NOT NULL DEFAULT 0 CHECK (ack_signed_b IN (0, 1)),
    face_verified_a              INTEGER NOT NULL DEFAULT 0 CHECK (face_verified_a IN (0, 1)),
    face_verified_b              INTEGER NOT NULL DEFAULT 0 CHECK (face_verified_b IN (0, 1)),
    trusted_contact_notified_a   INTEGER NOT NULL DEFAULT 0 CHECK (trusted_contact_notified_a IN (0, 1)),
    trusted_contact_notified_b   INTEGER NOT NULL DEFAULT 0 CHECK (trusted_contact_notified_b IN (0, 1)),
    revoked_by                   TEXT REFERENCES "User"(id),
    revoked_at                   TEXT,
    acknowledgement_version      TEXT
);

--  Invite 
-- { fromUser_id, toContact, mode: 'start_together' | 'join_pool',
--   targetStage: 'relationship' | 'engaged' | 'married' | null // null for join_pool }
CREATE TABLE IF NOT EXISTS "Invite" (
    id            TEXT PRIMARY KEY,
    from_user_id  TEXT NOT NULL REFERENCES "User"(id),
    to_contact    TEXT NOT NULL,
    mode          TEXT NOT NULL CHECK (mode IN ('start_together', 'join_pool')),
    target_stage  TEXT CHECK (
                    target_stage IS NULL OR target_stage IN ('relationship', 'engaged', 'married')
                  ),
    CHECK (
        (mode = 'join_pool' AND target_stage IS NULL)
        OR (mode = 'start_together' AND target_stage IS NOT NULL)
    )
);

--  Account: the credential, kept apart from the dating profile 
-- Added by Segment A. Nothing validates these yet (Case 1 specifies an
-- unvalidated front door); password_hash and the two verified_* flags
-- exist so Phase 3 can fill them without another schema change.
CREATE TABLE IF NOT EXISTS "Account" (
    id              TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES "User"(id),
    email           TEXT,
    phone           TEXT,
    -- sec-enc: HMAC blind index of the canonical phone (lookup/uniqueness when phone is encrypted).
    phone_index     TEXT,
    -- admin-fixes: HMAC blind index of the verified full name (admin search by full name).
    name_index      TEXT,
    password_hash   TEXT,
    auth_enabled    INTEGER NOT NULL DEFAULT 0 CHECK (auth_enabled IN (0, 1)),
    verified_email  INTEGER NOT NULL DEFAULT 0 CHECK (verified_email IN (0, 1)),
    verified_phone  INTEGER NOT NULL DEFAULT 0 CHECK (verified_phone IN (0, 1)),
    -- 2026-09-10. 1 only for accounts created once sign-up verification
    -- existed. Every row written before today keeps the default 0, which
    -- reads as "grandfathered" — see signup_verification.is_required().
    verification_required INTEGER NOT NULL DEFAULT 0 CHECK (verification_required IN (0, 1)),
    -- feat-lock: set by an owner (admin dashboard) with a required reason; a locked
    -- member cannot sign in and every session is revoked. NULL = not locked.
    locked_at       BIGINT,
    lock_reason     TEXT,
    -- feat-delete: set when the member asks to be deleted; the purge runs at deletion_due_at.
    deletion_requested_at BIGINT,
    deletion_due_at       BIGINT,
    -- Client answer 9: the one App Store / Google Play reviewer account (tools/create_reviewer_account.py).
    -- Signs in with phone + password; never shown to or matched with any member.
    reviewer        INTEGER NOT NULL DEFAULT 0 CHECK (reviewer IN (0, 1)),
    created_at      TEXT NOT NULL,
    UNIQUE (user_id)
);
CREATE INDEX IF NOT EXISTS idx_account_email ON "Account" (email);
CREATE INDEX IF NOT EXISTS idx_account_name_index ON "Account" (name_index);
CREATE INDEX IF NOT EXISTS idx_account_phone ON "Account" (phone);

--  Verification: per-field background checks (Segment B) 
-- User.bgv_status is the account-level roll-up; this is the field-level
-- detail behind it, because "salary in review, nationality verified" is a
-- state one enum value cannot express. bgv.aggregate_status() is the only
-- thing that collapses these into that column.
CREATE TABLE IF NOT EXISTS "Verification" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES "User"(id),
    field       TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'in_review', 'verified', 'failed')),
    note        TEXT,
    updated_at  TEXT NOT NULL,
    UNIQUE (user_id, field)
);
CREATE INDEX IF NOT EXISTS idx_verification_user ON "Verification" (user_id);

--  Payment: the four fees (Segment D) 
-- Scoped, not one-off: (user, purpose, scope_id) is unique, so the
-- availability fee charges again for the next date rather than being
-- "paid forever", and a webhook that arrives twice writes once.
CREATE TABLE IF NOT EXISTS "Payment" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES "User"(id),
    purpose     TEXT NOT NULL CHECK (purpose IN ('availability', 'agreement', 'stage_gate', 'guru')),
    scope_id    TEXT NOT NULL,
    amount_inr  INTEGER NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'paid', 'failed')),
    reference   TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE (user_id, purpose, scope_id)
);
CREATE INDEX IF NOT EXISTS idx_payment_user ON "Payment" (user_id);

-- ── Ceremony: playbook -> sign -> face -> verified (Segment E) ──
-- One row per (user, kind, scope), because the same kind recurs: a new
-- agreement for every date, a new checkpoint for every stage.
-- NOTE the quoting. db._table_name() quotes every identifier for
-- PostgreSQL, so an unquoted CREATE TABLE here would be folded to
-- lower case and never found again. test_schema_postgres.py enforces it.
CREATE TABLE IF NOT EXISTS "Ceremony" (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES "User"(id),
    kind          TEXT NOT NULL CHECK (kind IN (
                      'date_agreement', 'contact_share', 'home_invite',
                      'relationship_entry', 'stage_gate'
                  )),
    scope_id      TEXT NOT NULL,
    document_json TEXT,
    document_sha256 TEXT,
    signature_evidence_json TEXT,
    identity_capture_id TEXT,
    face_method TEXT,
    playbook_ack  INTEGER NOT NULL DEFAULT 0 CHECK (playbook_ack IN (0, 1)),
    signed_name   TEXT,
    signed_at     TEXT,
    face_verified INTEGER NOT NULL DEFAULT 0 CHECK (face_verified IN (0, 1)),
    -- Which terms were explicitly ticked, as a JSON list of ack keys. A
    -- signature that does not record WHAT was agreed to is a signature on
    -- nothing; ceremony.ACKS holds the wording for each key.
    acks_json     TEXT NOT NULL DEFAULT '[]',
    completed_at  TEXT,
    created_at    TEXT NOT NULL,
    UNIQUE (user_id, kind, scope_id)
);
CREATE INDEX IF NOT EXISTS idx_ceremony_scope ON "Ceremony" (kind, scope_id);


-- ── ErrorReport ───────────────────────────────────────────────────────
-- 2026-09-10, user's rule: "Can we have basic error handling so that
-- Internal server error is not shown. Enough details are captured for
-- issue resolution and debugging."
--
-- Written best-effort by errors.record(), on its own connection, because
-- the database is exactly the thing that may be broken when a 500 fires.
-- The stderr line is the copy that always exists; this is the one that
-- can be searched by the reference the person read off their screen.
--
-- Field NAMES only, never values — see errors._NEVER_RECORD.
CREATE TABLE IF NOT EXISTS "ErrorReport" (
    id           TEXT PRIMARY KEY,
    reference    TEXT NOT NULL,
    occurred_at  TEXT NOT NULL,
    status       INTEGER,
    build        TEXT,
    user_id      TEXT,
    method       TEXT,
    path         TEXT,
    endpoint     TEXT,
    error_type   TEXT,
    message      TEXT,
    stack        TEXT,
    context_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_errorreport_ref ON "ErrorReport" (reference);
CREATE INDEX IF NOT EXISTS idx_errorreport_at ON "ErrorReport" (occurred_at);


-- ── SignupVerification ────────────────────────────────────────────────
-- 2026-09-10, user's rule: "For the existing/simulated users can we leave
-- the email/phone verification for now. Can we do this as a process for
-- the new users signup."
--
-- One row per code issued. The code itself is NOT stored — only an
-- HMAC of it, because six digits is trivially brute-forced from a dump.
CREATE TABLE IF NOT EXISTS SignupVerification (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES "User"(id),
    channel      TEXT NOT NULL CHECK (channel IN ('email', 'phone')),
    destination  TEXT NOT NULL,
    code_hash    TEXT NOT NULL,
    sent_at      TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0,
    consumed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_signupverification_user ON SignupVerification (user_id, channel);


-- Phase 3: revocable sessions; raw access and refresh credentials are never stored.
CREATE TABLE IF NOT EXISTS "AuthSession" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    access_hash TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('web', 'mobile')),
    created_at BIGINT NOT NULL,
    access_expires_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL,
    revoked_at BIGINT,
    device_hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_authsession_user ON "AuthSession" (user_id);
CREATE TABLE IF NOT EXISTS "AuthRefresh" (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES "AuthSession"(id),
    expires_at BIGINT NOT NULL,
    consumed_at BIGINT
);
CREATE INDEX IF NOT EXISTS idx_authrefresh_session ON "AuthRefresh" (session_id);
CREATE TABLE IF NOT EXISTS "AuthThrottle" (
    id TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    expires_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS "AuthChallenge" (
    id TEXT PRIMARY KEY,
    account_id TEXT REFERENCES "Account"(id),
    channel TEXT NOT NULL CHECK (channel IN ('email', 'phone')),
    destination TEXT NOT NULL,
    provider_sid TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('web', 'mobile')),
    expires_at BIGINT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    consumed_at BIGINT,
    -- 1 = a sign-up code, 2 = the code was right but the number already has an account (sign in instead).
    signup INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_authchallenge_expiry ON "AuthChallenge" (expires_at);

-- Per-actor submissions preserve consent and distinguish reports from findings.
CREATE TABLE IF NOT EXISTS "DateFeedback" (
    id           TEXT PRIMARY KEY,
    dateplan_id  TEXT NOT NULL REFERENCES "DatePlan"(id),
    user_id      TEXT NOT NULL REFERENCES "User"(id),
    payload_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (dateplan_id, user_id)
);

-- Immutable resolution receipt: one lifecycle transition per date.
CREATE TABLE IF NOT EXISTS "DateResolution" (
    id           TEXT PRIMARY KEY,
    dateplan_id  TEXT NOT NULL REFERENCES "DatePlan"(id),
    kind         TEXT NOT NULL,
    actor_id     TEXT REFERENCES "User"(id),
    created_at   TEXT NOT NULL,
    UNIQUE (dateplan_id)
);


-- Assessed cancellation fee, not a successful payment or provider charge.
CREATE TABLE IF NOT EXISTS "DateCharge" (
    id          TEXT PRIMARY KEY,
    dateplan_id TEXT NOT NULL REFERENCES "DatePlan"(id),
    user_id     TEXT NOT NULL REFERENCES "User"(id),
    amount_inr  REAL NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    created_at  TEXT NOT NULL,
    UNIQUE (dateplan_id)
);

-- Only operator-invited accounts can own a resumable enrollment draft.
CREATE TABLE IF NOT EXISTS "RehearsalReady" (
    id TEXT PRIMARY KEY,
    dateplan_id TEXT NOT NULL REFERENCES "DatePlan"(id),
    user_id TEXT NOT NULL REFERENCES "User"(id),
    step TEXT NOT NULL CHECK (step IN ('date', 'debrief')),
    UNIQUE (dateplan_id, user_id, step)
);

CREATE TABLE IF NOT EXISTS "EnrollmentDraft" (
    id TEXT PRIMARY KEY REFERENCES "User"(id),
    payload_json TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS "RehearsalIntro" (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL UNIQUE REFERENCES "User"(id),
 week INTEGER NOT NULL,
 started_at TEXT NOT NULL,
 slots_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS "ProfilePhoto" (
    id TEXT PRIMARY KEY REFERENCES "User"(id),
    data_url TEXT NOT NULL
);

-- Private identity images: never join into public profiles or partner views.
CREATE TABLE IF NOT EXISTS "IdentityCapture" (
    id TEXT PRIMARY KEY REFERENCES "User"(id),
    capture_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('captured','submitted','verified','rejected','deleted')),
    authentication TEXT NOT NULL DEFAULT 'unspecified',
    account_binding_sha256 TEXT NOT NULL DEFAULT '',
    image_ciphertext TEXT,
    image_sha256 TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    image_expires_at TEXT NOT NULL,
    consent_version TEXT NOT NULL,
    consent_text TEXT NOT NULL,
    provider TEXT,
    provider_reference TEXT,
    reviewed_at TEXT,
    valid_until TEXT
);
CREATE TABLE IF NOT EXISTS "IdentityEvent" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    capture_id TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT ''
);

-- Guru stores encrypted private notes and explicitly shared discussions separately.
CREATE TABLE IF NOT EXISTS "GuruPrivate" (
    id TEXT PRIMARY KEY REFERENCES "User"(id),
    binding TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "GuruDiscussion" (
    id TEXT PRIMARY KEY,
    scope_id TEXT NOT NULL,
    scope_kind TEXT NOT NULL,
    user_a TEXT NOT NULL REFERENCES "User"(id),
    user_b TEXT NOT NULL REFERENCES "User"(id),
    binding_a TEXT NOT NULL,
    binding_b TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS guru_discussion_members ON "GuruDiscussion"(user_a, user_b);

-- Provider billing ledger: separate from legacy simulated Payment rows.
CREATE TABLE IF NOT EXISTS "BookingPreference" (
    id TEXT PRIMARY KEY,
    scope_id TEXT NOT NULL,
    lockin_id TEXT NOT NULL REFERENCES "LockIn"(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    market_id TEXT NOT NULL,
    places_json TEXT NOT NULL,
    revision INTEGER NOT NULL,
    UNIQUE(scope_id, user_id)
);
CREATE TABLE IF NOT EXISTS "RestaurantBooking" (
    id TEXT PRIMARY KEY REFERENCES "DatePlan"(id) ON DELETE CASCADE,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "RestaurantEvent" (
    id TEXT PRIMARY KEY,
    dateplan_id TEXT NOT NULL REFERENCES "DatePlan"(id) ON DELETE CASCADE,
    actor_id TEXT NOT NULL,
    created_at BIGINT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "BookingSnapshot" (
    id TEXT PRIMARY KEY,
    dateplan_id TEXT NOT NULL UNIQUE REFERENCES "DatePlan"(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    lockin_id TEXT NOT NULL REFERENCES "LockIn"(id) ON DELETE CASCADE,
    scope_id TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "BillingPurchase" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    product TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    reference_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    provider TEXT NOT NULL,
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL,
    price_json TEXT NOT NULL,
    status TEXT NOT NULL,
    payment_status TEXT NOT NULL,
    refund_status TEXT NOT NULL,
    provider_id TEXT UNIQUE,
    payment_id TEXT,
    refund_id TEXT,
    paid_until BIGINT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT,
    last_outcome TEXT,
    last_error_code TEXT,
    subscription_status TEXT,
    refund_reason TEXT,
    refund_actor TEXT,
    created_at BIGINT NOT NULL,
    updated_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_billing_owner ON "BillingPurchase" (user_id, product, scope_id, mode);
CREATE INDEX IF NOT EXISTS idx_billing_idempotency ON "BillingPurchase" (user_id, idempotency_key);
CREATE TABLE IF NOT EXISTS "BillingEvent" (
    id TEXT PRIMARY KEY,
    purchase_id TEXT NOT NULL REFERENCES "BillingPurchase"(id),
    kind TEXT NOT NULL,
    received_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "BillingEntitlement" (
    id TEXT PRIMARY KEY,
    purchase_id TEXT NOT NULL REFERENCES "BillingPurchase"(id),
    user_id TEXT NOT NULL REFERENCES "User"(id),
    product TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 0,
    expires_at BIGINT
);
CREATE INDEX IF NOT EXISTS idx_billing_entitlement_scope ON "BillingEntitlement" (user_id, product, mode, scope_id);
CREATE TABLE IF NOT EXISTS "BgvEvidence" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    environment TEXT NOT NULL,
    operation TEXT NOT NULL,
    status TEXT NOT NULL,
    fields_json TEXT NOT NULL,
    protected_details TEXT NOT NULL,
    protection TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "BgvRequest" (
 parent_request_id TEXT,
 case_check_id TEXT,
 poll_count INTEGER NOT NULL DEFAULT 0,
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES "User"(id),
 operation TEXT NOT NULL, environment TEXT NOT NULL, state TEXT NOT NULL,
 protected_input TEXT NOT NULL, protected_result TEXT,
 summary_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bgvrequest_user ON "BgvRequest" (user_id);
CREATE TABLE IF NOT EXISTS "WaitlistMarket" (
 id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'collecting', updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "WaitlistEntry" (
 id TEXT PRIMARY KEY, contact_hash TEXT NOT NULL UNIQUE,
 market_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
 contact_verified INTEGER NOT NULL DEFAULT 0,
 user_id TEXT REFERENCES "User"(id),
 protected_data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "WaitlistAudit" (
 id TEXT PRIMARY KEY, target_id TEXT NOT NULL, action TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);

-- Account-bound DigiLocker sessions; only minimal identity fields are retained encrypted.
CREATE TABLE IF NOT EXISTS "DigiLockerSession" (
    cooldown_until TEXT,
    protected_photo TEXT,
    case_check_id TEXT,
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    environment TEXT NOT NULL,
    state TEXT NOT NULL,
    protected_session TEXT,
    protected_result TEXT,
    consent_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS digilocker_user ON "DigiLockerSession"(user_id, created_at);

CREATE TABLE IF NOT EXISTS "BgvPolicy" (
 id TEXT PRIMARY KEY, definition_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "BgvMarketPolicy" (
 country_code TEXT NOT NULL, city_code TEXT NOT NULL, policy_id TEXT NOT NULL REFERENCES "BgvPolicy"(id),
 PRIMARY KEY (country_code,city_code)
);
CREATE TABLE IF NOT EXISTS "BgvProviderCoverage" (
 id TEXT PRIMARY KEY, provider TEXT NOT NULL, check_key TEXT NOT NULL,
 country_code TEXT NOT NULL, city_code TEXT NOT NULL, environment TEXT NOT NULL, state TEXT NOT NULL,
 UNIQUE (provider,check_key,country_code,city_code,environment)
);
CREATE TABLE IF NOT EXISTS "BgvCase" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), policy_id TEXT NOT NULL REFERENCES "BgvPolicy"(id),
 country_code TEXT NOT NULL, city_code TEXT NOT NULL, environment TEXT NOT NULL,
 definition_json TEXT NOT NULL, assignment_reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "BgvCaseCheck" (
 id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES "BgvCase"(id),
 check_definition_id TEXT NOT NULL, provider TEXT NOT NULL,
 UNIQUE (case_id,check_definition_id)
);
CREATE TABLE IF NOT EXISTS "DeletionRecord" (
    id               TEXT PRIMARY KEY,
    purged_at        BIGINT NOT NULL,
    rows_deleted     INTEGER NOT NULL,
    rows_anonymised  INTEGER NOT NULL
);

-- Client answer 7 (2026-11-27): after the purge only a keyed hash (blind index) of the
-- member's phone, or email when there is no phone, and the exit type remain, until
-- delete_after (DHASHU_DELETED_RETENTION_DAYS, default 730). No member id. Admin-only.
CREATE TABLE IF NOT EXISTS "DeletedContactRetention" (
    id             TEXT PRIMARY KEY,
    contact_kind   TEXT NOT NULL CHECK (contact_kind IN ('phone', 'email')),
    contact_index  TEXT NOT NULL,
    index_key      TEXT NOT NULL,
    exit_type      TEXT NOT NULL CHECK (exit_type IN ('good_exit', 'bad_exit')),
    purged_at      BIGINT NOT NULL,
    delete_after   BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deleted_contact_index ON "DeletedContactRetention" (contact_index);
CREATE INDEX IF NOT EXISTS idx_deleted_contact_expiry ON "DeletedContactRetention" (delete_after);


CREATE TABLE IF NOT EXISTS "MemberLockEvent" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    action      TEXT NOT NULL CHECK (action IN ('lock', 'unlock')),
    reason      TEXT NOT NULL,
    admin_id    TEXT NOT NULL,
    created_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_member_lock_event_user ON "MemberLockEvent" (user_id, created_at);

-- prd-waitlist: single-use invite codes (hash only), one live code per waitlist entry.
CREATE TABLE IF NOT EXISTS "WaitlistInvite" (
    id          TEXT PRIMARY KEY,
    code_hash   TEXT NOT NULL UNIQUE,
    entry_id    TEXT NOT NULL REFERENCES "WaitlistEntry"(id),
    market_id   TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','used','revoked')),
    created_by  TEXT NOT NULL,
    created_at  BIGINT NOT NULL,
    expires_at  BIGINT NOT NULL,
    sent_at     BIGINT,
    used_at     BIGINT,
    used_by     TEXT
);
CREATE INDEX IF NOT EXISTS idx_waitlist_invite_entry ON "WaitlistInvite" (entry_id, status);

-- e2e-flow 8: notification choices (stored now; push delivery is off until Firebase is set up).
CREATE TABLE IF NOT EXISTS "NotificationPreference" (
    user_id     TEXT PRIMARY KEY,
    prefs_json  TEXT NOT NULL,
    updated_at  BIGINT NOT NULL
);

-- e2e-flow 16: "Report a problem" (a typed message only; owner-only admin list).
CREATE TABLE IF NOT EXISTS "ProblemReport" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    category    TEXT NOT NULL CHECK (category IN ('bug','display','account','payment','safety','other')),
    message     TEXT NOT NULL,
    app_version TEXT,
    status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','seen','closed')),
    created_at  BIGINT NOT NULL,
    -- admin-fixes (feature D): admin triage. open / in_progress / resolved (NULL = open; "closed" reads as resolved).
    triage      TEXT,
    assignee    TEXT,
    reply_note  TEXT,
    triaged_at  BIGINT,
    triaged_by  TEXT
);
CREATE INDEX IF NOT EXISTS idx_problem_report_created ON "ProblemReport" (created_at);
CREATE INDEX IF NOT EXISTS idx_problem_report_user ON "ProblemReport" (user_id, created_at);
-- admin-fixes (features C + D, owner 2 Dec): internal notes on a member, written by admins only.
-- Append-only: an edit adds a new row (replaces_id) and marks the old one superseded; a delete is
-- owner-only and soft (deleted_at/deleted_by), kept for the audit. Never read by any member API.
CREATE TABLE IF NOT EXISTS "AdminNote" (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    body          TEXT NOT NULL,
    author_id     TEXT NOT NULL,
    author_email  TEXT NOT NULL,
    created_at    BIGINT NOT NULL,
    replaces_id   TEXT,
    superseded_at BIGINT,
    deleted_at    BIGINT,
    deleted_by    TEXT
);
CREATE INDEX IF NOT EXISTS idx_admin_note_user ON "AdminNote" (user_id, created_at);
-- guru-admin (owner, 2 Dec): free Guru access given in admin (a gift: never a purchase, receipt or
-- revenue), owner settings stored in the database (guru_access_mode, cached provider checks) with
-- who/when/reason history, and counts-only Guru usage per member and IST day (never message text).
CREATE TABLE IF NOT EXISTS "GuruAccessGrant" (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL,
    granted_by        TEXT NOT NULL,
    reason            TEXT NOT NULL,
    starts_at         BIGINT NOT NULL,
    ends_at           BIGINT,
    revoked_at        BIGINT,
    revoked_by        TEXT,
    ended_notified_at BIGINT
);
CREATE INDEX IF NOT EXISTS idx_guru_grant_user ON "GuruAccessGrant" (user_id, starts_at);
-- Admin > Payments (2026-12): gateway keys saved by an owner. protected_value is Fernet-encrypted
-- (DHASHU_GATEWAY_ENCRYPTION_KEY) and is never returned to any page after it is saved.
CREATE TABLE IF NOT EXISTS "GatewayCredential" (
    id              TEXT PRIMARY KEY,
    gateway         TEXT NOT NULL,
    environment     TEXT NOT NULL,
    field           TEXT NOT NULL,
    protected_value TEXT NOT NULL,
    updated_by      TEXT NOT NULL,
    updated_at      BIGINT NOT NULL
);
-- One row per refund asked for, written BEFORE the gateway is called, so a lost answer is never
-- answered with a second refund. token is the id the gateway sees.
CREATE TABLE IF NOT EXISTS "BillingRefund" (
    id                 TEXT PRIMARY KEY,
    purchase_id        TEXT NOT NULL REFERENCES "BillingPurchase"(id),
    provider           TEXT NOT NULL,
    token              TEXT NOT NULL UNIQUE,
    amount             INTEGER NOT NULL CHECK (amount > 0),
    status             TEXT NOT NULL,
    provider_refund_id TEXT,
    reason             TEXT,
    actor              TEXT,
    created_at         BIGINT NOT NULL,
    updated_at         BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_billing_refund_purchase ON "BillingRefund" (purchase_id, created_at);
-- Every gateway notification and how it was answered. Codes only: no payload, signature or member data.
CREATE TABLE IF NOT EXISTS "PaymentWebhookLog" (
    id          TEXT PRIMARY KEY,
    provider    TEXT NOT NULL,
    kind        TEXT NOT NULL,
    outcome     TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    purchase_id TEXT,
    received_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payment_webhook_log ON "PaymentWebhookLog" (received_at);
-- A payment link an owner made for one member. id is the SHA-256 of the link's token; the token
-- itself is shown once and never stored.
CREATE TABLE IF NOT EXISTS "PaymentLink" (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES "User"(id),
    product      TEXT NOT NULL,
    reference_id TEXT,
    purchase_id  TEXT,
    created_by   TEXT NOT NULL,
    created_at   BIGINT NOT NULL,
    expires_at   BIGINT NOT NULL,
    revoked_at   BIGINT
);
CREATE INDEX IF NOT EXISTS idx_payment_link_user ON "PaymentLink" (user_id, created_at);
-- One person, one account: keyed hashes of a confirmed Aadhaar identity (never the number, name or date).
CREATE TABLE IF NOT EXISTS "IdentityFingerprint" (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES "User"(id),
    kind       TEXT NOT NULL,
    created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_identity_fingerprint_user ON "IdentityFingerprint" (user_id);
CREATE TABLE IF NOT EXISTS "AppSetting" (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  BIGINT NOT NULL,
    updated_by  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "AppSettingHistory" (
    id          TEXT PRIMARY KEY,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    previous    TEXT,
    reason      TEXT NOT NULL,
    changed_by  TEXT NOT NULL,
    changed_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_setting_history ON "AppSettingHistory" (key, changed_at);
CREATE TABLE IF NOT EXISTS "GuruUsageDay" (
    user_id         TEXT NOT NULL,
    day             TEXT NOT NULL,
    messages        INTEGER NOT NULL DEFAULT 0,
    ai_replies      INTEGER NOT NULL DEFAULT 0,
    guided_replies  INTEGER NOT NULL DEFAULT 0,
    together        INTEGER NOT NULL DEFAULT 0,
    last_at         BIGINT NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE INDEX IF NOT EXISTS idx_guru_usage_day ON "GuruUsageDay" (day);

-- quick-fixes item 15: Verification rules, one row per saved version per environment (test | live).
-- Never deleted (history); the newest version is active. With no row the code defaults apply.
CREATE TABLE IF NOT EXISTS "VerificationRules" (
    id           TEXT PRIMARY KEY,
    environment  TEXT NOT NULL,
    version      INTEGER NOT NULL,
    rules_json   TEXT NOT NULL,
    diff_json    TEXT,
    impact_json  TEXT,
    created_at   BIGINT NOT NULL,
    created_by   TEXT NOT NULL,
    reason       TEXT NOT NULL,
    UNIQUE (environment, version)
);
CREATE INDEX IF NOT EXISTS idx_verification_rules_env ON "VerificationRules" (environment, version);


-- guru-batch C: private date-prep checklist ticks (one row per member and current date).
CREATE TABLE IF NOT EXISTS "GuruChecklist" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    scope_id    TEXT NOT NULL,
    ticks_json  TEXT NOT NULL,
    updated_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_guru_checklist_user ON "GuruChecklist" (user_id);

-- guru-batch F: private reply ratings; a reference to the reply only, never its text.
CREATE TABLE IF NOT EXISTS "GuruFeedback" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    topic       TEXT NOT NULL,
    mode        TEXT NOT NULL CHECK (mode IN ('ai','guided')),
    message_at  TEXT NOT NULL,
    rating      TEXT NOT NULL CHECK (rating IN ('up','down')),
    reason      TEXT,
    created_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_guru_feedback_user ON "GuruFeedback" (user_id);

-- payments-verify B6: the owner's "Reset this step" for a verification step stuck as
-- outcome unknown / uncertain / stalled. Who, when, why; never automatic.
CREATE TABLE IF NOT EXISTS "VerificationReset" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    step TEXT NOT NULL,
    provider TEXT NOT NULL,
    previous_state TEXT NOT NULL,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verification_reset_user ON "VerificationReset" (user_id);

CREATE TABLE IF NOT EXISTS "SecurityEvent" (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    detail      TEXT,
    created_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_security_event_user ON "SecurityEvent" (user_id, created_at);

CREATE TABLE IF NOT EXISTS "ProviderJob" (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, user_id TEXT NOT NULL, ref TEXT NOT NULL,
 idempotency_key TEXT NOT NULL UNIQUE,
 state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','succeeded','failed','dead')),
 attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
 run_after BIGINT NOT NULL, lease_until BIGINT, last_error TEXT,
 created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_provider_job_claim ON "ProviderJob" (state, run_after);

CREATE TABLE IF NOT EXISTS "BgvAttempt" (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES "BgvRequest"(id),
 protected_evidence TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "BgvReview" (
 id TEXT PRIMARY KEY, case_check_id TEXT NOT NULL REFERENCES "BgvCaseCheck"(id),
 source_id TEXT, decision TEXT NOT NULL, protected_note TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "AvatarJob" (
 id TEXT PRIMARY KEY REFERENCES "User"(id), state TEXT NOT NULL,
 protected_selfie TEXT, selfie_sha256 TEXT, protected_options TEXT, protected_selected TEXT,
 selected_index INTEGER, consent_version TEXT, consent_at TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 regenerations INTEGER NOT NULL DEFAULT 0
);

-- Admin -> member page: support lifted the 30-day wait that started at AvatarJob.consent_at. One row, one run.
CREATE TABLE IF NOT EXISTS "AvatarLockRelease" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), consent_at TEXT NOT NULL,
 reason TEXT NOT NULL, admin_id TEXT NOT NULL, created_at BIGINT NOT NULL, UNIQUE (user_id, consent_at)
);

CREATE TABLE IF NOT EXISTS "FaceImageLease" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, protected_images TEXT NOT NULL,
 expires_at TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS "FaceMatchJob" (
 id TEXT PRIMARY KEY REFERENCES "User"(id), state TEXT NOT NULL, protected_input TEXT, protected_result TEXT,
 selfie_sha256 TEXT NOT NULL, digilocker_session_id TEXT NOT NULL, consent_version TEXT NOT NULL, consent_at TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS "LivenessSession" (
 id TEXT PRIMARY KEY REFERENCES "User"(id), flow_id TEXT NOT NULL UNIQUE, state TEXT NOT NULL,
 digilocker_session_id TEXT NOT NULL, protected_input TEXT, protected_session TEXT, protected_result TEXT,
 fetch_count INTEGER NOT NULL DEFAULT 0, next_fetch_at TEXT NOT NULL,
 consent_version TEXT NOT NULL, consent_at TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 capture_until TEXT NOT NULL, expires_at TEXT NOT NULL,
 retry_count INTEGER NOT NULL DEFAULT 0,
 retry_window_start TEXT,
 protected_history TEXT
);

CREATE TABLE IF NOT EXISTS "SignzyGuard" (
 id TEXT PRIMARY KEY, environment TEXT NOT NULL, operation TEXT NOT NULL,
 error_code TEXT NOT NULL, paused_until INTEGER NOT NULL DEFAULT 0,
 active INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL, resume_reason TEXT,
 recheck_count INTEGER NOT NULL DEFAULT 0,
 last_recheck_at INTEGER
);

-- Observed member activity from authenticated requests, using real UTC time.
CREATE TABLE IF NOT EXISTS "UserActivity" (
 user_id TEXT PRIMARY KEY REFERENCES "User"(id) ON DELETE CASCADE,
 first_seen_at BIGINT NOT NULL,
 last_seen_at BIGINT NOT NULL,
 platform TEXT NOT NULL, auth_kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS user_activity_seen ON "UserActivity"(last_seen_at);

-- A short-lived, one-use password setup/reset grant, issued only after provider OTP approval.
CREATE TABLE IF NOT EXISTS "PasswordGrant" (
    session_id TEXT PRIMARY KEY REFERENCES "AuthSession"(id),
    expires_at BIGINT NOT NULL,
    consumed_at BIGINT
);

CREATE TABLE IF NOT EXISTS "MemberEmailChallenge" (
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES "AuthSession"(id),
 destination TEXT NOT NULL, provider_sid TEXT NOT NULL, expires_at BIGINT NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0, consumed_at BIGINT
);

-- Reviewed names never expand the curated activity list automatically.
CREATE TABLE IF NOT EXISTS "ActivityAlias" (
 id TEXT PRIMARY KEY, canonical TEXT NOT NULL, reviewed_by TEXT NOT NULL, updated_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "ActivitySuggestion" (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
 canonical TEXT, reviewed_by TEXT, updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS "DiscoveryMarket" (
 id TEXT PRIMARY KEY, discovery INTEGER NOT NULL DEFAULT 0,
 verification INTEGER NOT NULL DEFAULT 0, payments INTEGER NOT NULL DEFAULT 0,
 restaurants INTEGER NOT NULL DEFAULT 0, support INTEGER NOT NULL DEFAULT 0,
 paused INTEGER NOT NULL DEFAULT 0, updated_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "DiscoveryExposure" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id),
 candidate_id TEXT NOT NULL REFERENCES "User"(id), day TEXT NOT NULL, created_at BIGINT NOT NULL,
 UNIQUE(user_id,candidate_id,day)
);
CREATE TABLE IF NOT EXISTS "DiscoveryDecision" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id),
 candidate_id TEXT NOT NULL REFERENCES "User"(id), action TEXT NOT NULL,
 updated_at BIGINT NOT NULL, UNIQUE(user_id,candidate_id)
);
CREATE TABLE IF NOT EXISTS "DiscoveryProposal" (
 meeting_area TEXT,
 id TEXT PRIMARY KEY, user_a TEXT NOT NULL REFERENCES "User"(id),
 user_b TEXT NOT NULL REFERENCES "User"(id), cycle INTEGER NOT NULL,
 state TEXT NOT NULL, confirm_a INTEGER NOT NULL DEFAULT 0, confirm_b INTEGER NOT NULL DEFAULT 0,
 expires_at BIGINT NOT NULL, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "DiscoveryAllocation" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), cycle INTEGER NOT NULL,
 proposal_id TEXT NOT NULL REFERENCES "DiscoveryProposal"(id), UNIQUE(user_id,cycle)
);
CREATE TABLE IF NOT EXISTS "DiscoveryEvent" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id),
 candidate_id TEXT REFERENCES "User"(id), action TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "DiscoveryBlock" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id),
 candidate_id TEXT NOT NULL REFERENCES "User"(id), UNIQUE(user_id,candidate_id)
);

-- push batch: one row per phone for push notifications. id = HMAC of the FCM token; the token
-- itself is encrypted (Fernet) in protected_token and never logged or returned.
CREATE TABLE IF NOT EXISTS "PushDevice" (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES "User"(id),
    protected_token TEXT NOT NULL,
    platform TEXT NOT NULL,
    created_at BIGINT NOT NULL,
    last_seen_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_push_device_user ON "PushDevice" (user_id);

-- Private safety metadata; content is reviewed through the owner Problem reports inbox.
CREATE TABLE IF NOT EXISTS "MemberSafetyAction" (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL,
 target_user_id TEXT NOT NULL,
 context TEXT NOT NULL,
 context_id TEXT NOT NULL,
 action TEXT NOT NULL,
 reason TEXT NOT NULL,
 details TEXT NOT NULL,
 request_id TEXT NOT NULL,
 created_at BIGINT NOT NULL, UNIQUE(user_id, request_id)
);
CREATE INDEX IF NOT EXISTS idx_member_safety_user ON "MemberSafetyAction" (user_id, created_at);


CREATE TABLE IF NOT EXISTS "ManualBookingRule" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "ManualRestaurantSlot" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 capacity INTEGER NOT NULL,
 allocated INTEGER NOT NULL DEFAULT 0,
 payload_json TEXT NOT NULL,
 CHECK(capacity >= 1 AND allocated >= 0 AND allocated <= capacity)
);
CREATE TABLE IF NOT EXISTS "ManualRestaurantAllocation" (
 id TEXT PRIMARY KEY,
 slot_id TEXT NOT NULL,
 selected_by TEXT NOT NULL,
 state TEXT NOT NULL,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL,
 reference TEXT NOT NULL DEFAULT '',
 created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "ManualBookingHistory" (
 id TEXT PRIMARY KEY,
 scope_id TEXT NOT NULL,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL,
 created_by TEXT NOT NULL,
 created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_manual_allocation_slot ON "ManualRestaurantAllocation" (slot_id);

CREATE TABLE IF NOT EXISTS "RestaurantSuggestion" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 searched_at BIGINT NOT NULL,
 payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "PlacesDailyUsage" (
 id TEXT PRIMARY KEY,
 attempts INTEGER NOT NULL CHECK (attempts >= 0)
);
