"""Holster CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import holsters_ops
from voltline.specs_holsters import HOLSTER_KINDS, REPAIR_KINDS

HOLSTERS_VERBS: tuple[Verb, ...] = (
    Verb(
        "connector-holster",
        "register",
        "register a holster",
        holsters_ops.register_holster,
        args=(
            arg("--charge-point-id", int, required=True),
            arg("--kind", required=True, choices=HOLSTER_KINDS),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "connector-holster",
        "report-broken",
        "report a broken holster",
        holsters_ops.report_broken,
        with_id=True,
    ),
    Verb(
        "connector-holster",
        "repair",
        "repair a holster",
        holsters_ops.repair_holster,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=REPAIR_KINDS),
            arg("--repaired-on", date_arg, required=True),
            arg("--cost-cents", int, required=True),
        ),
    ),
    period_verb(
        "connector-holster", "report", "holster repairs in a period", holsters_ops.holsters_report
    ),
    period_verb(
        "connector-holster",
        "trend",
        "holsters trend vs previous period",
        holsters_ops.holsters_trend,
    ),
)
