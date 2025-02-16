"""Webhook operations: subscribe, queue, attempt, retry, disable.

Delivery itself happens outside this CLI; operators record each
attempt's outcome here. Backoff doubles per attempt, a delivery
that exhausts its attempts stops, and a subscription whose
deliveries keep exhausting is disabled with the reason kept.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_webhook import WEBHOOK_EVENTS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment

DISABLE_AFTER_EXHAUSTED = 3


def subscribe(conn: sqlite3.Connection, *, actor: str, owner_name: str,
              endpoint_url: str, event_type: str,
              roaming_partner_id: int | None = None,
              secret_ref: str | None = None,
              max_attempts: int = 5) -> Record:
    """Subscribe an HTTPS endpoint to one event type."""
    owner = require_text(owner_name, "a subscription names its owner",
                         code="blank_owner")
    url = require_text(endpoint_url, "a subscription names its endpoint",
                       code="blank_endpoint")
    if not url.startswith("https://"):
        raise ValidationError("webhook endpoints must use HTTPS",
                              code="endpoint_not_https")
    if event_type not in WEBHOOK_EVENTS:
        raise ValidationError(f"unknown webhook event {event_type!r}",
                              code="bad_event_type")
    if not 1 <= max_attempts <= 20:
        raise ValidationError("max attempts sits outside 1..20",
                              code="bad_max_attempts")
    with transaction(conn):
        if roaming_partner_id is not None:
            load(conn, "roaming_partner", roaming_partner_id)
        duplicate = conn.execute(
            "SELECT id FROM webhook_subscriptions WHERE endpoint_url = ?"
            " AND event_type = ? AND status = 'active'",
            (url, event_type)).fetchone()
        if duplicate is not None:
            raise StateError(f"subscription {duplicate['id']} already "
                             "covers this endpoint and event",
                             code="subscription_exists")
        return insert(conn, "webhook_subscription", actor,
                      roaming_partner_id=roaming_partner_id,
                      owner_name=owner, endpoint_url=url,
                      event_type=event_type, status="active",
                      secret_ref=secret_ref, max_attempts=max_attempts,
                      consecutive_failures=0)


def set_subscription_status(conn: sqlite3.Connection, subscription_id: int,
                            *, actor: str, status: str,
                            reason: str | None = None) -> Record:
    """Pause, reactivate or disable a subscription."""
    if status not in ("active", "paused", "disabled"):
        raise ValidationError(f"cannot move a subscription to {status!r}",
                              code="bad_subscription_status")
    with transaction(conn):
        subscription = load(conn, "webhook_subscription", subscription_id)
        current = require_status(
            subscription, "webhook_subscription",
            ("active", "paused", "disabled"), "move")
        if current == status:
            raise StateError(f"subscription {subscription_id} is already "
                             f"{status}", code="subscription_unchanged")
        values: dict[str, object] = {"status": status}
        if status == "disabled":
            values["disable_reason"] = require_text(
                reason or "", "disabling a subscription states why",
                code="blank_disable_reason")
        if status == "active":
            values["consecutive_failures"] = 0
            values["disable_reason"] = None
        return apply(conn, "webhook_subscription", subscription_id, actor,
                     **values)


def queue_delivery(conn: sqlite3.Connection, subscription_id: int, *,
                   actor: str, payload_ref: str,
                   queued_on: date) -> Record:
    """Queue one event payload for an active subscription."""
    payload = require_text(payload_ref,
                           "a delivery references its payload",
                           code="blank_payload_ref")
    with transaction(conn):
        subscription = load(conn, "webhook_subscription", subscription_id)
        require_status(subscription, "webhook_subscription", ("active",),
                       "queue deliveries for")
        return insert(conn, "webhook_delivery", actor,
                      webhook_subscription_id=subscription_id,
                      event_type=subscription["event_type"],
                      status="pending", payload_ref=payload, attempts=0,
                      queued_on=queued_on.isoformat())


def queue_event(conn: sqlite3.Connection, *, actor: str, event_type: str,
                payload_ref: str, queued_on: date) -> Record:
    """Fan one event out to every active subscription for it."""
    if event_type not in WEBHOOK_EVENTS:
        raise ValidationError(f"unknown webhook event {event_type!r}",
                              code="bad_event_type")
    payload = require_text(payload_ref,
                           "a delivery references its payload",
                           code="blank_payload_ref")
    with transaction(conn):
        subscriptions = conn.execute(
            "SELECT id FROM webhook_subscriptions WHERE event_type = ?"
            " AND status = 'active' ORDER BY id",
            (event_type,)).fetchall()
        queued = [insert(conn, "webhook_delivery", actor,
                         webhook_subscription_id=int(row["id"]),
                         event_type=event_type, status="pending",
                         payload_ref=payload, attempts=0,
                         queued_on=queued_on.isoformat())
                  for row in subscriptions]
        return {"event_type": event_type, "payload_ref": payload,
                "queued": len(queued),
                "delivery_ids": [row["id"] for row in queued]}


def record_attempt(conn: sqlite3.Connection, delivery_id: int, *,
                   actor: str, response_status: int | None = None,
                   error: str | None = None,
                   at: datetime | None = None) -> Record:
    """Record one delivery attempt; 2xx delivers, else backoff."""
    attempt_moment = resolve_moment(at)
    if response_status is not None and not 100 <= response_status <= 599:
        raise ValidationError("response status sits outside 100..599",
                              code="bad_response_status")
    if response_status is None and not (error or "").strip():
        raise ValidationError("a failed attempt records its error",
                              code="blank_attempt_error")
    with transaction(conn):
        delivery = load(conn, "webhook_delivery", delivery_id)
        require_status(delivery, "webhook_delivery",
                       ("pending", "failed"), "attempt")
        subscription_id = as_int(delivery, "webhook_subscription_id")
        subscription = load(conn, "webhook_subscription", subscription_id)
        attempts = as_int(delivery, "attempts") + 1
        if response_status is not None and 200 <= response_status < 300:
            apply(conn, "webhook_subscription", subscription_id, actor,
                  consecutive_failures=0,
                  last_delivered_at=format_ts(attempt_moment))
            return apply(conn, "webhook_delivery", delivery_id, actor,
                         status="delivered", attempts=attempts,
                         response_status=response_status,
                         delivered_at=format_ts(attempt_moment),
                         next_attempt_at=None, last_error=None)
        exhausted = attempts >= as_int(subscription, "max_attempts")
        backoff = timedelta(minutes=2 ** attempts)
        updated_delivery = apply(
            conn, "webhook_delivery", delivery_id, actor,
            status="exhausted" if exhausted else "failed",
            attempts=attempts, response_status=response_status,
            last_error=(error or f"HTTP {response_status}")[:500],
            next_attempt_at=None if exhausted else format_ts(
                attempt_moment + backoff))
        if exhausted:
            failures = as_int(subscription, "consecutive_failures") + 1
            values: dict[str, object] = {"consecutive_failures": failures}
            if failures >= DISABLE_AFTER_EXHAUSTED:
                values["status"] = "disabled"
                values["disable_reason"] = (
                    f"{failures} deliveries exhausted in a row")
            apply(conn, "webhook_subscription", subscription_id, actor,
                  **values)
        return updated_delivery

