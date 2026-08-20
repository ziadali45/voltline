"""Cycle rack CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import cyclerack_ops
from voltline.specs_cyclerack import RACK_KINDS

CYCLERACK_VERBS: tuple[Verb, ...] = (
    Verb(
        "cycle-rack",
        "register",
        "register a cycle rack",
        cyclerack_ops.register_rack,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=RACK_KINDS),
            arg("--spaces", int, required=True),
        ),
    ),
    Verb(
        "cycle-rack",
        "count",
        "count occupied spaces",
        cyclerack_ops.count_rack,
        with_id=True,
        args=(arg("--occupied", int, required=True),),
    ),
    Verb(
        "bike-locker",
        "register",
        "register a bike locker",
        cyclerack_ops.register_locker,
        args=(SITE_ID_ARG, arg("--label", required=True)),
    ),
    Verb(
        "bike-locker",
        "allocate",
        "allocate a locker",
        cyclerack_ops.allocate_locker,
        with_id=True,
        args=(arg("--holder", required=True), arg("--allocated-on", date_arg, required=True)),
    ),
    period_verb(
        "cycle-rack", "report", "cycle parking in a period", cyclerack_ops.cyclerack_report
    ),
    period_verb(
        "cycle-rack", "trend", "cyclerack trend vs previous period", cyclerack_ops.cyclerack_trend
    ),
)
