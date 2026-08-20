"""Home installation specs: surveys, quotes and visits.

A home charger sale is a small construction project: survey the
supply, quote against what the survey found, then visit to
install and commission. A quote cannot be accepted after it
expires, and a visit cannot complete before its survey passed.
"""

from __future__ import annotations

from voltline.spec import (
    boolean,
    cents,
    day,
    entity,
    enum,
    integer,
    ref_to,
    status,
    text,
)

SURVEY_STATUSES = ("booked", "passed", "failed", "cancelled")
SUPPLY_TYPES = ("single_phase", "three_phase", "looped_service")
QUOTE_STATUSES = ("draft", "sent", "accepted", "declined", "expired")
VISIT_STATUSES = ("scheduled", "completed", "failed", "cancelled")
VISIT_KINDS = ("install", "commissioning", "remedial", "removal")

INSTALLATION_SURVEY = entity(
    "installation_survey",
    "installation_surveys",
    "A home survey assessing supply for a charger install.",
    ref_to("customer"),
    status(SURVEY_STATUSES, "booked"),
    text("address", required=True, max_length=500),
    day("survey_on", required=True, indexed=True),
    enum("supply_type", SUPPLY_TYPES),
    integer("supply_amps", minimum=1, maximum=400),
    boolean("consumer_unit_upgrade", default=False),
    integer("cable_run_m", minimum=0, maximum=500),
    text("findings", max_length=1000, protected=True),
    text("failure_reason", max_length=500, protected=True),
)

INSTALLATION_QUOTE = entity(
    "installation_quote",
    "installation_quotes",
    "A priced quote against a passed survey.",
    ref_to("installation_survey"),
    status(QUOTE_STATUSES, "draft"),
    cents("charger_cents", required=True, minimum=0),
    cents("labour_cents", required=True, minimum=0),
    cents("materials_cents", default=0, minimum=0),
    cents("grant_cents", default=0, minimum=0),
    cents("total_cents", default=0, minimum=0, protected=True),
    day("issued_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True),
    day("accepted_on", protected=True),
)

INSTALLATION_VISIT = entity(
    "installation_visit",
    "installation_visits",
    "A booked visit to install, commission or remedy a charger.",
    ref_to("installation_quote"),
    enum("kind", VISIT_KINDS, required=True, indexed=True),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    text("engineer", max_length=120),
    text("charger_serial", max_length=120, protected=True),
    integer("commissioned_kw", minimum=1, maximum=350, protected=True),
    text("outcome_note", max_length=1000, protected=True),
    text("failure_reason", max_length=500, protected=True),
)

INSTALL_ENTITIES = (INSTALLATION_SURVEY, INSTALLATION_QUOTE, INSTALLATION_VISIT)
