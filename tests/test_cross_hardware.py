"""Cross-hardware reports: chargers, plugs and vehicles. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, seeded_fault, start_session
from voltline.domain import charging, cross_hardware
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_charge_point_vendor_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-VF1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    vendflt_siemens = make(conn, "charge_point", site_id=rid(network["site"]),
            vendor="Siemens", model="Sicharge D")
    seeded_fault(conn, rid(vendflt_siemens), "E-VF2", "low", datetime(2026, 12, 11, 9,
            tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_hardware.charge_point_vendor_faults(conn, *DEC)
    by_vendflt = {row["vendor"]: row for row in report["vendors"]}
    assert by_vendflt['unknown_vendor']["charge_points"] == 1
    assert by_vendflt['unknown_vendor']["faults"] == 1
    assert by_vendflt['unknown_vendor']["severe"] == 1
    assert by_vendflt['Siemens']["charge_points"] == 1
    assert by_vendflt['Siemens']["faults"] == 1
    assert by_vendflt['Siemens']["severe"] == 0
    assert by_vendflt['ABB']["charge_points"] == 1
    assert by_vendflt['ABB']["faults"] == 0
    assert report["faults"] == 2


def test_connector_cable_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(network["connector"]), code="E-CF1", severity="high",
            status="open", source="telemetry", reported_at="2026-12-10T09:00:00Z")
    cabflt_long = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="L12", standard="ccs", cable_length_m=12)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(cabflt_long), code="E-CF2", severity="low", status="open",
            source="customer", reported_at="2026-12-11T09:00:00Z")
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="S3",
            standard="type2", cable_length_m=3)
    report = cross_hardware.connector_cable_band_faults(conn, *DEC)
    by_cabflt = {row["cable_band"]: row for row in report["bands"]}
    assert by_cabflt['unknown']["connectors"] == 1
    assert by_cabflt['unknown']["faults"] == 1
    assert by_cabflt['unknown']["severe"] == 1
    assert by_cabflt['10_plus_m']["connectors"] == 1
    assert by_cabflt['10_plus_m']["faults"] == 1
    assert by_cabflt['10_plus_m']["severe"] == 0
    assert by_cabflt['under_5m']["connectors"] == 1
    assert by_cabflt['under_5m']["faults"] == 0
    assert by_cabflt['5_to_9m']["connectors"] == 0
    assert report["faults"] == 2


def test_site_timezone_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-TZ1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    tzflt_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    tzflt_point = make(conn, "charge_point", site_id=rid(tzflt_site), vendor="Siemens")
    seeded_fault(conn, rid(tzflt_point), "E-TZ2", "low", datetime(2026, 12, 11, 9, tzinfo=UTC))
    tzflt_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(tzflt_paris), vendor="ABB")
    report = cross_hardware.site_timezone_faults(conn, *DEC)
    by_tzflt = {row["timezone"]: row for row in report["timezones"]}
    assert by_tzflt['UTC']["sites"] == 1
    assert by_tzflt['UTC']["faults"] == 1
    assert by_tzflt['UTC']["severe"] == 1
    assert by_tzflt['Europe/Berlin']["sites"] == 1
    assert by_tzflt['Europe/Berlin']["faults"] == 1
    assert by_tzflt['Europe/Berlin']["severe"] == 0
    assert by_tzflt['Europe/Paris']["sites"] == 1
    assert by_tzflt['Europe/Paris']["faults"] == 0
    assert report["faults"] == 2


def test_vehicle_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Renault", model="Zoe",
            battery_capacity_kwh=52, max_charge_kw=50, connector_standard="type2")
    vehstd2_suspended = make(conn, "customer", status="suspended", email="leaf10@example.com")
    make(conn, "vehicle", customer_id=rid(vehstd2_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_hardware.vehicle_connector_standard_customers(conn)
    by_vehstd2 = {row["connector_standard"]: row for row in report["standards"]}
    assert by_vehstd2['ccs']["vehicles"] == 1
    assert by_vehstd2['ccs']["battery_kwh_total"] == 82
    assert by_vehstd2['ccs']["active_customers"] == 1
    assert by_vehstd2['type2']["vehicles"] == 1
    assert by_vehstd2['type2']["battery_kwh_total"] == 52
    assert by_vehstd2['chademo']["vehicles"] == 1
    assert by_vehstd2['chademo']["suspended_customers"] == 1
    assert by_vehstd2['nacs']["vehicles"] == 0
    assert report["vehicles"] == 3


def test_charge_point_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11)
    cpstat_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB",
            max_power_kw=150)
    cpstat_plug = make(conn, "connector", charge_point_id=rid(cpstat_point), label="F1",
            standard="ccs", max_power_kw=150)
    cpstat_session = start_session(conn, network, connector_id=rid(cpstat_plug),
            started_at=datetime(2026, 12, 13, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(cpstat_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 13, 11, tzinfo=UTC))
    # Sold while online, faulted afterwards.
    conn.execute("UPDATE charge_points" " SET status = 'faulted' WHERE id = ?",
            (rid(cpstat_point),))
    cpstat_offline = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22, status="offline")
    make(conn, "connector", charge_point_id=rid(cpstat_offline), label="O1", standard="type2",
            max_power_kw=22)
    report = cross_hardware.charge_point_status_sessions(conn, *DEC)
    by_cpstat = {row["charge_point_status"]: row for row in report["statuses"]}
    assert by_cpstat['online']["charge_points"] == 1
    assert by_cpstat['online']["sessions"] == 1
    assert by_cpstat['faulted']["charge_points"] == 1
    assert by_cpstat['faulted']["sessions"] == 1
    assert by_cpstat['faulted']["amount_cents"] == 950
    assert by_cpstat['offline']["charge_points"] == 1
    assert by_cpstat['offline']["sessions"] == 0
    assert by_cpstat['maintenance']["charge_points"] == 0
    assert report["sessions"] == 2


def test_connector_standard_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=12)
    stdcust_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    stdcust_driver = make(conn, "customer", email="zoe10@example.com")
    stdcust_session = start_session(conn, network, connector_id=rid(stdcust_plug),
            customer_id=rid(stdcust_driver), started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(stdcust_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="CH1",
            standard="chademo", max_power_kw=50)
    report = cross_hardware.connector_standard_customers(conn, *DEC)
    by_stdcust = {row["standard"]: row for row in report["standards"]}
    assert by_stdcust['ccs']["connectors"] == 1
    assert by_stdcust['ccs']["sessions"] == 1
    assert by_stdcust['ccs']["customers"] == 1
    assert by_stdcust['ccs']["amount_cents"] == 950
    assert by_stdcust['type2']["connectors"] == 1
    assert by_stdcust['type2']["sessions"] == 1
    assert by_stdcust['type2']["customers"] == 1
    assert by_stdcust['type2']["energy_mwh"] == 10000000
    assert by_stdcust['chademo']["connectors"] == 1
    assert by_stdcust['chademo']["sessions"] == 0
    assert report["sessions"] == 2
