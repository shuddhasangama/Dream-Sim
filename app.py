"""Flask play-test UI for the DREAM simulation harness.

Local-only manual testing tool: pick a user, act as them, walk the Dating
week, watch REACH's reciprocity read respond to widened filters, and
advance the journey state machine. Reads and writes data/dream.db through
the existing modules (db.py, matching.py, cadence.py, journey.py,
generate_users.py) — this file is glue/presentation only, it never
reimplements their logic.

Run: python app.py   (serves http://localhost:5000)
"""

from __future__ import annotations

import json
import os
import random
import uuid
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for

import auth
import auth_sessions
import local_harness
import bgv
import brand
import public_pages   # dec3 phone fixes O: shared public pages, /privacy, policy links
import cadence
import calendar_dating
import ceremony
import chemistry
import clock as clock_module
import accelerated_clock
import manual_clock
import async_rehearsal
import week_activity
import date_alignment
import dateplan
import db
import demo
import disclosure
import errors
import escalations
import expectations
import form_memory
import gate_conversation
import guru
import guru_dating
import guru_relationship
import invite_home
import journey
import journey_api
import locale_defaults
import matching
import next_level
import onboarding
import payments
from paging import page_number
import progress
import stats_edit
import signup_verification
import stage_gate
import vision
import week_map
import week_service
import meeting_area
import neighbourhood_catalog
from api_contract import ApiError, allowlist
from generate_users import COHABIT_FOCUS, KIDS_STANCES, from_user_row, to_user_row

APP_DIR = Path(__file__).parent
SIM_STATE_PATH = APP_DIR / "data" / "sim_state.json"

# A fixed epoch so simulated "today" dates are derived from the week
# number, never from the wall clock — journey.py requires an explicit
# `today` and this keeps that reproducible across runs, matching
# docs/CLAUDE.md's "seeded randomness so runs are reproducible" convention.
# Canonical value lives in clock.py (road-fixes-clock-spec.md §7: one
# clock module) — real_time_clock() needs the same epoch this uses, so
# there's exactly one place either could drift from the other.
WEEK_ONE_MONDAY = clock_module.WEEK_ONE_MONDAY

# ROAD's weekly routine grid — the full 7-day week, distinct from Dating's
# own Fri/Sat/Sun date-slot days (calendar_dating.DAY_SLOTS).
WEEK_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# One-time exceptions to the weekly routine (travel, obligatory visits) are
# CalendarEntry rows — the brief already models these, no new table needed.
EXCEPTION_TYPES = ["obligation", "travel"]
TRAVEL_MODES = ["solo", "partner_solo", "together"]

# The window each day that's ever considered for derived availability —
# an assumption, not something the user specified: nobody's free time is
# computed before 07:00 or after 23:00. Gaps shorter than MIN_GAP_MINUTES
# are dropped as noise (a 5-minute sliver between two routine blocks isn't
# a real offer of availability).
DAY_WINDOW_START = "07:00"
DAY_WINDOW_END = "23:00"
MIN_GAP_MINUTES = 30

ROAD_STEPS = [
    ("routine", "Routine"),
    ("obligations", "Obligations"),
    ("availability", "Availability"),
    ("vision", "Vision"),
]

# Which vision keys get a stance decided here rather than at Dating
# signup, and what the options are for each (generate_users.py's
# KIDS_STANCES/COHABIT_FOCUS — imported below). Travel together has no
# stance in this product, so it's never in this map.
VISION_STANCE_OPTIONS = {
    "Kids": KIDS_STANCES,
    "Cohabitate": COHABIT_FOCUS,
}

app = Flask(__name__)
import web_icons as _web_icons   # owner icon rule: DhaShu's own SVG icons in every web template
app.jinja_env.globals['icon'] = _web_icons.icon
# quick-fixes item 11: member pages show real dates ("This week · 30 Nov – 6 Dec"), admin keeps the number.
import week_label as _week_label
app.jinja_env.globals['week_label'] = lambda week: _week_label.week_label(week, get_clock().week)
app.jinja_env.globals['admin_week'] = lambda week: _week_label.admin_label(week, get_clock().week)
# c-scale-budget: registered first so it runs last (after the API envelope).
import response_compression
response_compression.register(app)
# mon-sentry: request id first, one JSON log line per request, Sentry only with SENTRY_DSN.
import observability
observability.register(app)
# sec-headers: security headers + CSP (HTML report-only by default).
import security_headers
security_headers.register(app)
# c-api-abuse: method allow-list, body limits, JSON-only writes, CORS lock, enumeration
# detection; rate limits only with DHASHU_ABUSE_LIMITS=1. Before sign-in checks.
import abuse_guard
abuse_guard.register(app)
# sec-ip: warn when running on Railway without a trusted-proxy mode (docs/CLIENT_IP.md).
import client_ip
client_ip.startup_check()
# dec-pay: refuse unsafe billing settings in production (live keys required; no test keys).
import billing_catalog
billing_catalog.startup_check()
if billing_catalog.startup_notice():
    print(billing_catalog.startup_notice(), flush=True)
    __import__("logging").getLogger("dhashu.billing").warning(billing_catalog.startup_notice())
# c-security-suite: strip secret-bearing keys from any API JSON response (second layer).
import response_trim
response_trim.register(app)
import security_config
app.secret_key = security_config.require_secret_key()


# ── simulation-wide state: the current clock (week + day + hour) ──────────
# Dating's staggered timeline (docs/dating-stage-spec.md §1) needs more than
# a week counter — every user in a city is on the same clock.SimulationClock,
# and what's revealed/open/closed right now depends on day+hour within the
# week, not just which week it is. Replaces the old plain week_number file;
# get_week_number() stays as a thin accessor (clock.week) since ROAD/journey
# code elsewhere only ever needed the week number.

_DEFAULT_CLOCK = {"week": 1, "day": "Mon", "hour": 12}


def get_clock() -> clock_module.SimulationClock:
    """The one place DHASHU_SIMULATED_CLOCK is actually branched on
    (road-fixes-clock-spec.md §7). Production (the env var off) always
    reads real wall-clock time — the file-backed override below is never
    consulted, so nothing a client sent earlier can leak into a build
    that has since turned simulation off."""
    if manual_clock.enabled():
        if not hasattr(g, 'held_dating_clock'):
            g.held_dating_clock = manual_clock.snapshot(get_db())
        return g.held_dating_clock
    if not clock_module.simulated():
        return clock_module.real_time_clock()
    if async_rehearsal.enabled():
        user = getattr(g, 'api_user', None) or current_user()
        return async_rehearsal.snapshot(get_db(), user['user_id'] if user else None)[0]
    if accelerated_clock.enabled():
        if not hasattr(g, 'accelerated_test_clock'):
            from datetime import timezone
            now = datetime.now(timezone.utc)
            plans = db.fetch_all(get_db(), 'DatePlan')
            g.accelerated_test_clock = accelerated_clock.read(plans, now)
            g.accelerated_test_metadata = accelerated_clock.metadata(now)
        return g.accelerated_test_clock
    if not SIM_STATE_PATH.exists():
        raw = _DEFAULT_CLOCK
    else:
        raw = json.loads(SIM_STATE_PATH.read_text(encoding="utf-8"))
    return clock_module.SimulationClock.at(raw.get("week", 1), raw.get("day", "Mon"), raw.get("hour", 12))


def set_clock(c: clock_module.SimulationClock) -> None:
    if manual_clock.enabled():
        raise ApiError('state_conflict', 'Only the test operator can change the shared date.', 409)
    if async_rehearsal.enabled():
        raise ApiError('rehearsal_active', 'Partner actions control the rehearsal; manual clock jumps are disabled.', 409)
    if accelerated_clock.enabled():
        raise ApiError('accelerated_clock_active', 'The shared test timetable controls the clock; manual jumps are disabled.', 409)
    # Deliberately NOT gated on clock_module.simulated() here: this writes
    # the override file, but get_clock() above is the only thing that
    # reads it, and get_clock() ignores that file entirely whenever
    # SIMULATED is off. That's what actually makes a client-supplied
    # override inert in production (§7.2) — server-side/operator tooling
    # (the web admin routes, enrollment_admin.py, this project's own test
    # suite) can still call this directly without needing the env var on.
    SIM_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SIM_STATE_PATH.write_text(json.dumps({"week": c.week, "day": c.day, "hour": c.hour}), encoding="utf-8")


def get_week_number() -> int:
    return get_clock().week


def week_to_date(week_number: int) -> str:
    return (WEEK_ONE_MONDAY + timedelta(weeks=week_number - 1)).isoformat()


def slot_datetime(week: int, day: str, meal_slot: str) -> str:
    """A real ISO date+time for a confirmed (week, day, meal_slot) — the
    one place Dating-stage code touches an actual calendar date, via the
    same WEEK_ONE_MONDAY epoch CalendarEntry/week_to_date() already use.
    Meal slots map to representative hours (breakfast 09:00, lunch 13:00,
    coffee 17:00, dinner 19:30) — illustrative for this simulation, not a
    real venue's opening hours."""
    day_offset = clock_module.DAYS_OF_WEEK.index(day)
    the_date = WEEK_ONE_MONDAY + timedelta(weeks=week - 1, days=day_offset)
    hour, minute = dateplan.slot_start(meal_slot)
    return f"{the_date.isoformat()}T{hour:02d}:{minute:02d}"


# ── one sqlite connection per request ──────────────────────────────────────


def get_db():
    if "db" not in g:
        g.db = db.acquire()   # pooled for PostgreSQL (perf-pool)
        # Schema DDL is not per request any more: once per process per database
        # (DHASHU_SCHEMA_INIT, see db.ensure_schema).
        db.ensure_schema(g.db)
        __import__('platform_settings').refresh(g.db)   # owner's live switches (every few seconds at most)
    return g.db


# ── when something breaks ──────────────────────────────────────────────────
# 2026-09-10, user's rule: "Can we have basic error handling so that
# Internal server error is not shown. Enough details are captured for issue
# resolution and debugging which will serve as a pointer for you."
#
# One handler shape for every status. The person gets the product's own
# page and a reference code; we get the incident on stderr and, where the
# database is still working, in ErrorReport.


def _current_user_id() -> str | None:
    try:
        return session.get("user_id")
    except Exception:
        return None


def _handle(status: int, exc: BaseException | None, log_it: bool):
    detail = errors.describe(request, _current_user_id(), exc, status)
    if log_it:
        errors.log(detail)
        errors.record(db.acquire, detail, release=db.release)
        if exc is not None and status >= 500:
            # mon-sentry: the app handles every exception itself, so report 5xx explicitly
            # (no-op unless SENTRY_DSN is set; observability.scrub removes personal data).
            try:
                import sentry_sdk
                if sentry_sdk.get_client().is_active():
                    sentry_sdk.capture_exception(exc)
            except Exception:   # noqa: BLE001
                pass

    copy = errors.copy_for(status)
    # An API caller gets JSON with the same reference, so a failing fetch
    # in app.js can show the person something better than "failed".
    wants_json = (request.path.startswith("/api/")
                  or request.accept_mimetypes.best == "application/json"
                  or request.is_json)
    if wants_json:
        return jsonify({"error": copy["title"], "detail": copy["body"],
                        "reference": detail["reference"] if log_it else None}), status
    return render_template("error.html", status=status, copy=copy,
                           reference=detail["reference"] if log_it else None), status


@app.errorhandler(400)
def _error_400(exc):
    return _handle(400, exc, log_it=False)


@app.errorhandler(403)
def _error_403(exc):
    return _handle(403, exc, log_it=False)


@app.errorhandler(404)
def _error_404(exc):
    # A mistyped URL is not an incident. Recording every one of them fills
    # the table with crawler noise and buries the errors that matter.
    return _handle(404, exc, log_it=False)


def _busy_exceptions():
    """c-resilience: errors that mean "the database is overloaded right now"."""
    found = []
    try:
        from psycopg_pool import PoolTimeout
        found.append(PoolTimeout)
        from psycopg import errors as pg_errors
        found += [pg_errors.QueryCanceled, pg_errors.LockNotAvailable]
    except ImportError:
        pass
    return found


def _service_busy(exc):
    # Logged only: writing the incident to the database would wait on the very
    # resource that is exhausted. The member gets a clear, retryable 503.
    errors.log(errors.describe(request, _current_user_id(), exc, 503))
    if request.path.startswith('/api/'):
        response = jsonify(error='The service is busy. Please try again in a moment.', code='service_busy')
        response.status_code = 503
    else:
        # Static page: no template or session lookups, which could need the
        # database that is busy.
        response = app.make_response(('<!doctype html><title>Busy</title><h1>We are busy right now</h1>'
                                      '<p>Please try again in a moment.</p>', 503))
        response.headers['Content-Type'] = 'text/html; charset=utf-8'
    response.headers['Retry-After'] = '2'
    return response


for _busy in _busy_exceptions():
    app.register_error_handler(_busy, _service_busy)


@app.errorhandler(Exception)
def _error_unhandled(exc):
    """Everything that is not a deliberate abort(). This is the one the
    user was seeing as "Internal Server Error"."""
    from werkzeug.exceptions import HTTPException
    if isinstance(exc, HTTPException):
        # Flask routes known statuses to the handlers above; anything else
        # (405, 413, …) keeps its own status and is still shown in our
        # own page rather than Werkzeug's.
        return _handle(exc.code or 500, exc, log_it=(exc.code or 500) >= 500)
    return _handle(500, exc, log_it=True)


@app.teardown_appcontext
def close_db(_exception=None):
    conn = g.pop("db", None)
    if conn is not None:
        db.release(conn)   # back to the pool (rolled back + reset), or closed


# ── cosmetic display names (not part of the data model — generate_users.py
# deliberately has no name field; this is presentation-only, deterministic
# per user_id so the same user always gets the same name) ──────────────────

FIRST_NAMES = {
    "female": ["Priya", "Ananya", "Meera", "Kavya", "Isha", "Riya", "Sneha", "Tara", "Divya", "Neha", "Pooja", "Simran"],
    "male": ["Arjun", "Rohan", "Vikram", "Aditya", "Karan", "Rahul", "Aryan", "Dev", "Nikhil", "Siddharth", "Varun", "Ishaan"],
}
LAST_NAMES = ["Sharma", "Mehta", "Iyer", "Rao", "Kapoor", "Nair", "Reddy", "Bhatt", "Chopra", "Menon", "Gupta", "Desai"]


def display_name(user_id: str, gender: str) -> str:
    rng = random.Random(user_id)
    first = rng.choice(FIRST_NAMES.get(gender, FIRST_NAMES["female"]))
    last = rng.choice(LAST_NAMES)
    return f"{first} {last}"


def _page_cacheable() -> bool:
    """Only read-only page requests reuse values; any write clears them (page_cache.py)."""
    import page_cache
    return page_cache.enabled()


def own_display_name(user_id,gender):
    if _page_cacheable():
        names = getattr(g, '_cached_display_names', None)
        if names is None:
            names = g._cached_display_names = {}
    else:
        names = {}
    key = (user_id, gender)
    if key in names:
        return names[key]
    import verified_identity
    identity=verified_identity.owner_identity(get_db(),user_id)
    if identity:
        name = identity['name']
    else:
        row=db.fetch_one(get_db(),'User',id=user_id)
        stats=db.load_json_field(row['stats_json'],{}) if row else {}
        if stats.get('signup_version')==3:
            draft=db.fetch_one(get_db(),'EnrollmentDraft',id=user_id)
            payload=db.load_json_field(draft['payload_json'],{}) if draft else {}
            name = 'Your profile'
            if payload.get('identity_claims'):
                from bgv_app import Protection
                claims=Protection().open(payload['identity_claims'])
                name = claims.get('name') or name
        # Real login accounts must never inherit a fictional simulation identity.
        elif db.fetch_one(get_db(),'Account',user_id=user_id):
            name = 'Your profile'
        else:
            name = display_name(user_id,gender)
    names[key] = name
    return name


# ── when a match's name becomes visible ───────────────────────────────────
# 2026-09-09 (evening), user's rule: "the match names to be not visible
# until after the date feedback is provided and lock-in."
#
# Nothing enforced this. A candidate's name sat on the weekly match card
# above the Pass / Express interest buttons — somebody you have no
# relationship with at all — and stayed visible through every screen
# after it.
#
# The line is per PAIR, not per person: having met one match does not
# reveal the next one's name. It is drawn where disclosure.py already
# draws FIRST_DATE — a recorded DateOutcome for a date the two of them
# had — which is the same moment the post-date screens open.
#
# TO RELAX THIS: set NAMES_BEFORE_MEETING = True and names appear as they
# did before. Nothing else needs changing.

NAMES_BEFORE_MEETING = False
MASKED_NAME = "Your match"


def _have_met(viewer_id: str, other_id: str) -> bool:
    """Whether these two have had a date with feedback recorded."""
    if viewer_id == other_id:
        return True
    pairs = db.fetch_all(get_db(), "LockIn", user_a=viewer_id, user_b=other_id)
    pairs += db.fetch_all(get_db(), "LockIn", user_a=other_id, user_b=viewer_id)
    for lock in pairs:
        plan = _dateplan_for_lockin(lock["id"])
        if plan and db.fetch_one(get_db(), "DateOutcome", dateplan_id=plan["id"]):
            return True
    return False


def named_for(viewer_id: str, other: dict | None, masked: str = MASKED_NAME) -> dict | None:
    """`other` as the viewer may see them — name included only once the
    two of them have actually met. Everything else about the profile is
    unchanged: this hides a name, not a person."""
    if other is None:
        return None
    import account_deletion   # feat-delete: neutral for a member who asked to be deleted
    if other.get("user_id") in account_deletion.hidden_ids(get_db()):
        return {"user_id": other["user_id"], "name": "No longer available", "unavailable": True}
    shown = with_view_fields(other)
    if NAMES_BEFORE_MEETING or _have_met(viewer_id, other["user_id"]):
        import verified_identity
        identity=verified_identity.owner_identity(get_db(),other["user_id"])
        return {**shown,"name":identity["name"]} if identity else shown
    return {**shown, "name": masked}


def with_view_fields(user: dict) -> dict:
    """Attach display-only fields to a generate_users()-shaped dict without
    touching the underlying data."""
    real_account=db.fetch_one(get_db(),'Account',user_id=user['user_id'])
    name='Member' if real_account or user.get('stats',{}).get('signup_version')==3 else display_name(user['user_id'],user['gender'])
    return {**user, "name": name}


# ── loading users/couples from the DB ──────────────────────────────────────


def load_pool() -> list[dict]:
    import match_checks
    return match_checks.attach(get_db(),[from_user_row(r) for r in db.fetch_all(get_db(), "User")])


def load_user(user_id: str) -> dict | None:
    row = db.fetch_one(get_db(), "User", id=user_id)
    import match_checks
    return match_checks.attach(get_db(),[from_user_row(row)])[0] if row else None


def find_couple_for_user(user_id: str) -> dict | None:
    conn = get_db()
    rows=db.fetch_all(conn,'Couple',partner_a_id=user_id)+db.fetch_all(conn,'Couple',partner_b_id=user_id)
    # Historical exited couples must not hide a subsequent active partnership.
    return next((row for row in rows if not db.fetch_all(conn,'Exit',couple_id=row['id'])),None)


def partner_id_in(couple: dict, user_id: str) -> str:
    return couple["partner_b_id"] if couple["partner_a_id"] == user_id else couple["partner_a_id"]


def current_user() -> dict | None:
    cacheable = _page_cacheable()
    if cacheable and hasattr(g, '_cached_current_user'):
        return g._cached_current_user
    if auth.enabled():
        active = auth.resolve(get_db)
        user = load_user(active["user_id"]) if active else None
    else:
        # Local harness only (local_harness.py): a harness bearer token from the
        # emulator. Inert unless DHASHU_LOCAL_HARNESS is active for this request.
        handled, harness_user_id = local_harness.bearer_user_id(get_db)
        if handled:
            user = load_user(harness_user_id) if harness_user_id else None
        else:
            user_id = session.get("user_id")
            user = load_user(user_id) if user_id else None
    if cacheable:
        g._cached_current_user = user
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("signup"))
        if user['journey_state'] == 'dating':
            import dating_deadlines
            dating_deadlines.expire(get_db(), get_clock(), user['user_id'])
        return view(*args, **kwargs)

    return wrapped


def _milestones_for(user: dict) -> set:
    """Turn this user's actual rows into the milestone set disclosure.py
    reasons about. The only place that maps database facts onto them."""
    if user is None:
        return set()
    cacheable = _page_cacheable()
    cached = getattr(g, '_cached_milestones', None) if cacheable else None
    if cached is not None and cached[0] is user:
        return cached[1]
    active = _my_active_lockin(user["user_id"])
    plan = _dateplan_for_lockin(active["id"]) if active else None
    outcome = db.fetch_one(get_db(), "DateOutcome", dateplan_id=plan["id"]) if plan else None
    reached = disclosure.milestones_for(
        bgv_status=user["bgv_status"],
        journey_state=user["journey_state"],
        has_active_lockin=active is not None,
        has_dateplan=plan is not None,
        has_date_outcome=bool(active and active.get('dates_completed',0)>0) or outcome is not None,
    )
    if cacheable:
        g._cached_milestones = (user, reached)
    return reached


def unlocked_or_redirect(key: str):
    """Route guard. Returns a redirect when the surface is not open yet,
    or None to carry on. Guarding in the route matters as much as hiding
    the link — a bookmarked URL must not get past the timing rules."""
    user = current_user()
    reached = _milestones_for(user)
    if disclosure.is_open(key, reached):
        return None
    return render_template(
        "locked.html",
        label=disclosure.BY_KEY[key][1],
        reason=disclosure.locked_reason(key, reached),
    ), 403


# ── the mock-up's bottom tabs ─────────────────────────────────────────────
# 2026-09-11: Week · Matches · Guru · You. Destinations resolve through
# disclosure, so a tab never points at a screen this person cannot open —
# an unverified user gets REACH under "Matches" and no Week tab at all,
# which is exactly the rule the nav already follows.
BOTTOM_TABS = [
    {"key": "week", "label": "Week", "glyph": "◴", "endpoint": "week"},
    {"key": "reach", "label": "Matches", "glyph": "◈", "endpoint": "reach"},
    {"key": "guru", "label": "Guru", "glyph": "●", "endpoint": "guru_view"},
    {"key": "stats", "label": "You", "glyph": "■", "endpoint": "stats_view"},
]


def _bottom_tabs(milestones: set[str], active_endpoint: str | None) -> list[dict]:
    tabs = []
    for tab in BOTTOM_TABS:
        if not disclosure.is_open(tab["key"], milestones):
            continue
        tabs.append({**tab, "active": tab["endpoint"] == active_endpoint})
    return tabs


@app.context_processor
def inject_globals():
    # Route guards may already have populated these request-local g caches.
    user = current_user()
    reached = _milestones_for(user) if user else set()
    locked = reach_locked(user) if user else False
    return {
        "session_user": user,
        "brand_name": brand.NAME,
        "support_email": brand.SUPPORT_EMAIL,
        # payments-verify A6: Terms/Privacy link slots, shown only when configured.
        # dec3 phone fixes O2: one source (public_pages): Privacy falls back to our own /privacy.
        "terms_url": public_pages.terms_url() or "",
        "privacy_url": public_pages.privacy_url() or "",
        "bottom_tabs": _bottom_tabs(reached, request.endpoint) if user else [],
        "session_user_name": own_display_name(user["user_id"], user["gender"]) if user else None,
        "week_number": get_week_number(),
        "reach_locked": locked,
        "demo_enabled": demo.is_enabled(),
        "demo_clock": demo.clock_view(get_clock()) if demo.is_enabled() else None,
        "payment_bypass": billing_catalog.payment_bypass(),
        "needs_verification": bool(user) and not __import__('launch_controls').cleared(user["bgv_status"]),
        "health_labels": __import__("profile_choices").HEALTH,
        "nav_links": disclosure.nav_for(reached, reach_locked=locked),
        "milestones": reached,
        # 2026-09-04: a stage, not a step count. "Step 11 of 12" invited
        # the question "what are the other eleven?", which is the very
        # confusion it existed to remove.
        "journey_stage": progress.stage_view(user["journey_state"], reached) if user else None,
        # 2026-09-09: where "back" goes, from disclosure.PARENT rather
        # than from whatever each template remembered to write. A view
        # whose parent depends on context passes back_to=, which wins.
        "back_link": _back_link(),
        # 2026-09-09: what a rejected submit is re-filled from. Present on
        # every render so a template can use it without its route having
        # to remember to pass it.
        "remembered": _recall_form(),
    }


def _remember_form(error: str | None = None, endpoint: str | None = None):
    """Keep this submission so the screen it goes back to can re-fill it.

    Call immediately before the redirect on a failed submit. The form is
    read straight off the request, so a route does not have to assemble
    its own copy, and multi-value fields survive as lists.
    """
    fields = {k: (v if len(v) > 1 else v[0])
              for k, v in request.form.to_dict(flat=False).items()}
    session["form_memory"] = form_memory.capture(
        endpoint or (request.endpoint or ""), fields, error)


def _recall_form() -> dict:
    """What to re-fill the screen being rendered, and why it came back.

    One-shot: reading it clears it, so a form is remembered for exactly
    one render. Without that, a rejected submit would keep re-appearing
    on every later visit to the same screen.
    """
    memory = session.get("form_memory")
    endpoint = (request.endpoint or "").split(".")[-1]
    got = form_memory.recall(memory, endpoint)
    if got["recalled"]:
        session.pop("form_memory", None)
    return got


def _back_link() -> dict | None:
    """The one back link for this screen: label and url, or None when the
    screen is a destination in its own right.

    Resolved from the endpoint being rendered, so a new screen inherits a
    correct link by being listed in disclosure.PARENT — rather than by
    someone remembering to add one to its template.
    """
    endpoint = (request.endpoint or "").split(".")[-1]
    key = disclosure.ENDPOINT_TO_KEY.get(endpoint)
    parent = (disclosure.parent_of(key) if key is not None
              else disclosure.ENDPOINT_PARENT.get(endpoint))
    if parent is None:
        return None
    return _link_to(parent)


def _link_to(endpoint: str) -> dict | None:
    """Label and url for an endpoint, named as the surface names itself so
    the link reads as the screen you are going back to."""
    key = disclosure.ENDPOINT_TO_KEY.get(endpoint)
    label = disclosure.BY_KEY[key][1] if key in disclosure.BY_KEY else endpoint
    try:
        return {"label": label, "url": url_for(endpoint)}
    except Exception:
        return None


