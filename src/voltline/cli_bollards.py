"""Bollard CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import bollards_ops
from voltline.specs_bollards import BOLLARD_KINDS, STRIKE_SEVERITIES

BOLLARDS_VERBS: tuple[Verb, ...] = (
    Verb(
        "bollard",
        "register",
        "register a bollard",
        bollards_ops.register_bollard,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=BOLLARD_KINDS),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "bollard",
        "strike",
        "record a vehicle strike",
        bollards_ops.record_strike,
        with_id=True,
        args=(
            arg("--severity", required=True, choices=STRIKE_SEVERITIES),
            arg("--struck-on", date_arg, required=True),
        ),
    ),
    period_verb("bollard", "report", "bollard strikes in a period", bollards_ops.bollards_report),
    period_verb(
        "bollard", "trend", "bollards trend vs previous period", bollards_ops.bollards_trend
    ),
)
