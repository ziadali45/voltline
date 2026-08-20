"""Extinguisher CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import extinguisher_ops
from voltline.specs_extinguisher import AGENT_KINDS, SERVICE_RESULTS

EXTINGUISHER_VERBS: tuple[Verb, ...] = (
    Verb(
        "extinguisher",
        "register",
        "register an extinguisher",
        extinguisher_ops.register_extinguisher,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--agent", required=True, choices=AGENT_KINDS),
            arg("--size-kg", int, required=True),
            arg("--next-service-on", date_arg, required=True),
        ),
    ),
    Verb(
        "extinguisher",
        "service",
        "service an extinguisher",
        extinguisher_ops.service_extinguisher,
        with_id=True,
        args=(
            arg("--result", required=True, choices=SERVICE_RESULTS),
            arg("--engineer", required=True),
            arg("--serviced-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "extinguisher",
        "report",
        "extinguisher services in a period",
        extinguisher_ops.extinguisher_report,
    ),
    period_verb(
        "extinguisher",
        "trend",
        "extinguisher trend vs previous period",
        extinguisher_ops.extinguisher_trend,
    ),
)
