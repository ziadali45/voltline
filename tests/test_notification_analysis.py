"""Notification analysis reports against seeded messages."""

from __future__ import annotations

import sqlite3

from conftest import ACTOR, make, queued_notification
from voltline.domain import campaigns, notification_analysis, notification_delivery
from voltline.store import Record, rid


def test_notification_channel_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sent_note = queued_notification(
        conn, network, "email", "session_complete", payload_summary="20 kWh delivered"
    )
    campaigns.mark_notification(conn, rid(sent_note), "sent", actor=ACTOR)
    failed_note = queued_notification(conn, network, "email", "fault_alert")
    campaigns.mark_notification(conn, rid(failed_note), "failed", actor=ACTOR)
    queued_notification(conn, network, "sms", "session_complete", payload_summary="20 kWh by sms")
    channel_report = notification_analysis.channel_mix(conn)
    channel_by_name = {row["channel"]: row for row in channel_report["channels"]}
    assert channel_by_name["email"]["notifications"] == 2
    assert channel_by_name["email"]["failure_permille"] == 500
    assert channel_by_name["email"]["payload_present"] == 1
    assert channel_by_name["sms"]["queued_permille"] == 1000
    assert channel_by_name["push"]["notifications"] == 0
    assert channel_report["notifications"] == 3
    assert channel_report["active_channels"] == 2


def test_template_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    template_customer = rid(network["customer"])
    make(
        conn,
        "notification",
        customer_id=template_customer,
        channel="email",
        template="invoice_ready",
        status="failed",
        payload_summary="Invoice 9",
    )
    make(
        conn,
        "notification",
        customer_id=template_customer,
        channel="sms",
        template="invoice_ready",
        status="sent",
    )
    make(
        conn,
        "notification",
        customer_id=template_customer,
        channel="push",
        template="invoice_ready",
        status="queued",
    )
    make(
        conn,
        "notification",
        status="sent",
        customer_id=template_customer,
        channel="email",
        template="welcome",
        payload_summary="Welcome aboard",
    )
    template_report = notification_analysis.template_outcomes(conn)
    template_lead = template_report["templates"][0]
    assert template_lead["template"] == "invoice_ready"
    assert template_lead["notifications"] == 3 and template_lead["channels"] == 3
    assert template_lead["failure_permille"] == 500
    assert template_lead["share_permille"] == 750
    assert template_lead["queued_without_payload"] == 1
    assert template_report["notifications"] == 4
    assert template_report["template_total"] == 2


def test_customer_pressure(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pressure_customer = rid(network["customer"])
    quiet_customer = make(conn, "customer", name="Quiet Pressure")
    make(
        conn,
        "notification",
        customer_id=pressure_customer,
        channel="email",
        template="pressure_queued",
        status="queued",
    )
    make(
        conn,
        "notification",
        status="sent",
        customer_id=pressure_customer,
        channel="sms",
        template="pressure_sent",
    )
    make(
        conn,
        "notification",
        status="failed",
        customer_id=pressure_customer,
        channel="push",
        template="pressure_failed",
    )
    pressure_report = notification_analysis.customer_pressure(conn)
    pressure_lead = pressure_report["customers"][0]
    assert pressure_lead["customer_id"] == pressure_customer
    assert pressure_lead["notifications"] == 3 and pressure_lead["channels"] == 3
    assert pressure_lead["failure_permille"] == 500
    assert pressure_lead["queued_permille"] == 333
    assert pressure_lead["messages_per_channel_milli"] == 1000
    assert pressure_report["silent_customers"] == 1
    assert pressure_report["customers"][1]["customer_id"] == rid(quiet_customer)


def test_retry_candidates(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    retry_customer = rid(network["customer"])
    retry_other = make(conn, "customer", name="Retry Other")
    make(
        conn,
        "notification",
        customer_id=retry_customer,
        channel="email",
        template="retry_invoice",
        status="failed",
        payload_summary="Invoice 3",
    )
    make(
        conn,
        "notification",
        status="failed",
        customer_id=retry_customer,
        channel="email",
        template="retry_fault",
    )
    make(
        conn,
        "notification",
        template="retry_queued",
        status="queued",
        customer_id=retry_customer,
        channel="email",
    )
    make(
        conn,
        "notification",
        customer_id=rid(retry_other),
        channel="sms",
        template="retry_sms",
        status="failed",
    )
    retry_report = notification_delivery.retry_candidates(conn)
    retry_lead = retry_report["retry_groups"][0]
    assert retry_lead["customer_id"] == retry_customer
    assert retry_lead["channel"] == "email" and retry_lead["failed_messages"] == 2
    assert retry_lead["failed_templates"] == 2 and retry_lead["queued_on_route"] == 1
    assert retry_lead["retry_priority"] == 2250
    assert retry_lead["payload_permille"] == 500
    assert retry_report["failed_messages"] == 3
    assert retry_report["customers_affected"] == 2


def test_payload_coverage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    coverage_customer = rid(network["customer"])
    make(
        conn,
        "notification",
        customer_id=coverage_customer,
        channel="email",
        template="coverage_invoice",
        status="queued",
    )
    make(
        conn,
        "notification",
        status="sent",
        customer_id=coverage_customer,
        channel="email",
        template="coverage_invoice",
        payload_summary="Invoice 7",
    )
    make(
        conn,
        "notification",
        customer_id=coverage_customer,
        channel="sms",
        template="coverage_invoice",
        status="queued",
        payload_summary="Invoice 7 sms",
    )
    make(
        conn,
        "notification",
        customer_id=coverage_customer,
        channel="push",
        template="coverage_welcome",
        status="failed",
    )
    coverage_report = notification_delivery.payload_coverage(conn)
    coverage_lead = coverage_report["template_channels"][0]
    assert coverage_lead["template"] == "coverage_invoice"
    assert coverage_lead["channel"] == "email"
    assert coverage_lead["coverage_permille"] == 500
    assert coverage_lead["queued_missing"] == 1
    assert coverage_lead["queued_missing_permille"] == 1000
    assert coverage_report["payload_missing"] == 2
    assert coverage_report["queued_missing"] == 1
    assert "Invoice 7" not in str(coverage_report)
