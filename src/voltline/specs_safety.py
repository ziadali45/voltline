"""Safety specs: incidents and corrective actions.

An incident is not closed when the paperwork is filed; it
closes when every corrective action is verified done. The
severity ladder drives notification deadlines, and actions
carry owners and due dates so overdue safety work is a
query, not a memory.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, stamp, status, text

INCIDENT_KINDS = (
    "electric_shock",
    "arc_flash",
    "fire",
    "vehicle_collision",
    "slip_trip",
    "chemical_spill",
    "near_miss",
    "other",
)
SEVERITIES = ("minor", "moderate", "major", "critical")
INCIDENT_STATUSES = ("reported", "investigating", "actions_open", "closed")
ACTION_STATUSES = ("open", "done", "verified", "overdue")

SAFETY_INCIDENT = entity(
    "safety_incident",
    "safety_incidents",
    "A safety incident or near miss at a site.",
    ref_to("site"),
    ref_to("charge_point", required=False),
    enum("kind", INCIDENT_KINDS, required=True, indexed=True),
    enum("severity", SEVERITIES, required=True, indexed=True),
    status(INCIDENT_STATUSES, "reported"),
    stamp("occurred_at", required=True, indexed=True),
    text("description", required=True, max_length=2000),
    text("reported_by", required=True, max_length=120),
    text("injured_party", max_length=200),
    text("immediate_action", max_length=1000),
    text("root_cause", max_length=2000, protected=True),
    text("investigator", max_length=120, protected=True),
    stamp("notified_at", protected=True),
    day("closed_on", protected=True),
)

CORRECTIVE_ACTION = entity(
    "corrective_action",
    "corrective_actions",
    "One corrective action arising from an incident investigation.",
    ref_to("safety_incident"),
    text("action", required=True, max_length=1000),
    text("owner", required=True, max_length=120),
    status(ACTION_STATUSES, "open"),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
    text("evidence", max_length=1000, protected=True),
    text("verified_by", max_length=120, protected=True),
    day("verified_on", protected=True),
)

SAFETY_ENTITIES = (SAFETY_INCIDENT, CORRECTIVE_ACTION)
