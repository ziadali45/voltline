"""Cross-people reports: customer and vehicle attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import (
    ACTOR,
    DEC,
    api_key_for,
    at,
    completed_session,
    expect_rows,
    make,
    notification_for,
    start_session,
    vehicle_for,
)
from voltline.domain import charging, cross_people
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_vehicle_model_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=12)
    modss_car = vehicle_for(conn, network, make="Tesla", model="Model 3", connector_standard="ccs")
    modss_session = start_session(
        conn, network, vehicle_id=rid(modss_car),
        started_at=at(15, 10))
    charging.stop_session(conn, rid(modss_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 15, 11,
                                            tzinfo=UTC))
    report = cross_people.vehicle_model_sessions(conn, *DEC)
    expect_rows(report, "models", "model", {
        "no_vehicle": {"sessions": 1, "vehicles": 0},
        "Model 3": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500, "vehicles": 1},
    }, sessions=2, amount_cents=1450)


def test_customer_email_domain_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    edom_ada = make(conn, "customer", email="ada@example.com")
    make(conn, "notification", customer_id=rid(edom_ada),
         channel="email", template="receipt", status="sent",
         payload_summary="receipt 950")
    make(conn, "notification", customer_id=rid(edom_ada),
         channel="push", template="receipt", status="queued",
         payload_summary="receipt 950")
    edom_bob = make(conn, "customer", email="bob@fleet.io")
    make(conn, "notification", customer_id=rid(edom_bob),
         channel="sms", template="dunning", status="failed",
         payload_summary="balance due")
    report = cross_people.customer_email_domain_notifications(conn)
    expect_rows(report, "domains", "email_domain", {
        "example.com": { "notifications": 2, "sent": 1, "queued": 1, "customers": 1,
            "channels": 2},
        "fleet.io": {"notifications": 1, "failed": 1, "failure_permille": 1000},
    }, notifications=3, hidden=("ada@example.com", "receipt 950"))


def test_api_key_expiry_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    api_key_for(conn, network, label="old sync", scopes="read", status="active",
        expires_at="2026-12-01T00:00:00Z")
    api_key_for(conn, network, label="ops console", scopes="read,admin", status="active",
        expires_at="2027-02-01T00:00:00Z")
    api_key_for(conn, network, label="fleet writer", scopes="read,write", status="revoked")
    keyexp_suspended = make(conn, "customer",
                            status="suspended")
    make(conn, "api_key", customer_id=rid(keyexp_suspended),
         label="long lived", scopes="read", status="active",
         expires_at="2028-01-01T00:00:00Z")
    report = cross_people.api_key_expiry_band_customers(conn, date(2026, 12, 20))
    expect_rows(report, "bands", "expiry_band", {
        "expired_by_date": {"keys": 1, "active": 1},
        "within_90_days": {"keys": 1, "admin_keys": 1},
        "no_expiry": {"keys": 1, "revoked": 1},
        "later": {"keys": 1, "suspended_customers": 1},
    }, keys=4, admin_keys=1, hidden=("key_hash",))


def test_vehicle_charge_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=13)
    vehchg_slow = vehicle_for(conn, network, max_charge_kw=40, connector_standard="ccs")
    vehchg_slow_session = start_session(
        conn, network, vehicle_id=rid(vehchg_slow),
        started_at=at(16, 10))
    charging.stop_session(conn, rid(vehchg_slow_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 16, 11,
                                            tzinfo=UTC))
    vehchg_fast = vehicle_for(conn, network, max_charge_kw=200, connector_standard="ccs")
    vehchg_fast_session = start_session(
        conn, network, vehicle_id=rid(vehchg_fast),
        started_at=at(17, 10))
    charging.stop_session(conn, rid(vehchg_fast_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 17, 11,
                                            tzinfo=UTC))
    report = cross_people.vehicle_charge_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "charge_band", {
        "no_vehicle": {"sessions": 1},
        "under_50kw": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
        "150_plus_kw": {"sessions": 1, "energy_mwh": 20000000, "amount_cents": 950},
        "50_to_149kw": {"sessions": 0},
    }, sessions=3, amount_cents=2400)


def test_customer_joined_weekday_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=14)
    joinwd_monday = make(conn, "customer",
                         joined_on="2026-12-07")
    completed_session(conn, network, day=18,
                      customer=joinwd_monday)
    make(conn, "customer", joined_on="2026-12-12")
    report = cross_people.customer_joined_weekday_sessions(conn, *DEC)
    expect_rows(report, "weekdays", "joined_weekday", {
        "unknown": {"customers": 1, "sessions": 1},
        "monday": { "customers": 1, "sessions": 1, "amount_cents": 950,
            "sessions_per_customer_milli": 1000},
        "saturday": {"customers": 1, "sessions": 0},
        "friday": {"customers": 0},
    }, sessions=2, customers=3)


def test_customer_credit_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    crednot_zero = make(conn, "customer",
                        credit_limit_cents=0)
    make(conn, "notification", customer_id=rid(crednot_zero),
         channel="sms", template="dunning", status="failed",
         payload_summary="balance due")
    make(conn, "customer", credit_limit_cents=10_000)
    report = cross_people.customer_credit_band_notifications(conn)
    expect_rows(report, "bands", "credit_band", {
        "200_plus": {"customers": 1, "notifications": 1, "sent": 1},
        "zero": {"customers": 1, "notifications": 1, "failed": 1, "failure_permille": 1000},
        "50_to_199": {"customers": 1, "notifications": 0},
        "under_50": {"customers": 0},
    }, notifications=2, hidden=("balance due",))
