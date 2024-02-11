"""Cross-people reports: customer and vehicle attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_people
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_vehicle_model_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=12)
    modss_car = make(conn, "vehicle",
                     customer_id=rid(network["customer"]),
                     make="Tesla", model="Model 3",
                     connector_standard="ccs")
    modss_session = start_session(
        conn, network, vehicle_id=rid(modss_car),
        started_at=datetime(2026, 12, 15, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(modss_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 15, 11,
                                            tzinfo=UTC))
    report = cross_people.vehicle_model_sessions(conn, *DEC)
    by_modss = {row["model"]: row for row in report["models"]}
    assert by_modss['no_vehicle']["sessions"] == 1
    assert by_modss['no_vehicle']["vehicles"] == 0
    assert by_modss['Model 3']["sessions"] == 1
    assert by_modss['Model 3']["energy_mwh"] == 10000000
    assert by_modss['Model 3']["amount_cents"] == 500
    assert by_modss['Model 3']["vehicles"] == 1
    assert report["sessions"] == 2
    assert report["amount_cents"] == 1450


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
    by_edom = {row["email_domain"]: row for row in report["domains"]}
    assert by_edom['example.com']["notifications"] == 2
    assert by_edom['example.com']["sent"] == 1
    assert by_edom['example.com']["queued"] == 1
    assert by_edom['example.com']["customers"] == 1
    assert by_edom['example.com']["channels"] == 2
    assert by_edom['fleet.io']["notifications"] == 1
    assert by_edom['fleet.io']["failed"] == 1
    assert by_edom['fleet.io']["failure_permille"] == 1000
    assert report["notifications"] == 3
    assert "ada@example.com" not in str(report)
    assert "receipt 950" not in str(report)


def test_api_key_expiry_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="old sync", scopes="read", status="active",
         expires_at="2026-12-01T00:00:00Z")
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="ops console", scopes="read,admin",
         status="active", expires_at="2027-02-01T00:00:00Z")
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="fleet writer", scopes="read,write",
         status="revoked")
    keyexp_suspended = make(conn, "customer",
                            status="suspended")
    make(conn, "api_key", customer_id=rid(keyexp_suspended),
         label="long lived", scopes="read", status="active",
         expires_at="2028-01-01T00:00:00Z")
    report = cross_people.api_key_expiry_band_customers(conn, date(2026, 12, 20))
    by_keyexp = {row["expiry_band"]: row for row in report["bands"]}
    assert by_keyexp['expired_by_date']["keys"] == 1
    assert by_keyexp['expired_by_date']["active"] == 1
    assert by_keyexp['within_90_days']["keys"] == 1
    assert by_keyexp['within_90_days']["admin_keys"] == 1
    assert by_keyexp['no_expiry']["keys"] == 1
    assert by_keyexp['no_expiry']["revoked"] == 1
    assert by_keyexp['later']["keys"] == 1
    assert by_keyexp['later']["suspended_customers"] == 1
    assert report["keys"] == 4
    assert report["admin_keys"] == 1
    assert "key_hash" not in str(report)


def test_vehicle_charge_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=13)
    vehchg_slow = make(conn, "vehicle",
                       customer_id=rid(network["customer"]),
                       max_charge_kw=40,
                       connector_standard="ccs")
    vehchg_slow_session = start_session(
        conn, network, vehicle_id=rid(vehchg_slow),
        started_at=datetime(2026, 12, 16, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(vehchg_slow_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 16, 11,
                                            tzinfo=UTC))
    vehchg_fast = make(conn, "vehicle",
                       customer_id=rid(network["customer"]),
                       max_charge_kw=200,
                       connector_standard="ccs")
    vehchg_fast_session = start_session(
        conn, network, vehicle_id=rid(vehchg_fast),
        started_at=datetime(2026, 12, 17, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(vehchg_fast_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 17, 11,
                                            tzinfo=UTC))
    report = cross_people.vehicle_charge_band_sessions(conn, *DEC)
    by_vehchg = {row["charge_band"]: row for row in report["bands"]}
    assert by_vehchg['no_vehicle']["sessions"] == 1
    assert by_vehchg['under_50kw']["sessions"] == 1
    assert by_vehchg['under_50kw']["energy_mwh"] == 10000000
    assert by_vehchg['under_50kw']["amount_cents"] == 500
    assert by_vehchg['150_plus_kw']["sessions"] == 1
    assert by_vehchg['150_plus_kw']["energy_mwh"] == 20000000
    assert by_vehchg['150_plus_kw']["amount_cents"] == 950
    assert by_vehchg['50_to_149kw']["sessions"] == 0
    assert report["sessions"] == 3
    assert report["amount_cents"] == 2400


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
    by_joinwd = {row["joined_weekday"]: row for row in report["weekdays"]}
    assert by_joinwd['unknown']["customers"] == 1
    assert by_joinwd['unknown']["sessions"] == 1
    assert by_joinwd['monday']["customers"] == 1
    assert by_joinwd['monday']["sessions"] == 1
    assert by_joinwd['monday']["amount_cents"] == 950
    assert by_joinwd['monday']["sessions_per_customer_milli"] == 1000
    assert by_joinwd['saturday']["customers"] == 1
    assert by_joinwd['saturday']["sessions"] == 0
    assert by_joinwd['friday']["customers"] == 0
    assert report["sessions"] == 2
    assert report["customers"] == 3


def test_customer_credit_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification",
         customer_id=rid(network["customer"]),
         channel="email", template="receipt", status="sent",
         payload_summary="receipt 950")
    crednot_zero = make(conn, "customer",
                        credit_limit_cents=0)
    make(conn, "notification", customer_id=rid(crednot_zero),
         channel="sms", template="dunning", status="failed",
         payload_summary="balance due")
    make(conn, "customer", credit_limit_cents=10_000)
    report = cross_people.customer_credit_band_notifications(conn)
    by_crednot = {row["credit_band"]: row for row in report["bands"]}
    assert by_crednot['200_plus']["customers"] == 1
    assert by_crednot['200_plus']["notifications"] == 1
    assert by_crednot['200_plus']["sent"] == 1
    assert by_crednot['zero']["customers"] == 1
    assert by_crednot['zero']["notifications"] == 1
    assert by_crednot['zero']["failed"] == 1
    assert by_crednot['zero']["failure_permille"] == 1000
    assert by_crednot['50_to_199']["customers"] == 1
    assert by_crednot['50_to_199']["notifications"] == 0
    assert by_crednot['under_50']["customers"] == 0
    assert report["notifications"] == 2
    assert "balance due" not in str(report)
