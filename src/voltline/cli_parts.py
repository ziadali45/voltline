"""Spare-part CLI verbs: catalogue, stock movements and reports."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, register_verbs, ts_arg
from voltline.domain import parts_ops
from voltline.specs_parts import PART_CATEGORIES

PART_VERBS: tuple[Verb, ...] = (
    Verb("spare-part", "register", "register a catalogue spare part",
         parts_ops.register_spare_part, args=(
             arg("--sku", required=True), arg("--name", required=True),
             arg("--category", required=True, choices=PART_CATEGORIES),
             arg("--unit-cost-cents", int, required=True),
             arg("--reorder-level", int, required=True), arg("--supplier"))),
    Verb("spare-part", "discontinue", "discontinue a part with nothing reserved",
         parts_ops.discontinue_spare_part, with_id=True),
    Verb("part-stock", "receive", "receive spare parts at a site",
         parts_ops.receive_parts, args=(
             arg("--spare-part-id", int, required=True),
             arg("--site-id", int, required=True),
             arg("--quantity", int, required=True),
             arg("--recorded-at", ts_arg, required=True), arg("--bin-label"))),
    Verb("part-stock", "reserve", "reserve available stock for a job",
         parts_ops.reserve_parts, args=(
             arg("--part-stock-id", int, required=True),
             arg("--quantity", int, required=True),
             arg("--recorded-at", ts_arg, required=True),
             arg("--maintenance-job-id", int))),
    Verb("part-stock", "issue", "issue reserved stock to a job",
         parts_ops.issue_parts, args=(
             arg("--part-stock-id", int, required=True),
             arg("--quantity", int, required=True),
             arg("--recorded-at", ts_arg, required=True),
             arg("--maintenance-job-id", int))),
    Verb("part-stock", "return", "return unused parts to the shelf",
         parts_ops.return_parts, args=(
             arg("--part-stock-id", int, required=True),
             arg("--quantity", int, required=True),
             arg("--recorded-at", ts_arg, required=True),
             arg("--reason", required=True))),
    Verb("part-stock", "adjust", "adjust stock after a count, with a reason",
         parts_ops.adjust_stock, args=(
             arg("--part-stock-id", int, required=True),
             arg("--delta", int, required=True),
             arg("--recorded-at", ts_arg, required=True),
             arg("--reason", required=True))),
    Verb("part-stock", "low-stock", "stock at or below reorder level",
         parts_ops.low_stock_report, actor=False, args=(
             arg("--site-id", int),)),
    Verb("part-stock", "value", "units and stock value summary",
         parts_ops.stock_value_summary, actor=False, args=(
             arg("--site-id", int),)),
    Verb("part-stock", "history", "movement ledger for one stock row",
         parts_ops.movement_history, actor=False, with_id=True, args=(
             arg("--kind"),)),
)


def register_parts_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, PART_VERBS)
