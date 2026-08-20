"""Coaching CLI verbs: challenges, entries, leaderboard."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import coaching_ops

COACHING_VERBS: tuple[Verb, ...] = (
    Verb(
        "eco-challenge",
        "plan",
        "plan a challenge",
        coaching_ops.plan_challenge,
        args=(
            arg("--name", required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
            arg("--target-permille", int, default=800),
        ),
    ),
    Verb("eco-challenge", "start", "start a challenge", coaching_ops.start_challenge, with_id=True),
    Verb(
        "eco-challenge",
        "enter",
        "enter a customer",
        coaching_ops.enter_challenge,
        with_id=True,
        args=(CUSTOMER_ID_ARG,),
    ),
    Verb(
        "challenge-entry",
        "score-trip",
        "score a trip",
        coaching_ops.score_trip,
        with_id=True,
        args=(arg("--score-permille", int, required=True),),
    ),
    Verb("eco-challenge", "end", "end a challenge", coaching_ops.end_challenge, with_id=True),
    Verb(
        "eco-challenge",
        "leaderboard",
        "challenge leaderboard",
        coaching_ops.leaderboard,
        with_id=True,
    ),
    period_verb("eco-challenge", "report", "coaching in a period", coaching_ops.coaching_report),
    period_verb(
        "eco-challenge", "trend", "coaching trend vs previous period", coaching_ops.coaching_trend
    ),
)
