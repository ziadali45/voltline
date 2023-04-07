"""Finance and access CLI verbs: settlement, invoicing, keys, campaigns."""

from __future__ import annotations

import argparse
from datetime import date

from voltline.cli_common import Context, add_period, add_verb, date_arg, group_verbs, ts_arg
from voltline.domain import accounts, campaigns, invoicing, roaming


def _register_settlement(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "settlement")

    def preview(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return roaming.settlement_preview(
            ctx.conn, args.partner_id, args.period_start, args.period_end
        ), 0

    parser = add_verb(verbs, "settlement", "preview", "preview a settlement", preview)
    parser.add_argument("--partner-id", type=int, required=True)
    add_period(parser)

    def generate(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return roaming.generate_settlement(
            ctx.conn, actor=ctx.require_actor(), partner_id=args.partner_id,
            period_start=args.period_start, period_end=args.period_end,
            due_days=args.due_days,
        ), 0

    parser = add_verb(verbs, "settlement", "generate", "generate a settlement", generate)
    parser.add_argument("--partner-id", type=int, required=True)
    add_period(parser)
    parser.add_argument("--due-days", type=int, default=30)

    for verb, target in (("issue", "issued"), ("pay", "paid"),
                         ("dispute", "disputed"), ("cancel", "cancelled")):
        def handler(ctx: Context, args: argparse.Namespace,
                    _target: str = target) -> tuple[object, int]:
            return roaming.set_settlement_status(
                ctx.conn, args.id, _target, actor=ctx.require_actor()
            ), 0

        parser = add_verb(verbs, "settlement", verb, f"mark a settlement {target}", handler)
        parser.add_argument("id", type=int)

    partner_verbs = group_verbs(subparsers, "roaming-partner")

    def authorize(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return roaming.authorize_roaming_session(
            ctx.conn, actor=ctx.require_actor(), partner_id=args.id,
            connector_id=args.connector_id, tariff_id=args.tariff_id,
            start_meter_mwh=args.start_meter_mwh, external_id=args.external_id,
            started_at=args.at,
        ), 0

    parser = add_verb(partner_verbs, "roaming-partner", "authorize",
                      "authorise a roaming session", authorize)
    parser.add_argument("id", type=int)
    parser.add_argument("--connector-id", type=int, required=True)
    parser.add_argument("--tariff-id", type=int, required=True)
    parser.add_argument("--start-meter-mwh", type=int, required=True)
    parser.add_argument("--external-id", required=True)
    parser.add_argument("--at", type=ts_arg)


def _register_invoice(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "invoice")

    def generate(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.generate_invoice(
            ctx.conn, actor=ctx.require_actor(), customer_id=args.customer_id,
            period_start=args.period_start, period_end=args.period_end,
            tax_bps=args.tax_bps, due_days=args.due_days,
        ), 0

    parser = add_verb(verbs, "invoice", "generate", "invoice a customer's sessions", generate)
    parser.add_argument("--customer-id", type=int, required=True)
    add_period(parser)
    parser.add_argument("--tax-bps", type=int, default=0)
    parser.add_argument("--due-days", type=int, default=14)

    def issue(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.issue_invoice(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "invoice", "issue", "issue a draft invoice", issue)
    parser.add_argument("id", type=int)

    def void(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.void_invoice(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "invoice", "void", "void an unpaid invoice", void)
    parser.add_argument("id", type=int)

    def sweep(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.sweep_overdue_invoices(
            ctx.conn, actor=ctx.require_actor(), today=args.today or date.today()
        ), 0

    parser = add_verb(verbs, "invoice", "sweep-overdue", "mark past-due invoices", sweep)
    parser.add_argument("--today", type=date_arg)

    payment_verbs = group_verbs(subparsers, "payment")

    def record(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.record_payment(
            ctx.conn, actor=ctx.require_actor(), customer_id=args.customer_id,
            amount_cents=args.amount_cents, method=args.method,
            invoice_id=args.invoice_id, reference=args.reference, received_at=args.at,
        ), 0

    parser = add_verb(payment_verbs, "payment", "record", "record money received", record)
    parser.add_argument("--customer-id", type=int, required=True)
    parser.add_argument("--amount-cents", type=int, required=True)
    parser.add_argument("--method", required=True,
                        choices=["card", "bank_transfer", "wallet", "cash"])
    parser.add_argument("--invoice-id", type=int)
    parser.add_argument("--reference")
    parser.add_argument("--at", type=ts_arg)

    def refund(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.refund_payment(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(payment_verbs, "payment", "refund", "reverse a payment", refund)
    parser.add_argument("id", type=int)


def _register_customer(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "customer")
    for verb, target in (("suspend", "suspended"), ("reactivate", "active"),
                         ("close", "closed")):
        def handler(ctx: Context, args: argparse.Namespace,
                    _target: str = target) -> tuple[object, int]:
            return accounts.set_customer_status(
                ctx.conn, args.id, _target, actor=ctx.require_actor()
            ), 0

        parser = add_verb(verbs, "customer", verb, f"mark a customer {target}", handler)
        parser.add_argument("id", type=int)

    def statement(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return invoicing.customer_statement(ctx.conn, args.id), 0

    parser = add_verb(verbs, "customer", "statement", "balance and activity totals",
                      statement)
    parser.add_argument("id", type=int)


def _register_api_key(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "api-key")

    def issue(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        scopes = tuple(part.strip() for part in args.scopes.split(",") if part.strip())
        return accounts.issue_api_key(
            ctx.conn, actor=ctx.require_actor(), label=args.label,
            customer_id=args.customer_id, scopes=scopes, expires_at=args.expires_at,
        ), 0

    parser = add_verb(verbs, "api-key", "issue", "issue a key (secret shown once)", issue)
    parser.add_argument("--label", required=True)
    parser.add_argument("--customer-id", type=int)
    parser.add_argument("--scopes", default="read", help="comma list: read,charge,reserve,admin")
    parser.add_argument("--expires-at", type=ts_arg)

    def verify(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        verdict = accounts.verify_api_key(
            ctx.conn, args.secret, required_scope=args.scope, moment=args.at
        )
        return verdict, 0 if verdict["valid"] else 1

    parser = add_verb(verbs, "api-key", "verify", "verify a presented key", verify)
    parser.add_argument("secret")
    parser.add_argument("--scope")
    parser.add_argument("--at", type=ts_arg)

    def revoke(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return accounts.revoke_api_key(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "api-key", "revoke", "revoke a key", revoke)
    parser.add_argument("id", type=int)

    def expire(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return accounts.expire_api_keys(
            ctx.conn, actor=ctx.require_actor(), moment=args.at
        ), 0

    parser = add_verb(verbs, "api-key", "expire-sweep", "expire keys past their expiry",
                      expire)
    parser.add_argument("--at", type=ts_arg)


def _register_campaign(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = group_verbs(subparsers, "firmware-campaign")


    def enrol(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.enrol_charge_point(
            ctx.conn, args.id, args.charge_point_id, actor=ctx.require_actor()
        ), 0

    parser = add_verb(verbs, "firmware-campaign", "enrol", "enrol a charge point", enrol)
    parser.add_argument("id", type=int)
    parser.add_argument("--charge-point-id", type=int, required=True)

    def roll_out(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.roll_out_campaign(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "firmware-campaign", "roll-out", "start the rollout", roll_out)
    parser.add_argument("id", type=int)

    def roll_back(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.roll_back_campaign(ctx.conn, args.id, actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "firmware-campaign", "roll-back", "restore previous firmware",
                      roll_back)
    parser.add_argument("id", type=int)

    target_verbs = group_verbs(subparsers, "campaign-target")

    def report(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.report_target(
            ctx.conn, args.id, args.outcome, actor=ctx.require_actor()
        ), 0

    parser = add_verb(target_verbs, "campaign-target", "report",
                      "report a target outcome", report)
    parser.add_argument("id", type=int)
    parser.add_argument("--outcome", required=True, choices=["updated", "failed"])

    notification_verbs = group_verbs(subparsers, "notification")

    def queue(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.queue_notification(
            ctx.conn, actor=ctx.require_actor(), customer_id=args.customer_id,
            channel=args.channel, template=args.template,
            payload_summary=args.payload_summary,
        ), 0

    parser = add_verb(notification_verbs, "notification", "queue",
                      "queue a customer notification", queue)
    parser.add_argument("--customer-id", type=int, required=True)
    parser.add_argument("--channel", required=True, choices=["email", "sms", "push"])
    parser.add_argument("--template", required=True)
    parser.add_argument("--payload-summary")

    def mark(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return campaigns.mark_notification(
            ctx.conn, args.id, args.outcome, actor=ctx.require_actor()
        ), 0

    parser = add_verb(notification_verbs, "notification", "mark",
                      "record a delivery outcome", mark)
    parser.add_argument("id", type=int)
    parser.add_argument("--outcome", required=True, choices=["sent", "failed"])


def register_finance_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    _register_settlement(subparsers)
    _register_invoice(subparsers)
    _register_customer(subparsers)
    _register_api_key(subparsers)
    _register_campaign(subparsers)

