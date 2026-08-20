"""Gift card CLI verbs: issue, load, redeem, freeze."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import giftcard_ops

GIFTCARD_VERBS: tuple[Verb, ...] = (
    Verb(
        "gift-card",
        "issue",
        "issue a gift card",
        giftcard_ops.issue_card,
        args=(
            arg("--code", required=True),
            arg("--issued-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--initial-cents", int, default=0),
        ),
    ),
    Verb(
        "gift-card",
        "load",
        "load a card",
        giftcard_ops.load_card,
        with_id=True,
        args=(
            arg("--amount-cents", int, required=True),
            arg("--loaded-on", date_arg, required=True),
        ),
    ),
    Verb(
        "gift-card",
        "redeem",
        "redeem card balance",
        giftcard_ops.redeem_card,
        with_id=True,
        args=(
            arg("--amount-cents", int, required=True),
            arg("--redeemed-on", date_arg, required=True),
            arg("--customer-id", int),
        ),
    ),
    Verb("gift-card", "freeze", "freeze a card", giftcard_ops.freeze_card, with_id=True),
    sweep_verb("gift-card", "expire", "expire old cards", giftcard_ops.expire_cards),
    period_verb("gift-card", "report", "gift cards in a period", giftcard_ops.giftcard_report),
    period_verb(
        "gift-card", "trend", "giftcard trend vs previous period", giftcard_ops.giftcard_trend
    ),
)
