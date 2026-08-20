"""Pest specs: control visits and findings.

Pest control visits inspect bait stations; findings drive
treatment follow-ups.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

PEST_KINDS = ("rodent", "insect", "bird", "other")
FINDING_STATUSES = ("open", "treated", "cleared")
VISIT_STATUSES = ("scheduled", "done", "missed")

PEST_VISIT = entity(
    "pest_visit",
    "pest_visits",
    "A pest control visit.",
    ref_to("site"),
    text("provider", required=True, max_length=200),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    integer("stations_checked", default=0, minimum=0, protected=True),
)

PEST_FINDING = entity(
    "pest_finding",
    "pest_findings",
    "A pest finding.",
    ref_to("site"),
    enum("kind", PEST_KINDS, required=True, indexed=True),
    status(FINDING_STATUSES, "open"),
    day("found_on", required=True, indexed=True),
    day("cleared_on", protected=True),
)

PEST_ENTITIES = (PEST_VISIT, PEST_FINDING)