@app.template_filter("height")
def height_filter(cm):
    """Client answer 6: '170 cm (5′ 7″)'; empty when no height is set."""
    import height_units
    return height_units.label(cm)


@app.template_filter("ft_in")
def ft_in_filter(cm):
    """(feet, inches) for prefilling the feet/inches inputs, or ('', '')."""
    import height_units
    try:
        return height_units.cm_to_ft_in(int(cm))
    except (TypeError, ValueError):
        return ('', '')


@app.template_filter("fmtval")
def fmtval(value):
    """Render a whatif lever's from/to value for display: lists join with
    commas, everything else prints as-is."""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return value


@app.template_filter("diet")
def diet_filter(value):
    """next-fixes item 8: the stored diet "Everything" reads "Non-vegetarian" (stored value unchanged)."""
    import diet_labels
    if isinstance(value, list):
        return [diet_labels.label(v) for v in value]
    return diet_labels.label(value)


@app.template_filter("slot")
def humanise_slot(value):
    """Turn a DatePlan's stored ISO slot into something a person reads.

    slot_datetime() writes "2026-01-10T19:30" because that is what the
    rest of the code wants back. Printing it raw in an agreement someone
    is being asked to sign is the wrong register — a clause should read
    like a sentence. Anything that is not an ISO slot passes through
    untouched, so a placeholder stays a placeholder."""
    if not isinstance(value, str) or "T" not in value:
        return value
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return value
    return f"{stamp:%a} {stamp.day} {stamp:%b}, {stamp:%H:%M}"


def save_preferences(user_id: str, preferences: dict) -> None:
    row = dict(db.fetch_one(get_db(), "User", id=user_id))
    row["preferences_json"] = json.dumps(preferences, ensure_ascii=False)
    db.insert_row(get_db(), "User", row)


def get_road(user_id: str, couple_id: str) -> dict:
    """Fetch this user's RoadProfile row, creating an empty one if it's
    somehow missing (journey.advance_stage() seeds it once on Relationship
    entry — self-healing here means a schema change or edge case can never
    leave /road with nothing to render)."""
    row = db.fetch_one(get_db(), "RoadProfile", user_id=user_id, couple_id=couple_id)
    if row is None:
        db.insert_row(
            get_db(),
            "RoadProfile",
            {"id": f"{couple_id}:{user_id}", "user_id": user_id, "couple_id": couple_id, "routine_json": "[]", "availability_json": "[]"},
        )
        row = db.fetch_one(get_db(), "RoadProfile", user_id=user_id, couple_id=couple_id)
    return row


def add_routine_block(user_id: str, couple_id: str, category: str, days: list[str], label: str, start: str, end: str) -> None:
    road_service.block(get_db(),user_id,couple_id,{'request_id':uuid.uuid4().hex,'category':category,'days':days,'label':label,'start':start,'end':end},get_clock())


def remove_routine_block(user_id: str, couple_id: str, block_id: str) -> None:
    road_service.remove_block(get_db(),user_id,couple_id,block_id)


def weekly_grid(blocks: list[dict]) -> dict[str, list[dict]]:
    """Group routine blocks by day, in WEEK_DAYS order, for rendering a
    Mon-Sun grid."""
    grid = {day: [] for day in WEEK_DAYS}
    for block in blocks:
        for day in block["days"]:
            if day in grid:
                grid[day].append(block)
    for day in grid:
        grid[day].sort(key=lambda b: b["start"])
    return grid


def _to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _to_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def derive_availability(routine_blocks: list[dict]) -> dict[str, list[dict]]:
    """This person's free time, per day — from two sources that can be used
    independently or together:

    1. Derived: DAY_WINDOW_START/END minus every work/fitness block
       touching that day. Only computed once at least one work/fitness
       block exists anywhere — if a person hasn't touched Routine at all,
       we deliberately do NOT default to "free all day, every day" (that's
       not a real signal, just an artifact of no data), so this source
       contributes nothing until Routine has something in it.
    2. Declared: "free"-category blocks added directly on the Availability
       step itself (road_availability_add_free) — for someone who wants
       to state exactly when they're free without building out a routine
       first. These always count, with or without a routine.

    The two are unioned per day. Purely computed — never stored — so it's
    always in sync with the current routine/declarations and can't go
    stale. Gaps/windows under MIN_GAP_MINUTES are dropped as noise."""
    busy_blocks = [b for b in routine_blocks if b["category"] != "free"]
    free_blocks = [b for b in routine_blocks if b["category"] == "free"]
    busy_grid = weekly_grid(busy_blocks)
    free_grid = weekly_grid(free_blocks)
    window_start, window_end = _to_minutes(DAY_WINDOW_START), _to_minutes(DAY_WINDOW_END)

    availability: dict[str, list[dict]] = {}
    for day in WEEK_DAYS:
        windows: set[tuple[int, int]] = set()

        if busy_blocks:
            busy = sorted((_to_minutes(b["start"]), _to_minutes(b["end"])) for b in busy_grid[day])
            cursor = window_start
            for busy_start, busy_end in busy:
                if busy_start > cursor:
                    windows.add((cursor, min(busy_start, window_end)))
                cursor = max(cursor, busy_end)
                if cursor >= window_end:
                    break
            if cursor < window_end:
                windows.add((cursor, window_end))

        for b in free_grid[day]:
            windows.add((max(window_start, _to_minutes(b["start"])), min(window_end, _to_minutes(b["end"]))))

        availability[day] = [
            {"day": day, "start": _to_hhmm(s), "end": _to_hhmm(e)}
            for s, e in sorted(windows)
            if e - s >= MIN_GAP_MINUTES
        ]
    return availability


def _slot_key(slot: dict) -> str:
    return f"{slot['day']}|{slot['start']}|{slot['end']}"


def shared_availability_keys(user_id: str, couple_id: str) -> set[str]:
    return {_slot_key(slot) for slot in live_shared_slots(user_id,couple_id)}


def set_shared_availability(user_id: str, couple_id: str, slot_keys: set[str]) -> None:
    live=road_service.availability(get_db(),user_id,couple_id,week_to_date(get_clock().week),derive_availability)
    chosen=[slot for daily in live.values() for slot in daily if _slot_key(slot) in slot_keys]
    road_service.share(get_db(),user_id,couple_id,chosen,week_to_date(get_clock().week),derive_availability)


def live_shared_slots(user_id: str, couple_id: str) -> list[dict]:
    return road_service.live_shared(get_db(),user_id,couple_id,week_to_date(get_clock().week),derive_availability)


def couple_availability_overlap(couple: dict, user_id: str) -> dict[str, list[dict]]:
    """The actual answer to "when could the two of them go on a date":
    per-day windows where MY shared availability and my partner's shared
    availability overlap in time — not just each person's free time
    listed side by side, the real intersection. This is what ROAD's
    Availability step exists to feed (docs note: Availability -> Dates).
    Empty for a day/entirely until BOTH partners have shared something
    that actually overlaps."""
    partner_id = partner_id_in(couple, user_id)
    mine = live_shared_slots(user_id, couple["id"])
    theirs = live_shared_slots(partner_id, couple["id"])

    by_day_mine: dict[str, list[tuple[int, int]]] = {}
    for s in mine:
        by_day_mine.setdefault(s["day"], []).append((_to_minutes(s["start"]), _to_minutes(s["end"])))
    by_day_theirs: dict[str, list[tuple[int, int]]] = {}
    for s in theirs:
        by_day_theirs.setdefault(s["day"], []).append((_to_minutes(s["start"]), _to_minutes(s["end"])))

    overlap: dict[str, list[dict]] = {}
    for day in WEEK_DAYS:
        windows = set()
        for a_start, a_end in by_day_mine.get(day, []):
            for b_start, b_end in by_day_theirs.get(day, []):
                lo, hi = max(a_start, b_start), min(a_end, b_end)
                if hi - lo >= MIN_GAP_MINUTES:
                    windows.add((lo, hi))
        overlap[day] = [{"day": day, "start": _to_hhmm(s), "end": _to_hhmm(e)} for s, e in sorted(windows)]
    return overlap


def add_exception(couple_id: str, owner_id: str, exc_type: str, title: str, start_date: str, end_date: str, travel_mode: str | None, shared: bool) -> None:
    road_service.obligation(get_db(),owner_id,couple_id,{'request_id':uuid.uuid4().hex,'type':exc_type,'title':title,'start_date':start_date,'end_date':end_date,'travel_mode':travel_mode if exc_type=='travel' else None,'shared':bool(shared)},get_clock())


# ── / — user picker ─────────────────────────────────────────────────────


@app.route("/pool")
def picker():
    import match_checks
    raw_page = request.args.get("page", "1")
    try:
        page = page_number(raw_page)
    except ValueError:
        abort(400)
    result = db.fetch_page(get_db(), "User", page=page, page_size=50,
                           order_by=("id",))
    users = [with_view_fields(u) for u in match_checks.attach(get_db(),
             [from_user_row(row) for row in result["rows"]])]
    return render_template("picker.html", users=users, page=result["page"],
                           has_more=result["has_more"])


@app.route("/login/<user_id>", methods=["POST"])
def login(user_id):
    if load_user(user_id) is None:
        abort(404)
    session["user_id"] = user_id
    return redirect(url_for("dashboard"))


@app.route("/logout", methods=["POST"])
def logout():
    if auth.enabled():
        active = auth.resolve(get_db)
        if active:
            auth_sessions.revoke(get_db(), active["id"], active["user_id"])
        session.clear()
        return redirect("/signin")
    session.pop("user_id", None)
    return redirect(url_for("picker"))


# ── /dashboard ──────────────────────────────────────────────────────────


@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    return render_template("dashboard.html", user=user, couple=couple,
                           verification=verification_status(user["user_id"]))


# ── /reach ──────────────────────────────────────────────────────────────

# REACH is the Dating-stage searching tool — once a couple has actually
# formed, reviewing/widening match filters no longer means anything (per
# docs/agent-1-reach.pdf §5, "REACH sunsets" once locked in). Locked out
# for these journey_states specifically, not just hidden in the nav: the
# routes below refuse to run REACH's math for a user in any of them.
REACH_LOCKED_STATES = {"relationship", "engaged", "married"}


def reach_locked(user: dict) -> bool:
    import reach_access
    cacheable = _page_cacheable()
    cached = getattr(g, '_cached_reach_locked', None) if cacheable else None
    if cached is not None and cached[0] is user:
        return cached[1]
    locked = reach_access.state(get_db(),user,get_clock())['locked']
    if cacheable:
        g._cached_reach_locked = (user, locked)
    return locked


# Age/height/weight/waist/distance get a drag-both-ends slider bar instead
# of a one-tap "Widen" card — the person controls min AND max directly.
# Nationality and religion stay as widen cards below the sliders — they're
# the sensitive, user-explored-only levers, never AI-suggested.
SLIDER_LEVERS = [
    # round3-fixes-spec.md §4.1: track range 21-80, matching onboarding's
    # own age floor (STAT_RANGES) rather than the older, narrower 18-70.
    {"key": "age", "label": "Age", "unit": "yrs", "min": 21, "max": 80, "step": 1},
    {"key": "height_cm", "label": "Height", "unit": "cm", "min": 140, "max": 210, "step": 1},
    {"key": "weight_kg", "label": "Weight", "unit": "kg", "min": 40, "max": 150, "step": 1},
    {"key": "waist_in", "label": "Waist", "unit": "in", "min": 20, "max": 55, "step": 1},
    {"key": "distance_km", "label": "Distance", "unit": "km", "min": 0, "max": 1600, "step": 10},
]
_SLIDER_KEYS = {s["key"] for s in SLIDER_LEVERS}
# quick-fixes item 16: the distance quick stops the app offers ("Widen to 50 km"), and the one rule for any
# range a member saves or previews: numbers only, clamped to the slider's own track, snapped to its step.
DISTANCE_STOPS = (10, 25, 50, 100, 200, 500, 1000, 1600)


def _clean_range(lever: str, lo, hi) -> tuple[float, float]:
    import math
    spec = next(s for s in SLIDER_LEVERS if s["key"] == lever)
    try:
        lo, hi = float(lo), float(hi)
    except (TypeError, ValueError):
        raise ValueError("Use numbers for your range.") from None
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("Use numbers for your range.")
    lo, hi = min(lo, hi), max(lo, hi)
    step = spec["step"]
    # The distance quick stops (10, 25, 50, 100 ... km) are exact; everything else snaps to the step, half up (as the app).
    def snap(v):
        clamped = min(spec["max"], max(spec["min"], v))
        if lever == "distance_km" and clamped in DISTANCE_STOPS:
            return clamped
        return min(spec["max"], max(spec["min"], spec["min"] + math.floor((v - spec["min"]) / step + 0.5) * step))
    lo, hi = snap(lo), snap(hi)
    return (int(lo) if float(lo).is_integer() else lo, int(hi) if float(hi).is_integer() else hi)


def _widen_to(user: dict) -> int | None:
    """The next distance quick stop above the member's own maximum: what "Widen to N km" applies."""
    adj = (user.get("preferences") or {}).get("adjustable") or {}
    rng = adj.get("distance_km")
    if not rng or "distance_km" in ((user.get("preferences") or {}).get("ignored") or []):
        return None
    return next((stop for stop in DISTANCE_STOPS if stop > rng[1]), None)
_PARTNER_GENDER = {"female": "male", "male": "female"}


def build_sliders(user: dict, pool: list[dict]) -> list[dict]:
    """One entry per SLIDER_LEVERS row: the user's current [min,max], a
    deterministic "recommended range" — the interquartile spread of that
    stat among prospective partners (matching.suggest_range(), population
    percentiles, no LLM call — see that function's docstring) — and,
    where it means something, the user's OWN value for that stat
    (self_value), so the bar shows where they themselves sit while they
    drag the range for a partner. distance_km has neither a population
    "typical value" nor a personal one (it's derived from two people's
    cities, not a stat either one "has"), so both stay None for it."""
    adjustable = user["preferences"]["adjustable"]
    sliders = []
    for spec in SLIDER_LEVERS:
        key = spec["key"]
        # 2026-09-04, user's rule: a slider only exists where the stat
        # does. Skipping it silently would leave a gap with no explanation,
        # so reach.html lists these separately as "unlock by filling it in".
        if key not in adjustable:
            continue
        self_value = user["stats"].get(key) if key in matching.RANGE_LEVERS else None
        # 2026-09-10: was matching.suggest_range(pool, ...) — the pool's
        # interquartile spread, which told a 65-year-old that 31-40 was
        # recommended for them. Anchored on their own value now.
        suggested = matching.recommend_range(self_value, key)
        sliders.append({**spec, "current": adjustable[key], "suggested": suggested, "self_value": self_value})
    return sliders


_STAT_PROMPTS = {
    "age": "your age",
    "nationality": "your nationality",
    "education": "your education",
    "height_cm": "your height",
    "weight_kg": "your weight",
    "waist_in": "your waist measurement",
    "religion": "your religion",
}


def locked_lever_view(user: dict) -> list[dict]:
    """The filters this user has not unlocked, and what unlocks each.

    Naming them beats hiding them: a short REACH with no explanation reads
    as the product failing, where "add your height to filter on height"
    reads as a trade the user can take or leave.
    """
    labels = {spec["key"]: spec.get("label", spec["key"]) for spec in SLIDER_LEVERS}
    labels.setdefault("religion", "Religion")
    labels.setdefault("nationality", "Nationality")
    return [
        {
            "lever": entry["lever"],
            "label": labels.get(entry["lever"], entry["lever"]),
            "needs": _STAT_PROMPTS.get(entry["needs"], entry["needs"]),
            "stat": entry["needs"],   # bug-age: the Stats field the fix opens
        }
        for entry in matching.locked_levers(user)
    ]


_FILTER_BLURBS = {
    "age": "", "height_cm": "", "weight_kg": "", "waist_in": "",
    "distance_km": "", "nationality": "", "religion": "", "education": "",
    "veg_only": "", "wants_kids": "", "no_kids_wanted": "",
    "non_smoker": "", "non_drinker": "",
    "no_existing_children": "", "has_existing_children": "",
}


def filter_view(user: dict, pool: list[dict]) -> list[dict]:
    """Every filter, its state, and what switching it would cost.

    2026-09-10, user's rules, in order:

      "wanted the Any filter to be right within the respective stats.
       Having 2 separate makes it too cumbersome and exhaustive. Make it
       simple/minimalistic please. Keep it in the same box."

      "Maybe keep basic stats here. And provide option to add additional
       where needed."

    The first version put every switch in a panel of its own above the
    sliders, so a person read Age twice — once as a range and once as a
    switch — and had to hold the two in their head together. There is one
    row per filter now, and the switch lives in it.

    The count beside each is what makes the switch worth having: filters
    AND-ed in both directions is a lot of conditions, and nobody can tell
    by looking which one is holding everybody out.
    """
    return [
        {**entry, "blurb": _FILTER_BLURBS.get(entry["name"], "")}
        for entry in matching.filter_states(user, pool)
    ]


def reach_pool(user: dict) -> tuple[list[dict], bool]:
    """Who REACH counts for this person, and whether unverified people
    are in that number.

    2026-09-10, user's rule: "When the signup is complete while the
    verification is still pending we still want to have REACH made
    available, just to give them the sense of available users. Here we
    would want to show the verified + unverified users. Once BGV
    completed we would want to show within REACH only the verified
    users."

    Before verification REACH is a sense of the place, so it counts
    everybody. After verification it has to be a forecast of who you can
    actually be matched with, and cadence.py will only ever match two
    verified people — so counting the rest would be a promise the week
    machine does not keep.

    The scoping happens HERE rather than in matching.py: that module
    stays free of journey state, and every REACH number on the screen —
    the headline, the per-filter deltas, the whatif — is computed from
    the one list this returns, so they cannot disagree with each other.
    """
    everyone = _reach_everyone(user)
    import reach_access   # client answer 5: one visibility rule (verified see only verified)
    return [u for u in everyone if reach_access.visible(user, u)], user["bgv_status"] != 'verified'


def _reach_everyone(user: dict) -> list[dict]:
    """Everyone REACH could ever count for this member, before the visibility rule."""
    import account_deletion   # feat-delete: a member who asked to be deleted is never shown
    import member_safety
    hidden = account_deletion.hidden_ids(get_db()) | member_safety.blocked_ids(get_db(), user['user_id'])   # always fresh: never served from the cache below
    # Never trust a different worker's cached clearance or availability.
    active = db.fetch_all(get_db(), 'LockIn', status='active')
    hidden.update(uid for pair in active for uid in (pair['user_a'], pair['user_b']))
    from signzy.runtime import effective_status
    statuses = {r['id']: r['bgv_status'] for r in get_db().execute(
        '''SELECT id,bgv_status FROM "User" WHERE journey_state IN ('onboarding','dating')''')}
    return [{**u, 'bgv_status': effective_status(statuses[u['user_id']], u.get('stats') or {})} for u in _reach_candidates(user)
            if u['user_id'] not in hidden and u['user_id'] in statuses]


def _reach_candidates(user: dict) -> list[dict]:
    """speed-verify: the expensive part (every member, then the discovery rules), kept a few
    seconds per member in reach_cache (same result, see reach_cache.py). The discovery
    rules use one batched lookup instead of ~7 queries per candidate (N+1)."""
    import reach_cache
    key = reach_cache.fingerprint(user)
    cached = reach_cache.get(user["user_id"], key)
    if cached is not None:
        return list(cached)
    everyone = [u for u in load_pool() if u.get("gender") and u.get("city") and u.get("visions") and u.get("journey_state") in ("onboarding", "dating")]
    if __import__("discovery").enabled():
        import discovery
        markets = {}
        def market_open(city):
            if city not in markets:
                markets[city] = discovery.market(get_db(), city)["discovery"]
            return markets[city]
        excluded = discovery.excluded_ids(get_db(), user["user_id"])
        everyone = [u for u in everyone if market_open(u["city"]) and u["user_id"] not in excluded]
    reach_cache.put(user["user_id"], key, everyone)
    return list(everyone)


def zero_reason(user: dict, pool: list[dict], counts: dict, counting_unverified: bool, filters: list[dict]) -> dict | None:
    """bug-zero: why REACH shows no potential matches, in plain words, from the same data
    the numbers come from, with one-tap fixes. None when there are matches. No number
    here is estimated: every count is a real count of the pool."""
    if (counts or {}).get("mutual_open", 0) > 0:
        return None
    if user.get('stats') is not None and meeting_area.saved(user) is not None and user.get('city') and user.get('visions'):
        import partner_preferences
        if neighbourhood_catalog.date_ids(user['city']):
            flexible = partner_preferences.update(user, 'neighbourhoods', ['Any'])
            added = matching.reciprocity_counts(flexible, pool)['mutual_open']
            if added or not set(meeting_area.saved(user)).intersection(neighbourhood_catalog.date_ids(user['city'])):
                return {'code': 'filters_too_narrow', 'filter': 'neighbourhoods', 'side': 'yours',
                        'message': 'Choose a shared date area or select Any if you can travel across the city.',
                        'fixes': [{'action': 'open_filters', 'filter': 'neighbourhoods', 'label': 'Choose date areas'}]}
    result = _zero_reason(user, pool, counts, counting_unverified, filters)
    # quick-fixes item 16: a distance fix also carries the server's suggestion ("Widen to 50 km", applied at once).
    if result and any(f.get("filter") == "distance_km" for f in result.get("fixes") or []):
        to = _widen_to(user)
        if to:
            result["widen_to"] = to
    return result


def _zero_reason(user: dict, pool: list[dict], counts: dict, counting_unverified: bool, filters: list[dict]) -> dict | None:
    fixes = []
    if counting_unverified:
        fixes_tail = [{"action": "finish_verification", "label": "Finish verification"}]
    else:
        fixes_tail = []
    missing = [name for name, key in (("gender", "gender"), ("city", "city"), ("Vision", "visions")) if not user.get(key)]
    if missing:
        return {"code": "profile_incomplete", "missing": missing,
                "message": "Your profile is missing " + ", ".join(missing) + ", so REACH cannot count anyone for you yet.",
                "fixes": [{"action": "complete_profile", "label": "Complete your profile"}] + fixes_tail}
    others = [u for u in pool if u["user_id"] != user["user_id"]]
    city = user.get("city")
    if not others or not any(u.get("city") == city for u in others):
        if not counting_unverified:
            waiting = [u for u in _reach_everyone(user) if u["user_id"] != user["user_id"] and not __import__('launch_controls').cleared(u.get("bgv_status"))
                       and u.get("city") == city]
            if waiting:
                return {"code": "others_not_verified",
                        "message": f"You are verified, so REACH counts only verified members. People in {city} are still finishing verification.",
                        "fixes": [{"action": "open_filters", "filter": "distance_km", "label": "Widen your distance"}]}
        return {"code": "no_one_in_city",
                "message": f"No one else in {city} is on DhaShu yet." if not others else f"No one else in {city} yet; people elsewhere are outside your distance.",
                "fixes": [{"action": "open_filters", "filter": "distance_km", "label": "Widen your distance"}] + fixes_tail}
    # signup-pay (owner, 1 Dec): say exactly WHOSE filter stops the matches, name it as a filter
    # ("Your nationality filter"), never as a profile field to fill, and only offer a fix the
    # member can actually make. side = "yours" | "theirs" | "both".
    # quick-fixes item 16: nationality and religion are never suggested as a filter to loosen (REACH's rule).
    loosen = max((f for f in (filters or []) if not f.get("ignored") and (f.get("delta_if_ignored") or 0) > 0
                  and not f.get("sensitive") and f.get("name") not in ("nationality", "religion")),
                 key=lambda f: f["delta_if_ignored"], default=None)
    widen = {"action": "open_filters", "filter": "distance_km", "label": "Widen your distance"}
    if loosen:
        name = str(loosen.get("label", loosen["name"])).lower()
        n = loosen["delta_if_ignored"]
        people = "person" if n == 1 else "people"
        return {"code": "filters_too_narrow", "side": "yours", "filter": loosen["name"],
                "message": f"Your {name} filter is what stops your matches here. Setting your {name} filter to Any would add {n} {people} whose filters also include you.",
                "fixes": [{"action": "open_filters", "filter": loosen["name"], "label": f"Change your {name} filter", "adds": n}] + fixes_tail}
    mine = [u for u in others if matching.fits_filters(user, u)]
    if mine:
        n = len(mine)
        return {"code": "filters_too_narrow", "side": "theirs",
                "message": (f"Members here have filters that don't include you. {n} {'member' if n == 1 else 'members'} here "
                            f"{'fits' if n == 1 else 'fit'} your filters, but only they can change their own filters. "
                            "Widening your distance can bring in more people."),
                "fixes": [widen] + fixes_tail}
    return {"code": "filters_too_narrow", "side": "both",
            "message": ("No one here fits all of your filters, and setting any single one of your filters to Any would not help: "
                        "the members it would add have filters that don't include you. You can review your filters or widen your distance."),
            "fixes": [{"action": "open_filters", "label": "Review your filters"}, widen] + fixes_tail}


def _ignored_summary(user: dict, filters: list[dict], *, include_neighbourhoods=True) -> dict:
    """How many filters the person has switched to Any, and whether that
    is all of them."""
    import meeting_area
    switched = matching.ignored_set(user["preferences"])
    marital_active = bool(user["preferences"].get("partner_choices", {}).get("marital_history")) and "marital_history" not in switched
    import match_checks
    work=match_checks.preferences(user)
    work_active=bool(work["categories"] or work["verified_only"])
    work_ignored=user["preferences"].get("work_verification_ignored",False)
    return {
        "ignored_count": len(switched)+int(work_active and work_ignored),
        "all_ignored": (not include_neighbourhoods or not meeting_area.scoped(user) or meeting_area.saved(user) is None) and not marital_active and bool(filters) and all(f["ignored"] for f in filters) and (not work_active or work_ignored),
    }


def _merge_sliders(sliders: list[dict], filters: list[dict]) -> list[dict]:
    """One object per range filter: its slider AND its Any switch, so the
    template renders a single control rather than two that disagree."""
    state = {f["name"]: f for f in filters}
    out = []
    for s in sliders:
        f = state.get(s["key"], {})
        out.append({**s,
                    "ignored": f.get("ignored", False),
                    "delta_if_ignored": f.get("delta_if_ignored", 0),
                    "basic": f.get("basic", False),
                    "sensitive": f.get("sensitive", False)})
    return out


