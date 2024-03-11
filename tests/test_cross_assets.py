"""Cross-asset reports: estate and fleet joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    make,
    seeded_booking,
    seeded_fault,
    start_session,
)
from voltline.domain import charging, cross_assets, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_grid_capacity_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    gridss_big = make(conn, "site", grid_capacity_kw=1200, city="Manchester", country_code="GB")
    gridss_point = make(conn, "charge_point", site_id=rid(gridss_big), vendor="ABB",
            max_power_kw=350)
    gridss_plug = make(conn, "connector", charge_point_id=rid(gridss_point), label="H1",
            standard="ccs", max_power_kw=350)
    gridss_session = start_session(conn, network, connector_id=rid(gridss_plug),
            started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(gridss_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    gridss_small = make(conn, "site", grid_capacity_kw=150, city="York", country_code="GB")
    gridss_small_point = make(conn, "charge_point", site_id=rid(gridss_small), max_power_kw=22)
    make(conn, "connector", charge_point_id=rid(gridss_small_point), label="Y1",
            standard="type2", max_power_kw=22)
    report = cross_assets.site_grid_capacity_band_sessions(conn, *DEC)
    by_gridss = {row["grid_band"]: row for row in report["bands"]}
    assert by_gridss['200_to_499kw']["sites"] == 1
    assert by_gridss['200_to_499kw']["sessions"] == 1
    assert by_gridss['1000_plus_kw']["sites"] == 1
    assert by_gridss['1000_plus_kw']["sessions"] == 1
    assert by_gridss['1000_plus_kw']["amount_cents"] == 950
    assert by_gridss['under_200kw']["sites"] == 1
    assert by_gridss['under_200kw']["sessions"] == 0
    assert by_gridss['500_to_999kw']["sites"] == 0
    assert report["sessions"] == 2
    assert report["sites"] == 3


def test_charge_point_power_band_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-PW1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    pwflt_slow = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22)
    seeded_fault(conn, rid(pwflt_slow), "E-PW2", "low", datetime(2026, 12, 11, 9, tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", max_power_kw=350)
    report = cross_assets.charge_point_power_band_faults(conn, *DEC)
    by_pwflt = {row["power_band"]: row for row in report["bands"]}
    assert by_pwflt['150_plus_kw']["charge_points"] == 2
    assert by_pwflt['150_plus_kw']["faults"] == 1
    assert by_pwflt['150_plus_kw']["severe"] == 1
    assert by_pwflt['150_plus_kw']["faults_per_point_milli"] == 500
    assert by_pwflt['22_to_49kw']["charge_points"] == 1
    assert by_pwflt['22_to_49kw']["faults"] == 1
    assert by_pwflt['22_to_49kw']["severe"] == 0
    assert by_pwflt['under_22kw']["charge_points"] == 0
    assert report["faults"] == 2


def test_connector_standard_maintenance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    stdjob_fault = make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(network["connector"]), code="E-STD", severity="high",
            status="open", source="telemetry", reported_at="2026-12-10T09:00:00Z")
    stdjob_job = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace plug",
            scheduled_for=date(2026, 12, 11), fault_id=rid(stdjob_fault), technician="Ada",
            estimated_cost_cents=6_000)
    faults.complete_maintenance(conn, rid(stdjob_job), actor=ACTOR, actual_cost_cents=7_500,
            moment=datetime(2026, 12, 11, 13, tzinfo=UTC))
    stdjob_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(stdjob_plug), code="E-T2J", severity="low", status="open",
            source="customer", reported_at="2026-12-12T09:00:00Z")
    report = cross_assets.connector_standard_maintenance(conn, *DEC)
    by_stdjob = {row["standard"]: row for row in report["standards"]}
    assert by_stdjob['ccs']["connectors"] == 1
    assert by_stdjob['ccs']["faults"] == 1
    assert by_stdjob['ccs']["severe_faults"] == 1
    assert by_stdjob['ccs']["jobs"] == 1
    assert by_stdjob['ccs']["completed_jobs"] == 1
    assert by_stdjob['ccs']["actual_cents"] == 7500
    assert by_stdjob['ccs']["actual_vs_estimate_permille"] == 1250
    assert by_stdjob['type2']["faults"] == 1
    assert by_stdjob['type2']["jobs"] == 0
    assert by_stdjob['chademo']["connectors"] == 0
    assert report["jobs"] == 1


def test_vehicle_make_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model Y",
            battery_capacity_kwh=75, max_charge_kw=170, connector_standard="ccs")
    makecust_suspended = make(conn, "customer", status="suspended", email="leaf8@example.com")
    make(conn, "vehicle", customer_id=rid(makecust_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_assets.vehicle_make_customers(conn)
    by_makecust = {row["make"]: row for row in report["makes"]}
    assert by_makecust['Tesla']["vehicles"] == 2
    assert by_makecust['Tesla']["customers"] == 1
    assert by_makecust['Tesla']["models"] == 2
    assert by_makecust['Tesla']["battery_kwh_total"] == 157
    assert by_makecust['Tesla']["active_customers"] == 1
    assert by_makecust['Nissan']["vehicles"] == 1
    assert by_makecust['Nissan']["suspended_customers"] == 1
    assert report["vehicles"] == 3
    assert report["battery_kwh_total"] == 187


def test_customer_status_vehicles(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="VW", model="ID.4",
            battery_capacity_kwh=55, max_charge_kw=110, connector_standard="ccs")
    custveh_suspended = make(conn, "customer", status="suspended", email="held8@example.com")
    make(conn, "vehicle", customer_id=rid(custveh_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    make(conn, "customer", status="closed", email="gone8@example.com")
    report = cross_assets.customer_status_vehicles(conn)
    by_custveh = {row["customer_status"]: row for row in report["statuses"]}
    assert by_custveh['active']["customers"] == 1
    assert by_custveh['active']["vehicles"] == 2
    assert by_custveh['active']["battery_kwh_total"] == 137
    assert by_custveh['active']["makes"] == 2
    assert by_custveh['suspended']["customers"] == 1
    assert by_custveh['suspended']["vehicles"] == 1
    assert by_custveh['closed']["customers"] == 1
    assert by_custveh['closed']["vehicles"] == 0
    assert report["vehicles"] == 3
    assert report["customers"] == 3


def test_site_country_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    ctryres_site = make(conn, "site", city="Berlin", country_code="DE",
            timezone="Europe/Berlin")
    ctryres_point = make(conn, "charge_point", site_id=rid(ctryres_site), vendor="Siemens")
    ctryres_plug = make(conn, "connector", charge_point_id=rid(ctryres_point), label="B1",
            standard="type2", max_power_kw=22)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 12, tzinfo=UTC), status="no_show", hold_fee=300,
            connector=ctryres_plug)
    report = cross_assets.site_country_reservations(conn, *DEC)
    by_ctryres = {row["country_code"]: row for row in report["countries"]}
    assert by_ctryres['unknown']["sites"] == 1
    assert by_ctryres['unknown']["reservations"] == 1
    assert by_ctryres['unknown']["completed"] == 1
    assert by_ctryres['DE']["sites"] == 1
    assert by_ctryres['DE']["reservations"] == 1
    assert by_ctryres['DE']["no_show"] == 1
    assert by_ctryres['DE']["no_show_permille"] == 1000
    assert report["reservations"] == 2
    assert report["hold_fees_cents"] == 800
