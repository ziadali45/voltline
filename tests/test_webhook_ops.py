"""Webhooks: HTTPS guard, fan-out, backoff, auto-disable."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import webhook_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC

AT = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _subscription(conn: sqlite3.Connection, **kw: object) -> Record:
    subscription_values: dict[str, object] = {
        "actor": ACTOR,
        "owner_name": "Partner Portal",
        "endpoint_url": "https://hooks.example.com/voltline",
        "event_type": "session.completed",
        **kw,
    }
    return webhook_ops.subscribe(conn, **subscription_values)  # type: ignore[arg-type]


def _queued(conn: sqlite3.Connection, subscription: Record, ref: str = "session:42") -> Record:
    return webhook_ops.queue_delivery(
        conn, rid(subscription), actor=ACTOR, payload_ref=ref, queued_on=date(2026, 12, 10)
    )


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
        conn, rid(subscription), actor=ACTOR, status="paused"
    )
    assert paused["status"] == "paused"
    with pytest.raises(StateError, match="queue deliveries"):
        _queued(conn, subscription)
    webhook_ops.set_subscription_status(conn, rid(subscription), actor=ACTOR, status="active")
    with pytest.raises(ValidationError) as reason:
        webhook_ops.set_subscription_status(conn, rid(subscription), actor=ACTOR, status="disabled")
    assert reason.value.code == "blank_disable_reason"
    disabled = webhook_ops.set_subscription_status(
        conn, rid(subscription), actor=ACTOR, status="disabled", reason="endpoint decommissioned"
    )
    assert disabled["disable_reason"] == "endpoint decommissioned"


def test_fan_out(conn: sqlite3.Connection) -> None:
    first = _subscription(conn)
    _subscription(conn, owner_name="Billing Sync", endpoint_url="https://billing.example.com/hooks")
    _subscription(
        conn, event_type="invoice.paid", endpoint_url="https://billing.example.com/invoices"
    )
    webhook_ops.set_subscription_status(conn, rid(first), actor=ACTOR, status="paused")
    result = webhook_ops.queue_event(
        conn,
        actor=ACTOR,
        event_type="session.completed",
        payload_ref="session:42",
        queued_on=date(2026, 12, 10),
    )
    assert result["queued"] == 1
    empty = webhook_ops.queue_event(
        conn,
        actor=ACTOR,
        event_type="fault.opened",
        payload_ref="fault:7",
        queued_on=date(2026, 12, 10),
    )
    assert empty["queued"] == 0


def test_successful_attempt(conn: sqlite3.Connection) -> None:
    subscription = _subscription(conn)
    delivery = _queued(conn, subscription)
    delivered = webhook_ops.record_attempt(
        conn, rid(delivery), actor=ACTOR, response_status=204, at=AT
    )
    assert delivered["status"] == "delivered"
    assert delivered["attempts"] == 1
    summary = webhook_ops.subscription_summary(conn, rid(subscription))
    assert summary["delivery_permille"] == 1000
    assert summary["last_delivered_at"] is not None
    with pytest.raises(StateError, match="attempt"):
        webhook_ops.record_attempt(conn, rid(delivery), actor=ACTOR, response_status=200, at=AT)


def test_backoff_and_exhaustion(conn: sqlite3.Connection) -> None:
    subscription = _subscription(conn, max_attempts=2)
    delivery = _queued(conn, subscription)
    failed = webhook_ops.record_attempt(
        conn, rid(delivery), actor=ACTOR, response_status=500, at=AT
    )
    assert failed["status"] == "failed"
    assert failed["next_attempt_at"] == "2026-12-10T12:02:00Z"
    due_now = webhook_ops.due_deliveries(conn, at=AT)
    assert due_now["due_count"] == 0
    due_later = webhook_ops.due_deliveries(conn, at=datetime(2026, 12, 10, 12, 3, tzinfo=UTC))
    assert due_later["due_count"] == 1
    exhausted = webhook_ops.record_attempt(
        conn,
        rid(delivery),
        actor=ACTOR,
        error="connection refused",
        at=datetime(2026, 12, 10, 12, 3, tzinfo=UTC),
    )
    assert exhausted["status"] == "exhausted"
    retried = webhook_ops.retry_delivery(conn, rid(delivery), actor=ACTOR)
    assert retried["status"] == "pending" and retried["attempts"] == 0


def test_auto_disable_after_streak(conn: sqlite3.Connection) -> None:
    subscription = _subscription(conn, max_attempts=1)
    for index in range(3):
        delivery = _queued(conn, subscription, ref=f"session:{index}")
        webhook_ops.record_attempt(conn, rid(delivery), actor=ACTOR, response_status=503, at=AT)
    summary = webhook_ops.subscription_summary(conn, rid(subscription))
    assert summary["status"] == "disabled"
    assert summary["consecutive_failures"] == 3
    reactivated = webhook_ops.set_subscription_status(
        conn, rid(subscription), actor=ACTOR, status="active"
    )
    assert reactivated["consecutive_failures"] == 0


def test_webhook_report(conn: sqlite3.Connection) -> None:
    subscription = _subscription(conn)
    delivery = _queued(conn, subscription)
    webhook_ops.record_attempt(conn, rid(delivery), actor=ACTOR, response_status=200, at=AT)
    _queued(conn, subscription, ref="session:43")
    report = webhook_ops.webhook_report(conn, *DECEMBER)
    assert report["deliveries"] == 2
    assert report["by_event"] == {"session.completed": 2}
    assert report["delivery_permille"] == 1000
    assert report["subscriptions"] == 1


def test_webhook_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    subscription = cli_json(
        db_path,
        "webhook-subscription",
        "subscribe",
        "--owner-name",
        "Partner Portal",
        "--endpoint-url",
        "https://hooks.example.com/voltline",
        "--event-type",
        "session.completed",
    )
    subscription_id = str(subscription["id"])
    delivery = cli_json(
        db_path,
        "webhook-subscription",
        "queue",
        subscription_id,
        "--payload-ref",
        "session:42",
        "--queued-on",
        "2026-12-10",
    )
    attempted = cli_json(
        db_path,
        "webhook-delivery",
        "attempt",
        str(delivery["id"]),
        "--response-status",
        "204",
        "--at",
        "2026-12-10T12:00:00Z",
    )
    assert attempted["status"] == "delivered"
    summary = cli_json(db_path, "webhook-subscription", "summary", subscription_id)
    assert summary["delivery_permille"] == 1000
