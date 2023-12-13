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
    for sent_channel, sent_template in (("email", "session_complete"),
                                        ("sms", "session_complete"),
                                        ("push", "invoice_ready")):
        queued_note = campaigns.queue_notification(
            conn, actor=ACTOR, customer_id=sent_customer, channel=sent_channel,
            template=sent_template, payload_summary="seeded summary")
        campaigns.mark_notification(
            conn, rid(queued_note), actor=ACTOR, outcome="sent",
            moment=datetime(2026, 12, 15, 9, 30, tzinfo=UTC))
    late_note = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=sent_customer, channel="email",
        template="invoice_ready", payload_summary="late summary")
    campaigns.mark_notification(conn, rid(late_note), actor=ACTOR, outcome="sent",
                                moment=datetime(2026, 12, 15, 21, 5, tzinfo=UTC))
    campaigns.queue_notification(conn, actor=ACTOR, customer_id=sent_customer,
                                 channel="sms", template="session_complete",
                                 payload_summary="still queued")
    sent_report = notification_delivery.sent_hour_profile(conn, *DEC)
    assert len(sent_report["hours"]) == 24
    assert sent_report["hours"][9]["sent"] == 3
    assert sent_report["hours"][9]["email"] == 1
    assert sent_report["hours"][21]["sent"] == 1
    assert sent_report["peak_hour"] == 9
    assert sent_report["sent"] == 4
    assert sent_report["queued"] == 1
    assert "seeded summary" not in str(sent_report)