@app.route("/reach")
@login_required
def reach():
    user = current_user()
    if reach_locked(user):
        return redirect(url_for("week"))
    pool, counting_unverified = reach_pool(user)
    counts = matching.reciprocity_counts(user, pool)
    deltas = [d for d in matching.whatif_deltas(user, pool) if d["lever"] not in _SLIDER_KEYS]
    filters = filter_view(user, pool)
    sliders = _merge_sliders(build_sliders(user, pool), filters)
    choices = [f for f in filters if f["control"] == "choice"]
    import partner_preferences
    fields = {p['field']: p for p in partner_preferences.view(user)}
    return render_template(
        "reach.html", counts=counts, deltas=deltas,
        date_areas=fields.get('neighbourhoods'),
        marital=fields['marital_history'],
        zero_reason=zero_reason(user, pool, counts, counting_unverified, filters),   # bug-zero
        health_filter=__import__("profile_choices").reach_health(user),
        locked_levers=locked_lever_view(user),
        basic_sliders=[s for s in sliders if s["basic"]],
        more_sliders=[s for s in sliders if not s["basic"]],
        basic_choices=[c for c in choices if c["basic"]],
        more_choices=[c for c in choices if not c["basic"]],
        counting_unverified=counting_unverified,
        verification_required=not __import__('launch_controls').checks_skipped(),
        # Counted from what they actually switched, not from what they
        # happen not to hold. A brand-new user has never set a smoking
        # dealbreaker; telling them "5 set to Any" would be news to them.
        **_ignored_summary(user, filters))


@app.route("/reach/ignore", methods=["POST"])
@login_required
def reach_ignore():
    """Set one filter to "any", or put it back. Nothing is deleted: the
    range or dealbreaker stays exactly where it was and returns intact
    when the person switches it on again."""
    user = current_user()
    if reach_locked(user):
        return jsonify({"error": "REACH is locked once you're past Dating"}), 403

    payload = request.get_json(silent=True) or {}
    name = payload.get("filter")
    if name not in matching.IGNORABLE:
        return jsonify({"error": f"{name!r} cannot be set to any"}), 400

    updated = matching.set_ignored(user, name, bool(payload.get("ignore")))
    save_preferences(user["user_id"], updated["preferences"])
    return jsonify(_reach_state(user["user_id"]))


@app.route("/reach/show-all", methods=["POST"])
@login_required
def reach_show_all():
    """Every filter to any at once, or every filter back on."""
    user = current_user()
    if reach_locked(user):
        return jsonify({"error": "REACH is locked once you're past Dating"}), 403

    payload = request.get_json(silent=True) or {}
    # Older installed apps explicitly promise "Any for other filters".
    updated = matching.set_ignored_all(user, bool(payload.get("ignore")),
                                       include_neighbourhoods=payload.get("include_neighbourhoods") is True)
    save_preferences(user["user_id"], updated["preferences"])
    return jsonify(_reach_state(user["user_id"]))


@app.route('/bio')
@login_required
def bio_page():
    return render_template('bio.html')


@app.route('/reach/health', methods=['POST'])
@login_required
def reach_health_update():
    import profile_choices
    from api_contract import ApiError
    user = current_user()
    if reach_locked(user):
        return jsonify(error='Health preferences are frozen with REACH for this match.'), 403
    try:
        prefs = profile_choices.openness(request.get_json(silent=True) or {})
    except ApiError as exc:
        return jsonify(error=str(exc)), 400
    current = dict(user['preferences'])
    current['health_openness'] = prefs
    current['health_filter_ignored'] = False
    save_preferences(user['user_id'], current)
    return jsonify(_reach_state(user['user_id']))


def _reach_state(user_id: str) -> dict:
    """The whole screen's numbers, recomputed from storage. Every REACH
    action returns this rather than a partial patch, so the counts on the
    screen can never disagree with what is saved."""
    import profile_choices
    import match_checks
    fresh = load_user(user_id)
    pool, counting_unverified = reach_pool(fresh)
    filters = filter_view(fresh, pool)
    counts = matching.reciprocity_counts(fresh, pool)
    return {
        "partner_choices": __import__("partner_preferences").view(fresh),
        "vision_summary": matching.vision_summary(fresh),
        "zero_reason": zero_reason(fresh, pool, counts, counting_unverified, filters),   # bug-zero
        "city": fresh.get("city"),   # vis-reachov: the member's own city, for "28 people fit you in Bangalore"
        "health_filter": profile_choices.reach_health(fresh),
        "work_verification_filter": match_checks.reach(fresh),
        "counts": counts,
        "deltas": [d for d in matching.whatif_deltas(fresh, pool)
                   if d["lever"] not in _SLIDER_KEYS],
        "filters": filters,
        "sliders": _merge_sliders(build_sliders(fresh, pool), filters),
        "counting_unverified": counting_unverified,
        "verification_required": not __import__('launch_controls').checks_skipped(),
        "discovery": __import__("discovery").snapshot(get_db(),user_id,__import__("discovery").cycle_for(get_clock())) if __import__("discovery").enabled() else None,
        # round3-fixes-spec.md §4.3: the web route (below) has always
        # passed this to its template; the JSON API never did, so a
        # locked lever (its stat not filled in yet — e.g. height, weight,
        # religion) simply had no representation at all here and quietly
        # vanished from the mobile screen instead of explaining itself.
        "locked_levers": locked_lever_view(fresh),
        # Older clients treat all_ignored as the state of non-area filters only.
        **_ignored_summary(fresh, filters, include_neighbourhoods=(
            (request.get_json(silent=True) or {}).get('include_neighbourhoods') is True
            if request.path.endswith('/reach/show-all') else not request.path.startswith('/api/v1/'))),
    }


@app.route('/reach/work-verification',methods=['POST'])
@login_required
def reach_work_verification():
    import match_checks
    from api_contract import ApiError
    from evolution_service import transaction
    user=current_user()
    with transaction(get_db(), user['user_id']):
        fresh=load_user(user['user_id'])
        if reach_locked(fresh):return jsonify(error='REACH preferences are frozen during match review and date planning/debrief.'),403
        try:value=match_checks.validate(request.get_json(silent=True))
        except ApiError as exc:return jsonify(error=exc.message),exc.status
        prefs={**fresh['preferences'],'work_verification':value,'work_verification_ignored':False}
        save_preferences(user['user_id'],prefs)
    return jsonify(_reach_state(user['user_id']))


@app.route("/reach/widen", methods=["POST"])
@login_required
def reach_widen():
    user = current_user()
    if reach_locked(user):
        return jsonify({"error": "REACH is locked once you're past Dating"}), 403

    payload = request.get_json(silent=True) or {}
    lever = payload.get("lever")
    if lever not in matching.LEVERS:
        return jsonify({"error": f"unknown lever {lever!r}"}), 400

    widened = matching.apply_lever_widen(user, lever)
    save_preferences(user["user_id"], widened["preferences"])
    return jsonify(_reach_state(user["user_id"]))


@app.route('/reach/set-choices', methods=['POST'])
@login_required
def reach_set_choices():
    import partner_preferences
    import evolution_service
    user=current_user()
    with evolution_service.transaction(get_db(), user['user_id']):
        user=load_user(user['user_id'])
        if reach_locked(user):
            return jsonify({'error':'REACH is locked while a match or date is active.'}),403
        payload=request.get_json(silent=True) or {}
        try:
            updated=partner_preferences.update(user,payload.get('field'),payload.get('selected_values'))
        except (ValueError,TypeError,ApiError):
            return jsonify({'error':'Choose listed partner preferences.'}),400
        save_preferences(user['user_id'],updated['preferences'])
    return jsonify(_reach_state(user['user_id']))


@app.route("/reach/set-range", methods=["POST"])
@login_required
def reach_set_range():
    user = current_user()
    if reach_locked(user):
        return jsonify({"error": "REACH is locked once you're past Dating"}), 403

    payload = request.get_json(silent=True) or {}
    lever = payload.get("lever")
    if lever not in _SLIDER_KEYS:
        return jsonify({"error": f"unknown slider lever {lever!r}"}), 400
    try:
        lo, hi = _clean_range(lever, payload.get("min"), payload.get("max"))   # quick-fixes item 16
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    updated = matching.set_range(user, lever, lo, hi)
    save_preferences(user["user_id"], updated["preferences"])
    return jsonify(_reach_state(user["user_id"]))


def preview_areas(user, values):
    import partner_preferences
    if reach_locked(user):
        raise ApiError('reach_locked', 'REACH is paused during matching.', 403)
    candidate = partner_preferences.update(user, 'neighbourhoods', values)
    pool, _ = reach_pool(user)
    return matching.reciprocity_counts(candidate, pool)


@app.route("/reach/preview-range", methods=["POST"])
@login_required
def reach_preview_range():
    """quick-fixes item 16: the counts a range WOULD give, for the live line while dragging. Nothing is saved;
    the member's own filters only (no other member's data or ids), the same counting as the screen."""
    user = current_user()
    if reach_locked(user):
        return jsonify({"error": "REACH is locked once you're past Dating"}), 403
    payload = request.get_json(silent=True) or {}
    lever = payload.get("lever")
    if lever not in _SLIDER_KEYS:
        return jsonify({"error": f"unknown slider lever {lever!r}"}), 400
    try:
        lo, hi = _clean_range(lever, payload.get("min"), payload.get("max"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    fresh = load_user(user["user_id"])
    candidate = matching.set_range(fresh, lever, lo, hi)
    pool, _ = reach_pool(fresh)
    return jsonify({"lever": lever, "min": lo, "max": hi, "counts": matching.reciprocity_counts(candidate, pool)})


# ── Dating stage (docs/dating-stage-spec.md) ───────────────────────────────


def _active_lockins() -> list[dict]:
    return db.fetch_all(get_db(), "LockIn", status="active")


def _active_lockin_ids(active: list[dict] | None = None) -> set[str]:
    rows = _active_lockins() if active is None else active
    ids: set[str] = set()
    for row in rows:
        ids.add(row["user_a"])
        ids.add(row["user_b"])
    return ids


def _my_active_lockin(user_id: str, active: list[dict] | None = None) -> dict | None:
    if active is None:
        return week_service.active_for(get_db(), user_id)
    rows = _active_lockins() if active is None else active
    for row in rows:
        if user_id in (row["user_a"], row["user_b"]):
            return row
    return None


def _partner_id_in_lockin(lockin_row: dict, user_id: str) -> str:
    return lockin_row["user_a"] if lockin_row["user_b"] == user_id else lockin_row["user_b"]


def _released_this_week(user_id: str, week: int) -> bool:
    """round3-fixes-spec.md §5.3: whether this person's pair was
    released back to the pool THIS week — RC applies to them again. No
    lock-in this week, or one still active/completed (advanced to
    Relationship), both answer False; only an actual release does."""
    return bool(db.fetch_all(get_db(), "LockIn", user_a=user_id, status="released", week=week)) or \
        bool(db.fetch_all(get_db(), "LockIn", user_b=user_id, status="released", week=week))


def _get_or_generate_matches(user: dict, clock: clock_module.SimulationClock) -> list[dict]:
    """HTML adapter for the same atomic weekly preparation used by JSON."""
    try:
        return week_service.prepare(get_db(), user['user_id'], clock)
    except ApiError as exc:
        if exc.code in ('matching_unavailable', 'week_not_started', 'reach_locked'):
            return []
        raise


def _match_status(row: dict, clock: clock_module.SimulationClock) -> str:
    m = {
        "revealed_at": clock_module.SimulationClock.parse(row["week"], row["revealed_at"]),
        "window_closes_at": clock_module.SimulationClock.parse(row["week"], row["window_closes_at"]),
        "action": row["action"],
    }
    return cadence.match_status(m, clock)


def _interested_in_me(user_id: str, week: int) -> set[str]:
    """Real, recorded interest — every user_id whose own Match row already
    has action='interest' pointed at `user_id` this week (§3's
    transparency rule: "if one party expresses interest, the other is
    shown that fact")."""
    rows = db.fetch_all(get_db(), "Match", candidate_id=user_id, week=week, action="interest")
    return {r["user_id"] for r in rows}


def _dateplan_for_lockin(lockin_id: str) -> dict | None:
    return planning_service.current_plan(get_db(), lockin_id)


def _boundary_of(user_id: str) -> str | None:
    """One person's greeting preference, from the one place it is stored."""
    row = db.fetch_one(get_db(), "ChemistryEntry", user_id=user_id, key="physical_boundary")
    return row["value"] if row else None


def _plan_slot(plan: dict) -> tuple[int, int] | None:
    """Where this date sits in the simulated week, as (day_index, hour).

    Derived from the stored ISO datetime rather than a new column: the
    epoch that produced it (WEEK_ONE_MONDAY) starts on a Monday, so the
    weekday IS the day index. One source of truth, no migration.

    week_map.plan_slot() is this exact computation, made public there so
    round3-fixes-spec.md §5.2's personalized debrief moment reuses it
    instead of a second copy."""
    return week_map.plan_slot(plan)


def _debrief_is_open(plan: dict, clock: clock_module.SimulationClock) -> bool:
    """2026-09-04, user's rule: the debrief opens an hour after the date
    starts, not on Sunday night — so a no-show can be reported the same
    evening rather than three days later.

    A plan whose slot cannot be read opens the debrief rather than sealing
    it shut. Being unable to say when the date was is not a reason to stop
    someone reporting what happened at it."""
    try:
        return date_cycle_service.timing(plan, clock, WEEK_ONE_MONDAY)['open']
    except ApiError:
        return False



def _cancellation_terms(plan: dict, clock: clock_module.SimulationClock) -> dict:
    """What cancelling this date right now would cost."""
    notice = date_cycle_service.timing(plan,clock,WEEK_ONE_MONDAY)['notice_hours']
    return dateplan.cancellation(notice,payments.fee(payments.CANCELLATION)['amount_inr'])


# DateOutcome stores each partner's green/red flags as *_flags_json text
# columns; everywhere else in app.py/outcomes.py works with plain
# a_green_flags/a_red_flags/b_green_flags/b_red_flags list keys instead —
# these two helpers are the only place that translates between the two,
# so a row read from the DB, passed through outcomes.py, and written back
# never has to think about (de)serialization itself.
_OUTCOME_FLAG_FIELDS = ("a_green_flags", "a_red_flags", "b_green_flags", "b_red_flags")


def _outcome_from_row(row: dict) -> dict:
    outcome = dict(row)
    for field in _OUTCOME_FLAG_FIELDS:
        outcome[field] = db.load_json_field(outcome.pop(f"{field}_json", None), [])
    return outcome


def _bool_ints(row: dict) -> dict:
    """Convert every True/False value in a pure-function's returned dict
    to 1/0 before an insert_row() call — every boolean-shaped column in
    this schema is an INTEGER CHECK (x IN (0,1)), not a real boolean
    type, and sqlite3 would otherwise happily insert a Python bool as
    itself (it's an int subclass) but other code paths that build the
    same row manually (request.form membership checks) already produce
    plain ints, so this keeps both paths consistent."""
    return {k: (int(v) if isinstance(v, bool) else v) for k, v in row.items()}


def _my_role_in_lockin(lockin_row: dict, user_id: str) -> str:
    return "a" if lockin_row["user_a"] == user_id else "b"


def _prerequisites_for_user(user_id: str) -> dict:
    user = load_user(user_id)
    # from_user_row() deliberately pulls city/gender/age_band OUT of
    # "stats" into top-level user fields (matching.py's own established
    # shape) — vision.MANDATORY_STATS_FIELDS' "city" entry means put it
    # back for this one check, not that it's missing from the user.
    stats = {**user["stats"], "city": user["city"], "gender": user.get("gender")}
    vision_entries = db.fetch_all(get_db(), "VisionEntry", user_id=user_id)
    chemistry_entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user_id)
    return vision.prerequisites_met(vision_entries, stats, chemistry_entries)


def _prerequisites_for_couple(user_a_id: str, user_b_id: str) -> dict:
    a, b = _prerequisites_for_user(user_a_id), _prerequisites_for_user(user_b_id)
    return {"met": a["met"] and b["met"], "a": a, "b": b}


# Added at StageGate insert time, not by stage_gate.open_gate() itself —
# see schema.sql's own comment on these columns for why.
_GATE_FLAG_DEFAULTS = {
    "confirm_a": 0, "confirm_b": 0,
    "exclusivity_ack_a": 0, "exclusivity_ack_b": 0,
    "consent_a": 0, "consent_b": 0,
    "biometric_a": 0, "biometric_b": 0,
}


def _auto_resolve_stale_outcome(lockin_row, plan, clock):
    try:
        date_cycle_service.reconcile(get_db(), current_user()['user_id'], plan['id'], clock, WEEK_ONE_MONDAY)
    except ApiError as exc:
        if exc.status not in (403,409):
            raise
    return db.fetch_one(get_db(), 'LockIn', id=lockin_row['id'])


@app.route("/week")
@login_required
def week():
    user = current_user()
    clock = get_clock()
    week_number = clock.week

    # 2026-09-10, user's rule: "Once the users are registered and bgv
    # verification is completed I would want to show the Calendar process
    # which is available in the mock-up to give the brief summary of the
    # calendar days and respective stages."
    #
    # THE WEEK grid, on every branch of this screen — the rhythm does not
    # stop applying because you happen to be locked in this week. Derived
    # from clock.py, so it cannot drift from what the machine actually
    # does. See week_map.py.
    the_week = {
        "grid": week_map.grid(clock),
        "legend": week_map.legend(),
        "explained": week_map.explained(),
        "phase_copy": week_map.phase_copy(clock_module.phase(clock)),
        "now": f"{clock.day} {clock.hour:02d}:00",
    }

    if user["journey_state"] != "dating":
        couple = find_couple_for_user(user["user_id"])
        partner = load_user(partner_id_in(couple, user["user_id"])) if couple else None
        return render_template(
            "week.html", mode="post_dating", couple=couple, the_week=the_week,
            partner=named_for(user["user_id"], partner) if partner else None
        )

    active = _my_active_lockin(user["user_id"])
    if active is not None:
        plan = _dateplan_for_lockin(active["id"])
        if plan is not None:
            active = _auto_resolve_stale_outcome(active, plan, clock)
        if active["status"] != "active":
            # just got released/completed by the lazy check above — treat
            # as "not locked in" for this render, matches will regenerate
            active = None

    # round3-fixes-spec.md §5.2/§5.3: swap the generic Debrief/RC-Opens
    # placeholders for this person's real ones, only where real ones
    # exist — everyone else still sees the same fixed timetable as before.
    personal_debrief = None
    if active is not None:
        confirmed_plan = _dateplan_for_lockin(active["id"])
        if confirmed_plan is not None and confirmed_plan.get("status") == "confirmed":
            personal_debrief = week_map.personal_debrief_moment(confirmed_plan)
    personal_pool_return = (
        week_map.pool_return_moment(_released_this_week(user["user_id"], week_number))
        if active is None else None
    )
    rows = [] if active else _get_or_generate_matches(user, clock)
    the_week["grid"] = week_map.grid(clock, personal_debrief=personal_debrief,
                                      personal_pool_return=personal_pool_return,
                                      match_slots={row['slot'] for row in rows})
    if clock_module.phase(clock).startswith('match_'):
        the_week["phase_copy"] = ("You're matched." if active else
            "Review your introductions." if rows else "No introductions are available.")

    if active is not None:
        partner = named_for(user["user_id"], load_user(_partner_id_in_lockin(active, user["user_id"])))
        plan = _dateplan_for_lockin(active["id"])
        outcome_row = db.fetch_one(get_db(), "DateOutcome", dateplan_id=plan["id"]) if plan else None
        outcome = _outcome_from_row(outcome_row) if outcome_row else None
        my_role = "a" if active["user_a"] == user["user_id"] else "b"
        return render_template(
            "week.html",
            the_week=the_week,
            mode="locked_in",
            partner=partner,
            lockin=active,
            plan=plan,
            green_flags=guru_dating.GREEN_FLAGS,
            red_flags=guru_dating.RED_FLAGS,
            outcome=outcome,
            my_role=my_role,
            phase=clock_module.phase(clock),
            clock=clock,
        )

    already_interested = _interested_in_me(user["user_id"], week_number)

    slots = []
    for row in rows:
        candidate = load_user(row["candidate_id"])
        if candidate is None or not meeting_area.shared(user, candidate):
            continue
        slots.append(
            {
                "row": row,
                "status": _match_status(row, clock),
                "date_area": meeting_area.preview(user, candidate),
                "candidate": named_for(user["user_id"], candidate),
                "their_interest_real": row["candidate_id"] in already_interested,
            }
        )

    return render_template("week.html", mode="dating", clock=clock, the_week=the_week,
                           phase=clock_module.phase(clock), slots=slots)


@app.route("/week/act", methods=["POST"])
@login_required
def week_act():
    user = current_user()
    try:
        week_service.decide(get_db(), user['user_id'], request.form.get('match_id'),
                            request.form.get('action'), request.form.get('pass_reason'), get_clock(), request.form.get('meeting_area') or None)
    except ApiError as exc:
        if exc.code == 'contact_verification_required':
            _remember_form("Confirm your email or phone before you say yes to someone.", endpoint='week')
            return redirect(url_for('verify_contact'))
        if exc.code == 'date_preferences_required':        # client answer 3: prompt, then come back
            session['date_prefs_prompt'] = {'message': exc.message, 'back': url_for('week')}
            return redirect(url_for('date_preferences_view'))
        if exc.status == 400:
            abort(400)
        # Preserve existing web stale-action behaviour; APIs return precise errors.
    return redirect(url_for('week'))


# ── Dating calendar (docs/dating-stage-spec.md §5) ─────────────────────────


@app.route("/calendar")
@login_required
def calendar_view():
    guard = unlocked_or_redirect("calendar")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    if _dateplan_for_lockin(active["id"]) is not None:
        return redirect(url_for("plan_view"))  # slot already confirmed

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))
    week = planning_service.week_for(get_clock())
    my_slots = set(planning_service.slots(get_db(), active['id'], user['user_id'], week))
    their_slots = planning_service.slots(get_db(), active['id'], partner_id, week)
    overlap = calendar_dating.compute_overlap(list(my_slots), their_slots)
    choose = planning_service.offer_open(get_clock())
    import manual_restaurants

    return render_template(
        "calendar.html",
        proposal=planning_service.proposal_for(active, user['user_id'], week or max(active['week'], get_clock().week),
                                              len(db.fetch_all(get_db(), 'DatePlan', lockin_id=active['id']))+1,
                                              shared_areas=manual_restaurants.flexible_areas(get_db(),active)),
        booking=booking_coordination.view(get_db(), user['user_id'], active['id'], week=week, show_offers=choose),
        planning_week=get_clock().week, can_choose=choose or week is None,
        cycle=len(db.fetch_all(get_db(), "DatePlan", lockin_id=active["id"]))+1,
        partner=partner,
        valid_slots=calendar_dating.valid_slots(),
        my_slots=my_slots,
        their_submitted=bool(their_slots),
        overlap=overlap,
    )


@app.route('/calendar/neighbourhoods', methods=['POST'])
@login_required
def calendar_neighbourhoods():
    import booking_coordination
    user = current_user()
    active = _my_active_lockin(user['user_id'])
    if active is None:
        return redirect(url_for('week'))
    try:
        booking_coordination.update(get_db(), user['user_id'], active['id'], {
            'scope': request.form.get('scope'),
            'revision': int(request.form['revision']) if request.form.get('revision', '').isdigit() else None,
            'neighbourhoods': request.form.getlist('neighbourhood'),
        })
    except ApiError as exc:
        abort(exc.status, description=exc.message)
    return redirect(url_for('calendar_view'))


@app.route("/calendar/submit", methods=["POST"])
@login_required
def calendar_submit():
    user = current_user()
    active = _my_active_lockin(user['user_id'])
    if active is None:
        return redirect(url_for('week'))
    gate = _require_payment(user, payments.AVAILABILITY)
    if gate is not None:
        return gate
    chosen = []
    for raw in request.form.getlist('slot'):
        day, _, meal = raw.partition('|')
        item = {'day': day, 'meal_slot': meal}
        if item not in chosen:
            chosen.append(item)
    try:
        planning_service.check_window(get_clock(), request.form.get('week', type=int))
        planning_service.availability(get_db(), user['user_id'], active['id'], chosen,
                                      week=planning_service.week_for(get_clock()), share=request.form.get('share_offer') == 'yes')
    except ApiError as exc:
        if exc.code == 'date_preferences_required':    # client answer 3: prompt, then come back
            session['date_prefs_prompt'] = {'message': exc.message, 'back': url_for('calendar_view')}
            return redirect(url_for('date_preferences_view'))
        abort(exc.status, description=exc.message)
    return redirect(url_for('calendar_view'))


@app.route("/date-preferences", methods=["GET", "POST"])
@login_required
def date_preferences_view():
    """Client answer 3: neighbourhood, diet, cuisine and budget. Optional at signup,
    asked for here when a match is accepted or a date is planned."""
    import date_preferences
    user = current_user()
    prompt = session.get('date_prefs_prompt') or {}
    error = None
    if request.method == 'POST':
        body = {'neighbourhoods': request.form.getlist('neighbourhoods'), 'cuisine': request.form.getlist('cuisine'),
                'budget': request.form.getlist('budget')}
        if request.form.get('diet'):
            body['diet'] = request.form.get('diet')
        try:
            state = date_preferences.save(get_db(), user['user_id'], body, get_clock)
        except ApiError as exc:
            error = exc.message
        else:
            if not state['missing']:
                session.pop('date_prefs_prompt', None)
                session['date_prefs_saved'] = True
                return redirect(auth.safe_next(prompt.get('back') or url_for('dashboard')))
            error = 'Still needed: ' + ', '.join(state['labels'][g] for g in state['missing']) + '.'
    return render_template('date_preferences.html', state=date_preferences.view(get_db(), user['user_id'], get_clock),
                           prompt=prompt.get('message'), error=error)

@app.route("/calendar/confirm", methods=["POST"])
@login_required
def calendar_confirm():
    user = current_user()
    active = _my_active_lockin(user['user_id'])
    if active is None:
        return redirect(url_for('week'))
    try:
        plan = planning_service.confirm(get_db(), user['user_id'], active['id'],
                                 request.form.get('day'), request.form.get('meal_slot'), slot_datetime,
                                 int(request.form['cycle']) if request.form.get('cycle','').isdigit() else None,
                                 clock=get_clock(), supplied_week=request.form.get('week', type=int),
                                 area=request.form.get('neighbourhood'), accept_offer=request.form.get('accept_offer') == 'yes',
                                 proposal_id=request.form.get('proposal_id'))
        if not plan:
            return redirect(url_for('calendar_view'))
    except ApiError as exc:
        if exc.code == 'alignment_required':
            return redirect(url_for('align_view'))
        if exc.code == 'payment_required':
            return _payment_required_response()
        abort(exc.status, description=exc.message)
    return redirect(url_for('plan_view'))

