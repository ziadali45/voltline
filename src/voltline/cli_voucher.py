"""Voucher CLI verbs: batches, issue, redemption, expiry."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import voucher_ops

VOUCHER_VERBS: tuple[Verb, ...] = (
    Verb(
        "voucher-batch",
        "open",
        "open a voucher batch",
        voucher_ops.create_batch,
        args=(
            arg("--name", required=True),
            arg("--face-cents", int, required=True),
            arg("--quantity", int, required=True),
            arg("--valid-from", date_arg, required=True),
            arg("--valid-until", date_arg, required=True),
        ),
    ),
    Verb(
        "voucher-batch",
        "set-status",
        "activate or close a batch",
        voucher_ops.set_batch_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("active", "closed")),),
    ),
    Verb(
        "voucher-batch",
        "issue",
        "issue one voucher from a batch",
        voucher_ops.issue_voucher,
        with_id=True,
        args=(
            arg("--code", required=True),
            arg("--issued-on", date_arg, required=True),
            CUSTOMER_ID_ARG,
        ),
    ),
    Verb(
        "voucher",
        "redeem",
        "spend part or all of a voucher",
        voucher_ops.redeem_voucher,
        with_id=True,
        args=(
            AMOUNT_CENTS_ARG,
            arg("--redeemed-on", date_arg, required=True),
            arg("--invoice-id", int),
        ),
    ),
    reason_verb(
        "voucher-redemption",
        "reverse",
        "reverse a redemption and restore the balance",
        voucher_ops.reverse_redemption,
    ),
    reason_verb("voucher", "void", "void a voucher with grounds", voucher_ops.void_voucher),
    sweep_verb("voucher", "expire", "expire vouchers past expiry", voucher_ops.expire_vouchers),
    Verb(
        "voucher-batch",
        "summary",
        "issued and outstanding for a batch",
        voucher_ops.batch_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "voucher",
        "expiring",
        "vouchers expiring in the horizon",
        voucher_ops.vouchers_expiring,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "voucher-redemption",
        "report",
        "redemptions applied and reversed in a period",
        voucher_ops.voucher_report,
    ),
)
