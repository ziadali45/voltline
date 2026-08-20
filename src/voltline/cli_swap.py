"""Swap CLI verbs: packs and battery swaps."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import swap_ops

SWAP_VERBS: tuple[Verb, ...] = (
    Verb(
        "swap-pack",
        "register",
        "register a swap pack",
        swap_ops.register_pack,
        args=(
            SITE_ID_ARG,
            arg("--pack-code", required=True),
            arg("--health-permille", int, required=True),
        ),
    ),
    Verb(
        "swap-pack",
        "recharge",
        "recharge a pack",
        swap_ops.recharge_pack,
        with_id=True,
        args=(arg("--health-permille", int, required=True),),
    ),
    Verb(
        "battery-swap",
        "perform",
        "perform a battery swap",
        swap_ops.perform_swap,
        args=(
            CUSTOMER_ID_ARG,
            SITE_ID_ARG,
            arg("--duration-minutes", int, required=True),
            arg("--swapped-on", date_arg, required=True),
        ),
    ),
    period_verb("battery-swap", "report", "swaps in a period", swap_ops.swap_report),
)
