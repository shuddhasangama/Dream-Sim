"""Refuse production startup when test-only switches are enabled.

The guard logs setting names only. It never logs values, which may contain
account identifiers or other operational data.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("dhashu.prod_guard")

TRUTHY = frozenset({"1", "true", "yes", "on"})
TEST_SWITCHES = {
    "DHASHU_MANUAL_CLOCK_START": "nonempty",
    "DHASHU_SIMULATED_CLOCK": "truthy",
    "DHASHU_TESTER_NO_OTP": "truthy",
    "DHASHU_IDENTITY_TEST_AUTO_APPROVE": "truthy",
    "DHASHU_IDENTITY_VERIFICATION_MODE": "simulation",
    "BETA_DATE_SIMULATION_ENABLED": "truthy",
    "DHASHU_TEST_REPEAT": "truthy",
    "DHASHU_ACCELERATED_TEST": "truthy",
    "DHASHU_ASYNC_TEST": "truthy",
    "DHASHU_FIXED_TEST_PAIRS": "nonempty",
    # cq-legacy (clean-up): the simulator / demo panel is local-only (DEMO_MODE defaults to off);
    # production now refuses it like the other test switches.
    "DEMO_MODE": "truthy",
}
PRODUCTION_ENVIRONMENTS = (
    "RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_NAME", "DHASHU_ENVIRONMENT",
    "APP_ENV", "ENVIRONMENT", "FLASK_ENV", "NODE_ENV",
)


def production(env=None) -> bool:
    """Whether the supplied environment explicitly identifies production."""
    env = os.environ if env is None else env
    return any(str(env.get(name, "")).strip().lower() in {"prod", "production"}
               for name in PRODUCTION_ENVIRONMENTS)


def enabled_test_switches(env=None) -> list[str]:
    """Return active test setting names in stable order, without their values."""
    env = os.environ if env is None else env
    active = []
    for name, kind in TEST_SWITCHES.items():
        value = str(env.get(name, "")).strip()
        if ((kind == "truthy" and value.lower() in TRUTHY)
                or (kind == "simulation" and value.lower() == "simulation")
                or (kind == "nonempty" and bool(value))):
            active.append(name)
    return sorted(active)


def guru_testers_with_live_billing(env=None) -> bool:
    """guru-testers: DHASHU_GURU_TESTERS is a TEST-mode list. Together with live billing it is refused."""
    env = os.environ if env is None else env
    return bool(str(env.get("DHASHU_GURU_TESTERS", "")).strip()) and str(env.get("DHASHU_BILLING_MODE", "")).strip().lower() == "live"


def assert_safe_startup(env=None) -> None:
    """Fail closed in production if any test-only behavior is configured."""
    env = os.environ if env is None else env
    manual = str(env.get("DHASHU_MANUAL_CLOCK_START", "")).strip()
    if manual and not production(env):
        from manual_clock import parse
        parse(manual)
        if any(str(env.get(k, '')).strip().lower() in TRUTHY for k in (
                'DHASHU_SIMULATED_CLOCK','DHASHU_ASYNC_TEST','DHASHU_ACCELERATED_TEST','DHASHU_TEST_REPEAT')):
            raise RuntimeError('Turn off simulated, async, accelerated and repeating clocks before using manual time.')
    if guru_testers_with_live_billing(env):
        # Any environment: live billing means real members and real money.
        log.error("Startup refused: DHASHU_GURU_TESTERS is set while DHASHU_BILLING_MODE=live; remove DHASHU_GURU_TESTERS")
        raise RuntimeError("DHASHU_GURU_TESTERS is for test billing only; remove it when DHASHU_BILLING_MODE=live")
    if not production(env):
        return
    active = enabled_test_switches(env)
    if not active:
        return
    for name in active:
        log.error("Production startup refused: test-only setting %s is enabled", name)
    raise RuntimeError("Test-only settings are forbidden in production: " + ", ".join(active))