@app.route("/calendar/no-overlap", methods=["POST"])
@login_required
def calendar_no_overlap():
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))

    choice = request.form.get('choice', 'next_weekend')
    try:
        planning_service.no_overlap(get_db(), user['user_id'], active['id'], choice)
    except ApiError as exc:
        abort(exc.status, description=exc.message)
    return redirect(url_for('week' if choice == 'return_to_pool' else 'calendar_view'))


# ── Date plan & signing (docs/dating-stage-spec.md §6-8) ───────────────────


@app.route("/plan")
@login_required
def plan_view():
    guard = unlocked_or_redirect("plan")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    plan = _dateplan_for_lockin(active["id"])
    if plan is None:
        return redirect(url_for("calendar_view"))

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))
    my_role = "a" if active["user_a"] == user["user_id"] else "b"
    partner_role = "b" if my_role == "a" else "a"
    my_selections = db.load_json_field(plan[f"selections_{my_role}_json"], {})

    signatures = db.fetch_all(get_db(), "Signature", dateplan_id=plan["id"])
    my_signature = next((s for s in signatures if s["user_id"] == user["user_id"]), None)
    confirmed = dateplan.is_confirmed(signatures, active["user_a"], active["user_b"])

    greetings = planning_service.boundaries(get_db(), active, plan, user['user_id'])
    my_boundary = greetings['mine']
    briefing = guru_dating.pre_date_briefing(greetings['partner'])

    return render_template(
        "plan.html",
        restaurant_enabled=restaurant_service.enabled(),
        booking=booking_coordination.plan_summary(get_db(), plan['id']),
        partner=partner,
        plan=plan,
        my_selections=my_selections,
        my_signature=my_signature,
        confirmed=confirmed,
        briefing=briefing,
        ack_fields=dateplan.ACK_FIELDS,
        my_boundary=my_boundary,
        # Signed once is signed. The form comes back only if they ask for
        # it, and the screen otherwise offers a way onward rather than the
        # same request again.
        signed=my_signature is not None and dateplan.is_fully_acknowledged(dict(my_signature)),
        editing=request.args.get("edit") == "1",
        bill_split_labels=dateplan.BILL_SPLIT_LABELS,
        phase=clock_module.phase(get_clock()),
        cancellable=plan["status"] == "confirmed",
        cancellation=_cancellation_terms(plan, get_clock()),
        cancellation_fee=payments.amount_label(payments.CANCELLATION),
        notice_hours=dateplan.CANCELLATION_NOTICE_HOURS,
    )


@app.route("/plan/selections", methods=["POST"])
@login_required
def plan_selections():
    user = current_user()
    active = _my_active_lockin(user['user_id'])
    plan = _dateplan_for_lockin(active['id']) if active else None
    if plan is None:
        return redirect(url_for('calendar_view'))
    try:
        planning_service.selections(get_db(), user['user_id'], plan['id'],
                                    {k: request.form.get(k) for k in ('dietary', 'dress')})
    except ApiError as exc:
        abort(exc.status, description=exc.message)
    return redirect(url_for('plan_view'))

@app.route("/plan/sign", methods=["POST"])
@login_required
def plan_sign():
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    plan = _dateplan_for_lockin(active["id"])
    if plan is None:
        return redirect(url_for("calendar_view"))

    # Segment D: the agreement fee is charged before either party can sign.
    gate = _require_payment(user, payments.AGREEMENT)
    if gate is not None:
        return gate

    try:
        planning_service.legacy_sign(get_db(), user['user_id'], plan['id'],
            {f: f in request.form for f in dateplan.ACK_FIELDS}, str(get_clock()),
            lambda who, retry: dateplan.verify_face(who, seed=uuid.uuid4().hex if retry else None))
    except ApiError as exc:
        abort(exc.status, description=exc.message)

    return redirect(url_for("plan_view"))


def _feedback_plan_id():
    explicit = request.form.get('plan_id')
    if explicit:
        return explicit
    active = _my_active_lockin(current_user()['user_id'])
    if not active:
        return None
    rows = db.fetch_all(get_db(), 'DatePlan', lockin_id=active['id'])
    # Legacy first-cycle forms remain supported; repeat cycles MUST name the date.
    if len(rows)>1:
        abort(409, description='Reload the date page before submitting.')
    plan = _dateplan_for_lockin(active['id'])
    return plan['id'] if plan else None


def _feedback_back() -> str:
    """Where to land after recording flags or a decision. The debrief screen
    (Segment F) and the week screen post to these same two routes, so the
    rules stay in one place and only the destination differs."""
    return "debrief_view" if request.form.get("back") == "debrief_view" else "week"


@app.route("/plan/feedback/flags", methods=["POST"])
@login_required
def plan_feedback_flags():
    pid = _feedback_plan_id()
    if not pid:
        return redirect(url_for(_feedback_back()))
    body = {'share_feedback':request.form.get('share_feedback') == 'yes', 'green_flags':request.form.getlist('green_flags') + ([request.form['custom_green_flag'].strip()] if request.form.get('custom_green_flag','').strip() else []),
            'red_flags':request.form.getlist('red_flags') + ([request.form['custom_red_flag'].strip()] if request.form.get('custom_red_flag','').strip() else []),
            'together_photo':'together_photo' in request.form,'bill_photo':'bill_photo' in request.form}
    try:
        date_cycle_service.flags(get_db(),current_user()['user_id'],pid,body,get_clock(),WEEK_ONE_MONDAY)
    except ApiError as exc:
        if exc.code == 'validation_error':
            _remember_form(exc.message, endpoint=_feedback_back())
            return redirect(url_for(_feedback_back()))
        abort(exc.status, description=exc.message)
    return redirect(url_for(_feedback_back()))


@app.route("/plan/feedback", methods=["POST"])
@login_required
def plan_feedback():
    pid = _feedback_plan_id()
    if not pid:
        return redirect(url_for(_feedback_back()))
    try:
        date_cycle_service.decide(get_db(),current_user()['user_id'],pid,
            {'decision':request.form.get('decision'),'reason':request.form.get('reason')},get_clock(),WEEK_ONE_MONDAY)
    except ApiError as exc:
        if exc.code == 'flags_required':
            return redirect(url_for(_feedback_back()))
        abort(exc.status,description=exc.message)
    done=date_cycle_service.receipt(get_db(),pid)
    return redirect(url_for('gate_view' if done and done['kind']=='both_relationship' else _feedback_back()))


# ── Contact exchange / invite home (docs/relationship-stage-spec.md Part A,
#    docs/intimacy-expectations-spec.md Part C) ─────────────────────────────


@app.route("/escalations")
@login_required
def escalations_view():
    guard = unlocked_or_redirect("escalations")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    if not escalations.unlocks_available(active["dates_completed"]):
        return render_template("escalations.html", unlocked=False, dates_completed=active["dates_completed"])

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))

    contact_requests = db.fetch_all(get_db(), "ContactRequest", pair_id=active["id"])
    my_sent = [r for r in contact_requests if r["requester_id"] == user["user_id"]]
    their_sent = [r for r in contact_requests if r["requester_id"] == partner_id]

    invites = db.fetch_all(get_db(), "HomeInvite", pair_id=active["id"])
    invite = invites[-1] if invites else None  # only one pending/accepted at a time by design

    # Segment G: each escalation is gated behind its own ceremony, and the
    # home invite is gated behind contact sharing as well — you do not
    # invite someone home before you have exchanged a phone number.
    share = _ceremony_pair_state(ceremony.CONTACT_SHARE, active["id"], active)
    home = _ceremony_pair_state(ceremony.HOME_INVITE, active["id"], active)
    home["blocked_by"] = None if share["both_complete"] else share["label"]

    return render_template(
        "escalations.html",
        share_ceremony=share,
        home_ceremony=home,
        unlocked=True,
        partner=partner,
        channels=escalations.CONTACT_CHANNELS,
        my_sent=my_sent,
        their_sent=their_sent,
        contact_status=escalations.contact_status_for_requester,
        invite=invite,
        invite_status=invite_home.status_for_requester,
        expectation_flags=invite_home.EXPECTATION_FLAGS,
        expectation_copy=invite_home.EXPECTATION_FLAG_COPY,
        rules_of_engagement=invite_home.RULES_OF_ENGAGEMENT,
        guidance=invite_home.INTIMACY_EXPECTED_GUIDANCE,
        my_role=_my_role_in_lockin(active, user["user_id"]),
        my_user_id=user["user_id"],
        lockin_week=active["week"],
    )


@app.route("/escalations/contact/request", methods=["POST"])
@login_required
def escalations_contact_request():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.contact_request(get_db(),user['user_id'],active['id'],request.form.get('channel'),get_clock())
        except ApiError: pass
    return redirect(url_for('escalations_view'))


@app.route("/escalations/contact/respond", methods=["POST"])
@login_required
def escalations_contact_respond():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.contact_respond(get_db(),user['user_id'],active['id'],request.form.get('request_id'),request.form.get('response'),get_clock())
        except ApiError as exc:
            if exc.code=='agreement_required': return redirect(url_for('ceremony_view',kind=ceremony.CONTACT_SHARE))
            if exc.status in (403,404): abort(exc.status)
    return redirect(url_for('escalations_view'))


@app.route("/escalations/invite/propose", methods=["POST"])
@login_required
def escalations_invite_propose():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try:
            after_date_service.invite_propose(get_db(),user['user_id'],active['id'],{'request_id':request.form.get('request_id') or uuid.uuid4().hex,'proposed_datetime':request.form.get('proposed_datetime'),'expectation_flag':request.form.get('expectation_flag')},get_clock())
        except ApiError as exc:
            if exc.code=='agreement_required':return redirect(url_for('ceremony_view',kind=ceremony.HOME_INVITE))
    return redirect(url_for('escalations_view'))


@app.route("/escalations/invite/see-flag", methods=["POST"])
@login_required
def escalations_invite_see_flag():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.invite_action(get_db(),user['user_id'],active['id'],request.form.get('invite_id'),'see-flag',{'response':request.form.get('response')},get_clock())
        except ApiError as exc:
            if exc.status in (403,404): abort(exc.status)
    return redirect(url_for('escalations_view'))


@app.route("/escalations/invite/respond", methods=["POST"])
@login_required
def escalations_invite_respond():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.invite_action(get_db(),user['user_id'],active['id'],request.form.get('invite_id'),'respond',{'response':request.form.get('response')},get_clock())
        except ApiError as exc:
            if exc.status in (403,404): abort(exc.status)
    return redirect(url_for('escalations_view'))


@app.route("/escalations/invite/guidance", methods=["POST"])
@login_required
def escalations_invite_guidance():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.invite_action(get_db(),user['user_id'],active['id'],request.form.get('invite_id'),'guidance',{'response':request.form.get('response')},get_clock())
        except ApiError as exc:
            if exc.status in (403,404): abort(exc.status)
    return redirect(url_for('escalations_view'))


@app.route("/escalations/invite/acknowledge", methods=["POST"])
@login_required
def escalations_invite_acknowledge():
    actor=current_user(); active_pair=_my_active_lockin(actor['user_id'])
    if active_pair is None: abort(404)
    try: after_date_service.owned(get_db(),actor['user_id'],active_pair['id'],'HomeInvite',request.form.get('invite_id'))
    except ApiError as exc: abort(exc.status)
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    invite = db.fetch_one(get_db(), "HomeInvite", id=request.form.get("invite_id"))
    if invite is None or active is None:
        return redirect(url_for("escalations_view"))
    party = _my_role_in_lockin(active, user["user_id"])
    import identity_capture
    face_verified = identity_capture.verified(get_db(), user['user_id']) if identity_capture.enabled() else dateplan.verify_face(user["user_id"], seed=uuid.uuid4().hex)
    try:
        updated = invite_home.acknowledge(invite, party, face_verified)
    except ValueError:
        return redirect(url_for("escalations_view"))
    db.insert_row(get_db(), "HomeInvite", _bool_ints(updated))
    return redirect(url_for("escalations_view"))


@app.route("/escalations/invite/trusted-contact", methods=["POST"])
@login_required
def escalations_invite_trusted_contact():
    actor=current_user(); active_pair=_my_active_lockin(actor['user_id'])
    if active_pair is None: abort(404)
    try: after_date_service.owned(get_db(),actor['user_id'],active_pair['id'],'HomeInvite',request.form.get('invite_id'))
    except ApiError as exc: abort(exc.status)
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    invite = db.fetch_one(get_db(), "HomeInvite", id=request.form.get("invite_id"))
    if invite is None or active is None:
        return redirect(url_for("escalations_view"))
    updated = invite_home.notify_trusted_contact(invite, _my_role_in_lockin(active, user["user_id"]))
    db.insert_row(get_db(), "HomeInvite", updated)
    return redirect(url_for("escalations_view"))


@app.route("/escalations/invite/revoke", methods=["POST"])
@login_required
def escalations_invite_revoke():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.invite_action(get_db(),user['user_id'],active['id'],request.form.get('invite_id'),'revoke',{'response':request.form.get('response')},get_clock())
        except ApiError as exc:
            if exc.status in (403,404): abort(exc.status)
    return redirect(url_for('escalations_view'))


# ── Dating exit / Relationship entry gate (docs/relationship-stage-spec.md
#    Part B) ──────────────────────────────────────────────────────────────


def _gate_for_lockin(lockin_id: str) -> dict | None:
    return db.fetch_one(get_db(), "StageGate", pair_id=lockin_id)


def _gate_analysis_for(pair_id: str) -> dict | None:
    row = db.fetch_one(get_db(), "GateAnalysis", pair_id=pair_id)
    if row is None:
        return None
    return {
        "pair_id": row["pair_id"],
        "divergences": db.load_json_field(row["divergences_json"], []),
        "must_resolve": db.load_json_field(row["must_resolve_json"], []),
        "guru_prompts": db.load_json_field(row["guru_prompts_json"], []),
    }


def _maybe_compute_gate_analysis(gate: dict, active: dict) -> None:
    """Once both partners have answered every stage-gate question, run
    stage_gate.analyze_gate() once and persist it — idempotent and cheap
    enough to call on every /gate page load rather than needing its own
    background trigger."""
    if _gate_analysis_for(gate["pair_id"]) is not None:
        return
    responses_a = db.fetch_all(get_db(), "GateResponse", pair_id=gate["pair_id"], user_id=active["user_a"])
    responses_b = db.fetch_all(get_db(), "GateResponse", pair_id=gate["pair_id"], user_id=active["user_b"])
    if not (stage_gate.all_questions_answered(responses_a) and stage_gate.all_questions_answered(responses_b)):
        return
    analysis = stage_gate.analyze_gate(gate["pair_id"], responses_a, responses_b)
    db.insert_row(
        get_db(), "GateAnalysis",
        {
            "id": f"analysis:{gate['pair_id']}",
            "pair_id": gate["pair_id"],
            "divergences_json": db.json_field(analysis["divergences"]),
            "must_resolve_json": db.json_field(analysis["must_resolve"]),
            "guru_prompts_json": db.json_field(analysis["guru_prompts"]),
        },
    )


@app.route("/gate")
@login_required
def gate_view():
    guard = unlocked_or_redirect("gate")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    gate = _gate_for_lockin(active["id"])
    if gate is None:
        return render_template("gate.html", gate=None, lockin=active)

    my_role = _my_role_in_lockin(active, user["user_id"])
    partner_role = "b" if my_role == "a" else "a"
    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))

    my_responses = db.fetch_all(get_db(), "GateResponse", pair_id=gate["pair_id"], user_id=user["user_id"])
    partner_responses = db.fetch_all(get_db(), "GateResponse", pair_id=gate["pair_id"], user_id=partner_id)
    if gate["status"] == "open":
        _maybe_compute_gate_analysis(gate, active)
    analysis = _gate_analysis_for(gate["pair_id"])

    answered_keys = {r["question_key"] for r in my_responses}
    next_question = next((q for q in stage_gate.STAGE_GATE_QUESTIONS if q["key"] not in answered_keys), None)
    both_answered = stage_gate.all_questions_answered(my_responses) and stage_gate.all_questions_answered(partner_responses)
    has_mismatch = stage_gate.has_unresolved_exclusivity_mismatch(analysis) if analysis else False

    prerequisites = None
    if analysis is not None and gate[f"confirm_{my_role}"] and gate[f"confirm_{partner_role}"] and not has_mismatch:
        prerequisites = _prerequisites_for_couple(active["user_a"], active["user_b"])

    conversation = _gate_conversation_state(dict(gate), active)
    return render_template(
        "gate.html",
        conversation=conversation,
        gate=gate,
        lockin=active,
        partner=partner,
        my_role=my_role,
        questions=stage_gate.STAGE_GATE_QUESTIONS,
        answered_keys=answered_keys,
        next_question=next_question,
        both_answered=both_answered,
        analysis=analysis,
        has_mismatch=has_mismatch,
        prerequisites=prerequisites,
    )


def _clock_hours(clock) -> int:
    """The simulated clock as a flat hour count, so a pause can be measured
    across day and week boundaries without date arithmetic."""
    return (clock.week - 1) * 24 * 7 + clock.day_index * 24 + clock.hour


def _gate_conversation_state(gate: dict, active: dict) -> dict:
    """Everything the gate screen needs, in Guru's words.

    Nothing either person wrote reaches the other from here. What crosses
    is which question was asked — unattributed — and a comparison of two
    scale answers phrased as a shared position.
    """
    user = current_user()
    round_no = gate.get("round_no") or 1
    asks = db.fetch_all(get_db(), "GateAsk", pair_id=active["id"])
    this_round = [a for a in asks if (a["round_no"] or 1) == round_no]
    asked_keys = [a["question_key"] for a in this_round]

    responses = db.fetch_all(get_db(), "GateResponse", pair_id=active["id"])
    def answers_of(uid):
        return {r["question_key"]: (r["readiness_scale"] or r["answer_text"])
                for r in responses if r["user_id"] == uid}

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    mine, theirs = answers_of(user["user_id"]), answers_of(partner_id)
    now = _clock_hours(get_clock())

    return {
        "round_no": round_no,
        "asked": [gate_conversation.relay(k) for k in asked_keys],
        "asked_keys": asked_keys,
        "i_asked": [a["question_key"] for a in this_round if a["asked_by"] == user["user_id"]],
        "my_answers": mine,
        "unanswered": [k for k in asked_keys if k not in mine],
        "report": gate_conversation.report(asked_keys, mine, theirs),
        "reflection": gate_conversation.reflection(gate.get("answers_closed_at"), now),
        "may_commit": gate_conversation.may_commit(
            asked_keys, mine, theirs, gate.get("answers_closed_at"), now),
        "askable": gate_conversation.askable([a["question_key"] for a in asks]),
        "max_asks": gate_conversation.MAX_ASKS_PER_ROUND,
        "reflection_hours": gate_conversation.REFLECTION_HOURS,
    }


@app.route("/gate/ask", methods=["POST"])
@login_required
def gate_ask():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={'question_keys':request.form.getlist('question_key')}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'ask',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/respond", methods=["POST"])
@login_required
def gate_respond():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={'question_key':request.form.get('question_key'),'value':request.form.get('readiness_scale') or request.form.get('answer_text') or None}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'answer',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/raise", methods=["POST"])
@login_required
def gate_raise():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'raise',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/answer", methods=["POST"])
@login_required
def gate_answer():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={'question_key':request.form.get('question_key'),'value':request.form.get('readiness_scale') or request.form.get('answer_text') or None}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'answer',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/confirm", methods=["POST"])
@login_required
def gate_confirm():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'confirm',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc:
        _remember_form(exc.message,endpoint='gate_view')
        if exc.code=='reflection_required':return redirect(url_for('gate_view',early='1'))
    return redirect(url_for('gate_view'))


