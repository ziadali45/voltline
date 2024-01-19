"""Cross-network reports: estate attributes against activity and outcomes. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    make,
    seeded_booking,
    seeded_job,
)
from voltline.domain import charging, cross_network, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_connector_cable_fault_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    short = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
                 label="S", standard="ccs", max_power_kw=50, cable_length_m=2)
    long = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
                label="L", standard="type2", max_power_kw=22, cable_length_m=6)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         connector_id=rid(short), code="CABLE-STRAIN", severity="critical",
         reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         connector_id=rid(long), code="CABLE-WEAR", severity="low",
         status="resolved", reported_at="2026-12-11T09:00:00Z")
    report = cross_network.connector_cable_fault_bands(conn, *DEC)
    by_cable_band = {row["cable_band"]: row for row in report["bands"]}
    assert by_cable_band["unknown"]["connectors"] == 1
    assert by_cable_band["unknown"]["faults"] == 0
    assert by_cable_band["short"]["faults"] == 1
    assert by_cable_band["short"]["severe"] == 1
    assert by_cable_band["short"]["open_faults"] == 1
    assert by_cable_band["short"]["faults_per_connector_milli"] == 1000
    assert by_cable_band["short"]["severe_permille"] == 1000
    assert by_cable_band["standard"]["connectors"] == 0
    assert by_cable_band["long"]["faults"] == 1
    assert by_cable_band["long"]["severe_permille"] == 0
    assert report["faults"] == 2
    assert report["connectors"] == 3
    assert report["open_faults"] == 1


def test_site_country_charging(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    eg_site = make(conn, "site", country_code="EG", grid_capacity_kw=300,
                   status="active")
    eg_point = make(conn, "charge_point", site_id=rid(eg_site),
                    max_power_kw=150, status="online")
    eg_plug = make(conn, "connector", charge_point_id=rid(eg_point),
                   label="EG1", standard="ccs", max_power_kw=150)
    eg_session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(eg_plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(
        conn, rid(eg_session), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_network.site_country_charging(conn, *DEC)
    by_country_code = {row["country_code"]: row for row in report["countries"]}
    assert by_country_code["unknown"]["sites"] == 1
    assert by_country_code["unknown"]["sessions"] == 1
    assert by_country_code["unknown"]["amount_cents"] == 950
    assert by_country_code["EG"]["sessions"] == 1
    assert by_country_code["EG"]["energy_mwh"] == 20_000_000
    assert by_country_code["EG"]["session_share_permille"] == 500
    assert by_country_code["EG"]["average_amount_milli_cents"] == 950_000
    assert report["sessions"] == 2
    assert report["amount_cents"] == 1900


def test_charge_point_model_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    volt = make(conn, "charge_point", site_id=rid(network["site"]),
                model="VoltBox X", max_power_kw=50, status="faulted")
    make(conn, "fault", charge_point_id=rid(volt), code="PSU",
         severity="critical", reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         code="FAN", severity="low", status="resolved",
         reported_at="2026-12-11T09:00:00Z")
    report = cross_network.charge_point_model_faults(conn, *DEC)
    by_model = {row["model"]: row for row in report["models"]}
    assert by_model["VoltBox X"]["charge_points"] == 1
    assert by_model["VoltBox X"]["faults"] == 1
    assert by_model["VoltBox X"]["severe"] == 1
    assert by_model["VoltBox X"]["open_faults"] == 1
    assert by_model["VoltBox X"]["faults_per_point_milli"] == 1000
    assert by_model["unknown"]["resolved"] == 1
    assert by_model["unknown"]["severe_permille"] == 0
    assert report["faults"] == 2
    assert report["charge_points"] == 2


def test_site_status_open_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         code="GRID", severity="critical",
         reported_at="2026-12-10T09:00:00Z")
    works = make(conn, "site", grid_capacity_kw=200, status="maintenance")
    works_point = make(conn, "charge_point", site_id=rid(works),
                       max_power_kw=50, status="maintenance")
    make(conn, "fault", charge_point_id=rid(works_point), code="FAN",
         severity="low", reported_at="2026-12-11T09:00:00Z")
    report = cross_network.site_status_open_faults(conn)
    by_site_status = {row["site_status"]: row for row in report["statuses"]}
    assert by_site_status["active"]["sites"] == 1
    assert by_site_status["active"]["connectors"] == 1
    assert by_site_status["active"]["open_faults"] == 1
    assert by_site_status["active"]["severe_open"] == 1
    assert by_site_status["active"]["severe_permille"] == 1000
    assert by_site_status["maintenance"]["open_faults"] == 1
    assert by_site_status["maintenance"]["severe_open"] == 0
    assert by_site_status["planned"]["sites"] == 0
    assert by_site_status["decommissioned"]["open_faults"] == 0
    assert report["open_faults"] == 2
    assert report["sites"] == 2


def test_connector_standard_reservations(conn: sqlite3.Connection,
                                         network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 10, 10, tzinfo=UTC),
                   datetime(2026, 12, 10, 11, tzinfo=UTC),
                   status="completed", hold_fee=500)
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 11, 10, tzinfo=UTC),
                   datetime(2026, 12, 11, 10, 30, tzinfo=UTC),
                   status="cancelled")
    type2 = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
                 label="T2", standard="type2", max_power_kw=22)
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 12, 10, tzinfo=UTC),
                   datetime(2026, 12, 12, 11, tzinfo=UTC),
                   status="no_show", hold_fee=300, connector=type2)
    report = cross_network.connector_standard_reservations(conn, *DEC)
    by_standard = {row["standard"]: row for row in report["standards"]}
    assert by_standard["ccs"]["connectors"] == 1
    assert by_standard["ccs"]["reservations"] == 2
    assert by_standard["ccs"]["completed"] == 1
    assert by_standard["ccs"]["cancelled"] == 1
    assert by_standard["ccs"]["hold_fees_cents"] == 500
    assert by_standard["ccs"]["held_minutes"] == 90
    assert by_standard["ccs"]["average_held_milli_minutes"] == 45_000
    assert by_standard["type2"]["no_show"] == 1
    assert by_standard["type2"]["no_show_permille"] == 1000
    assert by_standard["chademo"]["reservations"] == 0
    assert report["reservations"] == 3
    assert report["hold_fees_cents"] == 800


def test_charge_point_heartbeat_bands(conn: sqlite3.Connection,
                                      network: dict[str, Record]) -> None:
    make(conn, "charge_point", site_id=rid(network["site"]),
         max_power_kw=50, status="online",
         last_heartbeat_at="2026-12-24T10:00:00Z")
    make(conn, "charge_point", site_id=rid(network["site"]),
         max_power_kw=22, status="faulted",
         last_heartbeat_at="2026-12-10T10:00:00Z")
    make(conn, "charge_point", site_id=rid(network["site"]),
         max_power_kw=22, status="offline",
         last_heartbeat_at="2026-12-21T10:00:00Z")
    report = cross_network.charge_point_heartbeat_bands(conn, date(2026, 12, 25))
    by_heartbeat_band = {row["heartbeat_band"]: row for row in report["bands"]}
    assert by_heartbeat_band["never"]["charge_points"] == 1
    assert by_heartbeat_band["never"]["online"] == 1
    assert by_heartbeat_band["fresh"]["charge_points"] == 1
    assert by_heartbeat_band["fresh"]["online_permille"] == 1000
    assert by_heartbeat_band["stale"]["charge_points"] == 1
    assert by_heartbeat_band["dark"]["charge_points"] == 1
    assert by_heartbeat_band["dark"]["faulted"] == 1
    assert by_heartbeat_band["dark"]["share_permille"] == 250
    assert report["charge_points"] == 4
    assert report["dark_power_kw"] == 22
    assert report["never_commissioned"] == 1


def test_site_grid_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "load_event", site_id=rid(network["site"]),
         starts_at="2026-12-10T17:00:00Z", ends_at="2026-12-10T19:00:00Z",
         cap_kw=100, reason="emergency", status="completed")
    small = make(conn, "site", grid_capacity_kw=50, status="active")
    make(conn, "load_event", site_id=rid(small),
         starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T18:00:00Z",
         cap_kw=25, reason="peak_shaving", status="completed")
    report = cross_network.site_grid_load_events(conn, *DEC)
    by_grid_band = {row["grid_band"]: row for row in report["bands"]}
    assert by_grid_band["250_to_499"]["sites"] == 1
    assert by_grid_band["250_to_499"]["load_events"] == 1
    assert by_grid_band["250_to_499"]["capped_minutes"] == 120
    assert by_grid_band["250_to_499"]["emergency_events"] == 1
    assert by_grid_band["250_to_499"]["average_cap_milli_kw"] == 100_000
    assert by_grid_band["under_100"]["load_events"] == 1
    assert by_grid_band["under_100"]["emergency_permille"] == 0
    assert by_grid_band["500_plus"]["sites"] == 0
    assert report["load_events"] == 2
    assert report["capped_minutes"] == 180


def test_charge_point_power_maintenance(conn: sqlite3.Connection,
                                        network: dict[str, Record]) -> None:
    rapid_job = seeded_job(conn, rid(network["charge_point"]),
                           "Replace PSU", date(2026, 12, 10), "Ada", 10_000)
    faults.complete_maintenance(conn, rid(rapid_job), actor=ACTOR,
                                actual_cost_cents=12_000)
    slow = make(conn, "charge_point", site_id=rid(network["site"]),
                max_power_kw=50, status="online")
    seeded_job(conn, rid(slow), "Inspect cable", date(2026, 12, 12),
               "Ben", 5_000)
    report = cross_network.charge_point_power_maintenance(conn, *DEC)
    by_power_band = {row["power_band"]: row for row in report["bands"]}
    assert by_power_band["150_plus_kw"]["jobs"] == 1
    assert by_power_band["150_plus_kw"]["completed"] == 1
    assert by_power_band["150_plus_kw"]["estimated_cents"] == 10_000
    assert by_power_band["150_plus_kw"]["actual_cents"] == 12_000
    assert by_power_band["150_plus_kw"]["actual_of_estimate_permille"] == 1200
    assert by_power_band["50_to_149kw"]["jobs"] == 1
    assert by_power_band["50_to_149kw"]["completion_permille"] == 0
    assert by_power_band["under_22kw"]["jobs"] == 0
    assert report["jobs"] == 2
    assert report["actual_cents"] == 12_000
