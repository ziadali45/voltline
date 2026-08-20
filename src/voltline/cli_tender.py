"""Tender CLI verbs: bids, scoring, award."""

from __future__ import annotations

import argparse

from voltline.cli_common import (
    Verb,
    arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import tender_ops


def scores_arg(text: str) -> dict[int, int]:
    """Parse ``bid_id:quality`` pairs separated by commas."""
    scores: dict[int, int] = {}
    for pair in text.split(","):
        bid, _, quality = pair.partition(":")
        try:
            scores[int(bid)] = int(quality)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(
                f"expected bid_id:quality pairs, got {pair!r}"
            ) from exc
    return scores


TENDER_VERBS: tuple[Verb, ...] = (
    Verb(
        "tender",
        "create-tender",
        "create a procurement tender",
        tender_ops.create_tender,
        args=(
            arg("--title", required=True),
            arg("--budget-cents", int, required=True),
            arg("--opens-on", date_arg, required=True),
            arg("--deadline-on", date_arg, required=True),
            arg("--quality-weight-bps", int, default=4000),
        ),
    ),
    Verb(
        "tender",
        "set-status",
        "open, evaluate or cancel a tender",
        tender_ops.set_tender_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("open", "evaluating", "cancelled")),),
    ),
    Verb(
        "tender",
        "bid",
        "submit a supplier bid",
        tender_ops.submit_bid,
        with_id=True,
        args=(
            arg("--supplier", required=True),
            arg("--amount-cents", int, required=True),
            arg("--submitted-on", date_arg, required=True),
        ),
    ),
    Verb(
        "tender",
        "score",
        "score bids on quality and price",
        tender_ops.score_bids,
        with_id=True,
        args=(arg("--quality-scores", scores_arg, required=True),),
    ),
    Verb(
        "tender",
        "award",
        "award the tender to one scored bid",
        tender_ops.award_tender,
        with_id=True,
        args=(arg("--bid-id", int, required=True), arg("--awarded-on", date_arg, required=True)),
    ),
    Verb("tender-award", "sign", "mark a tender award signed", tender_ops.sign_award, with_id=True),
    Verb(
        "tender",
        "summary",
        "bids, spread and winner for a tender",
        tender_ops.tender_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "tender",
        "closing",
        "open tenders closing in the horizon",
        tender_ops.tenders_closing,
        extra=(arg("--within-days", int, default=14),),
    ),
    period_verb("tender", "report", "tenders and awards in a period", tender_ops.tender_report),
)
