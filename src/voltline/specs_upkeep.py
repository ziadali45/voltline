"""Site upkeep specs: plans, visits, issues.

A plan puts a site on a cleaning cadence with a contractor;
visits are scheduled from the cadence and scored on completion,
and issues raised on a visit stay open until resolved.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

PLAN_STATUSES = ("active", "paused", "ended")
VISIT_STATUSES = ("scheduled", "completed", "missed", "cancelled")
ISSUE_STATUSES = ("open", "resolved")

UPKEEP_PLAN = entity(
    "upkeep_plan",
    "upkeep_plans",
    "A site's cleaning and upkeep cadence with a contractor.",
    ref_to("site"),
    status(PLAN_STATUSES, "active"),
    text("contractor", required=True, max_length=160),
    integer("frequency_days", required=True, minimum=1, maximum=90),
    cents("visit_fee_cents", required=True, minimum=0),
    day("starts_on", required=True, indexed=True),
    day("next_due_on", required=True, indexed=True, protected=True),
)

UPKEEP_VISIT = entity(
    "upkeep_visit",
    "upkeep_visits",
    "One scheduled upkeep visit, scored when completed.",
    ref_to("upkeep_plan"),
    status(VISIT_STATUSES, "scheduled"),
    day("scheduled_on", required=True, indexed=True),
    day("completed_on", protected=True),
    integer("score", minimum=0, maximum=100, protected=True),
    cents("fee_cents", default=0, minimum=0, protected=True),
    text("notes", max_length=1000, protected=True),
)

UPKEEP_ISSUE = entity(
    "upkeep_issue",
    "upkeep_issues",
    "An issue found on an upkeep visit, open until resolved.",
    ref_to("upkeep_visit"),
    status(ISSUE_STATUSES, "open"),
    text("description", required=True, max_length=500),
    day("raised_on", required=True),
    day("resolved_on", protected=True),
    text("resolution", max_length=500, protected=True),
)

UPKEEP_ENTITIES = (UPKEEP_PLAN, UPKEEP_VISIT, UPKEEP_ISSUE)
