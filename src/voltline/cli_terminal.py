"""Payment terminal CLI verbs: sales, settlement, cert expiry."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import terminal_ops

TERMINAL_VERBS: tuple[Verb, ...] = (
    Verb(
        "payment-terminal",
        "register",
        "register a payment terminal",
        terminal_ops.register_terminal,
        args=(
            SITE_ID_ARG,
            arg("--serial", required=True),
            arg("--model", required=True),
            arg("--cert-expires-on", date_arg, required=True),
            arg("--fee-bps", int, default=150),
        ),
    ),
    Verb(
        "payment-terminal",
        "set-status",
        "activate, suspend or retire a terminal",
        terminal_ops.set_terminal_status,
        with_id=True,
        args=(
            arg("--status", required=True, choices=("active", "suspended", "retired")),
            arg("--reason"),
            arg("--today", date_arg),
        ),
    ),
    Verb(
        "payment-terminal",
        "sell",
        "record a card-present sale",
        terminal_ops.record_sale,
        with_id=True,
        args=(
            AMOUNT_CENTS_ARG,
            arg("--card-last4", required=True),
            arg("--sold-on", date_arg, required=True),
            arg("--approved", bool_arg, default=True),
            arg("--auth-code"),
            arg("--decline-reason"),
            arg("--customer-id", int),
        ),
    ),
    Verb(
        "terminal-sale",
        "refund",
        "refund part or all of a sale",
        terminal_ops.refund_sale,
        with_id=True,
        args=(AMOUNT_CENTS_ARG,),
    ),
    Verb(
        "payment-terminal",
        "settle",
        "close a terminal settlement day",
        terminal_ops.close_settlement,
        with_id=True,
        args=(arg("--settlement-day", date_arg, required=True),),
    ),
    Verb(
        "terminal-settlement",
        "pay",
        "mark a settlement paid out",
        terminal_ops.pay_settlement,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True),),
    ),
    Verb(
        "payment-terminal",
        "summary",
        "sales and settlement net for one terminal",
        terminal_ops.terminal_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "payment-terminal",
        "certs-expiring",
        "terminals whose certificate expires in the horizon",
        terminal_ops.certs_expiring,
        extra=(arg("--within-days", int, default=60),),
    ),
    period_verb(
        "terminal-sale",
        "report",
        "terminal sales and settlement net in a period",
        terminal_ops.terminal_report,
    ),
)
