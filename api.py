"""Versioned JSON boundary; journey rules remain in the existing application.

Dependencies are supplied at registration so this module never imports app.py
or creates a second Flask application (including under Gunicorn).
"""
import math
import time

from flask import Blueprint, g, jsonify, request
import clock as clock_module
import accelerated_clock
from api_contract import ApiError, json_object


def register_api(app, *, current_user, reach_locked, reach_state, reach_actions, area_preview,
                 journey_state=None, week_reads=None, week_prepare=None, match_action=None, planning=None, date_cycle=None, evolution=None, after_date=None, relationship=None, enrollment=None,
                 get_clock=None, set_clock=None):
    api = Blueprint("api_v1", __name__, url_prefix="/api/v1")
    if enrollment is not None:
        import enrollment_api
        enrollment_api.register(api, **enrollment)
        import discovery
        discovery.register(api,enrollment['get_db'],get_clock)
        import provider_jobs
        provider_jobs.register(api,enrollment['get_db'])
        import self_signup
        self_signup.register(api,enrollment['get_db'],get_clock)
    if relationship is not None:
        import relationship_api
        relationship_api.register(api, **relationship)
    if after_date is not None:
        import after_date_api
        after_date_api.register(api, **after_date)
    if evolution is not None:
        import evolution_api
        evolution_api.register(api, reach_locked=reach_locked, **evolution)
        import identity_capture
        identity_capture.register(api, evolution['get_db'])
        import face_match_service
        face_match_service.register(api,evolution['get_db'])
        import avatar_service
        avatar_service.register(api, evolution['get_db'])
        import bgv_app_api
        bgv_app_api.register(api, evolution['get_db'])
        import digilocker_api
        digilocker_api.register(api, evolution['get_db'])
        import verification_summary   # signup-pay: the Verification screen in one request
        verification_summary.register(api, evolution['get_db'])
        import push_service   # push batch: the member's phones for push notifications
        push_service.register_routes(api, evolution['get_db'])
        import pay_api   # payments-verify: the app's PayU flow for every paid step
        pay_api.register(api, evolution['get_db'])
        import guru_navigator
        guru_navigator.register(api, evolution['get_db'], journey_state)
        import account_deletion   # feat-delete: delete with a grace period
        account_deletion.register(api, evolution['get_db'])
        import date_preferences   # client answer 3
        date_preferences.register(api, evolution['get_db'], get_clock)
        import static_lists   # perf-static: public lists with ETag + Cache-Control
        static_lists.register(api, evolution['get_db'])
        import waitlist_invites   # prd-waitlist: invite code check (public) and redeem
        waitlist_invites.register(api, evolution['get_db'])
        import member_support   # e2e-flow 8/16: notification choices and "Report a problem"
        member_support.register(api, evolution['get_db'])
        import member_safety
        member_safety.register(api, evolution['get_db'])
        import background_prompt   # ethnicity-restore fallback (DHASHU_ETHNICITY_PROMPT)
        background_prompt.register(api, evolution['get_db'])
    if planning is not None:
        import planning_api
        planning_api.register(api, **planning)
        import billing_api
        billing_api.register(api, planning['get_db'])
    if date_cycle is not None:
        import date_cycle_api
        date_cycle_api.register(api, **date_cycle)

    def failure(code, message, status):
        return jsonify(error=message, code=code), status

    @api.errorhandler(ApiError)
    def contract_error(exc):
        return failure(exc.code, exc.message, exc.status)

    @api.before_request
    def authenticate():
        if request.endpoint in ("api_v1.health", "api_v1.ready", "api_v1.catalog", "api_v1.invite_check"):
            return None   # catalog: shared public lists only (static_lists.py)
        g.api_user = current_user()
        if g.api_user is None:
            return failure("authentication_required", "Sign in to continue.", 401)
        if planning and get_clock and g.api_user.get('journey_state') == 'dating':
            import dating_deadlines
            dating_deadlines.expire(planning['get_db'](), get_clock(), g.api_user['user_id'])
        if request.path.startswith("/api/v1/reach") and reach_locked(g.api_user):
            return failure("reach_locked", "REACH is paused during match review and date planning/debrief. It reopens when no candidates remain or you return to the pool.", 403)

    @api.get("/health")
    def health():
        # Liveness only: no database initialization or simulation mutations.
        return jsonify(status="ok", api_version="v1")

    @api.get("/ready")
    def ready():
        # mon-health: readiness = can this process reach the database quickly?
        # Separate connection, never the request pool's hot path; no details leak.
        import health_checks
        ok = health_checks.database_ready()
        return (jsonify(status="ready", api_version="v1") if ok
                else (jsonify(error="Service not ready.", code="not_ready"), 503))

    @api.get("/me")
    def me():
        return jsonify({key: g.api_user[key] for key in
                        ("user_id", "journey_state", "bgv_status")})

    @api.get("/profile")
    def profile():
        # Own-profile allowlist: never serialize Account, partner or pool rows.
        return jsonify({key: g.api_user[key] for key in
                        ("user_id", "city", "gender", "age_band", "stats",
                         "visions", "preferences", "journey_state", "bgv_status")})

    @api.get("/reach")
    def reach():
        return jsonify(reach_state(g.api_user["user_id"]))

    if journey_state is not None:
        @api.get('/dashboard')
        @api.get('/journey/status')
        def journey_status():
            import background_prompt
            state = journey_state(g.api_user)
            if background_prompt.enabled():
                state = {**state, 'background_prompt': background_prompt.should_show(g.api_user)}
            # bug-setup: optional sign-up details left with "Set up later" (date preferences), so Home
            # can show one gentle reminder (Home itself only shows after sign-up). The member's own gaps (labels).
            if evolution and state.get('user', {}).get('journey_state') in ('onboarding', 'dating'):
                import date_preferences
                gaps = date_preferences.missing(date_preferences._stats(evolution['get_db'](), g.api_user['user_id']), g.api_user.get('preferences'))
                if gaps:
                    state = {**state, 'setup_later': {'date_preferences': [date_preferences.LABELS.get(k, k) for k in gaps]}}
            import account_deletion
            pending = account_deletion.scheduled(evolution['get_db'](), g.api_user['user_id']) if evolution else None
            if pending:
                state = {**state, 'account_deletion': {'due_at': pending['due_at']}}
            if evolution and state.get('user', {}).get('journey_state') in ('exiting', 'cooloff'):
                # feat-exit: the member's own exit (either side), so Home can show the next step.
                import relationship_service
                current = relationship_service.exit_for_member(evolution['get_db'](), g.api_user['user_id'])
                if current:
                    state = {**state, 'exit': current}
            import billing_catalog
            if billing_catalog.payment_bypass():   # the app shows "Test mode: payments off"
                state = {**state, 'payment_bypass': True}
            import bgv_policy   # the app hides every employment screen/row unless this is true
            state = {**state, 'employment_check_enabled': bgv_policy.employment_check_enabled()}
            return jsonify(state)

        @api.get('/guidance')
        def guidance():
            state = journey_state(g.api_user)
            if 'verified' not in state['milestones']:
                return failure('verification_required', 'Background verification must clear first.', 403)
            return jsonify(state['next_action'])

        if get_clock is not None and set_clock is not None:
            # road-fixes-clock-spec.md §7: testing-only, and the *server's*
            # own clock.simulated() decides that — never a client-supplied
            # value, and never inferred from anything else a client sends.
            # get_clock() already ignores this file's contents whenever
            # simulated() is false (app.py), but refusing here too means a
            # testing UI gets an honest 403 instead of a 200 that silently
            # changed nothing observable.
            @api.post('/simulated-clock')
            def simulated_clock_step():
                if not clock_module.simulated():
                    return failure('simulated_clock_disabled', 'The simulated clock is off in this build.', 403)
                if accelerated_clock.enabled():
                    return failure('accelerated_clock_active', 'The shared test timetable controls the clock; manual jumps are disabled.', 409)
                body = json_object(optional={'advance_hours', 'week', 'day', 'hour'})
                explicit = {'week', 'day', 'hour'} & body.keys()
                if ('advance_hours' in body) == bool(explicit):
                    return failure('validation_error', 'Provide either advance_hours or week+day+hour, not both.', 400)
                current = get_clock()
                if 'advance_hours' in body:
                    if type(body['advance_hours']) is not int:
                        return failure('validation_error', 'advance_hours must be an integer.', 400)
                    next_clock = current.advance_hours(body['advance_hours'])
                else:
                    if explicit != {'week', 'day', 'hour'}:
                        return failure('validation_error', 'week, day and hour are all required together.', 400)
                    try:
                        next_clock = clock_module.SimulationClock.at(body['week'], body['day'], body['hour'])
                    except (ValueError, TypeError) as exc:
                        return failure('validation_error', str(exc), 400)
                set_clock(next_clock)
                return jsonify(journey_state(g.api_user))

    if week_reads is not None:
        @api.get('/week')
        def week():
            return jsonify(week_reads['week'](g.api_user))

        @api.get('/matches/<match_id>')
        def match_detail(match_id):
            return jsonify(week_reads['match'](g.api_user, match_id))

        @api.get('/lock-ins/current')
        def current_lock_in():
            return jsonify({'lock_in': journey_state(g.api_user)['current_lock_in']})

        @api.post('/week/prepare')
        def prepare_week():
            json_object()
            week_prepare(g.api_user)
            return jsonify(week_reads['week'](g.api_user))

        @api.post('/matches/<match_id>/actions')
        def decide_match(match_id):
            body = json_object(required={'action'}, optional={'pass_reason', 'meeting_area'})
            return jsonify(match_action(g.api_user, match_id, body))

    @api.post('/reach/preview-areas')
    def preview_areas():
        body = json_object(required={'selected_values'})
        return jsonify(counts=area_preview(g.api_user, body['selected_values']))

    def action_view(action):
        def view():
            fields = {
                "health": {"mode", "categories", "include_undisclosed"},
                "work-verification": {"categories","include_undisclosed","verified_only","max_age_days"},
                "ignore": {"filter", "ignore"},
                "show-all": {"ignore"},
                "widen": {"lever"},
                "set-range": {"lever", "min", "max"},
                "set-choices": {"field", "selected_values"},
                "preview-range": {"lever", "min", "max"},   # quick-fixes item 16: counts only, nothing saved
            }[action]
            payload = json_object(required=fields, optional={'include_neighbourhoods'} if action == 'show-all' else set())
            if 'include_neighbourhoods' in payload and type(payload['include_neighbourhoods']) is not bool:
                return failure("validation_error", "include_neighbourhoods must be a boolean.", 400)
            for key in fields & {"filter", "lever"}:
                if not isinstance(payload[key], str):
                    return failure("validation_error", key + " must be a string.", 400)
            if action in ("widen", "set-range", "preview-range") and payload["lever"] not in g.api_user["preferences"]["adjustable"]:
                return failure("validation_error", "That filter is not available for your profile.", 400)
            if "ignore" in fields and type(payload["ignore"]) is not bool:
                return failure("validation_error", "ignore must be a boolean.", 400)
            if action in ("set-range", "preview-range"):
                for key in ("min", "max"):
                    value = payload[key]
                    try:
                        valid = type(value) in (int, float) and math.isfinite(value)
                    except OverflowError:
                        valid = False
                    if not valid:
                        return failure("validation_error", "min/max must be finite numbers.", 400)
                if payload["min"] > payload["max"]:
                    return failure("validation_error", "min must not exceed max.", 400)
            # Same handler, persistence and recomputed state as the web action.
            return reach_actions[action]()
        return view

    for action in reach_actions:
        api.add_url_rule("/reach/" + action, endpoint="reach_" + action.replace("-", "_"),
                         view_func=action_view(action), methods=["POST"])

    # speed-verify: Server-Timing on every API answer (total server time only; no personal data),
    # so slow endpoints show up in the browser, the app's network log and load tests.
    @app.before_request
    def api_timing_start():
        if request.path.startswith('/api/v1'):
            g.api_timing_start = time.perf_counter()

    @app.after_request
    def api_response(response):
        # App-level hook includes routing 404/405 and the existing incident handler.
        if request.path != "/api/v1" and not request.path.startswith("/api/v1/"):
            return response
        if response.status_code == 405:
            methods = getattr(request.routing_exception, "valid_methods", None)
            if methods:
                response.headers["Allow"] = ", ".join(sorted(methods))
        if response.status_code == 304:
            return response   # perf-static: an empty Not Modified keeps its ETag/Cache-Control
        payload = response.get_json(silent=True) or {}
        if response.status_code >= 400:
            codes = {400: "validation_error", 401: "authentication_required",
                     403: "forbidden", 404: "not_found", 405: "method_not_allowed",
                     415: "unsupported_media_type", 429: "rate_limited",
                     503: "auth_unavailable", 409: "state_conflict"}
            body = {"data": None, "error": {
                "code": payload.get("code", codes.get(response.status_code, "internal_error")),
                "message": payload.get("error", "Request failed."),
                "detail": payload.get("detail"), "reference": payload.get("reference") or g.get("request_id"),
            }}
        else:
            body = {"data": payload, "error": None}
        response.set_data(app.json.dumps(body))
        response.content_type = "application/json"
        started = g.get('api_timing_start')
        if started is not None:
            response.headers["Server-Timing"] = "app;dur=%.1f" % ((time.perf_counter() - started) * 1000)
        # Member data is never cached; only the public catalog lists opt in (static_lists.py).
        cacheable = g.get("cacheable") if response.status_code == 200 else None
        response.headers["Cache-Control"] = cacheable or "no-store"
        if cacheable:
            import static_lists
            response.headers["ETag"] = static_lists.etag_for(payload)
        return response

    app.register_blueprint(api)
