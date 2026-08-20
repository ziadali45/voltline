"""Patrol CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import patrol_ops
from voltline.specs_patrol import INCIDENT_KINDS, INCIDENT_SEVERITIES

PATROL_VERBS: tuple[Verb, ...] = (
    Verb(
        "security-patrol",
        "schedule",
        "schedule a patrol",
        patrol_ops.schedule_patrol,
        args=(
            SITE_ID_ARG,
            arg("--guard-name", required=True),
            arg("--patrol-on", date_arg, required=True),
            arg("--checkpoints-total", int, required=True),
        ),
    ),
    Verb(
        "security-patrol",
        "complete",
        "complete a patrol",
        patrol_ops.complete_patrol,
        with_id=True,
        args=(arg("--checkpoints-hit", int, required=True),),
    ),
    Verb(
        "security-incident",
        "log",
        "log an incident",
        patrol_ops.log_incident,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=INCIDENT_KINDS),
            arg("--severity", required=True, choices=INCIDENT_SEVERITIES),
            arg("--occurred-on", date_arg, required=True),
        ),
    ),
    period_verb("security-patrol", "report", "patrols in a period", patrol_ops.patrol_report),
)
