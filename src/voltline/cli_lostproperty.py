"""Lost property CLI verbs: items, claims, disposal."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import lostproperty_ops

LOSTPROPERTY_VERBS: tuple[Verb, ...] = (
    Verb(
        "found-item",
        "log",
        "log a found item",
        lostproperty_ops.log_item,
        args=(
            SITE_ID_ARG,
            arg("--description", required=True),
            arg("--found-by", required=True),
            arg("--found-on", date_arg, required=True),
        ),
    ),
    Verb(
        "found-item",
        "claim",
        "claim an item",
        lostproperty_ops.claim_item,
        with_id=True,
        args=(
            arg("--claimant", required=True),
            arg("--proof", required=True),
            arg("--claimed-on", date_arg, required=True),
            arg("--customer-id", int),
        ),
    ),
    Verb(
        "item-claim",
        "decide",
        "decide a claim",
        lostproperty_ops.decide_claim,
        with_id=True,
        args=(arg("--approved", bool_arg, required=True),),
    ),
    sweep_verb("found-item", "dispose", "dispose old items", lostproperty_ops.dispose_items),
    period_verb(
        "found-item", "report", "lost property in a period", lostproperty_ops.lostproperty_report
    ),
)
