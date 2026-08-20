"""Shower CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import showers_ops
from voltline.specs_showers import CLEAN_RESULTS, ROOM_KINDS

SHOWERS_VERBS: tuple[Verb, ...] = (
    Verb(
        "staff-room",
        "register",
        "register a staff room",
        showers_ops.register_room,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=ROOM_KINDS),
            arg("--capacity", int, required=True),
        ),
    ),
    Verb(
        "staff-room",
        "clean",
        "clean a staff room",
        showers_ops.clean_room,
        with_id=True,
        args=(
            arg("--result", required=True, choices=CLEAN_RESULTS),
            arg("--cleaner", required=True),
            arg("--cleaned-on", date_arg, required=True),
        ),
    ),
    period_verb("staff-room", "report", "facility cleans in a period", showers_ops.showers_report),
)
