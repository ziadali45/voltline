"""Webhooks: HTTPS guard, fan-out, backoff, auto-disable."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR
from voltline.domain import webhook_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC

AT = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _subscription(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "owner_name": "Partner Portal",
        "endpoint_url": "https://hooks.example.com/voltline",
        "event_type": "session.completed", **kw}
    return webhook_ops.subscribe(conn, **values)  # type: ignore[arg-type]


def _queued(conn: sqlite3.Connection, subscription: Record,
            ref: str = "session:42") -> Record:
    return webhook_ops.queue_delivery(
        conn, rid(subscription), actor=ACTOR, payload_ref=ref,
        queued_on=date(2026, 12, 10))


def test_subscribe_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as https:
        _subscription(conn, endpoint_url="http://hooks.example.com/x")
    assert https.value.code == "endpoint_not_https"
    with pytest.raises(ValidationError) as event:
        _subscription(conn, event_type="session.exploded")
    assert event.value.code == "bad_event_type"
    subscription = _subscription(conn)
    assert subscription["max_attempts"] == 5
    with pytest.raises(StateError) as duplicate:
        _subscription(conn)
    assert duplicate.value.code == "subscription_exists"
    other_event = _subscription(conn, event_type="invoice.paid")
    assert other_event["event_type"] == "invoice.paid"


def test_pause_and_disable(conn: sqlite3.Connection) -> None:
    subscription = _subscription(conn)
    paused = webhook_ops.set_subscription_status(
        conn, rid(subscription), actor=ACTOR, status="paused")
    assert paused["status"] == "paused"
    with pytest.raises(StateError, match="queue deliveries"):
        _queued(conn, subscription)
    webhook_ops.set_subscription_status(
        conn, rid(subscription), actor=ACTOR, status="active")
    with pytest.raises(ValidationError) as reason:
        webhook_ops.set_subscription_status(
            conn, rid(subscription), actor=ACTOR, status="disabled")
    assert reason.value.code == "blank_disable_reason"
    disabled = webhook_ops.set_subscription_status(
        conn, rid(subscription), actor=ACTOR, status="disabled",
        reason="endpoint decommissioned")
    assert disabled["disable_reason"] == "endpoint decommissioned"


def test_fan_out(conn: sqlite3.Connection) -> None:
    first = _subscription(conn)
    _subscription(conn, owner_name="Billing Sync",
                  endpoint_url="https://billing.example.com/hooks")
    _subscription(conn, event_type="invoice.paid",
                  endpoint_url="https://billing.example.com/invoices")
    webhook_ops.set_subscription_status(
        conn, rid(first), actor=ACTOR, status="paused")
    result = webhook_ops.queue_event(
        conn, actor=ACTOR, event_type="session.completed",
        payload_ref="session:42", queued_on=date(2026, 12, 10))
    assert result["queued"] == 1
    empty = webhook_ops.queue_event(
        conn, actor=ACTOR, event_type="fault.opened",
        payload_ref="fault:7", queued_on=date(2026, 12, 10))
    assert empty["queued"] == 0

