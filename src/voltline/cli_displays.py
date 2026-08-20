"""Display CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import displays_ops
from voltline.specs_displays import DISPLAY_KINDS, DISPLAY_STATUSES

DISPLAYS_VERBS: tuple[Verb, ...] = (
    Verb(
        "info-display",
        "register",
        "register a status display",
        displays_ops.register_display,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=DISPLAY_KINDS),
            arg("--location", required=True),
            arg("--installed-on", date_arg, required=True),
            arg("--brightness-pct", int, required=True),
        ),
    ),
    Verb(
        "info-display",
        "set-status",
        "set a display status",
        displays_ops.set_display_status,
        with_id=True,
        args=(arg("--new-status", required=True, choices=DISPLAY_STATUSES),),
    ),
    Verb(
        "info-display",
        "push",
        "push content to a display",
        displays_ops.update_display,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("shown", "failed")),
            arg("--updated-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "info-display", "report", "display updates in a period", displays_ops.displays_report
    ),
    period_verb(
        "info-display", "trend", "displays trend vs previous period", displays_ops.displays_trend
    ),
)