@app.route("/gate/decline", methods=["POST"])
@login_required
def gate_decline():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'decline',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/exclusivity-ack", methods=["POST"])
@login_required
def gate_exclusivity_ack():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    body={'acknowledged':True}
    body['round']=(gate or {}).get('round_no') or 1
    try: gate_service.action(get_db(),user['user_id'],active['id'],'exclusivity-ack',body,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc: _remember_form(exc.message,endpoint='gate_view')
    return redirect(url_for('gate_view'))


@app.route("/gate/consent", methods=["POST"])
@login_required
def gate_consent():
    """Segment H: this no longer signs anything itself.

    It used to run its own playbook-free signature and face check, which
    meant two implementations of one rule — and two places for the wording,
    the refusals and the record to drift apart. Consent for Relationship
    entry is ceremony #4 now, exactly like the date agreement, so this
    route's whole job is to send people to it.

    The gate row is still where the answer LANDS — _mirror_gate_consent()
    writes it when the ceremony completes, so stage_gate.py and everything
    downstream keep reading the columns they always did.
    """
    return redirect(url_for("ceremony_view", kind=ceremony.RELATIONSHIP_ENTRY))


def _mirror_gate_consent() -> None:
    """A completed relationship-entry ceremony is the gate's consent.

    Same shape as _mirror_date_signature(): the ceremony is the front end,
    the existing row stays the source of truth for every rule already
    written against it.
    """
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return
    gate = _gate_for_lockin(active["id"])
    if gate is None:
        return
    role = _my_role_in_lockin(active, user["user_id"])
    db.insert_row(get_db(), "StageGate", {**dict(gate),
                                          f"consent_{role}": 1,
                                          f"biometric_{role}": 1})


@app.route("/gate/enter-relationship", methods=["POST"])
@login_required
def gate_enter_relationship():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active is None:return redirect(url_for('week'))
    gate=_gate_for_lockin(active['id'])
    if gate is None:return redirect(url_for('gate_view'))
    try:
        gate_service.action(get_db(),user['user_id'],active['id'],'enter-relationship',{'round':gate.get('round_no') or 1},get_clock(),week_to_date(get_clock().week))
    except ApiError:
        return redirect(url_for('gate_view'))
    return redirect(url_for('journey_view'))


# ── Vision / Chemistry at Relationship entry (docs/relationship-stage-spec.md
#    Part C, docs/intimacy-expectations-spec.md Part A) ─────────────────────


def _stats_situation(user: dict) -> dict:
    """The three facts stats_edit.py decides on, read from the world.

    live_match  a candidate has been revealed to this user this week and
                the window has not closed. Somebody is deciding on these
                stats right now.
    keenness    either side has said yes — their interest in you, yours
                in them, or a lock-in that came of it. Holds through the
                date, which is the window the user asked us to protect.
    """
    week = get_week_number()
    mine = db.fetch_all(get_db(), "Match", user_id=user["user_id"], week=week)
    theirs = db.fetch_all(get_db(), "Match", candidate_id=user["user_id"], week=week)

    keenness = (
        any(m["action"] == "interest" for m in mine)
        or any(m["action"] == "interest" for m in theirs)
        or _my_active_lockin(user["user_id"]) is not None
    )
    now = _clock_hours(get_clock())
    def still_open(match):
        closes = clock_module.SimulationClock.parse(week, match["window_closes_at"])
        return _clock_hours(closes) > now

    live = any(m["action"] == "none" and still_open(m) for m in mine + theirs)

    return stats_edit.situation(
        in_relationship=user["journey_state"] in disclosure.RELATIONSHIP_STATES,
        keenness=keenness,
        live_match=live,
    )


@app.route("/stats")
@login_required
def stats_view():
    """Edit your stats — 2026-09-09, the user's rule: "There is no way to
    edit or update the Stats. Please make this available."

    What is editable and when is stats_edit.py's decision, not this
    route's. Everything is shown either way: a field you cannot change
    right now is shown WITH the reason, because a stat that quietly is
    not there reads as a bug.
    """
    user = current_user()
    state = _stats_situation(user)
    ver_rows = db.fetch_all(get_db(), "Verification", user_id=user["user_id"])
    checks = {r["field"]: r["status"] for r in ver_rows}
    rows = stats_edit.rows(user["stats"] or {}, state, stats_edit.verified_field_set(ver_rows))
    checked = stats_edit.checked_fields()
    for row in rows:
        # A field verification cannot tick now (profession while employment screening is off) shows no check.
        row["check"] = checks.get(stats_edit.bgv_field(row["key"])) if row["key"] not in stats_edit.VERIFIED or row["key"] in checked else None
        row["rechecking"] = row["check"] == bgv.IN_REVIEW
    return render_template(
        "stats.html",
        rows=rows,
        state=state,
        labels=onboarding.STAT_LABELS,
        options=onboarding.STAT_OPTIONS,
        ranges=onboarding.STAT_RANGES,
        units=onboarding.STAT_UNITS,
        multi=onboarding.MULTI_VALUE_STATS,
        caps=onboarding.MULTI_VALUE_LIMIT,
        discloses=stats_edit.discloses_to_partner(state),
        changes=db.fetch_all(get_db(), "StatChange", user_id=user["user_id"]),
        # One-shot confirmations, popped so a reload does not repeat them.
        just_saved=session.pop("stats_saved", None),
        just_reopened=session.pop("stats_reopened", None),
        just_sent=session.pop("stats_reverifying", None),
    )


@app.route("/stats/save", methods=["POST"])
@login_required
def stats_save():
    user=current_user()
    submitted={k:request.form.getlist(k) if k in onboarding.MULTI_VALUE_STATS else request.form.get(k)
               for k in stats_edit.ALL_FIELDS if k in request.form}
    if 'height_cm' in request.form or 'height_ft' in request.form:   # client answer 6: cm or feet/inches
        import height_units
        low, high = onboarding.STAT_RANGES['height_cm']
        cm, problem = height_units.from_form(request.form, low, high)
        if problem:
            _remember_form(problem, endpoint='stats_view')
            return redirect(url_for('stats_view'))
        submitted['height_cm'] = '' if cm is None else str(cm)
    result=evolution_service.save_stats(get_db(),user['user_id'],submitted,lambda:_stats_situation(user),get_clock())
    if result['errors'] or result['refused']:
        _remember_form(' '.join(result['errors'])+(' Held right now, so not changed: '+', '.join(result['refused']) if result['refused'] else ''),endpoint='stats_view')
    elif result['saved']:
        session['stats_saved']=result['saved']
        # A distinct banner line, so "this re-opened verification" reads
        # as its own fact rather than getting folded into the save note.
        if result['reopened']:
            session['stats_reopened']=result['reopened']
    return redirect(url_for('stats_view'))


@app.route("/stats/reverify", methods=["POST"])
@login_required
def stats_reverify():
    """Send a verified field back for a re-check.

    2026-09-09 (evening), user's rule: "Mandatory columns can be selected
    for reverify. This will be needed, sorry it was a miss from my end
    earlier." The earlier decision — verified fields simply not editable
    — left a genuine job change or a mistyped age with no route at all.

    This does not change the value. It marks the field as being
    re-checked, which is BGV's job to resolve; the stat itself only moves
    when the check clears.
    """
    user = current_user()
    fields = [f for f in request.form.getlist("field") if f in stats_edit.checked_fields()]
    if not fields:
        return redirect(url_for("stats_view"))

    for field in fields:
        key = stats_edit.bgv_field(field)
        existing = db.fetch_one(get_db(), "Verification",
                                user_id=user["user_id"], field=key)
        db.insert_row(get_db(), "Verification", {
            **(dict(existing) if existing else {"id": f"{user['user_id']}:{key}"}),
            "user_id": user["user_id"], "field": key,
            "status": bgv.IN_REVIEW,
            "note": "Re-check requested by the user.",
            "updated_at": str(get_clock()),
        })

    session["stats_reverifying"] = [onboarding.STAT_LABELS.get(f, f) for f in fields]
    return redirect(url_for("stats_view"))


@app.route("/vision/own-pillars", methods=["POST"])
@login_required
def vision_own_pillars():
    """Client answer 1: on the Custom plan, a member names up to four pillars of their own."""
    import vision_plans
    user = current_user()
    with evolution_service.transaction(get_db(), user["user_id"]):
        row = db.fetch_one(get_db(), "User", id=user["user_id"])
        stats = db.load_json_field(row["stats_json"], {})
        state = _stats_situation(user)
        if stats.get("vision_template") != "custom":
            _remember_form("Choose the Custom plan to add pillars of your own.", endpoint="vision_view")
        elif state.get("keenness") or state.get("live_match") or state.get("in_relationship"):
            _remember_form("Your current match or relationship holds this Vision.", endpoint="vision_view")
        else:
            own = [p for p in stats.get("vision_custom_pillars", []) if p not in request.form.getlist("remove")]
            if (request.form.get("add") or "").strip():
                own.append(request.form.get("add"))
            try:
                stats["vision_custom_pillars"] = vision_plans.validate_custom_pillars(own)
            except ApiError as exc:
                _remember_form(exc.message, endpoint="vision_view")
            else:
                row["stats_json"] = json.dumps(stats, ensure_ascii=False)
                db.insert_row(get_db(), "User", row)
    return redirect(url_for("vision_view"))


@app.route("/vision")
@login_required
def vision_view():
    user = current_user()
    entries = db.fetch_all(get_db(), "VisionEntry", user_id=user["user_id"])
    changes = db.fetch_all(get_db(), "VisionChange", user_id=user["user_id"])
    grouped: dict[str, list[dict]] = {}
    for e in entries:
        grouped.setdefault(e["element_key"], []).append(e)

    # 2026-09-09 (evening), user's report: "Why does Clicking on the
    # Vision doesn't show the User's vision preference."
    #
    # Because it never did. The screen rendered the RELATIONSHIP-stage
    # detail entries, keyed by vision.VISION_ELEMENT_KEYS ("children",
    # "cohabitation", …) — a different vocabulary from the goals chosen
    # at sign-up ("Kids", "Cohabitate", …), and empty for anyone who has
    # not reached that stage. So the screen showed six cards saying
    # "Nothing added yet" and none of the person's actual answers.
    goals = []
    for entry in (user.get("visions") or []):
        stance = entry.get("stance")
        goals.append({
            "key": entry.get("key"),
            "detail": list(stance) if isinstance(stance, list) else
                      ([stance] if stance else []),
        })

    return render_template(
        "vision.html",
        own_pillars=(user.get("stats") or {}).get("vision_custom_pillars", []),
        own_pillars_open=(user.get("stats") or {}).get("vision_template") == "custom",
        goals=goals,
        # The additive-detail half only means something once a couple is
        # working through ROAD together; before that it is six empty
        # boxes above the thing the person came to see.
        show_detail=user["journey_state"] in disclosure.RELATIONSHIP_STATES,
        element_keys=vision.VISION_ELEMENT_KEYS,
        pillar_options=vision.PILLAR_OPTIONS,
        detail_explanation=vision.VISION_DETAIL_EXPLANATION,
        rc_open=vision.rc_open(get_clock()),
        grouped=grouped,
        changes=changes,
    )


@app.route("/vision/add", methods=["POST"])
@login_required
def vision_add():
    # round3-fixes-spec.md §7.2: pillar + an optional sub_selection,
    # through the same validated evolution_service.add_vision_detail()
    # the JSON API uses — one implementation of "what Add Detail is
    # allowed to do", not a second copy that could drift from it.
    user = current_user()
    pillar = (request.form.get("pillar") or "").strip()
    sub_selection = (request.form.get("sub_selection") or "").strip() or None
    if not pillar:
        return redirect(url_for("vision_view"))
    try:
        evolution_service.add_vision_detail(get_db(), user["user_id"],
            {"request_id": uuid.uuid4().hex, "pillar": pillar, "sub_selection": sub_selection}, get_clock())
    except ApiError as exc:
        _remember_form(exc.message, endpoint="vision_view")
    return redirect(url_for("vision_view"))


@app.route("/vision/declare-change", methods=["POST"])
@login_required
def vision_declare_change():
    # round3-fixes-spec.md §7.3: add/remove sub-selections within an
    # existing pillar, disclosure- and RC-gated by
    # evolution_service.declare_vision_change() — same reasoning as
    # vision_add() above.
    user = current_user()
    pillar = (request.form.get("pillar") or "").strip()
    add = [v for v in request.form.getlist("add") if v]
    remove = [v for v in request.form.getlist("remove") if v]
    disclosed = "disclosed" in request.form
    if not pillar or (not add and not remove):
        _remember_form("A declared change needs the pillar and at least one addition or removal.",
                       endpoint="vision_view")
        return redirect(url_for("vision_view"))
    try:
        evolution_service.declare_vision_change(get_db(), user["user_id"], {
            "request_id": uuid.uuid4().hex, "pillar": pillar, "add": add, "remove": remove,
            "disclosed_to_partner": disclosed,
        }, get_clock())
    except ApiError as exc:
        _remember_form(exc.message, endpoint="vision_view")
    return redirect(url_for("vision_view"))


@app.route("/chemistry")
@login_required
def chemistry_view():
    """Chemistry is hobbies and activities — the things Guru suggests you
    try together through the DREAM stages. It is NOT the intimacy layer;
    that moved to /boundaries and /expectations, which open on their own
    schedule (see disclosure.py). Sharing one word for both was the
    confusion worth removing.
    """
    user = current_user()
    row = db.fetch_one(get_db(), "User", id=user["user_id"])
    skills = db.load_json_field(row.get("skills_json"), {}) or {}
    chosen = skills.get("activities", {})

    partner_chosen = {}
    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    active = _my_active_lockin(user["user_id"]) if user["journey_state"] == "dating" else None
    partner_id = partner_id_in(couple, user["user_id"]) if couple else (_partner_id_in_lockin(active, user["user_id"]) if active else None)
    if partner_id:
        prow = db.fetch_one(get_db(), "User", id=partner_id)
        if prow:
            partner_chosen = (db.load_json_field(prow.get("skills_json"), {}) or {}).get("activities", {})

    overlap = [
        {"activity": a, "mine": chosen[a], "theirs": partner_chosen[a]}
        for a in onboarding.ACTIVITIES
        if a in chosen and a in partner_chosen
    ]

    return render_template(
        "chemistry.html",
        activities=onboarding.ACTIVITIES,
        custom_activities=skills.get("custom_activities", []),
        min_activities=onboarding.MIN_SORTED,
        sorted_count=len(chosen),
        buckets=onboarding.BUCKETS,
        chosen=chosen,
        bucket_labels={b[0]: b[2] for b in onboarding.BUCKETS},
        by_bucket=skills.get("by_bucket", {}),
        overlap=overlap,
        has_partner=partner_id is not None,
    )


@app.route("/chemistry/activities", methods=["POST"])
@login_required
def chemistry_set_activities():
    """Client answer 4: at least 4 activities, from the catalogue or the member's own.
    Existing custom activities are kept (they used to be dropped by this form) and one
    new custom activity can be added; the same validator as the app enforces the rules."""
    uid=current_user()['user_id']
    skills=db.load_json_field(db.fetch_one(get_db(),'User',id=uid).get('skills_json'),{}) or {}
    custom=[x for x in skills.get('custom_activities',[]) if request.form.get('act__'+x)]
    submitted={a:request.form.get('act__'+a) for a in [*onboarding.ACTIVITIES,*custom] if request.form.get('act__'+a)}
    new_name=(request.form.get('new_activity') or '').strip()
    if new_name:
        custom.append(new_name)
        submitted[new_name]=request.form.get('new_activity_bucket') or ''
    keep_any=[x for x in skills.get('partner_any',[]) if x in submitted]
    try: evolution_service.save_activities(get_db(),uid,submitted,custom,keep_any)
    except ApiError as exc: _remember_form(exc.message,endpoint='chemistry_view')
    return redirect(url_for('chemistry_view'))


# ── the intimacy layer, split by when it should be asked ────────────────
# Both write the same ChemistryEntry rows through chemistry.set_entry(),
# so vision.py's Relationship-entry prerequisite check is unchanged. Only
# WHERE and WHEN they are asked has moved.

BOUNDARY_KEYS = ("physical_boundary",)
EXPECTATION_KEYS = ("intimacy_pace", "intimacy_importance", "intimacy_notes", "health_openness")


@app.route("/boundaries")
@login_required
def boundaries_view():
    """Opens once a date is set. A greeting preference is a decision about
    a specific evening with a specific person, not an abstract preference
    about a stranger — asking at sign-up gets answers people did not mean."""
    guard = unlocked_or_redirect("boundaries")
    if guard is not None:
        return guard
    user = current_user()
    entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])
    return render_template(
        "boundaries.html",
        by_key={e["key"]: e["value"] for e in entries},
        boundary_options=chemistry.PHYSICAL_BOUNDARY_OPTIONS,
    )


@app.route("/expectations")
@login_required
def expectations_view():
    """Opens after the first date. Intimacy expectations and openness to
    discussing sexual health and contraception are questions between two
    people who have met, not sign-up fields."""
    guard = unlocked_or_redirect("expectations")
    if guard is not None:
        return guard
    user = current_user()
    entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])

    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    active = _my_active_lockin(user["user_id"]) if user["journey_state"] == "dating" else None
    partner_id = partner_id_in(couple, user["user_id"]) if couple else (_partner_id_in_lockin(active, user["user_id"]) if active else None)

    mismatch = None
    if partner_id:
        mismatch = chemistry.on_chemistry_update(entries, db.fetch_all(get_db(), "ChemistryEntry", user_id=partner_id))

    # 2026-09-09: the five questions are a sequence, not a page. Which of
    # them is showing is expectations.py's decision, from the pace answer
    # and how long ago it was given — ChemistryEntry.updated_at is
    # already that timestamp, so nothing new is stored.
    by_key = {e["key"]: e["value"] for e in entries}
    pace_row = next((e for e in entries if e["key"] == expectations.PACE), None)
    pacing = expectations.state(
        by_key,
        pace_row["updated_at_hours"] if pace_row else None,
        _clock_hours(get_clock()),
    )

    return render_template(
        "expectations.html",
        by_key=by_key,
        pacing=pacing,
        pace_options=chemistry.INTIMACY_PACE_OPTIONS,
        health_options=chemistry.HEALTH_OPENNESS_OPTIONS,
        mismatch=mismatch,
        has_partner=partner_id is not None,
    )


@app.route("/vibes")
@login_required
def vibes_view():
    """The Relationship-entry chemistry keys — love language, how you each
    like to communicate, what makes you feel appreciated. Guru's material,
    so it opens with the Relationship stage."""
    guard = unlocked_or_redirect("relationship")
    if guard is not None:
        return guard
    user = current_user()
    entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])
    return render_template(
        "vibes.html",
        by_key={e["key"]: e["value"] for e in entries},
        mandatory_keys=chemistry.MANDATORY_KEYS,
    )


@app.route("/chemistry/set", methods=["POST"])
@login_required
def chemistry_set():
    user = current_user()
    key = (request.form.get("key") or "").strip()
    value = (request.form.get("value") or "").strip()
    if not key or not value:
        # The success path honours `back`; this early return did not, so a
        # blank submit bounced you from /expectations onto /chemistry.
        back = request.form.get("back")
        if back in ("boundaries_view", "expectations_view", "vibes_view"):
            return redirect(url_for(back))
        return redirect(url_for("chemistry_view"))
    row = chemistry.set_entry(user["user_id"], key, value, str(get_clock()),
                              _clock_hours(get_clock()))
    db.insert_row(get_db(), "ChemistryEntry", {"id": f"{user['user_id']}:{key}", **row})
    # Back to whichever screen asked. These keys now live on three
    # different surfaces (see disclosure.py), so a single hardcoded
    # redirect would bounce people off the page they were filling in.
    back = request.form.get("back")
    if back in ("boundaries_view", "expectations_view", "vibes_view"):
        return redirect(url_for(back))
    return redirect(url_for("chemistry_view"))


# ── The "Next Level" conversation (docs/intimacy-expectations-spec.md Part B)


@app.route("/next-level")
@login_required
def next_level_view():
    guard = unlocked_or_redirect("next_level")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))
    my_role = _my_role_in_lockin(active, user["user_id"])
    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))

    threads = db.fetch_all(get_db(), "NextLevelThread", pair_id=active["id"])
    my_entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])
    partner_entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=partner_id)
    mismatch = chemistry.on_chemistry_update(my_entries, partner_entries)

    visible = [next_level.visible_answers(t, my_role) for t in threads]

    return render_template(
        "next_level.html",
        partner=partner,
        threads=list(zip(threads, visible)),
        mismatch=mismatch,
        guru_can_offer=mismatch["offer_next_level"] and not next_level.guru_already_offered(threads),
        unlocked=escalations.unlocks_available(active["dates_completed"]),
        already_open=bool(threads),
    )


@app.route("/next-level/open", methods=["POST"])
@login_required
def next_level_open():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.next_level_action(get_db(),user['user_id'],active['id'],{},get_clock(),True)
        except ApiError: return redirect(url_for('week'))
    return redirect(url_for('next_level_view'))


@app.route("/next-level/answer", methods=["POST"])
@login_required
def next_level_answer():
    user=current_user(); active=_my_active_lockin(user['user_id'])
    if active:
        try: after_date_service.next_level_action(get_db(),user['user_id'],active['id'],{'question_key':request.form.get('question_key'),'declined':'declined' in request.form,'answer_text':(request.form.get('answer_text') or '').strip() or None},get_clock())
        except ApiError as exc: abort(exc.status)
    return redirect(url_for('next_level_view'))


# ── Relationship stage mechanics (docs/relationship-stage-spec.md Part D) ──


@app.route("/relationship")
@login_required
def relationship_view():
    guard = unlocked_or_redirect("relationship")
    if guard is not None:
        return guard
    user = current_user()
    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    if couple is None:
        return redirect(url_for("journey_view"))
    partner = named_for(user["user_id"], load_user(partner_id_in(couple, user["user_id"])))
    playbook = db.fetch_one(get_db(), "Playbook", couple_id=couple["id"], stage=couple["stage"])
    generic = db.load_json_field(playbook["tier_generic_json"], []) if playbook else []
    specific = db.load_json_field(playbook["tier_vision_json"], []) if playbook else []
    custom = db.load_json_field(playbook["tier_custom_json"], []) if playbook else []

    differences = [d for d in db.fetch_all(get_db(), "Difference", couple_id=couple["id"]) if d["raised_by"] == user["user_id"] or d["consent_to_share"]]
    open_differences = [d for d in differences if d["status"] == "open"]
    sorted_differences = [d for d in differences if d["status"] == "sorted"]

    report = db.fetch_one(get_db(), "WeeklyReport", couple_id=couple["id"], week_index=couple["stage_week_index"])
    checkpoint = journey.sixteen_week_checkpoint(couple)

    return render_template(
        "relationship.html",
        couple=couple,
        partner=partner,
        generic=generic,
        specific=specific,
        custom=custom,
        open_differences=open_differences,
        sorted_differences=sorted_differences,
        report=report,
        checkpoint=checkpoint,
        pillars=guru_relationship.PILLARS,
    )


@app.route("/relationship/playbook/add-custom", methods=["POST"])
@login_required
def relationship_playbook_add_custom():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.idea(get_db(),user['user_id'],pair['id'],{'request_id':request.form.get('request_id') or uuid.uuid4().hex,'stage':pair['stage'],'idea':request.form.get('idea')},get_clock(),False)
        except ApiError as exc: _remember_form(exc.message,endpoint='relationship_view')
    return redirect(url_for('relationship_view'))


@app.route("/relationship/romance/idea", methods=["POST"])
@login_required
def relationship_romance_idea():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.idea(get_db(),user['user_id'],pair['id'],{'request_id':request.form.get('request_id') or uuid.uuid4().hex,'stage':pair['stage'],'idea':request.form.get('idea')},get_clock(),True)
        except ApiError as exc: _remember_form(exc.message,endpoint='relationship_view')
    return redirect(url_for('relationship_view'))


@app.route("/relationship/difference/raise", methods=["POST"])
@login_required
def relationship_difference_raise():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.difference(get_db(),user['user_id'],pair['id'],{'request_id':request.form.get('request_id') or uuid.uuid4().hex,'stage':pair['stage'],'text':request.form.get('text')},get_clock())
        except ApiError as exc: _remember_form(exc.message,endpoint='relationship_view')
    return redirect(url_for('relationship_view'))


@app.route("/relationship/difference/consent", methods=["POST"])
@login_required
def relationship_difference_consent():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.difference_action(get_db(),user['user_id'],pair['id'],request.form.get('difference_id'),{'consent':'consent' in request.form},False)
        except ApiError as exc: abort(exc.status)
    return redirect(url_for('relationship_view'))


@app.route("/relationship/difference/resolve", methods=["POST"])
@login_required
def relationship_difference_resolve():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.difference_action(get_db(),user['user_id'],pair['id'],request.form.get('difference_id'),{'consent':'consent' in request.form},True)
        except ApiError as exc: abort(exc.status)
    return redirect(url_for('relationship_view'))


@app.route("/relationship/expense/check", methods=["POST"])
@login_required
def relationship_expense_check():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair:
        try: relationship_service.expense(get_db(),user['user_id'],pair['id'],{'request_id':uuid.uuid4().hex,'stage':pair['stage'],'week':pair['stage_week_index'],'strategy':request.form.get('expense_strategy'),'compliant':'compliant' in request.form},get_clock())
        except ApiError as exc: _remember_form(exc.message,endpoint='relationship_view')
    return redirect(url_for('relationship_view'))


# ── /journey ────────────────────────────────────────────────────────────


@app.route("/journey")
@login_required
def journey_view():
    user = current_user()
    # A Couple record only exists from Relationship onward (schema.sql's
    # own documented invariant) — a 'dating' user must never be shown one,
    # even if a stale row happens to reference them (e.g. left over from
    # a re-seed that reset journey_state without touching Couple). Matches
    # the same gate dashboard()/week() already use.
    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    partner = None
    road_block_count = 0
    exception_count = 0
    next_stage_name = None
    if couple:
        partner = named_for(user["user_id"], load_user(partner_id_in(couple, user["user_id"])))
        road = get_road(user["user_id"], couple["id"])
        road_block_count = len(db.load_json_field(road["routine_json"], []))
        exception_count = len(
            [e for e in db.fetch_all(get_db(), "CalendarEntry", couple_id=couple["id"]) if e["type"] in EXCEPTION_TYPES]
        )
        next_stage_name = journey.next_stage(couple["stage"])
    return render_template(
        "journey.html",
        couple=couple,
        partner=partner,
        road_block_count=road_block_count,
        exception_count=exception_count,
        next_stage=next_stage_name,
        stage_order=journey.STAGE_ORDER,
    )


@app.route("/married")
@login_required
def married_view():
    """Step 37 — the end of the journey.

    Deliberately the only screen in the product with nothing to do on it.
    Everything else asks for a decision, a signature or a slot; this one
    asks for nothing, which is the whole point of arriving. The four
    pillars keep running underneath, because a marriage is not a finish
    line — but the JOURNEY has one, and it should feel like it.
    """
    guard = unlocked_or_redirect("married")
    if guard is not None:
        return guard
    user = current_user()
    couple = find_couple_for_user(user["user_id"])
    if couple is None or couple["stage"] != "married":
        return redirect(url_for("journey_view"))
    partner_id = partner_id_in(couple, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))

    # What it took to get here, counted from the record rather than
    # asserted: every ceremony either of them completed along the way.
    signed = [
        dict(row) for row in db.fetch_all(get_db(), "Ceremony")
        if row["user_id"] in (couple["partner_a_id"], couple["partner_b_id"]) and row["completed_at"]
    ]
    by_kind: dict[str, int] = {}
    for row in signed:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1

    return render_template(
        "married.html",
        couple=couple,
        partner=partner,
        stage_order=journey.STAGE_ORDER,
        agreements=[
            {"label": ceremony.kind_meta(kind)["label"], "count": count}
            for kind, count in by_kind.items()
        ],
        total_signed=len(signed),
    )


@app.route('/journey/checkpoint', methods=['GET','POST'])
@login_required
def journey_checkpoint():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if not pair:return redirect(url_for('journey_view'))
    source=pair['stage'] if request.method=='GET' else request.form.get('source_stage')
    try:
        if request.method=='POST':
            body={'step':request.form.get('step')}
            if body['step']=='sign':body.update(signed_name=request.form.get('signed_name'),acks=request.form.getlist('acks'))
            relationship_service.checkpoint_step(get_db(),user['user_id'],pair['id'],source,body,get_clock())
        info=relationship_service.checkpoint_state(get_db(),user['user_id'],pair['id'],source)
    except ApiError as exc:
        if request.method=='POST':
            _remember_form(exc.message,endpoint='journey_checkpoint')
            return redirect(url_for('journey_checkpoint'))
        abort(exc.status,description=exc.message)
    return render_template('checkpoint.html',info=info)


@app.route("/journey/advance", methods=["POST"])
@login_required
def journey_advance():
    user=current_user(); pair=find_couple_for_user(user['user_id'])
    if pair is None:return redirect(url_for('journey_view'))
    source=request.form.get('source_stage')
    if not source:return redirect(url_for('journey_checkpoint'))
    try: relationship_service.advance(get_db(),user['user_id'],pair['id'],source,get_clock(),week_to_date(get_clock().week))
    except ApiError as exc:
        _remember_form(exc.message,endpoint='journey_checkpoint')
        return redirect(url_for('journey_checkpoint'))
    return redirect(url_for('journey_view'))


# ── /road — the ROAD pathway: Routine -> Obligations -> Availability ──────
#
# Three separate pages/steps, not one long form — Routine is captured
# first, then one-time Obligations, then Availability is DERIVED from
# both and shown to the person privately before they choose what (if
# anything) to expose to their partner.


def _couple_or_redirect():
    user = current_user()
    # Same invariant as journey_view()/week(): no Couple for a 'dating'
    # user, even if a stale row references them.
    couple = find_couple_for_user(user["user_id"]) if user["journey_state"] != "dating" else None
    return user, couple


@app.route("/road")
@login_required
def road_view():
    return redirect(url_for("road_routine"))


@app.route("/road/routine")
@login_required
def road_routine():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    road = get_road(user["user_id"], couple["id"])
    # "free" blocks are declared directly on the Availability step
    # (road_availability_add_free) — Routine only shows work/fitness, its
    # own scope.
    blocks = [b for b in db.load_json_field(road["routine_json"], []) if b["category"] != "free"]

    return render_template(
        "road_routine.html",
        steps=ROAD_STEPS,
        active_index=0,
        couple=couple,
        blocks=blocks,
        grid=weekly_grid(blocks),
        week_days=WEEK_DAYS,
    )


@app.route("/road/routine/add", methods=["POST"])
@login_required
def road_routine_add():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    category = request.form.get("category")
    if category not in ("work", "fitness"):
        abort(400)
    days = [d for d in request.form.getlist("days") if d in WEEK_DAYS]
    label = (request.form.get("label") or "").strip()
    start = request.form.get("start")
    end = request.form.get("end")
    if days and label and start and end:
        add_routine_block(user["user_id"], couple["id"], category, days, label, start, end)
    return redirect(url_for("road_routine"))


@app.route("/road/routine/remove", methods=["POST"])
@login_required
def road_routine_remove():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))
    block_id = request.form.get("block_id")
    if block_id:
        remove_routine_block(user["user_id"], couple["id"], block_id)
    return redirect(url_for("road_routine"))


@app.route("/road/obligations")
@login_required
def road_obligations():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    exceptions = sorted(
        (e for e in db.fetch_all(get_db(), "CalendarEntry", couple_id=couple["id"], owner_id=user["user_id"]) if e["type"] in EXCEPTION_TYPES),
        key=lambda e: e["starts_at"],
    )
    return render_template(
        "road_obligations.html",
        steps=ROAD_STEPS,
        active_index=1,
        couple=couple,
        exceptions=exceptions,
        exception_types=EXCEPTION_TYPES,
        travel_modes=TRAVEL_MODES,
    )


@app.route("/road/obligations/add", methods=["POST"])
@login_required
def road_obligations_add():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    exc_type = request.form.get("type")
    title = (request.form.get("title") or "").strip()
    start_date = request.form.get("start_date")
    end_date = request.form.get("end_date")
    travel_mode = request.form.get("travel_mode")
    shared = "shared" in request.form

    if exc_type in EXCEPTION_TYPES and title and start_date and end_date:
        if exc_type == "travel" and travel_mode not in TRAVEL_MODES:
            travel_mode = "solo"
        add_exception(couple["id"], user["user_id"], exc_type, title, start_date, end_date, travel_mode, shared)
    return redirect(url_for("road_obligations"))


@app.route("/road/obligations/remove", methods=["POST"])
@login_required
def road_obligations_remove():
    user,pair=_couple_or_redirect()
    if pair:
        try: road_service.remove_obligation(get_db(),user['user_id'],pair['id'],request.form.get('entry_id'))
        except ApiError as exc:abort(exc.status)
    return redirect(url_for('road_obligations'))


