"""Notification delivery reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC
from voltline.domain import campaigns, notification_delivery
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_sent_hour_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sent_customer = rid(network["customer"])
    for sent_channel, sent_template in (
        ("email", "session_complete"),
        ("sms", "session_complete"),
        ("push", "invoice_ready"),
    ):
        queued_note = campaigns.queue_notification(
            conn,
            actor=ACTOR,
            customer_id=sent_customer,
            channel=sent_channel,
            template=sent_template,
            payload_summary="seeded summary",
        )
        campaigns.mark_notification(
            conn,
            rid(queued_note),
            actor=ACTOR,
            outcome="sent",
            moment=datetime(2026, 12, 15, 9, 30, tzinfo=UTC),
        )
    late_note = campaigns.queue_notification(
        conn,
        actor=ACTOR,
        customer_id=sent_customer,
        channel="email",
        template="invoice_ready",
        payload_summary="late summary",
    )
    campaigns.mark_notification(
        conn,
        rid(late_note),
        actor=ACTOR,
        outcome="sent",
        moment=datetime(2026, 12, 15, 21, 5, tzinfo=UTC),
    )
    campaigns.queue_notification(
        conn,
        actor=ACTOR,
        customer_id=sent_customer,
        channel="sms",
        template="session_complete",
        payload_summary="still queued",
    )
    sent_report = notification_delivery.sent_hour_profile(conn, *DEC)
    assert len(sent_report["hours"]) == 24
    assert sent_report["hours"][9]["sent"] == 3
    assert sent_report["hours"][9]["email"] == 1
    assert sent_report["hours"][21]["sent"] == 1
    assert sent_report["peak_hour"] == 9
    assert sent_report["sent"] == 4
    assert sent_report["queued"] == 1
    assert "seeded summary" not in str(sent_report)


def test_notification_sent_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    nday_customer = rid(network["customer"])
    for nday_channel, nday_moment in (
        ("email", datetime(2026, 12, 7, 9, tzinfo=UTC)),
        ("sms", datetime(2026, 12, 14, 10, tzinfo=UTC)),
        ("push", datetime(2026, 12, 12, 18, tzinfo=UTC)),
    ):
        nday_note = campaigns.queue_notification(
            conn,
            actor=ACTOR,
            customer_id=nday_customer,
            channel=nday_channel,
            template="invoice_ready",
            payload_summary="weekday secret",
        )
        campaigns.mark_notification(
            conn, rid(nday_note), actor=ACTOR, outcome="sent", moment=nday_moment
        )
    campaigns.queue_notification(
        conn,
        actor=ACTOR,
        customer_id=nday_customer,
        channel="email",
        template="session_complete",
        payload_summary="still waiting",
    )
    nday_report = notification_delivery.sent_weekday(conn, *DEC)
    nday_by_label = {row["weekday"]: row for row in nday_report["weekdays"]}
    assert nday_by_label["monday"]["sent"] == 2
    assert nday_by_label["monday"]["email"] == 1
    assert nday_by_label["monday"]["sms"] == 1
    assert nday_by_label["monday"]["share_permille"] == 667
    assert nday_by_label["saturday"]["push"] == 1
    assert nday_by_label["sunday"]["sent"] == 0
    assert nday_report["busiest_weekday"] == "monday"
    assert nday_report["weekend_sent"] == 1
    assert nday_report["queued"] == 1
    assert "weekday secret" not in str(nday_report)
