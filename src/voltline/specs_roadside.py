"""Roadside specs: assistance cases and provider dispatches.

Drivers stranded by a failed charge get assistance; providers
are dispatched and arrival times tracked against SLA.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

CASE_STATUSES = ("open", "dispatched", "resolved", "cancelled")
ISSUE_KINDS = ("flat_battery", "charger_fault", "locked_cable", "payment_failure", "other")

ASSISTANCE_CASE = entity(
    "assistance_case",
    "assistance_cases",
    "A roadside assistance case for a driver.",
    ref_to("customer"),
    ref_to("site", required=False),
    status(CASE_STATUSES, "open"),
    enum("issue", ISSUE_KINDS, required=True, indexed=True),
    day("opened_on", required=True, indexed=True),
    day("resolved_on", protected=True),
    integer("response_minutes", protected=True),
)

ASSISTANCE_DISPATCH = entity(
    "assistance_dispatch",
    "assistance_dispatches",
    "A provider dispatched to a case.",
    ref_to("assistance_case"),
    text("provider", required=True, max_length=200),
    day("dispatched_on", required=True, indexed=True),
    cents("cost_cents", default=0, minimum=0, protected=True),
)

ROADSIDE_ENTITIES = (ASSISTANCE_CASE, ASSISTANCE_DISPATCH)
