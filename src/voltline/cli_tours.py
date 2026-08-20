"""Tour CLI verbs: scheduling, booking, attendance."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
)
from voltline.domain import tours_ops

TOUR_VERBS: tuple[Verb, ...] = (
    Verb(
        "site-tour",
        "schedule",
        "schedule a tour",
        tours_ops.schedule_tour,
        args=(
            SITE_ID_ARG,
            arg("--guide", required=True),
            arg("--tour-on", date_arg, required=True),
            arg("--capacity", int, required=True),
        ),
    ),
    Verb(
        "site-tour",
        "book",
        "book a visitor",
        tours_ops.book_visitor,
        with_id=True,
        args=(
            arg("--name", required=True),
            arg("--party-size", int, default=1),
            arg("--organisation"),
        ),
    ),
    Verb(
        "tour-visitor",
        "attend",
        "mark attendance",
        tours_ops.mark_attendance,
        with_id=True,
        args=(arg("--attended", bool_arg, default=True),),
    ),
    Verb("site-tour", "hold", "mark a tour held", tours_ops.hold_tour, with_id=True),
    period_verb("site-tour", "report", "tours in a period", tours_ops.tours_report),
)
