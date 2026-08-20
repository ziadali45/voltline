"""Cross-energy reports: meter energy against estate. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    load_event_on,
    make,
    seeded_fault,
    session_on,
    start_session,
    type2_plug,
    vehicle_for,
)
from voltline.domain import charging, cross_energy
from voltline.store import Record, rid


def test_meter_power_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mpband_first = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(mpband_first),
        recorded_at="2026-12-10T10:15:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=60_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(mpband_first),
        recorded_at="2026-12-10T10:45:00Z",
        meter_mwh=16_000_000,
        power_kw_milli=45_000,
    )
    mpband_second = completed_session(conn, network, day=11)
    make(
        conn,
        "meter_reading",
        session_id=rid(mpband_second),
        recorded_at="2026-12-11T10:30:00Z",
        meter_mwh=5_000_000,
    )
    report = cross_energy.meter_power_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "50_plus_kw": {"readings": 1, "sessions": 1, "max_power_kw_milli": 60000},
            "22_to_49kw": {"readings": 1, "average_power_kw_milli": 45000},
            "unknown": {"readings": 1},
            "under_7kw": {"readings": 0},
        },
        readings=3,
    )


def test_session_duration_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    durmeter_long = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(durmeter_long),
        recorded_at="2026-12-10T10:20:00Z",
        meter_mwh=8_000_000,
        power_kw_milli=55_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(durmeter_long),
        recorded_at="2026-12-10T10:50:00Z",
        meter_mwh=18_000_000,
        power_kw_milli=40_000,
    )
    durmeter_short = start_session(conn, network, started_at=at(12, 10))
    charging.stop_session(
        conn, rid(durmeter_short), actor=ACTOR, end_meter_mwh=6_000_000, ended_at=at(12, 10, 20)
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(durmeter_short),
        recorded_at="2026-12-12T10:10:00Z",
        meter_mwh=3_500_000,
        power_kw_milli=30_000,
    )
    report = cross_energy.session_duration_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "duration_band",
        {
            "60_to_119m": {
                "sessions": 1,
                "readings": 2,
                "readings_per_session_milli": 2000,
                "max_power_kw_milli": 55000,
            },
            "under_30m": {"sessions": 1, "readings": 1},
            "120_plus_m": {"sessions": 0},
        },
        sessions=2,
        readings=3,
    )


def test_connector_power_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cpmeter_rapid = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(cpmeter_rapid),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=60_000,
    )
    cpmeter_slow_plug = type2_plug(conn, network)
    cpmeter_slow = session_on(conn, network, day=13, connector_id=rid(cpmeter_slow_plug))
    make(
        conn,
        "meter_reading",
        session_id=rid(cpmeter_slow),
        recorded_at="2026-12-13T10:30:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=20_000,
    )
    report = cross_energy.connector_power_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "connectors": 1,
                "sessions": 1,
                "readings": 1,
                "average_power_kw_milli": 60000,
            },
            "22_to_49kw": {"connectors": 1, "readings": 1, "max_power_kw_milli": 20000},
            "under_22kw": {"connectors": 0},
        },
        sessions=2,
        readings=2,
    )


def test_site_country_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-CTRY", "high", at(10, 9))
    ctryflt_site = make(conn, "site", country_code="DE", timezone="Europe/Berlin")
    ctryflt_point = make(conn, "charge_point", site_id=rid(ctryflt_site), vendor="Siemens")
    seeded_fault(conn, rid(ctryflt_point), "E-DE", "low", at(11, 9))
    make(conn, "site", country_code="FR", timezone="Europe/Paris")
    report = cross_energy.site_country_faults(conn, *DEC)
    expect_rows(
        report,
        "countries",
        "country_code",
        {
            "unknown": {"sites": 1, "faults": 1, "severe": 1, "open_faults": 1},
            "DE": {"sites": 1, "faults": 1, "severe": 0},
            "FR": {"sites": 1, "faults": 0},
        },
        faults=2,
    )


def test_charge_point_age_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-AGE", "high", at(10, 7))
    ageflt_old = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", installed_on="2020-01-15"
    )
    seeded_fault(conn, rid(ageflt_old), "E-OLD", "low", at(11, 7))
    make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Siemens",
        installed_on="2026-06-01",
    )
    report = cross_energy.charge_point_age_band_faults(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "age_band",
        {
            "unknown": {"charge_points": 1, "faults": 1, "severe": 1},
            "over_3y": {"charge_points": 1, "faults": 1, "severe": 0},
            "under_1y": {"charge_points": 1, "faults": 0},
            "1_to_3y": {"charge_points": 0},
        },
        faults=2,
    )


def test_vehicle_battery_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    battmeter_plain = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(battmeter_plain),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=50_000,
    )
    battmeter_car = vehicle_for(conn, network, battery_capacity_kwh=82, connector_standard="ccs")
    battmeter_session = session_on(
        conn, network, day=14, end_meter=21_000_000, vehicle_id=rid(battmeter_car)
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(battmeter_session),
        recorded_at="2026-12-14T10:20:00Z",
        meter_mwh=8_000_000,
        power_kw_milli=70_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(battmeter_session),
        recorded_at="2026-12-14T10:50:00Z",
        meter_mwh=18_000_000,
        power_kw_milli=65_000,
    )
    report = cross_energy.vehicle_battery_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "battery_band",
        {
            "no_vehicle": {"sessions": 1, "readings": 1},
            "70_plus_kwh": {
                "sessions": 1,
                "readings": 2,
                "readings_per_session_milli": 2000,
                "max_power_kw_milli": 70000,
            },
            "under_40kwh": {"sessions": 0},
        },
        sessions=2,
        readings=3,
    )


def test_site_grid_capacity_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    gridmeter_mid = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(gridmeter_mid),
        recorded_at="2026-12-10T10:15:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=60_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(gridmeter_mid),
        recorded_at="2026-12-10T10:45:00Z",
        meter_mwh=16_000_000,
    )
    gridmeter_site = make(conn, "site", grid_capacity_kw=1200)
    gridmeter_point = make(conn, "charge_point", site_id=rid(gridmeter_site))
    gridmeter_plug = make(conn, "connector", charge_point_id=rid(gridmeter_point))
    gridmeter_big = session_on(conn, network, day=12, connector_id=rid(gridmeter_plug))
    make(
        conn,
        "meter_reading",
        session_id=rid(gridmeter_big),
        recorded_at="2026-12-12T10:30:00Z",
        meter_mwh=9_000_000,
        power_kw_milli=30_000,
    )
    report = cross_energy.site_grid_capacity_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_band",
        {
            "200_to_499kw": {
                "sites": 1,
                "sessions": 1,
                "readings": 2,
                "readings_with_power": 1,
                "readings_per_session_milli": 2000,
                "powered_reading_permille": 500,
                "sessions_per_site_milli": 1000,
                "max_power_kw_milli": 60000,
            },
            "1000_plus_kw": {
                "sites": 1,
                "sessions": 1,
                "readings": 1,
                "powered_reading_permille": 1000,
            },
            "under_200kw": {"sites": 0, "readings": 0},
        },
        sites=2,
        sessions=2,
        readings=3,
    )


def test_charge_point_vendor_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vendmeter_plain = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(vendmeter_plain),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=50_000,
    )
    vendmeter_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    vendmeter_plug = make(conn, "connector", charge_point_id=rid(vendmeter_point))
    vendmeter_session = session_on(conn, network, day=13, connector_id=rid(vendmeter_plug))
    make(
        conn,
        "meter_reading",
        session_id=rid(vendmeter_session),
        recorded_at="2026-12-13T10:20:00Z",
        meter_mwh=7_000_000,
        power_kw_milli=40_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(vendmeter_session),
        recorded_at="2026-12-13T10:50:00Z",
        meter_mwh=17_000_000,
        power_kw_milli=60_000,
    )
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens")
    report = cross_energy.charge_point_vendor_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "ABB": {
                "charge_points": 1,
                "sessions": 1,
                "readings": 2,
                "average_power_kw_milli": 50000,
                "reading_share_permille": 667,
                "readings_per_session_milli": 2000,
            },
            "unknown": {"charge_points": 1, "readings": 1, "average_power_kw_milli": 50000},
            "Siemens": {"charge_points": 1, "sessions": 0, "readings": 0},
        },
        charge_points=3,
        sessions=2,
        readings=3,
    )


def test_vehicle_max_charge_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    chargemeter_plain = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(chargemeter_plain),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=45_000,
    )
    chargemeter_slow_car = vehicle_for(conn, network, max_charge_kw=40)
    chargemeter_slow = session_on(conn, network, day=14, vehicle_id=rid(chargemeter_slow_car))
    make(
        conn,
        "meter_reading",
        session_id=rid(chargemeter_slow),
        recorded_at="2026-12-14T10:20:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=35_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(chargemeter_slow),
        recorded_at="2026-12-14T10:50:00Z",
        meter_mwh=9_000_000,
        power_kw_milli=38_000,
    )
    chargemeter_fast_car = vehicle_for(conn, network, max_charge_kw=200)
    chargemeter_fast = session_on(conn, network, day=15, vehicle_id=rid(chargemeter_fast_car))
    make(
        conn,
        "meter_reading",
        session_id=rid(chargemeter_fast),
        recorded_at="2026-12-15T10:30:00Z",
        meter_mwh=12_000_000,
    )
    report = cross_energy.vehicle_max_charge_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "charge_band",
        {
            "under_50kw": {
                "sessions": 1,
                "readings": 2,
                "vehicles": 1,
                "max_power_kw_milli": 38000,
                "readings_per_session_milli": 2000,
                "powered_reading_permille": 1000,
            },
            "150_plus_kw": {
                "sessions": 1,
                "readings": 1,
                "readings_with_power": 0,
                "powered_reading_permille": 0,
            },
            "no_vehicle": {"sessions": 1, "readings": 1, "vehicles": 0},
            "50_to_149kw": {"sessions": 0},
            "unknown_limit": {"sessions": 0},
        },
        sessions=3,
        readings=4,
        vehicles=2,
    )


def test_roaming_partner_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    roammeter_alpha = make(conn, "roaming_partner", code="ROAM-ALPHA")
    roammeter_first = completed_session(
        conn, network, day=10, partner=roammeter_alpha, external_id="EXT-ALPHA"
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(roammeter_first),
        recorded_at="2026-12-10T10:20:00Z",
        meter_mwh=8_000_000,
        power_kw_milli=55_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(roammeter_first),
        recorded_at="2026-12-10T10:50:00Z",
        meter_mwh=18_000_000,
    )
    roammeter_beta = make(conn, "roaming_partner", code="ROAM-BETA")
    roammeter_second = completed_session(
        conn, network, day=11, partner=roammeter_beta, external_id="EXT-BETA"
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(roammeter_second),
        recorded_at="2026-12-11T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=70_000,
    )
    make(conn, "roaming_partner", code="ROAM-IDLE")
    report = cross_energy.roaming_partner_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "partner_codes",
        "partner_code",
        {
            "ROAM-ALPHA": {
                "partners": 1,
                "sessions": 1,
                "readings": 2,
                "readings_with_power": 1,
                "sessions_per_partner_milli": 1000,
                "readings_per_session_milli": 2000,
                "powered_reading_permille": 500,
                "max_power_kw_milli": 55000,
            },
            "ROAM-BETA": {"sessions": 1, "readings": 1, "max_power_kw_milli": 70000},
            "ROAM-IDLE": {"partners": 1, "sessions": 0, "readings": 0},
        },
        partners=3,
        sessions=2,
        readings=3,
    )


def test_load_event_reason_meter_power(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-10T17:00:00Z",
        ends_at="2026-12-10T19:00:00Z",
        reason="peak_shaving",
        status="completed",
    )
    loadmeter_capped = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(loadmeter_capped),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
        power_kw_milli=90_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(loadmeter_capped),
        recorded_at="2026-12-10T17:30:00Z",
        meter_mwh=13_000_000,
        power_kw_milli=25_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(loadmeter_capped),
        recorded_at="2026-12-10T18:30:00Z",
        meter_mwh=15_000_000,
        power_kw_milli=15_000,
    )
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T19:00:00Z",
        reason="maintenance",
        status="completed",
    )
    loadmeter_maintained = completed_session(conn, network, day=11)
    make(
        conn,
        "meter_reading",
        session_id=rid(loadmeter_maintained),
        recorded_at="2026-12-11T17:45:00Z",
        meter_mwh=12_000_000,
        power_kw_milli=10_000,
    )
    report = cross_energy.load_event_reason_meter_power(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "peak_shaving": {
                "events": 1,
                "sites": 1,
                "sessions": 1,
                "readings": 2,
                "readings_with_power": 2,
                "max_power_kw_milli": 25000,
                "min_power_kw_milli": 15000,
                "power_range_kw_milli": 10000,
                "readings_per_event_milli": 2000,
                "powered_reading_permille": 1000,
            },
            "maintenance": {
                "events": 1,
                "readings": 1,
                "max_power_kw_milli": 10000,
                "power_range_kw_milli": 0,
            },
            "emergency": {"events": 0, "readings": 0},
        },
        events=2,
        readings=3,
    )


def test_customer_credit_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    creditmeter_rich = completed_session(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(creditmeter_rich),
        recorded_at="2026-12-10T10:20:00Z",
        meter_mwh=8_000_000,
        power_kw_milli=65_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(creditmeter_rich),
        recorded_at="2026-12-10T10:50:00Z",
        meter_mwh=18_000_000,
        power_kw_milli=60_000,
    )
    creditmeter_zero = make(conn, "customer", credit_limit_cents=0)
    creditmeter_session = session_on(conn, network, day=12, customer_id=rid(creditmeter_zero))
    make(
        conn,
        "meter_reading",
        session_id=rid(creditmeter_session),
        recorded_at="2026-12-12T10:30:00Z",
        meter_mwh=9_000_000,
    )
    make(conn, "customer", credit_limit_cents=10_000)
    report = cross_energy.customer_credit_band_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {
                "customers": 1,
                "sessions": 1,
                "readings": 2,
                "readings_per_customer_milli": 2000,
                "powered_reading_permille": 1000,
                "session_share_permille": 500,
                "max_power_kw_milli": 65000,
            },
            "zero": {
                "customers": 1,
                "sessions": 1,
                "readings": 1,
                "readings_with_power": 0,
                "readings_per_customer_milli": 1000,
            },
            "50_to_199": {"customers": 1, "sessions": 0, "readings": 0},
            "under_50": {"customers": 0},
        },
        customers=3,
        sessions=2,
        readings=3,
    )
