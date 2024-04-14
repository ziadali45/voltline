"""Cross-customer reports: account attributes against money and activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    api_key_for,
    at,
    completed_session,
    expect_rows,
    make,
    notification_for,
    payment_for,
    seeded_booking,
    vehicle_for,
)
from voltline.domain import cross_customer
from voltline.store import Record, rid


def test_customer_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    payment_for(conn, network, amount_cents=1000, method="card", status="completed",
        received_at="2026-12-10T12:00:00Z")
    payment_for(conn, network, amount_cents=200, method="card", status="refunded",
        received_at="2026-12-11T12:00:00Z")
    customer_suspended = make(conn, "customer", status="suspended")
    make(conn, "payment", customer_id=rid(customer_suspended),
         amount_cents=500, method="wallet", status="failed",
         received_at="2026-12-12T12:00:00Z")
    report = cross_customer.customer_status_payments(conn, *DEC)
    expect_rows(report, "statuses", "customer_status", {
        "active": {"customers": 1, "payments": 2, "completed_cents": 1000, "net_cents": 800},
        "suspended": {"failed": 1, "failure_permille": 1000},
        "closed": {"payments": 0},
    }, payments=3, net_cents=800)


def test_customer_joined_cohort_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=17)
    joined = make(conn, "customer", joined_on="2025-06-01")
    completed_session(conn, network, day=11, customer=joined)
    make(conn, "customer", joined_on="2026-01-15")
    report = cross_customer.customer_joined_cohort_sessions(conn, *DEC)
    expect_rows(report, "cohorts", "cohort", {
        "unknown": {"customers": 1, "sessions": 1, "active_permille": 1000},
        "2025": {"customers": 1, "active_customers": 1},
        "2026_plus": {"customers": 1, "sessions": 0, "active_permille": 0},
        "pre_2024": {"customers": 0},
    }, sessions=2, customers=3)


def test_vehicle_standard_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vehicle_for(conn, network, connector_standard="ccs", battery_capacity_kwh=75)
    vehicle_suspended = make(conn, "customer", status="suspended")
    make(conn, "vehicle", customer_id=rid(vehicle_suspended),
         connector_standard="type2", battery_capacity_kwh=40)
    report = cross_customer.vehicle_standard_customer_status(conn)
    expect_rows(report, "standards", "standard", {
        "ccs": {"vehicles": 1, "suspended_customers": 0, "average_battery_milli_kwh": 75_000},
        "type2": {"vehicles": 1, "suspended_permille": 1000},
        "chademo": {"vehicles": 0},
    }, vehicles=2, suspended_customers=1)


def test_customer_status_api_keys(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    api_key_for(conn, network, label="ops", status="active", scopes="read,admin")
    customer_suspended = make(conn, "customer", status="suspended")
    make(conn, "api_key", customer_id=rid(customer_suspended), label="old",
         status="active", scopes="read")
    make(conn, "api_key", customer_id=rid(customer_suspended), label="dead",
         status="revoked", scopes="charge")
    report = cross_customer.customer_status_api_keys(conn)
    expect_rows(report, "statuses", "customer_status", {
        "active": {"api_keys": 1, "admin_keys": 1, "never_used": 1},
        "suspended": {"api_keys": 2, "active_keys": 1, "active_permille": 500},
        "closed": {"api_keys": 0},
    }, api_keys=3, hidden=("key_hash",))


def test_notification_channel_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    notification_suspended = make(conn, "customer", status="suspended")
    make(conn, "notification", customer_id=rid(notification_suspended),
         channel="sms", template="dunning", status="failed")
    notification_for(conn, network, channel="push", template="reminder", status="queued")
    report = cross_customer.notification_channel_customer_status(conn)
    expect_rows(report, "channels", "channel", {
        "email": {"sent": 1, "payload_known": 1, "sent_permille": 1000},
        "sms": {"failed": 1, "suspended_customers": 1, "failure_permille": 1000},
        "push": {"queued": 1},
    }, notifications=3, hidden=("receipt 950",))


def test_customer_credit_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"],
                   at(10, 10),
                   at(10, 11),
                   status="completed", hold_fee=500)
    small = make(conn, "customer", credit_limit_cents=10_000)
    seeded_booking(conn, network, small,
                   at(11, 10),
                   at(11, 11),
                   status="no_show", hold_fee=300)
    make(conn, "customer", credit_limit_cents=0)
    report = cross_customer.customer_credit_band_reservations(conn, *DEC)
    expect_rows(report, "bands", "credit_band", {
        "200_plus": {"customers": 1, "completed": 1, "hold_fees_cents": 500},
        "50_to_199": {"no_show": 1, "no_show_permille": 1000},
        "zero": {"customers": 1, "reservations": 0},
        "under_50": {"customers": 0},
    }, reservations=2)
