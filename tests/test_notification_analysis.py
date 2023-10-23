"""Notification analysis reports against seeded messages."""

from __future__ import annotations

import sqlite3

from conftest import ACTOR
from voltline.domain import campaigns, notification_analysis
from voltline.store import Record, rid


def test_notification_channel_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    channel_customer = rid(network["customer"])
    sent_note = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=channel_customer, channel="email",
        template="session_complete", payload_summary="20 kWh delivered")
    campaigns.mark_notification(conn, rid(sent_note), "sent", actor=ACTOR)
    failed_note = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=channel_customer, template="fault_alert",
        channel="email")
    campaigns.mark_notification(conn, rid(failed_note), "failed", actor=ACTOR)
    campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=channel_customer, channel="sms",
        template="session_complete", payload_summary="20 kWh by sms")
    channel_report = notification_analysis.channel_mix(conn)
    channel_by_name = {row["channel"]: row for row in channel_report["channels"]}
    assert channel_by_name["email"]["notifications"] == 2
    assert channel_by_name["email"]["failure_permille"] == 500
    assert channel_by_name["email"]["payload_present"] == 1
    assert channel_by_name["sms"]["queued_permille"] == 1000
    assert channel_by_name["push"]["notifications"] == 0
    assert channel_report["notifications"] == 3
    assert channel_report["active_channels"] == 2
