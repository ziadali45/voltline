"""Finance and access CLI verbs: settlement, invoicing, keys, campaigns.

Declared as verb tables (see cli_common.Verb); only the verbs that
transform input (comma scopes, secret-from-environment, today's date) keep
a small custom handler, with their arguments still in the table.
"""

from __future__ import annotations

import argparse
import os
from datetime import date

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    CUSTOMER_ID_ARG,
    SESSION_START_ARGS,
    Context,
    Verb,
    arg,
    date_arg,
    ts_arg,
)
from voltline.domain import accounts, campaigns, invoicing, roaming
from voltline.errors import ValidationError
from voltline.specs_finance import PAYMENT_METHODS
from voltline.specs_platform import NOTIFICATION_CHANNELS

_PERIOD = (
    arg(
        "--from", date_arg, required=True, dest="period_start", help="period start date YYYY-MM-DD"
    ),
    arg(
        "--to",
        date_arg,
        required=True,
        dest="period_end",
        help="period end date YYYY-MM-DD (inclusive)",
    ),
)

_SETTLEMENT_VERBS = (
    Verb(
        "settlement",
        "preview",
        "preview a settlement",
        roaming.settlement_preview,
        actor=False,
        args=(
            arg("--partner-id", int, required=True, positional=True),
            arg(
                "--from",
                date_arg,
                required=True,
                dest="period_start",
                positional=True,
                help="period start date YYYY-MM-DD",
            ),
            arg(
                "--to",
                date_arg,
                required=True,
                dest="period_end",
                positional=True,
                help="period end date YYYY-MM-DD (inclusive)",
            ),
        ),
    ),
    Verb(
        "settlement",
        "generate",
        "generate a settlement",
        roaming.generate_settlement,
        args=(
            arg("--partner-id", int, required=True),
            *_PERIOD,
            arg("--due-days", int, default=30),
        ),
    ),
    *(
        Verb(
            "settlement",
            verb,
            f"mark a settlement {target}",
            roaming.set_settlement_status,
            with_id=True,
            fixed_positional=(target,),
        )
        for verb, target in (
            ("issue", "issued"),
            ("pay", "paid"),
            ("dispute", "disputed"),
            ("cancel", "cancelled"),
        )
    ),
    Verb(
        "roaming-partner",
        "authorize",
        "authorise a roaming session",
        roaming.authorize_roaming_session,
        with_id=True,
        id_param="partner_id",
        at=True,
        at_param="started_at",
        args=(*SESSION_START_ARGS, arg("--external-id", required=True)),
    ),
)


def _sweep_overdue(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    return invoicing.sweep_overdue_invoices(
        ctx.conn, actor=ctx.require_actor(), today=args.today or date.today()
    ), 0


_INVOICE_VERBS = (
    Verb(
        "invoice",
        "generate",
        "invoice a customer's sessions",
        invoicing.generate_invoice,
        args=(
            CUSTOMER_ID_ARG,
            *_PERIOD,
            arg("--tax-bps", int, default=0),
            arg("--due-days", int, default=14),
        ),
    ),
    Verb("invoice", "issue", "issue a draft invoice", invoicing.issue_invoice, with_id=True),
    Verb("invoice", "void", "void an unpaid invoice", invoicing.void_invoice, with_id=True),
    Verb(
        "invoice",
        "sweep-overdue",
        "mark past-due invoices",
        handler=_sweep_overdue,
        args=(arg("--today", date_arg, param=""),),
    ),
    Verb(
        "payment",
        "record",
        "record money received",
        invoicing.record_payment,
        at=True,
        at_param="received_at",
        args=(
            CUSTOMER_ID_ARG,
            AMOUNT_CENTS_ARG,
            arg("--method", required=True, choices=PAYMENT_METHODS),
            arg("--invoice-id", int),
            arg("--reference"),
        ),
    ),
    Verb("payment", "refund", "reverse a payment", invoicing.refund_payment, with_id=True),
    *(
        Verb(
            "customer",
            verb,
            f"mark a customer {target}",
            accounts.set_customer_status,
            with_id=True,
            fixed_positional=(target,),
        )
        for verb, target in (
            ("suspend", "suspended"),
            ("reactivate", "active"),
            ("close", "closed"),
        )
    ),
    Verb(
        "customer",
        "statement",
        "balance and activity totals",
        invoicing.customer_statement,
        with_id=True,
        actor=False,
    ),
)


def _issue_key(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    scopes = tuple(part.strip() for part in args.scopes.split(",") if part.strip())
    return accounts.issue_api_key(
        ctx.conn,
        actor=ctx.require_actor(),
        label=args.label,
        customer_id=args.customer_id,
        scopes=scopes,
        expires_at=args.expires_at,
    ), 0


def _verify_key(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    # The secret comes from the environment only, so it never
    # appears in the process list or shell history.
    presented = os.environ.get("VOLTLINE_API_KEY", "").strip()
    if not presented:
        raise ValidationError("set VOLTLINE_API_KEY to the secret to verify", code="missing_secret")
    verdict = accounts.verify_api_key(
        ctx.conn, presented, required_scope=args.scope, moment=args.at
    )
    return verdict, 0 if verdict["valid"] else 1


_ACCESS_VERBS = (
    Verb(
        "api-key",
        "issue",
        "issue a key (secret shown once)",
        handler=_issue_key,
        args=(
            arg("--label", required=True, param=""),
            arg("--customer-id", int, param=""),
            arg("--scopes", default="read", param="", help="comma list: read,charge,reserve,admin"),
            arg("--expires-at", ts_arg, param=""),
        ),
    ),
    Verb(
        "api-key",
        "verify",
        "verify a presented key",
        handler=_verify_key,
        at=True,
        actor=False,
        args=(arg("--scope", param=""),),
    ),
    Verb("api-key", "revoke", "revoke a key", accounts.revoke_api_key, with_id=True),
    Verb(
        "api-key",
        "expire-sweep",
        "expire keys past their expiry",
        accounts.expire_api_keys,
        at=True,
        at_param="moment",
    ),
    Verb(
        "firmware-campaign",
        "enrol",
        "enrol a charge point",
        campaigns.enrol_charge_point,
        with_id=True,
        args=(arg("--charge-point-id", int, required=True, positional=True),),
    ),
    Verb(
        "firmware-campaign",
        "roll-out",
        "start the rollout",
        campaigns.roll_out_campaign,
        with_id=True,
    ),
    Verb(
        "firmware-campaign",
        "roll-back",
        "restore previous firmware",
        campaigns.roll_back_campaign,
        with_id=True,
    ),
    Verb(
        "campaign-target",
        "report",
        "report a target outcome",
        campaigns.report_target,
        with_id=True,
        args=(arg("--outcome", required=True, choices=("updated", "failed"), positional=True),),
    ),
    Verb(
        "notification",
        "queue",
        "queue a customer notification",
        campaigns.queue_notification,
        args=(
            CUSTOMER_ID_ARG,
            arg("--channel", required=True, choices=NOTIFICATION_CHANNELS),
            arg("--template", required=True),
            arg("--payload-summary"),
        ),
    ),
    Verb(
        "notification",
        "mark",
        "record a delivery outcome",
        campaigns.mark_notification,
        with_id=True,
        args=(arg("--outcome", required=True, choices=("sent", "failed"), positional=True),),
    ),
)

FINANCE_VERBS = _SETTLEMENT_VERBS + _INVOICE_VERBS + _ACCESS_VERBS
