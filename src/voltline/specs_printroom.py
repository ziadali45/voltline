"""Print room specs: print jobs and paper stock.

Internal printing is charged back by department; paper
stock is tracked by size.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, status, text

PAPER_SIZES = ("a4", "a3", "letter", "label")
JOB_STATUSES = ("queued", "printing", "done", "cancelled")

PRINT_JOB = entity(
    "print_job",
    "print_jobs",
    "An internal print job.",
    text("department", required=True, max_length=100, indexed=True),
    enum("paper_size", PAPER_SIZES, required=True),
    status(JOB_STATUSES, "queued"),
    integer("pages", required=True, minimum=1),
    integer("copies", default=1, minimum=1),
    cents("charge_cents", default=0, minimum=0, protected=True),
    day("requested_on", required=True, indexed=True),
)

PAPER_STOCK = entity(
    "paper_stock",
    "paper_stocks",
    "Paper stock by size.",
    enum("paper_size", PAPER_SIZES, required=True, indexed=True),
    integer("reams", required=True, minimum=0),
    day("counted_on", required=True, indexed=True),
)

PRINTROOM_ENTITIES = (PRINT_JOB, PAPER_STOCK)
