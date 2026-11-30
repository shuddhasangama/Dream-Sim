"""Historical fee labels and scope metadata (Segment D).

This module does not grant access. Fee gates use billing_service.fee_satisfied,
which accepts only an explicit fee waiver or a verified billing entitlement.

Scope matters more than it looks. A fee is not "paid once, forever" — the
availability fee is per date, so the second date must charge again. Every
entitlement is therefore keyed on (user, purpose, scope_id), and choosing
the right scope_id is the caller's job:

    availability  -> the LockIn id      (one fee per date arranged)
    agreement     -> the DatePlan id    (one fee per agreement signed)
    stage_gate    -> the pair id        (one fee per checkpoint crossed)
    guru          -> the billing period (a subscription, not a one-off)

Pure historical fee and formatting functions; no active route writes Payment rows.
"""

from __future__ import annotations

import uuid
from typing import Any

# ── the fee labels (prd-pricing) ──────────────────────────────────────────
# prd-pricing (owner decision): billing_catalog.py is the ONLY price source. This
# module keeps the historical purpose names, labels and scoping notes; every amount
# below is READ from billing_catalog (PURPOSE_PRODUCT), never written here.

AVAILABILITY = "availability"
AGREEMENT = "agreement"
STAGE_GATE = "stage_gate"
GURU = "guru"
CANCELLATION = "cancellation"

# Which catalogue product prices each historical purpose. The date agreement is part of
# the date-mechanics payment; the stage checkpoint is Engagement + Marriage.
PURPOSE_PRODUCT = {AVAILABILITY: "date_mechanics", AGREEMENT: "date_mechanics",
                   STAGE_GATE: "engagement_marriage", GURU: "guru"}

FEES = {
    AVAILABILITY: {"label": "Date mechanics",
                   "blurb": "Opens date planning for this date once you have both paid.", "recurring": False},
    AGREEMENT: {"label": "Date mechanics",
                "blurb": "The date agreement is part of the date-mechanics payment.", "recurring": False},
    STAGE_GATE: {"label": "Engagement + Marriage",
                 "blurb": "The conversation that moves you both to the next stage, and the record of it.", "recurring": False},
    GURU: {"label": "Guru", "blurb": "Guru chat and guidance. Renews monthly; cancel anytime.", "recurring": True},
    # 2026-09-04, user's rule: a PENALTY charged after the fact to whoever cancels a
    # confirmed date inside 24 hours, never a gate. Amount: billing_catalog.LATE_CANCELLATION.
    CANCELLATION: {"label": "Late cancellation",
                   "blurb": "Charged when a confirmed date is cancelled inside 24 hours of the slot.", "recurring": False},
}
PURPOSES = tuple(FEES)

PAID = "paid"
FAILED = "failed"
PENDING = "pending"
STATUSES = (PENDING, PAID, FAILED)


def fee(purpose: str) -> dict[str, Any]:
    """Label, blurb and the amount in whole rupees, read from billing_catalog."""
    if purpose not in FEES:
        raise ValueError(f"Unknown purpose {purpose!r}; expected one of {PURPOSES}")
    import billing_catalog
    paise = billing_catalog.LATE_CANCELLATION if purpose == CANCELLATION else billing_catalog.amount(PURPOSE_PRODUCT[purpose])
    return {**FEES[purpose], "amount_inr": paise // 100}


def amount_label(purpose: str) -> str:
    return f"₹{fee(purpose)['amount_inr']:,}"


def payment_row(
    user_id: str,
    purpose: str,
    scope_id: str,
    created_at: str,
    status: str = PENDING,
) -> dict[str, Any]:
    """The Payment row to persist. `reference` stands in for the gateway's
    own order id — a real integration writes the gateway's value here
    instead of a generated one, and nothing else changes."""
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status!r}; expected one of {STATUSES}")
    return {
        "id": f"{user_id}:{purpose}:{scope_id}",
        "user_id": user_id,
        "purpose": purpose,
        "scope_id": scope_id,
        "amount_inr": fee(purpose)["amount_inr"],
        "status": status,
        "reference": f"sim_{uuid.uuid4().hex[:16]}",
        "created_at": created_at,
    }


def checkout_view(purpose: str, scope_id: str, paid: bool) -> dict[str, Any]:
    """Legacy formatting only. No HTTP route renders this view."""
    f = fee(purpose)
    return {
        "purpose": purpose,
        "scope_id": scope_id,
        "label": f["label"],
        "blurb": f["blurb"],
        "amount": amount_label(purpose),
        "recurring": f["recurring"],
        "period": "per month" if f["recurring"] else "one-off",
        "paid": paid,
        "cta": "Paid ✓" if paid else f"Pay {amount_label(purpose)}",
    }
