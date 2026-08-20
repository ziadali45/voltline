"""Cleaning specs: contracts, visits and inspections.

Sites are cleaned under contract; visits are logged and
quality inspected against a score threshold.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

FREQUENCIES = ("daily", "weekly", "fortnightly", "monthly")
VISIT_STATUSES = ("scheduled", "done", "missed")
CONTRACT_STATUSES = ("active", "paused", "ended")

CLEANING_CONTRACT = entity(
    "cleaning_contract",
    "cleaning_contracts",
    "A site cleaning contract.",
    ref_to("site"),
    text("provider", required=True, max_length=200),
    enum("frequency", FREQUENCIES, required=True),
    status(CONTRACT_STATUSES, "active"),
    cents("monthly_cents", required=True, minimum=0),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True),
)

CLEANING_VISIT = entity(
    "cleaning_visit",
    "cleaning_visits",
    "A cleaning visit.",
    ref_to("cleaning_contract"),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    integer("quality_score", protected=True),
)

CLEANING_ENTITIES = (CLEANING_CONTRACT, CLEANING_VISIT)
