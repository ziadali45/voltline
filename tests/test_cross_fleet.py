"""Cross-fleet reports: vehicles and customers joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, seeded_booking, start_session
from voltline.domain import charging, cross_fleet
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    vehcnt_fleet = make(conn, "customer", email="fleet@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="Transit",
            connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="E-Transit",
            connector_standard="ccs")
    completed_session(conn, network, day=12, customer=vehcnt_fleet)
    vehcnt_single = make(conn, "customer", email="single@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_single), make="Nissan", model="Leaf",
            connector_standard="chademo")
    report = cross_fleet.customer_vehicle_count_band_sessions(conn, *DEC)
    by_vehcnt = {row["vehicle_count_band"]: row for row in report["bands"]}
    assert by_vehcnt['no_vehicle']["customers"] == 1
    assert by_vehcnt['no_vehicle']["sessions"] == 1
    assert by_vehcnt['multi_vehicle']["customers"] == 1
    assert by_vehcnt['multi_vehicle']["sessions"] == 1
    assert by_vehcnt['multi_vehicle']["amount_cents"] == 950
    assert by_vehcnt['one_vehicle']["customers"] == 1
    assert by_vehcnt['one_vehicle']["sessions"] == 0
    assert report["customers"] == 3
    assert report["sessions"] == 2


def test_vehicle_standard_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    vehstd_ccs_car = make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla",
            model="Model Y", connector_standard="ccs")
    vehstd_ccs = start_session(conn, network, vehicle_id=rid(vehstd_ccs_car),
            started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(vehstd_ccs), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    vehstd_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    vehstd_t2_car = make(conn, "vehicle", customer_id=rid(network["customer"]), make="Renault",
            model="Zoe", connector_standard="type2")
    vehstd_t2 = start_session(conn, network, connector_id=rid(vehstd_plug),
            vehicle_id=rid(vehstd_t2_car), started_at=datetime(2026, 12, 15, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(vehstd_t2), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 15, 11, tzinfo=UTC))
    report = cross_fleet.vehicle_standard_sessions(conn, *DEC)
    by_vehstd = {row["vehicle_standard"]: row for row in report["standards"]}
    assert by_vehstd['no_vehicle']["sessions"] == 1
    assert by_vehstd['no_vehicle']["vehicles"] == 0
    assert by_vehstd['ccs']["sessions"] == 1
    assert by_vehstd['ccs']["amount_cents"] == 950
    assert by_vehstd['type2']["sessions"] == 1
    assert by_vehstd['type2']["energy_mwh"] == 10000000
    assert by_vehstd['type2']["amount_cents"] == 500
    assert report["sessions"] == 3
    assert report["amount_cents"] == 2400


def test_customer_status_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    custres_suspended = make(conn, "customer", status="suspended", email="held@example.com")
    seeded_booking(conn, network, custres_suspended, datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 11, tzinfo=UTC), status="booked", hold_fee=400)
    report = cross_fleet.customer_status_reservations(conn, *DEC)
    by_custres = {row["customer_status"]: row for row in report["statuses"]}
    assert by_custres['active']["customers"] == 1
    assert by_custres['active']["reservations"] == 1
    assert by_custres['active']["completed"] == 1
    assert by_custres['suspended']["customers"] == 1
    assert by_custres['suspended']["reservations"] == 1
    assert by_custres['suspended']["booked"] == 1
    assert by_custres['suspended']["hold_fees_cents"] == 400
    assert by_custres['closed']["customers"] == 0
    assert report["reservations"] == 2


def test_customer_balance_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]), channel="email",
            template="receipt", status="sent", payload_summary="receipt 950")
    balnot_owing = make(conn, "customer", email="owing@example.com")
    completed_session(conn, network, day=11, customer=balnot_owing)
    make(conn, "notification", customer_id=rid(balnot_owing), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    make(conn, "customer", email="quiet@example.com")
    report = cross_fleet.customer_balance_band_notifications(conn)
    by_balnot = {row["balance_band"]: row for row in report["bands"]}
    assert by_balnot['settled']["customers"] == 2
    assert by_balnot['settled']["notifications"] == 1
    assert by_balnot['settled']["sent"] == 1
    assert by_balnot['under_10']["customers"] == 1
    assert by_balnot['under_10']["notifications"] == 1
    assert by_balnot['under_10']["failed"] == 1
    assert by_balnot['under_10']["failure_permille"] == 1000
    assert by_balnot['100_plus']["customers"] == 0
    assert report["notifications"] == 2
    assert "balance due" not in str(report)


def test_vehicle_battery_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="VW", model="ID.4",
            battery_capacity_kwh=55, max_charge_kw=110, connector_standard="ccs")
    battcust_suspended = make(conn, "customer", status="suspended", email="parked@example.com")
    make(conn, "vehicle", customer_id=rid(battcust_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_fleet.vehicle_battery_band_customers(conn)
    by_battcust = {row["battery_band"]: row for row in report["bands"]}
    assert by_battcust['70_plus_kwh']["vehicles"] == 1
    assert by_battcust['70_plus_kwh']["battery_kwh_total"] == 82
    assert by_battcust['70_plus_kwh']["active_customers"] == 1
    assert by_battcust['40_to_69kwh']["vehicles"] == 1
    assert by_battcust['40_to_69kwh']["average_battery_milli_kwh"] == 55000
    assert by_battcust['under_40kwh']["vehicles"] == 1
    assert by_battcust['under_40kwh']["suspended_customers"] == 1
    assert report["vehicles"] == 3
    assert report["battery_kwh_total"] == 167


def test_customer_joined_year_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]), channel="email",
            template="receipt", status="sent", payload_summary="receipt 950")
    joinyr_old = make(conn, "customer", joined_on="2025-06-01", email="old@example.com")
    make(conn, "notification", customer_id=rid(joinyr_old), channel="sms", template="dunning",
            status="failed", payload_summary="balance due")
    make(conn, "customer", joined_on="2026-01-15", email="new@example.com")
    report = cross_fleet.customer_joined_year_notifications(conn)
    by_joinyr = {row["joined_year"]: row for row in report["years"]}
    assert by_joinyr['unknown']["customers"] == 1
    assert by_joinyr['unknown']["notifications"] == 1
    assert by_joinyr['unknown']["sent"] == 1
    assert by_joinyr['2025']["customers"] == 1
    assert by_joinyr['2025']["notifications"] == 1
    assert by_joinyr['2025']["failed"] == 1
    assert by_joinyr['2026']["customers"] == 1
    assert by_joinyr['2026']["notifications"] == 0
    assert report["customers"] == 3
    assert report["notifications"] == 2