@app.route("/road/availability")
@login_required
def road_availability():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    road = get_road(user["user_id"], couple["id"])
    blocks = db.load_json_field(road["routine_json"], [])
    free_blocks = [b for b in blocks if b["category"] == "free"]
    derived = road_service.availability(get_db(),user["user_id"],couple["id"],week_to_date(get_clock().week),derive_availability)
    shared_keys = shared_availability_keys(user["user_id"], couple["id"])
    partner = named_for(user["user_id"], load_user(partner_id_in(couple, user["user_id"])))
    overlap = couple_availability_overlap(couple, user["user_id"])
    overlap_count = sum(len(v) for v in overlap.values())

    return render_template(
        "road_availability.html",
        steps=ROAD_STEPS,
        active_index=2,
        couple=couple,
        partner=partner,
        week_days=WEEK_DAYS,
        derived=derived,
        free_blocks=free_blocks,
        shared_keys=shared_keys,
        slot_key=_slot_key,
        shared_count=len(shared_keys),
        overlap=overlap,
        overlap_count=overlap_count,
    )


@app.route("/road/availability/add-free", methods=["POST"])
@login_required
def road_availability_add_free():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    days = [d for d in request.form.getlist("days") if d in WEEK_DAYS]
    start = request.form.get("start")
    end = request.form.get("end")
    if days and start and end:
        add_routine_block(user["user_id"], couple["id"], "free", days, "Free time", start, end)
    return redirect(url_for("road_availability"))


@app.route("/road/availability/remove-free", methods=["POST"])
@login_required
def road_availability_remove_free():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))
    block_id = request.form.get("block_id")
    if block_id:
        remove_routine_block(user["user_id"], couple["id"], block_id)
    return redirect(url_for("road_availability"))


@app.route("/road/availability/share", methods=["POST"])
@login_required
def road_availability_share():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))
    chosen_keys = set(request.form.getlist("slot"))
    set_shared_availability(user["user_id"], couple["id"], chosen_keys)
    return redirect(url_for("road_availability"))


@app.route("/road/vision")
@login_required
def road_vision():
    user, couple = _couple_or_redirect()
    if couple is None:
        return redirect(url_for("journey_view"))

    partner = named_for(user["user_id"], load_user(partner_id_in(couple, user["user_id"])))
    my_pending = [v for v in user["visions"] if v["key"] in VISION_STANCE_OPTIONS]
    partner_visions = {v["key"]: v["stance"] for v in partner["visions"] if v["key"] in VISION_STANCE_OPTIONS}

    return render_template(
        "road_vision.html",
        steps=ROAD_STEPS,
        active_index=3,
        couple=couple,
        partner=partner,
        my_pending=my_pending,
        partner_visions=partner_visions,
        stance_options=VISION_STANCE_OPTIONS,
    )


@app.route("/road/vision/set", methods=["POST"])
@login_required
def road_vision_set():
    user,pair=_couple_or_redirect()
    if pair is None:return redirect(url_for('journey_view'))
    key=request.form.get('key')
    stance=request.form.getlist('stance') if key=='Cohabitate' else request.form.get('stance')
    try:road_service.vision_set(get_db(),user['user_id'],pair['id'],{'request_id':uuid.uuid4().hex,'key':key,'stance':stance,'disclosed_to_partner':'disclosed_to_partner' in request.form},get_clock(),VISION_STANCE_OPTIONS)
    except ApiError as exc:_remember_form(exc.message,endpoint='road_vision')
    return redirect(url_for('road_vision'))


# ── /admin — simulation clock control ──────────────────────────────────
# The staggered weekly timeline (docs/dating-stage-spec.md §1) needs to be
# steppable for testing/demoing without waiting real hours — this panel
# jumps the shared SimulationClock straight to any of the week's named
# checkpoints, or to next week's Monday noon.

_ADMIN_CHECKPOINTS = [
    ("match_1", "Match 1 reveals", clock_module.MATCH_1_REVEAL),
    ("match_2", "Match 2 reveals / Match 1 closes", clock_module.MATCH_2_REVEAL),
    ("match_3", "Match 3 reveals / Match 2 closes", clock_module.MATCH_3_REVEAL),
    ("calendar_open", "Calendar opens / Match 3 closes", clock_module.CALENDAR_OPENS),
    ("calendar_close", "Calendar closes", clock_module.CALENDAR_CLOSES),
    ("dates_live", "Dates go live", clock_module.DATES_LIVE),
    ("feedback", "Feedback opens (Sun night)", clock_module.FEEDBACK_OPENS),
]



# ── Sign-up and the three-step onboarding wizard ───────────────────────
# Steps 1-5 of the Case 1 walkthrough. The draft lives in the session and
# only becomes a User row at /onboarding/finish, so an abandoned sign-up
# leaves nothing behind. journey_state starts at 'onboarding' — Segment B
# (BGV) is what promotes a user to 'dating'.

ONBOARDING_STEPS = [
    ("signup", "Sign up"),
    ("onboard_vision", "Vision"),
    ("onboard_stats", "Stats"),
    ("onboard_chemistry", "Chemistry"),
    ("onboard_done", "Verification"),
]


def _draft() -> dict:
    """The in-progress onboarding draft held in the session."""
    if "onboarding" not in session:
        session["onboarding"] = onboarding.blank_draft()
    return session["onboarding"]


def _save_draft(draft: dict) -> None:
    session["onboarding"] = draft
    session.modified = True


def _onboarding_context(step_endpoint: str, **extra):
    """Shared template context: which wizard step we're on, for the rail."""
    steps = [
        {"endpoint": endpoint, "label": label, "index": i + 1,
         "state": "done" if i < [s[0] for s in ONBOARDING_STEPS].index(step_endpoint)
                  else ("current" if endpoint == step_endpoint else "todo")}
        for i, (endpoint, label) in enumerate(ONBOARDING_STEPS)
    ]
    return {"wizard_steps": steps, "step_total": len(ONBOARDING_STEPS), **extra}


@app.route("/")
def home():
    """The front door. Signed in, you go to your dashboard; otherwise you
    start signing up. The seeded-user picker used to live here — it is
    still available at /pool for play-testing the simulation."""
    if session.get("user_id") and current_user() is not None:
        return redirect(url_for("dashboard"))
    return redirect(url_for("signup"))


def _identifier_clash(email: str | None, phone: str | None,
                      exclude_user_id: str | None = None) -> str | None:
    """Whether this email or phone already belongs to somebody else.

    Read as a query rather than trusting a unique index alone: the index
    is the backstop, and a constraint violation surfaces as a 500 rather
    than as a sentence the person can act on.
    """
    rows = []
    if email:
        rows.extend(db.fetch_all(get_db(), "Account", email=email))
    if phone:
        rows.extend(db.fetch_all(get_db(), "Account", phone=phone))
        rows.extend(db.fetch_all(get_db(), "Account", phone='+' + phone))
    rows = [r for r in rows if r["user_id"] != exclude_user_id]
    return onboarding.duplicate_identifier(
        email, phone,
        {r["email"] for r in rows if r["email"]},
        # adithya-merge (found in review): compare digits, as the docstring of duplicate_identifier
        # promises ("+91 98765 43210 and 919876543210 the same number"); the "+" lookup could never match.
        {"".join(ch for ch in r["phone"] if ch.isdigit()) for r in rows if r["phone"]},
    )


@app.route("/signup", methods=["GET", "POST"])
def signup():
    """Step 1. Phone and email, neither validated — Case 1's unvalidated
    front door. Shape hints are shown, nothing is enforced, EXCEPT that
    an identifier already in use is refused (2026-09-09 evening)."""
    draft = _draft()
    error = None
    hints = {}

    if request.method == "POST":
        result = onboarding.normalise_identifiers(request.form.get("email"), request.form.get("phone"))
        taken = _identifier_clash(result["email"], result["phone"])
        if result["ok"] and taken is None:
            draft["email"] = result["email"]
            draft["phone"] = result["phone"]
            _save_draft(draft)
            return redirect(url_for("onboard_vision"))
        error = onboarding.DUPLICATE_MESSAGE[taken] if taken else result["error"]
        hints = result
        # Keep what they typed. Refusing a duplicate and clearing the box
        # is two punishments for one mistake.
        draft = {**draft, "email": result["email"], "phone": result["phone"]}

    return render_template(
        "signup.html",
        **_onboarding_context("signup", draft=draft, error=error, hints=hints),
    )


@app.route("/onboarding/vision", methods=["GET", "POST"])
def onboard_vision():
    """Step 2. The four end goals. Intimacy is mandatory with 1-2 kinds,
    plus at least one of Kids / Cohabitate / Travel together, and Kids
    requires Physical — the same rules generate_users enforces."""
    draft = _draft()
    error = None
    submitted = None

    if request.method == "POST":
        # 2026-09-09, user's rule: "Retain/remember selections if
        # 'Continue to Stats' fails." On a failed validation this used to
        # fall through to `draft.get("vision")` — which validation had
        # just declined to write — so the screen came back empty and the
        # error read as "start again" rather than "fix this one thing".
        submitted = {
            "intimacy_kinds": request.form.getlist("intimacy_kinds"),
            "other_keys": request.form.getlist("other_keys"),
            **{field: request.form.getlist(field)
               for field in onboarding.DETAIL_FIELD.values()},
        }
        # 2026-09-10: the Marriage preset. Applied on the SERVER as well
        # as in the browser, so the one-tick shortcut works with the
        # script disabled — and so it goes through exactly the same
        # validate_vision() as a hand-made selection.
        preset = onboarding.preset_selection(request.form.get("preset") or "")
        if preset:
            submitted = {**submitted, **preset}
        result = onboarding.validate_vision(
            submitted["intimacy_kinds"],
            submitted["other_keys"],
            submitted["cohabit_focus"],
            submitted["kids_route"],
        )
        if result["ok"]:
            draft["vision"] = {
                "intimacy_kinds": result["intimacy_kinds"],
                "other_keys": result["other_keys"],
                "cohabit_focus": result["cohabit_focus"],
                "kids_route": result["kids_route"],
            }
            _save_draft(draft)
            return redirect(url_for("onboard_stats"))
        error = result["error"]
        # A sub-option selects its parent, so show that as ticked even on
        # a rejected submit — otherwise the screen argues with the rule.
        submitted["other_keys"] = onboarding.selected_goals(
            submitted["other_keys"],
            {goal: submitted[field] for goal, field in onboarding.DETAIL_FIELD.items()})

    # What they just sent beats what was last saved. A rejected submission
    # is still the most recent thing they said.
    saved = submitted if submitted is not None else (draft.get("vision") or {})
    return render_template(
        "onboard_vision.html",
        **_onboarding_context(
            "onboard_vision",
            error=error,
            intimacy_kinds=onboarding.INTIMACY_KINDS,
            chosen_kinds=saved.get("intimacy_kinds", []),
            chosen_others=saved.get("other_keys", []),
            # One entry per goal, from onboarding.DETAILED_GOALS, so the
            # form and the validation cannot disagree about what exists.
            goals=[{
                "key": goal,
                "options": options,
                "field": onboarding.DETAIL_FIELD[goal],
                "hint": onboarding.DETAIL_HINT[goal],
                "chosen": saved.get(onboarding.DETAIL_FIELD[goal], []),
            } for goal, options in onboarding.DETAILED_GOALS.items()],
            # round3-fixes-spec.md §7.1: Travel together — ticked in
            # chosen_others like any other pillar, but no sub-option form
            # of its own, so the template needs to know it exists at all.
            simple_goals=onboarding.SIMPLE_GOALS,
            vision_detail_explanation=onboarding.VISION_DETAIL_EXPLANATION,
        ),
    )


@app.route("/onboarding/stats", methods=["GET", "POST"])
def onboard_stats():
    """Step 3. Stats, with the salary → bracket derivation. Only the
    bracket is ever shown to anyone else; the salary itself is not stored
    on the User row at all."""
    draft = _draft()
    error = None
    submitted = {}

    if request.method == "POST":
        # to_dict() keeps only the first value of a repeated field, which
        # silently drops every multi-select but the first choice. Read
        # each one with getlist so "Italian, Thai" survives as both.
        submitted = {
            **request.form.to_dict(),
            # Every multi-value field, not just the two declared groups —
            # budget and ethnicity joined them on 2026-09-09 (evening).
            **{key: request.form.getlist(key)
               for key in onboarding.MULTI_VALUE_STATS},
        }
        result = onboarding.validate_stats(submitted)
        if result["ok"]:
            draft["stats"] = result["stats"]
            draft["city"] = result["city"]
            draft["gender"] = result["gender"]
            _save_draft(draft)
            return redirect(url_for("onboard_chemistry"))
        error = result["error"]

    saved = draft.get("stats") or {}
    return render_template(
        "onboard_stats.html",
        **_onboarding_context(
            "onboard_stats",
            error=error,
            submitted=submitted,
            saved=saved,
            saved_city=draft.get("city"),
            saved_gender=draft.get("gender"),
            numeric_stats=onboarding.NUMERIC_STATS,
            choice_stats=onboarding.CHOICE_STATS,
            optional_numeric_stats=onboarding.OPTIONAL_NUMERIC_STATS,
            optional_choice_stats=onboarding.OPTIONAL_CHOICE_STATS,
            optional_multi_stats=onboarding.OPTIONAL_MULTI_STATS,
            cities=onboarding.CITIES_FOR_SIGNUP,
            genders=onboarding.GENDERS_FOR_SIGNUP,
            multi_stats=onboarding.MULTI_STATS,
            income_bands=onboarding.INCOME_BANDS,
            mandatory_labels=onboarding.MANDATORY_FIELD_LABELS,
            multi=onboarding.MULTI_VALUE_STATS,
            caps=onboarding.MULTI_VALUE_LIMIT,
            # City decides currency, which languages lead the list, and
            # which diets do. Asking for any of that separately is a
            # question the city already answered.
            locale=locale_defaults.defaults_for(
                submitted.get("city") or draft.get("city") or onboarding.CITIES_FOR_SIGNUP[0]),
        ),
    )


@app.route("/onboarding/chemistry", methods=["GET", "POST"])
def onboard_chemistry():
    """Step 4. Sort activities into four buckets. Not to be confused with
    chemistry.py, which is the Relationship-entry intimacy layer — this
    step writes User.skills_json."""
    draft = _draft()
    error = None

    if request.method == "POST":
        submitted = {activity: request.form.get(f"act__{activity}") for activity in onboarding.ACTIVITIES}
        submitted = {a: b for a, b in submitted.items() if b}
        result = onboarding.validate_activities(submitted)
        draft["activities"] = submitted
        _save_draft(draft)
        if result["ok"]:
            return redirect(url_for("onboard_finish"))
        error = result["error"]

    return render_template(
        "onboard_chemistry.html",
        **_onboarding_context(
            "onboard_chemistry",
            error=error,
            activities=onboarding.ACTIVITIES,
            buckets=onboarding.BUCKETS,
            chosen=draft.get("activities", {}),
            min_sorted=onboarding.MIN_SORTED,
        ),
    )


@app.route("/onboarding/finish", methods=["GET", "POST"])
def onboard_finish():
    """Step 5. Write the User and Account rows, sign the person in, and
    hand off to verification. This is the only place in the wizard that
    touches the database."""
    draft = _draft()

    if not draft.get("vision"):
        return redirect(url_for("onboard_vision"))
    if not draft.get("stats"):
        return redirect(url_for("onboard_stats"))
    if not onboarding.validate_activities(draft.get("activities", {}))["ok"]:
        return redirect(url_for("onboard_chemistry"))

    if request.method == "POST":
        # Re-checked at the write, not only at /signup: the two are
        # minutes apart, and someone can have the wizard open twice.
        taken = _identifier_clash(draft.get("email"), draft.get("phone"))
        if taken is not None:
            _remember_form(onboarding.DUPLICATE_MESSAGE[taken], endpoint="signup")
            return redirect(url_for("signup"))

        user_id = onboarding.new_user_id()
        visions = onboarding.build_visions(
            draft["vision"]["intimacy_kinds"],
            draft["vision"]["other_keys"],
            draft["vision"].get("cohabit_focus"),
            draft["vision"].get("kids_route"),
        )
        user_row = onboarding.build_user_row(
            user_id=user_id,
            city=draft["city"],
            gender=draft["gender"],
            stats=draft["stats"],
            visions=visions,
            activities=draft["activities"],
        )
        db.insert_row(get_db(), "User", user_row)
        db.insert_row(
            get_db(),
            "Account",
            onboarding.account_row(user_id, draft.get("email"), draft.get("phone"), str(get_clock())),
        )

        session.pop("onboarding", None)
        session["user_id"] = user_id
        return redirect(url_for("dashboard"))

    return render_template(
        "onboard_done.html",
        **_onboarding_context(
            "onboard_done",
            draft=draft,
            visions=onboarding.build_visions(
                draft["vision"]["intimacy_kinds"],
                draft["vision"]["other_keys"],
                draft["vision"].get("cohabit_focus"),
                draft["vision"].get("kids_route"),
            ),
            skills=onboarding.build_skills(draft["activities"]),
            bucket_labels={b[0]: b[2] for b in onboarding.BUCKETS},
            income_band=draft["stats"]["income_band"],
        ),
    )


# ── confirming a contact, for new sign-ups only ────────────────────────────
# 2026-09-10, user's rule: "For the existing/simulated users can we leave
# the email/phone verification for now. Can we do this as a process for
# the new users signup."


def _account_for(user_id: str) -> dict | None:
    row = db.fetch_one(get_db(), "Account", user_id=user_id)
    return dict(row) if row else None


def _latest_challenge(user_id: str, channel: str) -> dict | None:
    rows = [dict(r) for r in db.fetch_all(get_db(), "SignupVerification",
                                          user_id=user_id, channel=channel)]
    rows.sort(key=lambda r: r.get("sent_at") or "")
    return rows[-1] if rows else None


def verification_status(user_id: str) -> dict:
    return signup_verification.status(_account_for(user_id))


def contact_verified(user_id: str) -> bool:
    """The gate. False only for an account created since this existed
    that has confirmed neither channel."""
    return signup_verification.matching_satisfied(_account_for(user_id))


@app.route("/verify-contact", methods=["GET"])
@login_required
def verify_contact():
    user = current_user()
    state = verification_status(user["user_id"])
    # `remembered` reaches the template through the context processor,
    # which is where every other screen reads its error from.
    return render_template("verify_contact.html", state=state,
                           sent=session.pop("verification_shown_code", None),
                           channel_sent=session.pop("verification_channel", None))


@app.route("/verify-contact/send", methods=["POST"])
@login_required
def verify_contact_send():
    user = current_user()
    channel = (request.form.get("channel") or "").strip()
    account = _account_for(user["user_id"])
    if channel not in signup_verification.CHANNELS or not (account or {}).get(channel):
        _remember_form("There is nothing to send a code to on that channel.",
                       endpoint="verify_contact")
        return redirect(url_for("verify_contact"))

    previous = _latest_challenge(user["user_id"], channel)
    if not signup_verification.can_resend(previous):
        _remember_form(
            f"A code went out less than a minute ago. Give it "
            f"{signup_verification.RESEND_COOLDOWN_SECONDS} seconds before asking again.",
            endpoint="verify_contact")
        return redirect(url_for("verify_contact"))

    code = signup_verification.new_code()
    row = signup_verification.challenge_row(
        user["user_id"], channel, account[channel], code)
    db.insert_row(get_db(), "SignupVerification", row)
    get_db().commit()

    outcome = signup_verification.deliver(channel, account[channel], code)
    # Nothing is sent yet, so the code is shown on screen and the screen
    # says so. A page claiming to have sent an SMS it did not send is
    # worse than one that admits the channel is not built.
    if outcome.get("show_on_screen"):
        session["verification_shown_code"] = outcome["show_on_screen"]
        session["verification_channel"] = channel
    return redirect(url_for("verify_contact"))


@app.route("/verify-contact/check", methods=["POST"])
@login_required
def verify_contact_check():
    user = current_user()
    channel = (request.form.get("channel") or "").strip()
    if channel not in signup_verification.CHANNELS:
        abort(400)

    row = _latest_challenge(user["user_id"], channel)
    verdict = signup_verification.check(row, request.form.get("code", ""))

    if row is not None and verdict["reason"] == "wrong":
        # Count the try. Without this the attempt cap is decoration.
        db.insert_row(get_db(), "SignupVerification",
                      {**row, "attempts": int(row.get("attempts") or 0) + 1})

    if not verdict["ok"]:
        get_db().commit()
        _remember_form(verdict["message"], endpoint="verify_contact")
        return redirect(url_for("verify_contact"))

    db.insert_row(get_db(), "SignupVerification",
                  {**row, "consumed_at": str(get_clock())})
    account = _account_for(user["user_id"])
    db.insert_row(get_db(), "Account",
                  {**account, f"verified_{channel}": 1})
    get_db().commit()
    return redirect(url_for("dashboard"))


@app.route("/onboarding/restart", methods=["POST"])
def onboard_restart():
    session.pop("onboarding", None)
    return redirect(url_for("signup"))



# ── Segment B: background verification ─────────────────────────────────
# Steps 6-8 of the Case 1 walkthrough. The provider is stubbed; bgv.py's
# simulate_provider_callback() is the one function a real vendor replaces.


def _verification_statuses(user_id: str) -> dict:
    """This user's field statuses, seeding the rows on first look so the
    screen always has something to render."""
    rows = db.fetch_all(get_db(), "Verification", user_id=user_id)
    if not rows:
        for row in bgv.new_verification_rows(user_id, str(get_clock())):
            db.insert_row(get_db(), "Verification", row)
        rows = db.fetch_all(get_db(), "Verification", user_id=user_id)
    return bgv.statuses_from_rows(rows)


def _save_verification(user_id: str, statuses: dict) -> None:
    """Persist the field statuses, then roll them up into the User row's
    bgv_status and promote the user if verification just completed."""
    if bgv.is_verified(statuses):
        import self_signup
        if self_signup.invalid_basics(self_signup.parts(get_db(), user_id)[1]):
            return
    stamp = str(get_clock())
    for field, status in statuses.items():
        db.insert_row(
            get_db(), "Verification",
            {"id": f"{user_id}:{field}", "user_id": user_id, "field": field,
             "status": status, "note": None, "updated_at": stamp},
        )

    row = dict(db.fetch_one(get_db(), "User", id=user_id))
    row["bgv_status"] = bgv.aggregate_status(statuses)
    promoted = bgv.promotion_for(row["journey_state"], statuses)
    if promoted:
        row["journey_state"] = promoted
    db.insert_row(get_db(), "User", row)


@app.route("/verify")
@login_required
def verify_view():
    import verification_payment
    user = current_user()
    uid = user["user_id"]
    statuses = _verification_statuses(uid)
    pay = verification_payment.view(get_db(), uid)
    needs_payment = bool(pay.get("required") and not pay.get("can_begin"))
    return render_template(
        "verify.html",
        fields=bgv.field_view(statuses),
        action=bgv.next_action(statuses),
        account_status=bgv.aggregate_status(statuses),
        outcomes=[{"key": k, "label": v} for k, v in bgv.OUTCOME_LABELS.items()],
        is_verified=bgv.is_verified(statuses),
        needs_payment=needs_payment,
        pay_amount=pay.get("amount") or 0,
        pay_label=pay.get("label") or "Verification",
        pay_test=bool(pay.get("test_payment")),
    )


@app.route("/verify/pay", methods=["POST"])
@login_required
def verify_pay():
    """Web checkout gate: send the member to the hosted PayU checkout when
    verification is unpaid. Same payment the app uses; no-op once already paid."""
    import uuid as _uuid
    import verification_payment
    import billing_catalog as _catalog
    user = current_user()
    uid = user["user_id"]
    pay = verification_payment.view(get_db(), uid)
    if not pay.get("required") or pay.get("can_begin"):
        return redirect(url_for("verify_view"))          # nothing to pay / already paid
    try:
        if _catalog.mode() in _catalog.CHECKOUT_MODES:   # test / live: the app's PayU flow
            import pay_service
            result = pay_service.create_order(get_db(), uid, "verification",
                                              idempotency_key=_uuid.uuid4().hex)
            if result.get("state") == "checkout" and result.get("checkout_path"):
                return redirect(result["checkout_path"])
    except Exception:
        pass
    return redirect(url_for("verify_view"))


@app.route("/verify/start", methods=["POST"])
@login_required
def verify_start():
    import verification_payment
    user = current_user()
    uid = user["user_id"]
    if __import__('launch_controls').checks_skipped():
        return redirect(url_for("dashboard"))            # BGV is switched off: nothing to verify
    if not verification_payment.view(get_db(), uid).get("can_begin"):
        return redirect(url_for("verify_view"))          # payment required before BGV
    statuses = bgv.start_review(_verification_statuses(uid))
    _save_verification(uid, statuses)
    return redirect(url_for("verify_view"))


@app.route("/verify/simulate", methods=["POST"])
@login_required
def verify_simulate():
    """Stands in for the provider's webhook. A real integration deletes
    this route and receives the callback instead — everything downstream
    of bgv.simulate_provider_callback() stays as it is."""
    user = current_user()
    outcome = request.form.get("outcome", "all_pass")
    if outcome not in bgv.OUTCOMES or not __import__('launch_controls').bgv_enabled():
        return redirect(url_for("verify_view"))
    statuses = bgv.simulate_provider_callback(_verification_statuses(user["user_id"]), outcome)
    _save_verification(user["user_id"], statuses)
    return redirect(url_for("verify_view"))


# ── Segment C: the demo clock and the scripted partner ─────────────────
# The week machine gates on a simulated clock only the admin screen could
# move. This lets a viewer walk Monday into Tuesday from inside the
# journey, which is what makes steps 9-13 reachable at all.


@app.route("/demo/advance", methods=["POST"])
def demo_advance():
    if not demo.is_enabled():
        abort(404)
    step = request.form.get("step", "day")
    if step in demo.STEP_HOURS:
        set_clock(demo.advance(get_clock(), step))
    back = auth.safe_next(request.form.get("back") or auth.local_referrer())
    return redirect(back)


