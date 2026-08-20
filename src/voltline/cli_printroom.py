"""Print room CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import printroom_ops
from voltline.specs_printroom import PAPER_SIZES

PRINTROOM_VERBS: tuple[Verb, ...] = (
    Verb(
        "print-job",
        "request",
        "request a print job",
        printroom_ops.request_job,
        args=(
            arg("--department", required=True),
            arg("--paper-size", required=True, choices=PAPER_SIZES),
            arg("--pages", int, required=True),
            arg("--copies", int, default=1),
            arg("--requested-on", date_arg, required=True),
        ),
    ),
    Verb("print-job", "complete", "complete a print job", printroom_ops.complete_job, with_id=True),
    Verb(
        "paper-stock",
        "count",
        "count paper stock",
        printroom_ops.count_stock,
        args=(
            arg("--paper-size", required=True, choices=PAPER_SIZES),
            arg("--reams", int, required=True),
            arg("--counted-on", date_arg, required=True),
        ),
    ),
    period_verb("print-job", "report", "print jobs in a period", printroom_ops.printroom_report),
)
