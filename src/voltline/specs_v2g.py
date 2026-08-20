"""Vehicle-to-grid specs: enrolments, dispatches, earnings.

A driver enrols a vehicle with the state-of-charge floor the
network must never cross. Dispatches discharge inside a window
at an agreed price; earnings accrue per completed dispatch and
are paid out in batches, so a driver can see exactly which
evenings earned what.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    day,
    entity,
    integer,
    mwh,
    ref_to,
    stamp,
    status,
    text,
)

ENROLMENT_STATUSES = ("pending", "active", "paused", "withdrawn")
DISPATCH_STATUSES = ("scheduled", "discharging", "completed", "cancelled", "failed")
EARNING_STATUSES = ("accrued", "paid", "void")

V2G_ENROLMENT = entity(
    "v2g_enrolment",
    "v2g_enrolments",
    "A vehicle enrolled for vehicle-to-grid discharge.",
    ref_to("customer"),
    ref_to("vehicle"),
    status(ENROLMENT_STATUSES, "pending"),
    integer("min_soc_percent", required=True, minimum=10, maximum=95),
    integer("max_discharge_kw", required=True, minimum=1, maximum=350),
    cents("price_cents_per_kwh", required=True, minimum=1),
    day("enrolled_on", required=True),
    day("withdrawn_on", protected=True),
    text("pause_reason", max_length=500, protected=True),
)

V2G_DISPATCH = entity(
    "v2g_dispatch",
    "v2g_dispatches",
    "One scheduled discharge window for an enrolled vehicle.",
    ref_to("v2g_enrolment"),
    status(DISPATCH_STATUSES, "scheduled"),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    integer("target_kw", required=True, minimum=1),
    integer("start_soc_percent", minimum=0, maximum=100, protected=True),
    integer("end_soc_percent", minimum=0, maximum=100, protected=True),
    mwh("discharged_mwh", default=0, minimum=0, protected=True),
    text("failure_reason", max_length=500, protected=True),
)

V2G_EARNING = entity(
    "v2g_earning",
    "v2g_earnings",
    "Money accrued from one completed dispatch.",
    ref_to("v2g_dispatch"),
    ref_to("customer"),
    status(EARNING_STATUSES, "accrued"),
    cents("amount_cents", required=True, minimum=0, protected=True),
    day("accrued_on", required=True, indexed=True),
    day("paid_on", protected=True),
    text("payout_reference", max_length=120, protected=True),
    unique_together=(("v2g_dispatch_id",),),
)

V2G_ENTITIES = (V2G_ENROLMENT, V2G_DISPATCH, V2G_EARNING)
