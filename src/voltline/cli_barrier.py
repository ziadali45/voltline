"""Barrier CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import barrier_ops
from voltline.specs_barrier import BARRIER_KINDS, BARRIER_STATUSES, EVENT_KINDS

BARRIER_VERBS: tuple[Verb, ...] = (
    Verb(
        "entry-barrier",
        "register",
        "register a barrier",
        barrier_ops.register_barrier,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=BARRIER_KINDS),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "entry-barrier",
        "set-status",
        "set barrier status",
        barrier_ops.set_barrier_status,
        with_id=True,
        args=(arg("--status", required=True, choices=BARRIER_STATUSES),),
    ),
    Verb(
        "barrier-event",
        "log",
        "log a barrier event",
        barrier_ops.log_event,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=EVENT_KINDS),
            arg("--plate"),
            arg("--event-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "entry-barrier", "report", "barrier events in a period", barrier_ops.barrier_report
    ),
    period_verb(
        "entry-barrier", "trend", "barrier trend vs previous period", barrier_ops.barrier_trend
    ),
)
