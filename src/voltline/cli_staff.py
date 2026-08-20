"""Staff CLI verbs: rosters, appraisals, exit interviews."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import staff_ops
from voltline.specs_staff import EXIT_THEMES, RATINGS, SHIFT_KINDS

STAFF_VERBS: tuple[Verb, ...] = (
    Verb(
        "shift",
        "roster",
        "roster a staff shift",
        staff_ops.roster_shift,
        args=(
            SITE_ID_ARG,
            arg("--staff-name", required=True),
            arg("--kind", required=True, choices=SHIFT_KINDS),
            arg("--shift-on", date_arg, required=True),
            arg("--hours", int, required=True),
        ),
    ),
    Verb(
        "shift",
        "record",
        "record a shift outcome",
        staff_ops.record_shift_outcome,
        with_id=True,
        args=(arg("--outcome", required=True, choices=("worked", "absent")),),
    ),
    Verb(
        "appraisal",
        "hold",
        "record a held appraisal",
        staff_ops.hold_appraisal,
        args=(
            arg("--staff-name", required=True),
            arg("--reviewer", required=True),
            arg("--rating", required=True, choices=RATINGS),
            arg("--scheduled-on", date_arg, required=True),
            arg("--held-on", date_arg, required=True),
        ),
    ),
    Verb(
        "exit-interview",
        "record",
        "record an exit interview",
        staff_ops.record_exit,
        args=(
            arg("--staff-name", required=True),
            arg("--theme", required=True, choices=EXIT_THEMES),
            arg("--interviewed-on", date_arg, required=True),
        ),
    ),
    period_verb("shift", "report", "staffing in a period", staff_ops.staff_report),
)
