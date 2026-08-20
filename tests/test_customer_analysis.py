"""Customer analysis reports against seeded accounts."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import account_posture, accounts, customer_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_credit_headroom(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tight_customer = make(conn, "customer", credit_limit_cents=100)
    completed_session(conn, network, day=23, customer=tight_customer)
    report = customer_analysis.credit_headroom(conn)
    tightest = report["customers"][0]
    assert tightest["over_limit"] is True
    assert tightest["headroom_cents"] == -850
    assert tightest["utilisation_permille"] == 9500
    assert report["over_limit_customers"] == 1
    seeded_row = report["customers"][1]
    assert seeded_row["customer_id"] == rid(network["customer"])
    assert seeded_row["balance_cents"] == 0
    assert seeded_row["headroom_cents"] == 100_000


def test_spend_tiers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18, end_meter=21_000_000)
    make(conn, "customer", name="Dormant One")
    make(conn, "customer", name="Dormant Two")
    report = customer_analysis.spend_tiers(conn, *DEC)
    by_tier = {row["tier"]: row for row in report["tiers"]}
    assert by_tier["under_50"]["customers"] == 1
    assert by_tier["under_50"]["spend_cents"] == 950
    assert by_tier["no_spend"]["customers"] == 2
    assert report["customers"] == 3 and report["active_customers"] == 1
    assert by_tier["no_spend"]["customer_share_permille"] == 667


def test_session_cadence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=19, end_meter=21_000_000)
    completed_session(conn, network, day=19, end_meter=11_000_000)
    completed_session(conn, network, day=21, end_meter=21_000_000)
    report = customer_analysis.session_cadence(conn, *DEC)
    cadence_lead = report["customers"][0]
    assert (cadence_lead["sessions"], cadence_lead["active_days"]) == (3, 2)
    assert cadence_lead["sessions_per_active_day_milli"] == 1500
    assert cadence_lead["first_session_at"] == "2026-12-19T10:00:00Z"
    assert cadence_lead["last_session_at"] == "2026-12-21T10:00:00Z"
    assert report["sessions"] == 3 and report["spend_cents"] == 2400


def test_fleet_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fleet_owner = rid(network["customer"])
    make(
        conn,
        "vehicle",
        customer_id=fleet_owner,
        connector_standard="ccs",
        battery_capacity_kwh=75,
        max_charge_kw=150,
    )
    make(
        conn,
        "vehicle",
        customer_id=fleet_owner,
        plate="FLEET-2",
        connector_standard="ccs",
        battery_capacity_kwh=40,
        max_charge_kw=100,
    )
    make(
        conn,
        "vehicle",
        customer_id=fleet_owner,
        connector_standard="chademo",
        battery_capacity_kwh=30,
        max_charge_kw=50,
        plate="FLEET-3",
    )
    report = customer_analysis.fleet_mix(conn)
    fleet_by_standard = {row["standard"]: row for row in report["standards"]}
    assert fleet_by_standard["ccs"]["vehicles"] == 2
    assert fleet_by_standard["ccs"]["connectors"] == 1
    assert fleet_by_standard["ccs"]["vehicles_per_connector_milli"] == 2000
    assert fleet_by_standard["ccs"]["average_battery_milli_kwh"] == 57_500
    assert fleet_by_standard["chademo"]["vehicles_per_connector_milli"] == 0
    assert report["vehicles"] == 3


def test_api_key_posture(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    key_owner = rid(network["customer"])
    accounts.issue_api_key(
        conn,
        actor=ACTOR,
        label="posture-read",
        customer_id=key_owner,
        scopes=("read",),
        expires_at=datetime(2027, 1, 15, tzinfo=UTC),
    )
    accounts.issue_api_key(
        conn, actor=ACTOR, label="posture-admin", customer_id=key_owner, scopes=("read", "admin")
    )
    report = account_posture.api_key_posture(conn, DEC[1])
    by_status = {row["status"]: row for row in report["statuses"]}
    assert report["keys"] == 2 and report["active_keys"] == 2
    assert by_status["active"]["admin_keys"] == 1
    assert by_status["active"]["never_expires"] == 1
    assert report["expiring_within_30d"] == 1
    assert report["never_used"] == 2
    assert "key_hash" not in str(report) and "key_prefix" not in str(report)


def test_customer_balance_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18, customer=network["customer"])
    tight_balance = make(conn, "customer", name="Tight Balance", credit_limit_cents=100)
    completed_session(conn, network, day=19, customer=tight_balance)
    make(conn, "customer", name="Quiet Balance", credit_limit_cents=5000)
    balance_report = account_posture.balance_bands(conn)
    balance_by_band = {row["balance_band"]: row for row in balance_report["bands"]}
    assert balance_by_band["under_half"]["customers"] == 1
    assert balance_by_band["under_half"]["balance_cents"] == 950
    assert balance_by_band["over_limit"]["customers"] == 1
    assert balance_by_band["over_limit"]["average_balance_milli_cents"] == 950_000
    assert balance_by_band["in_credit"]["customers"] == 1
    assert balance_by_band["half_to_limit"]["customers"] == 0
    assert balance_report["customers"] == 3
    assert balance_report["balance_cents"] == 1900


def test_api_key_expiry_bands(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    expiry_customer = rid(network["customer"])
    accounts.issue_api_key(
        conn,
        actor=ACTOR,
        label="soon",
        customer_id=expiry_customer,
        scopes=("read",),
        expires_at=datetime(2027, 1, 3, tzinfo=UTC),
    )
    accounts.issue_api_key(
        conn,
        actor=ACTOR,
        label="stale",
        customer_id=expiry_customer,
        scopes=("admin",),
        expires_at=datetime(2026, 12, 20, tzinfo=UTC),
    )
    accounts.issue_api_key(
        conn, actor=ACTOR, label="forever", customer_id=expiry_customer, scopes=("charge",)
    )
    expiry_report = account_posture.api_key_expiry(conn, date(2026, 12, 31))
    expiry_by_band = {row["expiry_band"]: row for row in expiry_report["bands"]}
    assert expiry_by_band["within_7_days"]["keys"] == 1
    assert expiry_by_band["past_expiry"]["keys"] == 1
    assert expiry_by_band["past_expiry"]["admin_keys"] == 1
    assert expiry_by_band["no_expiry"]["keys"] == 1
    assert expiry_by_band["over_90_days"]["keys"] == 0
    assert expiry_report["active_keys"] == 3
    assert expiry_report["admin_keys"] == 1


def test_customer_status_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    suspended_customer = make(
        conn, "customer", status="suspended", credit_limit_cents=5_000, email="held@example.test"
    )
    make(
        conn,
        "vehicle",
        customer_id=rid(suspended_customer),
        plate="HELD-1",
        connector_standard="ccs",
        battery_capacity_kwh=50,
    )
    make(conn, "customer", status="closed", credit_limit_cents=0, email="gone@example.test")
    cust_active_id = rid(network["customer"])
    accounts.issue_api_key(
        conn, actor=ACTOR, label="status-mix key", customer_id=cust_active_id, scopes=("read",)
    )
    cust_report = customer_analysis.account_status_mix(conn)
    cust_by_status = {row["status"]: row for row in cust_report["statuses"]}
    assert cust_by_status["active"]["customers"] == 1
    assert cust_by_status["active"]["credit_limit_cents"] == 100_000
    assert cust_by_status["active"]["active_api_keys"] == 1
    assert cust_by_status["suspended"]["vehicles"] == 1
    assert cust_by_status["suspended"]["headroom_cents"] == 5_000
    assert cust_by_status["closed"]["share_permille"] == 333
    assert cust_report["customers"] == 3
    assert cust_report["over_limit"] == 0
    assert "held@example.test" not in str(cust_report)