@app.route("/demo/partner", methods=["POST"])
@login_required
def demo_partner():
    """Put one counterpart in the pool who is guaranteed to match this
    user, in both directions. Built to satisfy matching.fits_filters, not
    to bypass it — demo.verify_pairing() runs the real function, and this
    refuses rather than seeding a partner who would not actually match."""
    if not demo.is_enabled():
        abort(404)
    user = current_user()
    partner_id = demo.partner_id_for(user["user_id"])
    partner = demo.build_partner_for(user, partner_id)

    checks = demo.verify_pairing(user, partner)
    if not all(checks.values()):
        return render_template("demo_partner_failed.html", checks=checks, user=user), 409

    row = to_user_row(partner, journey_state="dating")
    row["bgv_status"] = "verified"
    db.insert_row(get_db(), "User", row)
    for field in bgv.FIELD_KEYS:
        db.insert_row(
            get_db(), "Verification",
            {"id": f"{partner_id}:{field}", "user_id": partner_id, "field": field,
             "status": bgv.VERIFIED, "note": "demo partner", "updated_at": str(get_clock())},
        )
    return redirect(url_for("week"))


# ── Segment D: the four fees ───────────────────────────────────────────
# Only the explicit waiver or verified PayU entitlements clear a gate.


def _payment_scope(user: dict, purpose: str) -> str | None:
    """What this fee is being charged FOR. A fee is never 'paid forever':
    the availability fee is per date, so the next date charges again."""
    if purpose == payments.GURU:
        return f"week-{get_week_number()}"
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return None
    if purpose == payments.AVAILABILITY:
        return planning_service.availability_scope(get_db(), active["id"])
    if purpose == payments.AGREEMENT:
        plan = _dateplan_for_lockin(active["id"])
        return plan["id"] if plan else None
    if purpose == payments.STAGE_GATE:
        return active["id"]
    return None


def _fee_satisfied(user_id: str, purpose: str, scope_id: str) -> bool:
    import billing_service
    return billing_service.fee_satisfied(get_db(), user_id, purpose, scope_id)


def _payment_required_response():
    if billing_catalog.mode() == 'disabled':
        abort(403, description='Payment is required and checkout is unavailable.')
    return redirect('/billing')


def _require_payment(user: dict, purpose: str):
    """Return a checkout response when a fee is due, or None when satisfied."""
    scope_id = _payment_scope(user, purpose)
    if scope_id is None:
        abort(403, description='Payment scope is unavailable.')
    if _fee_satisfied(user["user_id"], purpose, scope_id):
        return None
    return _payment_required_response()


# ═══════════════════════════════════════════════════════════════════════
#  SEGMENTS E, F, G — the ceremony, the debrief, and Guru's hub
# ═══════════════════════════════════════════════════════════════════════


# ── Segment E: the ceremony ────────────────────────────────────────────
# playbook -> sign -> face -> verified. Six occasions, one implementation
# (ceremony.py), because building it six times means six places to get the
# rules slightly different in.


def _ceremony_scope(kind: str) -> str | None:
    """What this ceremony is ABOUT for this user right now. The same kind
    recurs — a new agreement for every date, a new checkpoint for every
    stage — so the scope is what keeps them apart."""
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return None
    if kind == ceremony.DATE_AGREEMENT:
        plan = _dateplan_for_lockin(active["id"])
        return plan["id"] if plan else None
    return active["id"]


def _ceremony_signatories(peers: list[dict]) -> list[dict]:
    """Both parties and where each stands, for the block at the foot of
    the playbook.

    2026-09-09, user's rule: "this needs to have digital signature of both
    parties at the bottom." An agreement that ends at its last clause
    shows no evidence it was ever signed — you had to infer it from a
    banner further up. Ordered with the reader first, and a party who has
    not signed is shown as awaited rather than omitted, because the empty
    half is the informative half.
    """
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return []
    by_user = {p["user_id"]: p for p in peers}
    partner_id = _partner_id_in_lockin(active, user["user_id"])

    out = []
    for user_id, is_me in ((user["user_id"], True), (partner_id, False)):
        row = by_user.get(user_id)
        who = load_user(user_id)
        signed_name = (row or {}).get("signed_name")
        # 2026-09-10: the template used to prefer signed_name over the
        # masked one, so the moment a partner signed, their real legal
        # name replaced the mask and appeared on the other person's
        # screen. Signing disclosed exactly what the mask exists to hide.
        #
        # Your own signature is always shown to you in full — it is your
        # name. Theirs is initialled until you have met, on the same
        # _have_met() rule as everywhere else, and the full name is still
        # recorded against the signature either way.
        out.append({
            "is_me": is_me,
            "name": (named_for(user["user_id"], who) or {}).get("name", MASKED_NAME),
            "signed_name": signed_name,
            "signed_display": ceremony.signature_display(
                signed_name,
                revealed=is_me or _have_met(user["user_id"], user_id)),
            "signed_at": (row or {}).get("signed_at"),
            "face_verified": bool((row or {}).get("face_verified")),
            "complete": bool(row) and ceremony.is_complete(row),
        })
    return out


def _ceremony_state(kind: str, scope_id: str) -> dict:
    user = current_user()
    row = db.fetch_one(get_db(), "Ceremony", user_id=user["user_id"], kind=kind, scope_id=scope_id)
    if row is None:
        row = ceremony.new_state(user["user_id"], kind, scope_id, str(get_clock()))
        db.insert_row(get_db(), "Ceremony", row)
    return dict(row)


def _save_ceremony(state: dict) -> dict:
    if ceremony.is_complete(state):
        state = ceremony.complete(state, str(get_clock()))
    db.insert_row(get_db(), "Ceremony", _bool_ints(state))
    return state


def _date_ceremony_context(scope_id: str) -> dict:
    """Fill the seven clauses from what both people already told us.
    Nothing here is typed by hand — the agreement is a readback."""
    user = current_user()
    plan = db.fetch_one(get_db(), 'DatePlan', id=scope_id)
    active = db.fetch_one(get_db(), 'LockIn', id=plan['lockin_id']) if plan else None
    if plan is None or active is None or user['user_id'] not in (active['user_a'], active['user_b']):
        return {}
    entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])
    greeting = {e["key"]: e["value"] for e in entries}.get("physical_boundary")
    partner = load_user(_partner_id_in_lockin(active, user["user_id"]))
    import suggest_restaurants
    return {
        "restaurant": suggest_restaurants.agreement_venue(get_db(), plan),
        "slot": humanise_slot(plan.get("datetime")),
        "meal": plan.get("meal"),
        "cuisine": plan.get("cuisine"),
        "budget": plan.get("budget_estimate"),
        "bill_split": dateplan.BILL_SPLIT_LABELS.get(plan.get("bill_split"), plan.get("bill_split")),
        "my_diet": (user.get("stats") or {}).get("diet"),
        "their_diet": (partner.get("stats") or {}).get("diet") if partner else None,
        "greeting": greeting,
        # 2026-09-09: clause 1 names the parties, per the sample
        # playbook's section 1. An agreement between "First party" and
        # "Second party" is a template; one with two names on it is an
        # agreement.
        "my_name": with_view_fields(user)["name"],
        "partner_name": (named_for(user["user_id"], partner) or {}).get("name"),
        "cancellation_fee": payments.amount_label(payments.CANCELLATION),
        "notice_hours": dateplan.CANCELLATION_NOTICE_HOURS,
    }


@app.route("/ceremony/<kind>")
@login_required
def ceremony_view(kind):
    if kind not in ceremony.KINDS:
        abort(404)
    guard = unlocked_or_redirect("ceremony")
    if guard is not None:
        return guard
    scope_id = _ceremony_scope(kind)
    if scope_id is None:
        return redirect(url_for("guru_view"))

    state = _ceremony_state(kind, scope_id)
    meta = ceremony.kind_meta(kind)

    # The ceremony uses the same server-side fee policy as its POST gate.
    fee_gate = None
    if meta["fee"]:
        fee_scope = _payment_scope(current_user(), meta["fee"])
        if fee_scope is None or not _fee_satisfied(current_user()["user_id"], meta["fee"], fee_scope):
            fee_gate = meta["fee"]

    ctx = _date_ceremony_context(scope_id) if kind == ceremony.DATE_AGREEMENT else {}
    peers = [dict(p) for p in db.fetch_all(get_db(), "Ceremony", kind=kind, scope_id=scope_id)]

    return render_template(
        "ceremony.html",
        back_to=_link_to(CEREMONY_PARENT[kind]),
        kind=kind,
        meta=meta,
        state=state,
        step=ceremony.next_step(state),
        steps=ceremony.progress(state),
        acks=ceremony.acks_for(kind),
        signed_acks=ceremony.signed_acks(state),
        unsigned=request.args.get("unsigned") == "1",
        clauses=(ceremony.document_view(state, [])['clauses']
                 if kind == ceremony.DATE_AGREEMENT and state.get('document_json')
                 else ceremony.clauses_for(kind, ctx)),
        complete=ceremony.is_complete(state),
        fee_gate=fee_gate,
        billing_available=billing_catalog.mode() != 'disabled',
        face_failed=request.args.get("face") == "failed",
        signatories=_ceremony_signatories(peers),
        waiting_on_partner=(
            ceremony.is_complete(state)
            and len([p for p in peers if ceremony.is_complete(p)]) < 2
        ),
    )


@app.route("/ceremony/<kind>/step", methods=["POST"])
@login_required
def ceremony_step(kind):
    """One route for all three actions. Which step runs is decided by
    ceremony.next_step(), never by which form was posted — you cannot sign
    a playbook you have not opened, whatever the request body says."""
    import identity_capture
    if identity_capture.enabled():
        abort(409, description='Use the updated mobile app for identity capture and agreement signing.')
    if kind not in ceremony.KINDS:
        abort(404)
    guard = unlocked_or_redirect("ceremony")
    if guard is not None:
        return guard
    scope_id = _ceremony_scope(kind)
    if scope_id is None:
        return redirect(url_for("guru_view"))

    meta = ceremony.kind_meta(kind)
    if meta["fee"]:
        # Segment I: the ₹2,999 stage-gate fee is charged HERE, at the
        # checkpoint's ceremony, rather than sitting in the fee table
        # unconnected at both ends as it did before.
        gate = _require_payment(current_user(), meta["fee"])
        if gate is not None:
            return gate

    if kind == ceremony.DATE_AGREEMENT:
        state = planning_service.agreement_state(get_db(), current_user()['user_id'], scope_id, str(get_clock()))
        step = request.form.get('step') or ceremony.next_step(state)
        if step == ceremony.DONE:
            return redirect(url_for('ceremony_view', kind=kind))
        body = {'step': step}
        if step == ceremony.SIGN:
            body.update(signed_name=request.form.get('signed_name', ''), acks=request.form.getlist('acks'))
        try:
            planning_service.agreement(get_db(), current_user()['user_id'], scope_id, body, str(get_clock()),
                lambda who: dateplan.verify_face(who, seed=uuid.uuid4().hex),
                ceremony.clauses_for(kind, _date_ceremony_context(scope_id)))
        except ApiError as exc:
            if exc.code == 'validation_error':
                _remember_form(endpoint='ceremony_view')
                return redirect(url_for('ceremony_view', kind=kind, unsigned='1'))
            if exc.code == 'face_simulation_failed':
                return redirect(url_for('ceremony_view', kind=kind, face='failed'))
            abort(exc.status, description=exc.message)
        return redirect(url_for('ceremony_view', kind=kind))

    state = _ceremony_state(kind, scope_id)
    step = ceremony.next_step(state)
    face_failed = False

    if step == ceremony.PLAYBOOK:
        state = ceremony.ack_playbook(state)
    elif step == ceremony.SIGN:
        state = ceremony.sign(
            state, request.form.get("signed_name", ""),
            request.form.getlist("acks"), str(get_clock()),
        )
        if ceremony.next_step(state) == ceremony.SIGN:
            # Refused — a blank name or an unticked term. Say which rather
            # than bouncing them back to an unchanged page with no reason.
            # The ticked terms come back; the typed name does not (see
            # form_memory.NEVER_REMEMBER — re-filling a signature would
            # mean the second attempt was signed by the first attempt's
            # keystrokes).
            _remember_form(endpoint="ceremony_view")
            return redirect(url_for("ceremony_view", kind=kind, unsigned="1"))
    elif step == ceremony.FACE:
        # Reuses the existing stub rather than adding a second one. A fresh
        # seed every attempt, so a retry is a genuinely new draw — the
        # /plan/sign flow had to grow that fix after a user could get
        # permanently stuck repeating one deterministic failure.
        if dateplan.verify_face(current_user()["user_id"], seed=uuid.uuid4().hex):
            state = ceremony.capture_face(state)
        else:
            face_failed = True

    state = _save_ceremony(state)

    # Each ceremony writes back into whatever row the rest of the app
    # already reads, so nothing downstream had to learn about Ceremony.
    if ceremony.is_complete(state):
        if kind == ceremony.DATE_AGREEMENT:
            _mirror_date_signature()
        elif kind == ceremony.RELATIONSHIP_ENTRY:
            _mirror_gate_consent()
        elif kind == ceremony.STAGE_GATE:
            _mirror_stage_gate()

    if face_failed:
        return redirect(url_for("ceremony_view", kind=kind, face="failed"))
    return redirect(url_for("ceremony_view", kind=kind))


# 2026-09-09, user's rule: "Again there is no way to go back to where you
# were before." The ceremony is entered from four different places, so it
# is the one screen whose parent cannot live in disclosure.PARENT — it
# depends on what is being agreed to.

CEREMONY_PARENT = {
    ceremony.DATE_AGREEMENT:     "plan_view",
    ceremony.CONTACT_SHARE:      "after_date_view",
    ceremony.HOME_INVITE:        "escalations_view",
    ceremony.RELATIONSHIP_ENTRY: "gate_view",
    ceremony.STAGE_GATE:         "gate_view",
}


def _ceremony_pair_state(kind: str, scope_id: str, active: dict) -> dict:
    """Where a two-sided ceremony stands for this pair.

    Segment G's whole shape: a ceremony gates the thing it is about, and
    one signature gates nothing. Both flows — contact sharing and the home
    invite — ask this the same question rather than each inventing its own
    idea of "signed".
    """
    rows = [dict(r) for r in db.fetch_all(get_db(), "Ceremony", kind=kind, scope_id=scope_id)]
    mine = next((r for r in rows if r["user_id"] == current_user()["user_id"]), None)
    return {
        "kind": kind,
        "mine_complete": mine is not None and ceremony.is_complete(mine),
        "both_complete": ceremony.both_complete(rows, active["user_a"], active["user_b"]),
        "url": url_for("ceremony_view", kind=kind),
        "label": ceremony.kind_meta(kind)["label"],
    }


def _mirror_date_signature() -> None:
    """A completed date agreement is a signed DatePlan.

    dateplan.is_confirmed() / payment_open() / the whole feedback cycle all
    read Signature rows. Rather than teach them about Ceremony, the
    ceremony writes the row they already expect — face_verified is True
    because the ceremony's own face step has just passed, and every ack is
    True because the playbook it acknowledged contains all four."""
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    plan = _dateplan_for_lockin(active["id"]) if active else None
    if plan is None:
        return
    # The ceremony's ack keys for a date agreement are dateplan.ACK_FIELDS,
    # deliberately, so what gets mirrored is what the person actually
    # ticked rather than a blanket True. ceremony.sign() will not complete
    # without all four, so this is always full — but it is full because
    # they said so, not because this line says so.
    ticked = set(ceremony.signed_acks(_ceremony_state(ceremony.DATE_AGREEMENT, plan["id"])))
    sig = dateplan.sign(
        plan["id"], user["user_id"],
        {field: field in ticked for field in dateplan.ACK_FIELDS},
        signed_at=str(get_clock()), face_verified=True,
    )
    db.insert_row(get_db(), "Signature",
                  {"id": f"{plan['id']}:{user['user_id']}", **_bool_ints(sig)})
    signatures = db.fetch_all(get_db(), "Signature", dateplan_id=plan["id"])
    if dateplan.is_confirmed(signatures, active["user_a"], active["user_b"]) and plan["status"] != "confirmed":
        db.insert_row(get_db(), "DatePlan", {**plan, "status": "confirmed"})


def _mirror_stage_gate() -> None:
    """Ceremonies #5 and #6 — the Engaged and Married checkpoints.

    Same kind, different scope: stage_gate is scoped to the LockIn, so
    each stage's checkpoint is its own row and signing for one never reads
    as signing for the next.
    """
    _mirror_gate_consent()


# ── Segment F: the post-date debrief ───────────────────────────────────
# The rules already existed — guru_dating enforces one green flag and at
# most two red, outcomes.apply_resolution() runs the three-way branch, and
# plan_feedback_flags()/plan_feedback() persist both. What was missing was
# a screen of its own; this one posts to those same two routes rather than
# growing a second copy of the rules that could drift from the first.


def _debrief_opens_label(plan: dict) -> str:
    slot = _plan_slot(plan)
    if slot is None:
        return "shortly"
    day = clock_module.DAYS_OF_WEEK[slot[0]]
    return f"{day} {slot[1]:02d}:00"


@app.route("/debrief")
@login_required
def debrief_view():
    guard = unlocked_or_redirect("debrief")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    plan = _dateplan_for_lockin(active["id"]) if active else None
    if plan is None:
        return redirect(url_for("week"))

    row = db.fetch_one(get_db(), "DateOutcome", dateplan_id=plan["id"])
    outcome = _outcome_from_row(row) if row else None
    role = _my_role_in_lockin(active, user["user_id"])
    my_green = (outcome or {}).get(f"{role}_green_flags") or []
    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = load_user(partner_id)

    clock = get_clock()
    return render_template(
        "debrief.html",
        plan=plan,
        is_open=_debrief_is_open(plan, clock),
        opens_at=_debrief_opens_label(plan),
        happened=(outcome or {}).get("happened", 1),
        next_step=date_cycle_service.next_step_state(get_db(),user['user_id'],plan['id']),
        no_show_reported=(date_cycle_service.receipt(get_db(),plan['id']) or {}).get('kind') == 'no_show_reported',
        green_flags=guru_dating.GREEN_FLAGS,
        red_flags=guru_dating.RED_FLAGS,
        min_green=guru_dating.MIN_GREEN_FLAGS,
        max_red=guru_dating.MAX_RED_FLAGS,
        my_green=my_green,
        my_red=(outcome or {}).get(f"{role}_red_flags") or [],
        flags_given=len(my_green) >= guru_dating.MIN_GREEN_FLAGS,
        my_decision=(outcome or {}).get(f"{role}_decision"),
        # Through the same seam as everything else — this used to call
        # display_name() directly and so bypassed the masking entirely.
        partner_name=(named_for(user["user_id"], partner) or {}).get("name", MASKED_NAME),
    )


@app.route("/align", methods=["GET", "POST"])
@login_required
def align_view():
    """Budget, diet and cuisine — asked here rather than at sign-up.

    2026-09-04, user's rule: these are needed for a date, not for a
    profile. Asking at sign-up puts three questions between a stranger and
    their first match, and invites "it depends" as the honest answer. Asked
    now, there is a real evening waiting on them.

    Answers are written into stats, so someone who fills them in once is
    not asked again — and can change them for the next date.
    """
    guard = unlocked_or_redirect("align")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))

    error = None
    submitted = None
    if request.method == "POST":
        form = {**request.form.to_dict(),
                "cuisine": request.form.getlist("cuisine"),
                # multi-select since 2026-09-10, like sign-up and the editor
                "budget": request.form.getlist("budget")}
        submitted = form
        result = date_alignment.validate(form, user.get("city"))
        if result["ok"]:
            try:
                planning_service.alignment(get_db(), user['user_id'], active['id'], form)
            except ApiError as exc:
                abort(exc.status, description=exc.message)
            return redirect(url_for("calendar_view"))
        error = result["error"]

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = load_user(partner_id)
    return render_template(
        "align.html",
        error=error,
        fields=date_alignment.FIELDS,
        labels=date_alignment.LABELS,
        blurbs=date_alignment.BLURBS,
        options={f: date_alignment.member_options(f, user.get("city")) for f in date_alignment.FIELDS},
        # 2026-09-09: the same bug /onboarding/vision had. validate()
        # rejects on the FIRST missing field, so picking budget and diet
        # and forgetting cuisine used to wipe all three — this re-renders
        # from what was sent, not from stats it declined to write.
        saved={**(user["stats"] or {}), **(submitted or {})},
        # Through the same seam as everything else — this used to call
        # display_name() directly and so bypassed the masking entirely.
        partner_name=(named_for(user["user_id"], partner) or {}).get("name", MASKED_NAME),
        partner_pending=date_alignment.missing((partner or {}).get("stats", {})),
    )


@app.route("/plan/cancel", methods=["POST"])
@login_required
def plan_cancel():
    pid=_feedback_plan_id()
    if pid:
        try:
            date_cycle_service.cancel(get_db(),current_user()['user_id'],pid,get_clock(),WEEK_ONE_MONDAY)
        except ApiError as exc:
            abort(exc.status,description=exc.message)
    return redirect(url_for('week'))


@app.route("/debrief/next-step", methods=["POST"])
@login_required
def debrief_next_step():
    pid=request.form.get('plan_id')
    try:
        date_cycle_service.agree_next_step(get_db(),current_user()['user_id'],pid,request.form.get('choice'),get_clock())
    except ApiError as exc:
        abort(exc.status,description=exc.message)
    return redirect(url_for('guru_view' if request.form.get('choice')=='discuss' else 'week'))


@app.route("/debrief/no-show", methods=["POST"])
@login_required
def debrief_no_show():
    pid=_feedback_plan_id()
    if pid:
        try:
            date_cycle_service.no_show(get_db(),current_user()['user_id'],pid,get_clock(),WEEK_ONE_MONDAY)
        except ApiError as exc:
            if exc.code=='feedback_not_open':
                return redirect(url_for('debrief_view'))
            abort(exc.status,description=exc.message)
    return redirect(url_for('week'))


# ── Segment G: Guru's hub ──────────────────────────────────────────────
# The one tab that is always there once you are verified, carrying every
# contextual screen as a card. This is what replaced four separate tabs.


def _guru_facts(user: dict) -> dict:
    """The handful of things a milestone cannot express. Anything missing
    reads as not-yet-done, so Guru under-promises rather than telling
    someone a step is finished when it is not."""
    active = _my_active_lockin(user["user_id"])
    if active is None:
        matches = db.fetch_all(get_db(), 'Match', user_id=user['user_id'], week=get_clock().week)
        matches = week_service.visible_matches(get_db(), user['user_id'], matches)
        open_matches = [m for m in matches if week_service.status(m, get_clock()) == 'open' and m['action'] == 'none']
        return {"married": user["journey_state"] == "married",
                "available_match": min((m['slot'] for m in open_matches), default=None),
                "interest_sent": any(m['action'] == 'interest' for m in matches)}
    aligned = date_alignment.is_complete(user["stats"])
    married = user["journey_state"] == "married"
    gate_facts = _gate_facts(user, active)
    plan = _dateplan_for_lockin(active["id"])
    if plan is None:
        week = planning_service.week_for(get_clock())
        mine = set(planning_service.slots(get_db(), active['id'], user['user_id'], week))
        theirs = set(planning_service.slots(get_db(), active['id'], _partner_id_in_lockin(active, user['user_id']), week))
        return {"aligned": aligned, "date_preferences_reviewed": planning_service.date_preferences_ready(get_db(),user["user_id"],active), "married": married, "has_current_plan": False,
                "my_slots_saved": bool(mine), "partner_slots_saved": bool(theirs),
                "overlap": bool(mine & theirs), "planning_day": get_clock().day,
                "planning_hour": get_clock().hour,
                "dates_completed": active.get("dates_completed",0), **gate_facts}
    signature = db.fetch_one(get_db(), "Signature", dateplan_id=plan["id"], user_id=user["user_id"])
    entries = db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])
    row = db.fetch_one(get_db(), "DateOutcome", dateplan_id=plan["id"])
    outcome = _outcome_from_row(row) if row else {}
    role = _my_role_in_lockin(active, user["user_id"])
    timing = date_cycle_service.timing(plan, get_clock(), WEEK_ONE_MONDAY)
    return {
        "venue_step": planning_service.venue_step(get_db(), user['user_id'], plan),
        "needs_face": not signature and planning_service.agreement_state(get_db(),user['user_id'],plan['id'],str(get_clock())).get('signed_name') is not None,
        "agreement_signed": signature is not None and dateplan.is_fully_acknowledged(dict(signature)),
        "boundary_set": any(e["key"] == "physical_boundary" and e["value"] for e in entries),
        # An unsigned agreement for a date that already happened is not a
        # thing to chase — the evening is over. Guru asked for it anyway,
        # which pushed the debrief down the list on the one night the
        # debrief is the whole point.
        "date_done": row is not None or (plan["status"] == "confirmed" and timing["open"]),
        "debrief_open": plan["status"] == "confirmed" and timing["open"] and not timing["closed"],
        "has_current_plan": True,
        "date_confirmed": plan["status"] == "confirmed",
        "next_step_agreement": date_cycle_service.next_step_state(get_db(),user['user_id'],plan['id']),
        "partner_decision_made": outcome.get("b_decision" if role == "a" else "a_decision") is not None,
        "dates_completed": active.get("dates_completed",0),
        "flags_given": len(outcome.get(f"{role}_green_flags") or []) >= guru_dating.MIN_GREEN_FLAGS,
        "decision_made": outcome.get(f"{role}_decision") is not None,
        "aligned": aligned,
        "married": married,
        **gate_facts,
    }


def _gate_facts(user: dict, active: dict) -> dict:
    """Where an open stage gate stands, for Guru.

    2026-09-04, user's rule: "If one of them expressed moving to next
    stage it should be visible or first thing someone wants to see."
    Guru had no knowledge of the gate at all — it was one tile among
    nine. These three facts are what it needs to put it first and say
    the true thing about it.
    """
    gate = _gate_for_lockin(active["id"])
    if gate is None or gate["status"] not in ("open", "must_resolve"):
        return {"gate_open": False}

    round_no = gate["round_no"] or 1
    asked = [a["question_key"] for a in db.fetch_all(get_db(), "GateAsk", pair_id=active["id"])
             if (a["round_no"] or 1) == round_no]
    mine = {r["question_key"] for r in
            db.fetch_all(get_db(), "GateResponse", pair_id=active["id"], user_id=user["user_id"])}
    raised_by = gate["raised_by"] if "raised_by" in gate.keys() else None
    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = load_user(partner_id)
    # with_view_fields is where `name` comes from — the raw row has none.
    partner = named_for(user["user_id"], partner)
    return {
        "gate_open": True,
        "partner_name": partner.get("name") if partner else None,
        # None means neither of them moved first — they arrived together
        # at the debrief — so nobody gets named.
        "gate_raised_by_partner": raised_by is not None and raised_by != user["user_id"],
        "gate_waiting_on_me": [k for k in asked if k not in mine] != [],
        "gate_nothing_asked_yet": not asked,
    }


