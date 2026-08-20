"""Door CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import doors_ops
from voltline.specs_doors import DOOR_KINDS, SERVICE_RESULTS

DOORS_VERBS: tuple[Verb, ...] = (
    Verb(
        "automatic-door",
        "register",
        "register a door",
        doors_ops.register_door,
        args=(
            SITE_ID_ARG,
            arg("--entrance", required=True),
            arg("--kind", required=True, choices=DOOR_KINDS),
            arg("--next-service-on", date_arg, required=True),
        ),
    ),
    Verb(
        "automatic-door",
        "service",
        "service a door",
        doors_ops.service_door,
        with_id=True,
        args=(
            arg("--result", required=True, choices=SERVICE_RESULTS),
            arg("--engineer", required=True),
            arg("--serviced-on", date_arg, required=True),
        ),
    ),
    period_verb("automatic-door", "report", "door services in a period", doors_ops.doors_report),
    period_verb("automatic-door", "trend", "doors trend vs previous period", doors_ops.doors_trend),
)
