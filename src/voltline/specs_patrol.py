"""Patrol specs: security patrols and incidents.

Sites are patrolled on rounds; checkpoints are scanned and
incidents logged with severity.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

PATROL_STATUSES = ("scheduled", "completed", "missed")
INCIDENT_KINDS = ("trespass", "vandalism", "theft", "alarm",
                  "other")
INCIDENT_SEVERITIES = ("low", "medium", "high")
INCIDENT_STATUSES = ("open", "investigating", "closed")

SECURITY_PATROL = entity(
    "security_patrol", "security_patrols", "A security patrol.",
    ref_to("site"),
    text("guard_name", required=True, max_length=200),
    status(PATROL_STATUSES, "scheduled"),
    day("patrol_on", required=True, indexed=True),
    integer("checkpoints_total", required=True, minimum=1),
    integer("checkpoints_hit", default=0, minimum=0,
            protected=True))

SECURITY_INCIDENT = entity(
    "security_incident", "security_incidents",
    "A security incident at a site.",
    ref_to("site"),
    enum("kind", INCIDENT_KINDS, required=True, indexed=True),
    enum("severity", INCIDENT_SEVERITIES, required=True),
    status(INCIDENT_STATUSES, "open"),
    day("occurred_on", required=True, indexed=True))

PATROL_ENTITIES = (SECURITY_PATROL, SECURITY_INCIDENT)
