"""Office move CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import officemove_ops

OFFICEMOVE_VERBS: tuple[Verb, ...] = (
    Verb(
        "office-move",
        "plan",
        "plan an office move",
        officemove_ops.plan_move,
        args=(
            arg("--from-location", required=True),
            arg("--to-location", required=True),
            arg("--move-on", date_arg, required=True),
            arg("--budget-cents", int, required=True),
        ),
    ),
    Verb(
        "office-move",
        "spend",
        "record move spend",
        officemove_ops.record_spend,
        with_id=True,
        args=(arg("--amount-cents", int, required=True),),
    ),
    Verb(
        "move-crate",
        "pack",
        "pack a crate",
        officemove_ops.pack_crate,
        args=(
            arg("--crate-code", required=True),
            arg("--contents", required=True),
            arg("--packed-on", date_arg, required=True),
        ),
    ),
    Verb("move-crate", "deliver", "deliver a crate", officemove_ops.deliver_crate, with_id=True),
    Verb(
        "desk-assignment",
        "assign",
        "assign a desk",
        officemove_ops.assign_desk,
        args=(
            arg("--staff-name", required=True),
            arg("--desk-code", required=True),
            arg("--assigned-on", date_arg, required=True),
        ),
    ),
    period_verb("office-move", "report", "moves in a period", officemove_ops.officemove_report),
)
