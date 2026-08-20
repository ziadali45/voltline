"""Reader CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import readers_ops
from voltline.specs_readers import CHECK_RESULTS, READER_KINDS

READERS_VERBS: tuple[Verb, ...] = (
    Verb(
        "card-reader",
        "register",
        "register a card reader",
        readers_ops.register_reader,
        args=(
            arg("--charge-point-id", int, required=True),
            arg("--kind", required=True, choices=READER_KINDS),
            arg("--firmware", required=True),
            arg("--installed-on", date_arg, required=True),
            arg("--next-check-on", date_arg, required=True),
        ),
    ),
    Verb(
        "card-reader",
        "check",
        "check a card reader",
        readers_ops.check_reader,
        with_id=True,
        args=(
            arg("--result", required=True, choices=CHECK_RESULTS),
            arg("--reads-tested", int, required=True),
            arg("--reads-failed", int, required=True),
            arg("--checked-on", date_arg, required=True),
        ),
    ),
    period_verb("card-reader", "report", "reader checks in a period", readers_ops.readers_report),
)