@app.route("/after-date")
@login_required
def after_date_view():
    """Everything that opens after a first date, on one screen.

    2026-09-04, user's rule: "post date expectations all of these can be
    clubbed together". Expectations, contact sharing and the next-level
    conversation were three cards in Guru, and three cards asking to be
    chosen between is the confusion the review was about. They are one
    screen with three sections now — the same routes still exist for the
    forms to post to, they just are not three separate invitations.
    """
    guard = unlocked_or_redirect("after_date")
    if guard is not None:
        return guard
    user = current_user()
    active = _my_active_lockin(user["user_id"])
    if active is None:
        return redirect(url_for("week"))

    partner_id = _partner_id_in_lockin(active, user["user_id"])
    partner = named_for(user["user_id"], load_user(partner_id))
    entries = {e["key"]: e["value"]
               for e in db.fetch_all(get_db(), "ChemistryEntry", user_id=user["user_id"])}
    share = _ceremony_pair_state(ceremony.CONTACT_SHARE, active["id"], active)
    requests = db.fetch_all(get_db(), "ContactRequest", pair_id=active["id"])

    return render_template(
        "after_date.html",
        partner=partner,
        intimacy_keys=chemistry.INTIMACY_MANDATORY_KEYS,
        entries=entries,
        answered=len([k for k in chemistry.INTIMACY_MANDATORY_KEYS if entries.get(k)]),
        total=len(chemistry.INTIMACY_MANDATORY_KEYS),
        share_ceremony=share,
        shared_channels=[r for r in requests if r["status"] == "accepted"],
        pending_channels=[r for r in requests if r["status"] == "pending"],
        unlocked=escalations.unlocks_available(active["dates_completed"]),
    )


@app.route("/guru")
@login_required
def guru_view():
    guard = unlocked_or_redirect("guru")
    if guard is not None:
        return guard
    user = current_user()
    reached = _milestones_for(user)
    action = guru.next_action(reached, facts=_guru_facts(user))
    # 2026-09-04, user's rule: "Keep this intuitive rather than with
    # multiple options, which is very confusing." One answer, two cards,
    # and one link to the rest — not seven tiles competing with the
    # answer above them.
    open_cards = guru.cards(reached, exclude_endpoint=action["endpoint"])
    return render_template(
        "guru.html",
        cards=open_cards[:guru.MAX_CARDS],
        more=max(len(open_cards) - guru.MAX_CARDS, 0),
        action=action,
    )


@app.route("/guru/everything")
@login_required
def guru_all_view():
    """Every door currently open, for when the two on Guru are not it.

    The cap on Guru is a cap on what competes with the answer, not on
    what you are allowed to reach. Nothing is hidden — it is one link
    further away.
    """
    guard = unlocked_or_redirect("guru")
    if guard is not None:
        return guard
    user = current_user()
    reached = _milestones_for(user)
    return render_template("guru_all.html", cards=guru.cards(reached))


def _mutually_open_pairs(limit: int = 25) -> list[dict]:
    """Verified pairs who can actually match each other (Segment J, 40b).

    Finding a testable pair used to mean a SQL query against the deployed
    database — which is a poor answer to "who do I click to try this?".
    This runs matching.mutual_open() over the pool directly, so it cannot
    drift from the rules the week machine uses.
    """
    pool = [u for u in load_pool()
            if __import__('launch_controls').cleared(u["bgv_status"]) and u["journey_state"] == "dating"]
    locked = _active_lockin_ids()
    pairs = []
    for i, a in enumerate(pool):
        if a["user_id"] in locked:
            continue
        for b in pool[i + 1:]:
            if b["user_id"] in locked:
                continue
            if not matching.mutual_open(a, b):
                continue
            pairs.append({
                "a": with_view_fields(a), "b": with_view_fields(b),
                "city": a["city"],
            })
            if len(pairs) >= limit:
                return pairs
    return pairs


@app.route("/admin/errors")
def admin_errors():
    """Look up what actually happened, by the reference the person read
    off their screen. Newest first, and one row can be opened in full.

    This is the "pointer" half of the user's rule — the friendly page is
    useless on its own unless the code on it leads somewhere."""
    conn = get_db()
    reference = (request.args.get("ref") or "").strip().upper()
    raw_page = request.args.get("page", "1")
    try:
        page = page_number(raw_page)
    except ValueError:
        abort(400)
    if len(reference) > 120:
        abort(400)
    filters = {"reference": reference} if reference else {}
    result = db.fetch_page(conn, "ErrorReport", page=page, page_size=100,
                           order_by=("occurred_at", "id"), descending=True, **filters)
    rows = result["rows"]
    placeholder = db._placeholder(conn)
    count_sql = 'SELECT COUNT(*) FROM "ErrorReport"'
    if reference:
        count_sql += f" WHERE reference = {placeholder}"
    total = next(iter(db._row_to_dict(
        db._execute(conn, count_sql, (reference,) if reference else ()).fetchone()).values()))
    for row in rows:
        try:
            row["context"] = json.loads(row.get("context_json") or "{}")
        except (ValueError, TypeError):
            row["context"] = {}
    return render_template("admin_errors.html", rows=rows, reference=reference,
                           total=total, page=page, has_more=result["has_more"])


@app.route("/admin/pairs")
def admin_pairs():
    """Who can be used to walk the journey, right now, in this database."""
    return render_template("admin_pairs.html", pairs=_mutually_open_pairs(), week=get_week_number())


@app.route("/admin/reset-walkthrough", methods=["POST"])
def admin_reset_walkthrough():
    """Put a pair back to step 1 (Segment J, step 40).

    Deletes every row a run through the journey wrote for these two and
    returns both to a verified, dating, unmatched state — then resets the
    clock to Monday noon so the week starts over with them. The table
    order comes from demo.RESET_TABLES_IN_ORDER, children first, because
    getting it wrong leaves the pair in a worse state than the one being
    reset.
    """
    user_id = (request.form.get("user_id") or "").strip()
    partner_id = (request.form.get("partner_id") or "").strip() or None
    if not user_id:
        return redirect(url_for("admin_pairs"))

    plan = demo.reset_plan(user_id, partner_id)
    conn = get_db()
    ids = set(plan["user_ids"])

    # Every lock-in either of them is in, resolved UP FRONT. Most of the
    # journey's rows hang off a lock-in rather than a user, and matching
    # them by picking a user id out of the lock-in's own id string is the
    # kind of guess that leaves an orphan behind and fails on the parent
    # delete three tables later.
    lockin_ids = {row["id"] for row in db.fetch_all(conn, "LockIn")
                  if row["user_a"] in ids or row["user_b"] in ids}
    # A DatePlan's id is what Signature and DateOutcome point at.
    plan_ids = {row["id"] for row in db.fetch_all(conn, "DatePlan")
                if row["lockin_id"] in lockin_ids}

    for table in plan["tables"]:
        for row in db.fetch_all(conn, table):
            row = dict(row)
            if (
                {row.get("user_id"), row.get("requester_id"), row.get("owner_id"),
                 row.get("candidate_id")} & ids
                or row.get("id") in lockin_ids
                or row.get("pair_id") in lockin_ids
                or row.get("lockin_id") in lockin_ids
                or row.get("dateplan_id") in plan_ids
            ):
                db.delete_row(conn, table, row["id"])

    for uid in plan["user_ids"]:
        existing = db.fetch_one(conn, "User", id=uid)
        if existing is not None:
            db.insert_row(conn, "User", {**dict(existing),
                                         "journey_state": plan["journey_state"],
                                         "bgv_status": plan["bgv_status"]})

    set_clock(clock_module.SimulationClock.at(get_week_number(), "Mon", 12))
    return redirect(url_for("admin_pairs"))


@app.route("/admin/reset-week", methods=["GET", "POST"])
def admin_reset_week():
    if request.method == "POST":
        current = get_clock()
        action = request.form.get("action")
        if action == "next_week":
            set_clock(clock_module.SimulationClock.at(current.week + 1, "Mon", 12))
        else:
            point = next((p for key, _label, p in _ADMIN_CHECKPOINTS if key == action), None)
            if point is not None:
                set_clock(clock_module.checkpoint(current.week, point))
        return redirect(url_for("admin_reset_week"))

    clock = get_clock()
    return render_template("admin.html", clock=clock, phase=clock_module.phase(clock), checkpoints=_ADMIN_CHECKPOINTS)


def _api_match_view(user, row):
    state = week_service.status(row, get_clock())
    result = {**allowlist(row, ('id', 'week', 'slot', 'revealed_at', 'window_closes_at', 'action')),
              'status': state, 'candidate': None, 'their_interest': False, 'allowed_actions': []}
    if state == 'not_yet_revealed':
        return result
    import member_safety
    if row['candidate_id'] in member_safety.blocked_ids(get_db(), user['user_id']):
        return result
    candidate = load_user(row['candidate_id'])
    if candidate is None or not __import__('launch_controls').cleared(candidate['bgv_status']):
        return result
    shown = named_for(user['user_id'], candidate)
    if shown.get('unavailable'):
        return result
    result['candidate'] = {
        'display_name': shown['name'], 'city': shown['city'], 'visions': shown['visions'],
        'bgv_status': shown['bgv_status'],
        'stats': {k: shown['stats'][k] for k in ('age', 'height_cm', 'profession', 'income_band',
                   'education', 'diet', 'nationality') if k in shown['stats']}}
    import profile_choices
    result['candidate'].update(profile_choices.public_profile(get_db(), candidate))
    import match_checks
    result['candidate']['verification_summary']=match_checks.public(candidate)
    result['viewer_avatar']=__import__('avatar_service').public(get_db(),user['user_id'])
    result['candidate']['employment_category']=candidate['stats'].get('employment_category')
    result['candidate']['verified_fields'] = sorted(stats_edit.verified_field_set(db.fetch_all(get_db(), 'Verification', user_id=candidate['user_id'])))
    result['their_interest'] = candidate['user_id'] in _interested_in_me(user['user_id'], row['week'])
    result['date_area'] = meeting_area.preview(user, candidate)
    # Filter editing is frozen during review; that must not disable Like/Pass.
    if row['week'] == get_clock().week and state == 'open' and user['journey_state']=='dating' and not _my_active_lockin(user['user_id']):
        result['allowed_actions'] = ['pass']
        if (contact_verified(user['user_id']) and candidate['journey_state'] == 'dating'
                and not _my_active_lockin(candidate['user_id'])
                and week_service.fixed_test_pairs.permits(user['user_id'], candidate['user_id'])):
            result['allowed_actions'].append('interest')
    return result


def _api_match_detail(user, match_id):
    week_service.eligible_user(get_db(), user['user_id'])
    row = db.fetch_one(get_db(), 'Match', id=match_id)
    if row is None or row['user_id'] != user['user_id']:
        raise ApiError('not_found', 'Match not found.', 404)
    if week_service.status(row, get_clock()) == 'not_yet_revealed':
        raise ApiError('not_found', 'Match not found.', 404)
    if not week_service.visible_matches(get_db(), user['user_id'], [row]):
        raise ApiError('not_found', 'Match not found.', 404)
    return _api_match_view(user, row)


def _api_week_state(user):
    import discovery
    if discovery.enabled() and user['journey_state'] in ('onboarding','dating') and not week_service.active_for(get_db(),user['user_id']):
        return discovery.snapshot(get_db(),user['user_id'],discovery.cycle_for(get_clock()))
    state = _api_journey_state(user)
    if 'verified' not in state['milestones']:
        raise ApiError('verification_required', 'Background verification must clear first.', 403)
    clock = get_clock()
    mode = 'post_dating' if user['journey_state'] != 'dating' else ('locked_in' if state['current_lock_in'] else 'dating')
    rows = db.fetch_all(get_db(), 'Match', user_id=user['user_id'], week=clock.week) if mode == 'dating' else []
    prepared = bool(rows or db.fetch_one(get_db(), 'MatchBatch', user_id=user['user_id'], week=clock.week))
    rows = week_service.visible_matches(get_db(), user['user_id'], rows) if rows else []

    # round3-fixes-spec.md §5.2/§5.3: the same "replace in place"
    # personalization the web route applies — real debrief time for a
    # confirmed date, RC-relevance once actually released, generic
    # otherwise. `current_date_plan` above is allowlisted for the client
    # and drops `meal`, so the raw plan is re-read here rather than
    # widening that allowlist for an internal computation.
    personal_debrief = None
    date_payment = None
    if mode == 'locked_in':
        active = _my_active_lockin(user['user_id'])
        agreed = meeting_area.first_date(active)
        if agreed:
            state['current_lock_in']['date_area'] = neighbourhood_catalog.labels(user['city']).get(agreed)
        raw_plan = _dateplan_for_lockin(state['current_lock_in']['id'])
        if (not raw_plan and active and clock.day in ('Mon', 'Tue', 'Wed', 'Thu')
                and any(s['key'] == 'calendar' and s['eligible'] and s.get('request') for s in state['surfaces'])
                and planning_service.date_preferences_ready(get_db(), user['user_id'], active)):
            import pay_service
            date_payment = pay_service.status(get_db(), user['user_id'], 'date_mechanics', active['id'])
        if raw_plan is not None and raw_plan.get('status') == 'confirmed':
            personal_debrief = week_map.personal_debrief_moment(raw_plan)
    personal_pool_return = (
        week_map.pool_return_moment(_released_this_week(user['user_id'], clock.week))
        if mode == 'dating' else None
    )

    activity_status = week_activity.completed(get_db(), user['user_id'],
        state['current_lock_in'], state['current_date_plan'],
        db.fetch_all(get_db(), 'Match', user_id=user['user_id'], week=clock.week),
        week=planning_service.week_for(clock))
    return {'clock': state['clock'], 'phase': clock_module.phase(clock), 'mode': mode,
            'activity_status': activity_status,
            'prepared': prepared,
            'fixed_test_pair': user['user_id'] in week_service.fixed_test_pairs.configured(),
            'prepare_request': {'method': 'POST', 'path': '/api/v1/week/prepare', 'body': {}}
                if mode == 'dating' and (not prepared or (not rows and clock.day_index < 2)) and (async_rehearsal.enabled() or clock_module.phase(clock) != 'before_week_start') else None,
            'schedule': {'grid': week_map.grid(clock, personal_debrief=personal_debrief,
                                                personal_pool_return=personal_pool_return,
                                                match_slots={r['slot'] for r in rows} if prepared or mode != 'dating' else None),
                         'legend': week_map.legend()},
            'lock_in': state['current_lock_in'], 'date_plan': state['current_date_plan'],
            'date_payment': date_payment,
            'matches': [_api_match_view(user, row) for row in sorted(rows, key=lambda r: r['slot'])],
            # next-fixes item 9: a dating member with no match this week gets the real reason and the exact
            # next arrival (week/day/hour; the app formats it in IST), instead of one generic REACH line.
            'waiting': ({**__import__('week_waiting').reason(get_db(), user, clock),
                         'next': __import__('week_waiting').next_matches(clock)}
                        if mode == 'dating' and not rows else None)}


def _api_journey_state(user):
    if user.get('stats',{}).get('signup_version')==3 and user['stats'].get('signup_submitted') and user.get('bgv_status')!='verified':   # 'skipped' too: BGV switched back on re-checks it
        import self_signup
        self_signup.reconcile(get_db(),user['user_id'])
        user=from_user_row(db.fetch_one(get_db(),'User',id=user['user_id']))
    """Snapshot persisted state without Week's lazy generation/resolution."""
    active = _my_active_lockin(user['user_id'])
    plan = _dateplan_for_lockin(active['id']) if active else None
    couple = find_couple_for_user(user['user_id']) if user['journey_state'] in disclosure.RELATIONSHIP_STATES else None
    greetings = planning_service.boundaries(get_db(), active, plan, user['user_id']) if plan else None
    partner_greeting = greetings['partner'] if greetings else (
        _boundary_of(_partner_id_in_lockin(active, user['user_id'])) if active else None)
    result = journey_api.snapshot(
        user, active=active, plan=plan, couple=couple,
        reached=_milestones_for(user), contact=verification_status(user['user_id']),
        clock=get_clock(), reach_is_locked=reach_locked(user), facts=_guru_facts(user),
        display_name=own_display_name(user['user_id'], user['gender']), simulated=clock_module.simulated() and not manual_clock.enabled(),
        partner_greeting=partner_greeting)
    if greetings and result.get('current_date_plan') and (greetings['partner'] or greetings['mine']):
        result['current_date_plan']['greetings'] = {k:greetings[k] for k in ('mine','partner')}
    if manual_clock.enabled():
        result['clock']['held'] = True
    elif not clock_module.simulated():
        from datetime import timezone
        result['clock']['minute'] = datetime.now(timezone(timedelta(hours=5, minutes=30))).minute
    # Simulated testers may already carry the legacy "verified" milestone.
    # An explicitly assigned sandbox case must still expose its private Verify
    # screen; this does not alter the milestone or unlock any other account.
    if os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1' and not __import__('launch_controls').checks_skipped():
        pilot_user=db.fetch_one(get_db(),'User',id=user['user_id'])
        pilot_case=db.fetch_one(get_db(),'BgvCase',id=pilot_user.get('active_bgv_case_id')) if pilot_user and pilot_user.get('active_bgv_case_id') else None
        if pilot_case and pilot_case['user_id']==user['user_id'] and pilot_case['environment']=='preproduction':
            target=next((s for s in result['surfaces'] if s['key']=='verify'),None)
            if target is not None:
                target.update(eligible=True,blocked_reason=None,api_available=True,request={'method':'GET','path':'/api/v1/verification'})
    if active:
        partner=named_for(user['user_id'],load_user(_partner_id_in_lockin(active,user['user_id'])))
        if not plan and user['journey_state'] == 'dating':
            # Allow background refresh when the other member changes an offer.
            # Never include the partner's private choices in journey/status.
            import hashlib
            lid = active['id']
            week = planning_service.week_for(get_clock())
            rows = planning_service.slot_rows(get_db(), lid, _partner_id_in_lockin(active, user['user_id']), week)
            prefs = db.fetch_all(get_db(), 'BookingPreference', lockin_id=lid)
            changes = sorted(r['id'] for r in rows) + sorted(f"{r['id']}:{r['revision']}" for r in prefs)
            changes.append(active.get('time_proposal_json') or '')
            result['current_lock_in']['calendar_revision'] = hashlib.sha256('|'.join(changes).encode()).hexdigest()[:16]
        result['current_lock_in']['partner_name']=(partner or {}).get('name',MASKED_NAME)
        result['current_lock_in']['partner_summary']={k:(partner or {}).get('stats',{}).get(k) for k in ('city','age','profession')}
        result['current_lock_in']['partner_summary']['visions']=(partner or {}).get('visions',[])
        import avatar_service
        result['current_lock_in']['partner_avatar']=avatar_service.public(get_db(),partner['user_id']) if partner else {}
        result['current_lock_in']['my_avatar']=avatar_service.public(get_db(),user['user_id'])
        result['current_lock_in']['my_visions']=user.get('visions',[])
        import profile_choices
        result['current_lock_in']['my_vision_label']=profile_choices.template_label(user['stats'],user.get('visions',[]))
        result['current_lock_in']['partner_vision_label']=profile_choices.template_label((partner or {}).get('stats',{}),(partner or {}).get('visions',[]))
        result['current_lock_in']['name_hidden']=(partner or {}).get('name')==MASKED_NAME
    import dating_guidance
    result['next_action']['date_context']=dating_guidance.context(get_db(),user['user_id'],active,plan,get_clock(),WEEK_ONE_MONDAY) if active else None
    if couple and not active:
        import guru_exchange
        connection=guru_exchange.relationship_pair(get_db(),couple)
        if connection:
            result['next_action']['sharing_pair_id']=connection['id']
    result['accelerated_test'] = getattr(g, 'accelerated_test_metadata', None) if accelerated_clock.enabled() and not async_rehearsal.enabled() else None
    # Owner switch (Admin > Payments & settings): block screenshots / screen recording in the app. Default on.
    result['screen_protection'] = __import__('screen_protection').enabled()
    result['async_rehearsal'] = async_rehearsal.snapshot(get_db(), user['user_id'])[1] if async_rehearsal.enabled() else None
    rehearsal = result['async_rehearsal'] or {}
    if rehearsal.get('stage') == 'date' and rehearsal.get('my_ready'):
        result['next_action'].update(headline='Simulated date finished',
            body='Waiting for your partner before Debrief opens.', destination=None, cta=None)
    if __import__('discovery').enabled() and user['journey_state'] in ('onboarding','dating'):
        for surface in result['surfaces']:
            if surface['key']=='week':surface.update(eligible=True,blocked_reason=None,api_available=True,request={'method':'GET','path':'/api/v1/week'})
    result['own_avatar']=__import__('avatar_service').public(get_db(),user['user_id'])
    return result


from api import register_api
import planning_service
import booking_coordination
import date_cycle_service
import evolution_service
import after_date_service
import gate_service
import relationship_service
import road_service

# ── feat-delete: web account deletion + the public explanation page ──────

@app.get("/favicon.ico")
def favicon():
    """full-journey: browsers ask for the icon at the root (pages link favicon.svg / -32.png too)."""
    from flask import send_from_directory
    return send_from_directory(app.static_folder, "favicon.ico", mimetype="image/x-icon", max_age=86400)


@app.get("/delete-account")
def delete_account_info():
    """Public: how to delete an account (needed for the Apple and Google store listings)."""
    import account_deletion
    return render_template("delete_account_info.html", grace_days=account_deletion.grace_days(),
                           retention_days=account_deletion.retention_days(),
                           deleted_retention_days=account_deletion.deleted_retention_days(),
                           support_email=brand.SUPPORT_EMAIL,
                           # dec3 phone fixes O: the full web-app address (AUTH_PUBLIC_ORIGIN), not dhashu.com
                           app_origin=public_pages.app_address(), signin_url=public_pages.app_address("/signin"),
                           delete_url=public_pages.app_address("/account/delete"))


@app.get("/invite/<code>")
def invite_landing(code):
    """prd-waitlist: the link in an invite. Public, no lookup: it only shows the code and
    how to use it in the app (the app checks and redeems it, rate limited)."""
    import waitlist_invites
    value = waitlist_invites.normalize(code)
    return render_template("invite.html", code=waitlist_invites.pretty(value) if value else None,
                           support_email=brand.SUPPORT_EMAIL)


def _due_date(epoch):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%d %B %Y")


@app.route("/account/delete", methods=["GET", "POST"])
@login_required
def account_delete():
    import account_deletion
    from api_contract import ApiError
    uid = current_user()["user_id"]
    state = account_deletion.scheduled(get_db(), uid)
    ctx = {"grace_days": account_deletion.grace_days(), "scheduled": bool(state),
           "due_date": _due_date(state["due_at"]) if state else None}
    if request.method == "POST" and not state:
        try:
            account_deletion._confirmed(get_db(), uid, {"password": request.form.get("password", "")})
            state = account_deletion.request_deletion(get_db(), uid)
        except ApiError as exc:
            return render_template("account_delete.html", **ctx, error=exc.message), exc.status
        except LookupError:
            return render_template("account_delete.html", **ctx, error="This profile has no sign-in account."), 404
        session.clear()
        return render_template("account_delete.html", grace_days=ctx["grace_days"], done=True, due_date=_due_date(state["due_at"]))
    return render_template("account_delete.html", **ctx)


@app.post("/account/delete/cancel")
@login_required
def account_delete_cancel():
    import account_deletion
    account_deletion.cancel_deletion(get_db(), current_user()["user_id"])
    return redirect("/account/delete")


auth.register_auth(app, get_db)
# Refuses to boot if DHASHU_LOCAL_HARNESS=1 is combined with any production
# marker; registers /api/v1/dev/* only when the local harness is active.
local_harness.register(app, get_db)
import billing_api
billing_api.register_web(app, get_db, current_user)
import pay_api
pay_api.register_web(app, get_db)
import waitlist_api
waitlist_api.register(app, get_db)
import signzy_digilocker_callback
signzy_digilocker_callback.register(app)
# dec3 phone fixes O2: GET /privacy (public, cacheable) and the shared public-page footer global.
public_pages.register(app)
import face_image_lease
face_image_lease.register(app,get_db)
import restaurant_service
import restaurant_web
restaurant_web.register(app, get_db, current_user, login_required)

# sec-peruser: per-member write limits (abuse_guard), registered after sign-in.
abuse_guard.register_member_limits(app, current_user=current_user, get_db=get_db)
import rate_budgets   # security Part 4: per-route budgets (member id or trusted client IP)
rate_budgets.register(app, current_user=current_user, get_db=get_db)

register_api(
    app, current_user=current_user, reach_locked=reach_locked,
    enrollment={'get_db':get_db},
    relationship={'get_db':get_db,'get_clock':get_clock,'week_to_date':week_to_date,'derive':derive_availability,'vision_options':VISION_STANCE_OPTIONS},
    after_date={'get_db':get_db,'get_clock':get_clock,'week_to_date':week_to_date},
    evolution={'get_db':get_db,'get_clock':get_clock,'stats_situation':_stats_situation,'milestones':_milestones_for},
    reach_state=_reach_state, area_preview=preview_areas,
    date_cycle={"get_db":get_db,"get_clock":get_clock,"epoch":WEEK_ONE_MONDAY},
    planning={'get_db': get_db, 'get_clock': get_clock, 'slot_datetime': slot_datetime,
              'agreement_context': _date_ceremony_context},
    journey_state=_api_journey_state,
    week_reads={'week': _api_week_state, 'match': _api_match_detail},
    week_prepare=lambda user: week_service.prepare(get_db(), user['user_id'], get_clock()),
    match_action=lambda user, match_id, body: week_service.decide(
        get_db(), user['user_id'], match_id, body['action'], body.get('pass_reason'), get_clock(), body.get('meeting_area')),
    reach_actions={"work-verification": reach_work_verification, "health": reach_health_update, "ignore": reach_ignore, "show-all": reach_show_all,
                   "set-choices": reach_set_choices, "widen": reach_widen, "set-range": reach_set_range, "preview-range": reach_preview_range},
    get_clock=get_clock, set_clock=set_clock,
)


if __name__ == "__main__":
    # Local development server only (Railway runs gunicorn via service_entrypoint.py).
    # The Werkzeug debugger can execute code, so it is opt-in (dev-local.ps1 web sets
    # DHASHU_FLASK_DEBUG=1) and the server binds to loopback only.
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("DHASHU_FLASK_DEBUG", "0") == "1")
