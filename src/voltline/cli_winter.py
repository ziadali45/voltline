"""Winter CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import winter_ops
from voltline.specs_winter import RUN_KINDS

WINTER_VERBS: tuple[Verb, ...] = (
    Verb(
        "winter-run",
        "schedule",
        "schedule a winter run",
        winter_ops.schedule_run,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=RUN_KINDS),
            arg("--run-on", date_arg, required=True),
        ),
    ),
    Verb(
        "winter-run",
        "complete",
        "complete a winter run",
        winter_ops.complete_run,
        with_id=True,
        args=(arg("--salt-kg", int, required=True), arg("--areas-treated", int, required=True)),
    ),
    period_verb("winter-run", "report", "winter runs in a period", winter_ops.winter_report),
)
