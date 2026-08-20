"""Asbestos specs: register entries and surveys.

Asbestos-containing materials are registered by location
with risk ratings and re-inspection dates.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

RISK_RATINGS = ("low", "medium", "high")
ENTRY_STATUSES = ("present", "encapsulated", "removed")
SURVEY_KINDS = ("management", "refurbishment", "demolition")

ASBESTOS_ENTRY = entity(
    "asbestos_entry",
    "asbestos_entries",
    "A registered asbestos material.",
    ref_to("site"),
    text("location", required=True, max_length=300),
    text("material", required=True, max_length=200),
    enum("risk", RISK_RATINGS, required=True, indexed=True),
    status(ENTRY_STATUSES, "present"),
    day("identified_on", required=True, indexed=True),
    day("reinspect_on", required=True, indexed=True),
)

ASBESTOS_SURVEY = entity(
    "asbestos_survey",
    "asbestos_surveys",
    "An asbestos survey.",
    ref_to("site"),
    enum("kind", SURVEY_KINDS, required=True),
    text("surveyor", required=True, max_length=200),
    day("surveyed_on", required=True, indexed=True),
    integer("samples", required=True, minimum=0),
)

ASBESTOS_ENTITIES = (ASBESTOS_ENTRY, ASBESTOS_SURVEY)
