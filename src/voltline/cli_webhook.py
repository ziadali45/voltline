"""Webhook CLI verbs: subscriptions, queueing, attempts, due list."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import webhook_ops
from voltline.specs_webhook import SUBSCRIPTION_STATUSES, WEBHOOK_EVENTS

WEBHOOK_VERBS: tuple[Verb, ...] = (
    Verb(
        "webhook-subscription",
        "subscribe",
        "subscribe an HTTPS endpoint to an event",
        webhook_ops.subscribe,
        args=(
            arg("--owner-name", required=True),
            arg("--endpoint-url", required=True),
            arg("--event-type", required=True, choices=WEBHOOK_EVENTS),
            arg("--roaming-partner-id", int),
            arg("--secret-ref"),
            arg("--max-attempts", int, default=5),
        ),
    ),
    Verb(
        "webhook-subscription",
        "set-status",
        "pause, reactivate or disable a subscription",
        webhook_ops.set_subscription_status,
        with_id=True,
        args=(arg("--status", required=True, choices=SUBSCRIPTION_STATUSES), arg("--reason")),
    ),
    Verb(
        "webhook-subscription",
        "queue",
        "queue one payload for a subscription",
        webhook_ops.queue_delivery,
        with_id=True,
        args=(arg("--payload-ref", required=True), arg("--queued-on", date_arg, required=True)),
    ),
    Verb(
        "webhook-delivery",
        "queue-event",
        "fan an event out to active subscriptions",
        webhook_ops.queue_event,
        args=(
            arg("--event-type", required=True, choices=WEBHOOK_EVENTS),
            arg("--payload-ref", required=True),
            arg("--queued-on", date_arg, required=True),
        ),
    ),
    Verb(
        "webhook-delivery",
        "attempt",
        "record one delivery attempt outcome",
        webhook_ops.record_attempt,
        with_id=True,
        at=True,
        at_param="at",
        args=(arg("--response-status", int), arg("--error")),
    ),
    Verb(
        "webhook-delivery",
        "retry",
        "requeue an exhausted delivery",
        webhook_ops.retry_delivery,
        with_id=True,
    ),
    Verb(
        "webhook-delivery",
        "due",
        "deliveries whose retry time has come",
        webhook_ops.due_deliveries,
        actor=False,
        at=True,
        at_param="at",
    ),
    Verb(
        "webhook-subscription",
        "summary",
        "delivery outcomes for one subscription",
        webhook_ops.subscription_summary,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "webhook-delivery",
        "report",
        "delivery health for payloads queued in range",
        webhook_ops.webhook_report,
    ),
)
