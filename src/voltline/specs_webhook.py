"""Webhook specs: subscriptions and delivery attempts.

Partners subscribe to named events at an HTTPS endpoint. Every
delivery is a row with its attempt count and next retry, so a
failing endpoint is visible and eventually disabled instead of
retrying forever in a log nobody reads.
"""

from __future__ import annotations

from voltline.spec import (
    day,
    entity,
    enum,
    integer,
    ref_to,
    stamp,
    status,
    text,
)

WEBHOOK_EVENTS = ("session.completed", "session.failed",
                  "invoice.issued", "invoice.paid",
                  "fault.opened", "fault.resolved",
                  "reservation.created", "reservation.cancelled")
SUBSCRIPTION_STATUSES = ("active", "paused", "disabled")
DELIVERY_STATUSES = ("pending", "delivered", "failed", "exhausted")

WEBHOOK_SUBSCRIPTION = entity(
    "webhook_subscription", "webhook_subscriptions",
    "A partner endpoint subscribed to one event type.",
    ref_to("roaming_partner", required=False),
    text("owner_name", required=True, max_length=200),
    text("endpoint_url", required=True, max_length=500),
    enum("event_type", WEBHOOK_EVENTS, required=True, indexed=True),
    status(SUBSCRIPTION_STATUSES, "active"),
    text("secret_ref", max_length=200),
    integer("max_attempts", default=5, minimum=1, maximum=20),
    integer("consecutive_failures", default=0, minimum=0, protected=True),
    stamp("last_delivered_at", protected=True),
    text("disable_reason", max_length=500, protected=True))

WEBHOOK_DELIVERY = entity(
    "webhook_delivery", "webhook_deliveries",
    "One event payload owed to a subscription endpoint.",
    ref_to("webhook_subscription"),
    enum("event_type", WEBHOOK_EVENTS, required=True, indexed=True),
    status(DELIVERY_STATUSES, "pending"),
    text("payload_ref", required=True, max_length=200),
    integer("attempts", default=0, minimum=0, protected=True),
    stamp("next_attempt_at", indexed=True, protected=True),
    stamp("delivered_at", protected=True),
    integer("response_status", minimum=100, maximum=599, protected=True),
    text("last_error", max_length=500, protected=True),
    day("queued_on", required=True, indexed=True))

WEBHOOK_ENTITIES = (WEBHOOK_SUBSCRIPTION, WEBHOOK_DELIVERY)
