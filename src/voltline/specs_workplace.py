"""Workplace charging specs: schemes, enrolments, allowances.

An employer scheme gives enrolled staff a monthly energy
allowance at workplace sites. Allowance use is computed from
completed sessions in the month, never stored as a counter that
can drift from the sessions it claims to summarise.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    day,
    entity,
    integer,
    mwh,
    ref_to,
    status,
    text,
)

SCHEME_STATUSES = ("draft", "active", "suspended", "ended")
ENROLMENT_STATUSES = ("pending", "active", "paused", "left")
ALLOWANCE_STATUSES = ("open", "closed", "exceeded")

WORKPLACE_SCHEME = entity(
    "workplace_scheme",
    "workplace_schemes",
    "An employer's workplace charging scheme at one site.",
    ref_to("site"),
    status(SCHEME_STATUSES, "draft"),
    text("employer_name", required=True, max_length=200),
    mwh("monthly_allowance_mwh", required=True, minimum=1),
    cents("overage_cents_per_kwh", default=0, minimum=0),
    day("starts_on", required=True, indexed=True),
    day("ends_on", indexed=True),
    text("suspend_reason", max_length=500, protected=True),
)

WORKPLACE_ENROLMENT = entity(
    "workplace_enrolment",
    "workplace_enrolments",
    "An employee enrolled in a workplace scheme.",
    ref_to("workplace_scheme"),
    ref_to("customer"),
    status(ENROLMENT_STATUSES, "pending"),
    text("employee_ref", required=True, max_length=80),
    day("enrolled_on", required=True),
    day("left_on", protected=True),
    text("pause_reason", max_length=500, protected=True),
    unique_together=(("workplace_scheme_id", "employee_ref"),),
)

ALLOWANCE_PERIOD = entity(
    "allowance_period",
    "allowance_periods",
    "One enrolment's allowance month, closed with its usage.",
    ref_to("workplace_enrolment"),
    status(ALLOWANCE_STATUSES, "open"),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    mwh("allowance_mwh", required=True, minimum=1, protected=True),
    mwh("used_mwh", default=0, minimum=0, protected=True),
    mwh("overage_mwh", default=0, minimum=0, protected=True),
    cents("overage_cents", default=0, minimum=0, protected=True),
    integer("session_count", default=0, minimum=0, protected=True),
    unique_together=(("workplace_enrolment_id", "period_start"),),
)

WORKPLACE_ENTITIES = (WORKPLACE_SCHEME, WORKPLACE_ENROLMENT, ALLOWANCE_PERIOD)
