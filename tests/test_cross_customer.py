"""Cross-customer reports: account attributes against money and activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, completed_session, make, seeded_booking
from voltline.domain import cross_customer
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_customer_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=1000, method="card", status="completed",
         received_at="2026-12-10T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=200, method="card", status="refunded",
         received_at="2026-12-11T12:00:00Z")
    suspended = make(conn, "customer", status="suspended")
    make(conn, "payment", customer_id=rid(suspended),
         amount_cents=500, method="wallet", status="failed",
         received_at="2026-12-12T12:00:00Z")
    report = cross_customer.customer_status_payments(conn, *DEC)
    by_customer_status = {row["customer_status"]: row for row in report["statuses"]}
    assert by_customer_status["active"]["customers"] == 1
    assert by_customer_status["active"]["payments"] == 2
    assert by_customer_status["active"]["completed_cents"] == 1000
    assert by_customer_status["active"]["net_cents"] == 800
    assert by_customer_status["suspended"]["failed"] == 1
    assert by_customer_status["suspended"]["failure_permille"] == 1000
    assert by_customer_status["closed"]["payments"] == 0
    assert report["payments"] == 3
    assert report["net_cents"] == 800


def test_customer_joined_cohort_sessions(conn: sqlite3.Connection,
                                         network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    joined = make(conn, "customer", joined_on="2025-06-01")
    completed_session(conn, network, day=11, customer=joined)
    make(conn, "customer", joined_on="2026-01-15")
    report = cross_customer.customer_joined_cohort_sessions(conn, *DEC)
    by_cohort = {row["cohort"]: row for row in report["cohorts"]}
    assert by_cohort["unknown"]["customers"] == 1
    assert by_cohort["unknown"]["sessions"] == 1
    assert by_cohort["unknown"]["active_permille"] == 1000
    assert by_cohort["2025"]["customers"] == 1
    assert by_cohort["2025"]["active_customers"] == 1
    assert by_cohort["2026_plus"]["customers"] == 1
    assert by_cohort["2026_plus"]["sessions"] == 0
    assert by_cohort["2026_plus"]["active_permille"] == 0
    assert by_cohort["pre_2024"]["customers"] == 0
    assert report["sessions"] == 2
    assert report["customers"] == 3


def test_vehicle_standard_customer_status(conn: sqlite3.Connection,
                                          network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]),
         connector_standard="ccs", battery_capacity_kwh=75)
    suspended = make(conn, "customer", status="suspended")
    make(conn, "vehicle", customer_id=rid(suspended),
         connector_standard="type2", battery_capacity_kwh=40)
    report = cross_customer.vehicle_standard_customer_status(conn)
    by_standard = {row["standard"]: row for row in report["standards"]}
    assert by_standard["ccs"]["vehicles"] == 1
    assert by_standard["ccs"]["suspended_customers"] == 0
    assert by_standard["ccs"]["average_battery_milli_kwh"] == 75_000
    assert by_standard["type2"]["vehicles"] == 1
    assert by_standard["type2"]["suspended_permille"] == 1000
    assert by_standard["chademo"]["vehicles"] == 0
    assert report["vehicles"] == 2
    assert report["suspended_customers"] == 1


def test_customer_status_api_keys(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="ops", status="active", scopes="read,admin")
    suspended = make(conn, "customer", status="suspended")
    make(conn, "api_key", customer_id=rid(suspended), label="old",
         status="active", scopes="read")
    make(conn, "api_key", customer_id=rid(suspended), label="dead",
         status="revoked", scopes="charge")
    report = cross_customer.customer_status_api_keys(conn)
    by_customer_status = {row["customer_status"]: row for row in report["statuses"]}
    assert by_customer_status["active"]["api_keys"] == 1
    assert by_customer_status["active"]["admin_keys"] == 1
    assert by_customer_status["active"]["never_used"] == 1
    assert by_customer_status["suspended"]["api_keys"] == 2
    assert by_customer_status["suspended"]["active_keys"] == 1
    assert by_customer_status["suspended"]["active_permille"] == 500
    assert by_customer_status["closed"]["api_keys"] == 0
    assert "key_hash" not in str(report)
    assert report["api_keys"] == 3


def test_notification_channel_customer_status(conn: sqlite3.Connection,
                                              network: dict[str, Record]) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]),
         channel="email", template="receipt", status="sent",
         payload_summary="receipt 950")
    suspended = make(conn, "customer", status="suspended")
    make(conn, "notification", customer_id=rid(suspended),
         channel="sms", template="dunning", status="failed")
    make(conn, "notification", customer_id=rid(network["customer"]),
         channel="push", template="reminder", status="queued")
    report = cross_customer.notification_channel_customer_status(conn)
    by_channel = {row["channel"]: row for row in report["channels"]}
    assert by_channel["email"]["sent"] == 1
    assert by_channel["email"]["payload_known"] == 1
    assert by_channel["email"]["sent_permille"] == 1000
    assert by_channel["sms"]["failed"] == 1
    assert by_channel["sms"]["suspended_customers"] == 1
    assert by_channel["sms"]["failure_permille"] == 1000
    assert by_channel["push"]["queued"] == 1
    assert "receipt 950" not in str(report)
    assert report["notifications"] == 3


def test_customer_credit_band_reservations(conn: sqlite3.Connection,
                                           network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 10, 10, tzinfo=UTC),
                   datetime(2026, 12, 10, 11, tzinfo=UTC),
                   status="completed", hold_fee=500)
    small = make(conn, "customer", credit_limit_cents=10_000)
    seeded_booking(conn, network, small,
                   datetime(2026, 12, 11, 10, tzinfo=UTC),
                   datetime(2026, 12, 11, 11, tzinfo=UTC),
                   status="no_show", hold_fee=300)
    make(conn, "customer", credit_limit_cents=0)
    report = cross_customer.customer_credit_band_reservations(conn, *DEC)
    by_credit_band = {row["credit_band"]: row for row in report["bands"]}
    assert by_credit_band["200_plus"]["customers"] == 1
    assert by_credit_band["200_plus"]["completed"] == 1
    assert by_credit_band["200_plus"]["hold_fees_cents"] == 500
    assert by_credit_band["50_to_199"]["no_show"] == 1
    assert by_credit_band["50_to_199"]["no_show_permille"] == 1000
    assert by_credit_band["zero"]["customers"] == 1
    assert by_credit_band["zero"]["reservations"] == 0
    assert by_credit_band["under_50"]["customers"] == 0
    assert report["reservations"] == 2
