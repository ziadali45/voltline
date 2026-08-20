"""Archive CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb, sweep_verb
from voltline.domain import archive_ops

ARCHIVE_VERBS: tuple[Verb, ...] = (
    Verb(
        "archive-box",
        "store",
        "store an archive box",
        archive_ops.store_box,
        args=(
            arg("--box-code", required=True),
            arg("--contents", required=True),
            arg("--location", required=True),
            arg("--stored-on", date_arg, required=True),
            arg("--destroy-after", date_arg, required=True),
        ),
    ),
    Verb(
        "archive-box",
        "retrieve",
        "retrieve a box",
        archive_ops.retrieve_box,
        with_id=True,
        args=(arg("--requester", required=True), arg("--requested-on", date_arg, required=True)),
    ),
    Verb(
        "box-retrieval",
        "return",
        "return a box",
        archive_ops.return_box,
        with_id=True,
        args=(arg("--returned-on", date_arg, required=True),),
    ),
    sweep_verb(
        "archive-box", "destroy-due", "destroy boxes past retention", archive_ops.destroy_due
    ),
    period_verb("archive-box", "report", "archive in a period", archive_ops.archive_report),
    period_verb(
        "archive-box", "trend", "archive trend vs previous period", archive_ops.archive_trend
    ),
)
