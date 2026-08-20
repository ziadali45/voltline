"""Cross-hardware reports: chargers, plugs and vehicles. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    at,
    connector_on,
    expect_rows,
    fault_on,
    job_on,
    make,
    nissan_leaf,
    reservation_on,
    seeded_fault,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_hardware
from voltline.store import Record, rid


def test_charge_point_vendor_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-VF1", "high", at(10, 9))
    vendflt_siemens = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens", model="Sicharge D"
    )
    seeded_fault(conn, rid(vendflt_siemens), "E-VF2", "low", at(11, 9))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_hardware.charge_point_vendor_faults(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "unknown_vendor": {"charge_points": 1, "faults": 1, "severe": 1},
            "Siemens": {"charge_points": 1, "faults": 1, "severe": 0},
            "ABB": {"charge_points": 1, "faults": 0},
        },
        faults=2,
    )


def test_connector_cable_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(
        conn,
        network,
        code="E-CF1",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    cabflt_long = connector_on(conn, network, label="L12", standard="ccs", cable_length_m=12)
    fault_on(
        conn,
        network,
        connector_id=rid(cabflt_long),
        code="E-CF2",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-11T09:00:00Z",
    )
    connector_on(conn, network, label="S3", standard="type2", cable_length_m=3)
    report = cross_hardware.connector_cable_band_faults(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cable_band",
        {
            "unknown": {"connectors": 1, "faults": 1, "severe": 1},
            "10_plus_m": {"connectors": 1, "faults": 1, "severe": 0},
            "under_5m": {"connectors": 1, "faults": 0},
            "5_to_9m": {"connectors": 0},
        },
        faults=2,
    )


def test_site_timezone_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-TZ1", "high", at(10, 9))
    tzflt_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    tzflt_point = make(conn, "charge_point", site_id=rid(tzflt_site), vendor="Siemens")
    seeded_fault(conn, rid(tzflt_point), "E-TZ2", "low", at(11, 9))
    tzflt_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(tzflt_paris), vendor="ABB")
    report = cross_hardware.site_timezone_faults(conn, *DEC)
    expect_rows(
        report,
        "timezones",
        "timezone",
        {
            "UTC": {"sites": 1, "faults": 1, "severe": 1},
            "Europe/Berlin": {"sites": 1, "faults": 1, "severe": 0},
            "Europe/Paris": {"sites": 1, "faults": 0},
        },
        faults=2,
    )


def test_vehicle_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record], tesla: Record
) -> None:
    vehicle_for(
        conn,
        network,
        make="Renault",
        model="Zoe",
        battery_capacity_kwh=52,
        max_charge_kw=50,
        connector_standard="type2",
    )
    vehstd2_suspended = make(conn, "customer", status="suspended", email="leaf10@example.com")
    nissan_leaf(conn, vehstd2_suspended)
    report = cross_hardware.vehicle_connector_standard_customers(conn)
    expect_rows(
        report,
        "standards",
        "connector_standard",
        {
            "ccs": {"vehicles": 1, "battery_kwh_total": 82, "active_customers": 1},
            "type2": {"vehicles": 1, "battery_kwh_total": 52},
            "chademo": {"vehicles": 1, "suspended_customers": 1},
            "nacs": {"vehicles": 0},
        },
        vehicles=3,
    )


def test_charge_point_status_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    cpstat_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", max_power_kw=150
    )
    cpstat_plug = make(
        conn,
        "connector",
        charge_point_id=rid(cpstat_point),
        label="F1",
        standard="ccs",
        max_power_kw=150,
    )
    session_on(conn, network, day=13, end_meter=21_000_000, connector_id=rid(cpstat_plug))
    # Sold while online, faulted afterwards.
    conn.execute("UPDATE charge_points SET status = 'faulted' WHERE id = ?", (rid(cpstat_point),))
    cpstat_offline = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Wallbox",
        max_power_kw=22,
        status="offline",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(cpstat_offline),
        label="O1",
        standard="type2",
        max_power_kw=22,
    )
    report = cross_hardware.charge_point_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "charge_point_status",
        {
            "online": {"charge_points": 1, "sessions": 1},
            "faulted": {"charge_points": 1, "sessions": 1, "amount_cents": 950},
            "offline": {"charge_points": 1, "sessions": 0},
            "maintenance": {"charge_points": 0},
        },
        sessions=2,
    )


def test_connector_standard_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    stdcust_plug = type2_plug(conn, network)
    stdcust_driver = make(conn, "customer", email="zoe10@example.com")
    session_on(
        conn, network, day=14, connector_id=rid(stdcust_plug), customer_id=rid(stdcust_driver)
    )
    connector_on(conn, network, label="CH1", standard="chademo", max_power_kw=50)
    report = cross_hardware.connector_standard_customers(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {"connectors": 1, "sessions": 1, "customers": 1, "amount_cents": 950},
            "type2": {"connectors": 1, "sessions": 1, "customers": 1, "energy_mwh": 10000000},
            "chademo": {"connectors": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_charge_point_vendor_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    reservation_on(conn, network, day=10, hours=2, status="booked", hold_fee=300)
    vendres_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens", model="Sicharge D"
    )
    vendres_plug = make(
        conn,
        "connector",
        charge_point_id=rid(vendres_point),
        label="V1",
        standard="ccs",
        max_power_kw=300,
    )
    reservation_on(conn, network, day=11, connector=vendres_plug, status="completed", hold_fee=450)
    vendres_driver = make(conn, "customer", email="vendres@example.com")
    reservation_on(
        conn,
        network,
        day=12,
        hours=3,
        connector=vendres_plug,
        customer=vendres_driver,
        status="no_show",
        hold_fee=250,
    )
    vendres_idle = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360"
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(vendres_idle),
        label="V2",
        standard="ccs",
        max_power_kw=360,
    )
    report = cross_hardware.charge_point_vendor_reservations(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "unknown_vendor": {
                "charge_points": 1,
                "reservations": 1,
                "booked": 1,
                "hold_fees_cents": 300,
                "held_minutes": 120,
                "customers": 1,
            },
            "Siemens": {
                "reservations": 2,
                "completed": 1,
                "no_show": 1,
                "hold_fees_cents": 700,
                "held_minutes": 240,
                "customers": 2,
                "no_show_permille": 500,
                "completion_permille": 500,
                "reservations_per_point_milli": 2000,
            },
            "ABB": {"charge_points": 1, "reservations": 0},
        },
        reservations=3,
        hold_fees_cents=1000,
    )


def test_charge_point_firmware_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session_on(conn, network, day=10)
    fw_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Wallbox",
        firmware_version="2.4.1",
        max_power_kw=22,
    )
    fw_plug = make(
        conn,
        "connector",
        charge_point_id=rid(fw_point),
        label="W1",
        standard="type2",
        max_power_kw=22,
    )
    session_on(conn, network, day=11, connector_id=rid(fw_plug))
    fw_faulted = session_on(conn, network, day=12, connector_id=rid(fw_plug))
    # Sold on the new release, then the session faulted out.
    conn.execute("UPDATE sessions SET status = 'faulted' WHERE id = ?", (rid(fw_faulted),))
    fw_unknown = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", firmware_version=None
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(fw_unknown),
        label="W2",
        standard="ccs",
        max_power_kw=50,
    )
    report = cross_hardware.charge_point_firmware_sessions(conn, *DEC)
    expect_rows(
        report,
        "firmwares",
        "firmware_version",
        {
            "1.0.0": {
                "charge_points": 1,
                "sessions_started": 1,
                "completed_sessions": 1,
                "faulted_sessions": 0,
                "amount_cents": 500,
                "completion_permille": 1000,
            },
            "2.4.1": {
                "sessions_started": 2,
                "completed_sessions": 1,
                "faulted_sessions": 1,
                "energy_mwh": 10000000,
                "amount_cents": 500,
                "completion_permille": 500,
                "faulted_permille": 500,
                "starts_per_point_milli": 2000,
            },
            "unknown_firmware": {"charge_points": 1, "sessions_started": 0},
        },
        sessions_started=3,
        faulted_sessions=1,
    )


def test_connector_status_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sampled = session_on(conn, network, day=10)
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-10T10:15:00Z",
        meter_mwh=3_500_000,
        power_kw_milli=40_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=80_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-10T10:45:00Z",
        meter_mwh=8_500_000,
    )
    thin_plug = connector_on(conn, network, label="M9", standard="type2", max_power_kw=22)
    thin_session = session_on(conn, network, day=11, connector_id=rid(thin_plug))
    make(
        conn,
        "meter_reading",
        session_id=rid(thin_session),
        recorded_at="2026-12-11T10:20:00Z",
        meter_mwh=4_250_000,
        power_kw_milli=25_000,
    )
    # Sampled while available, faulted afterwards.
    conn.execute("UPDATE connectors SET status = 'faulted' WHERE id = ?", (rid(thin_plug),))
    connector_on(conn, network, label="M10", standard="chademo", max_power_kw=50, status="offline")
    report = cross_hardware.connector_status_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "connector_status",
        {
            "available": {
                "connectors": 1,
                "meter_samples": 3,
                "sampled_sessions": 1,
                "powered_samples": 2,
                "peak_power_kw_milli": 80_000,
                "average_power_kw_milli": 60_000,
                "powered_permille": 667,
                "samples_per_session_milli": 3000,
            },
            "faulted": {
                "connectors": 1,
                "meter_samples": 1,
                "peak_power_kw_milli": 25_000,
                "powered_permille": 1000,
            },
            "offline": {"connectors": 1, "meter_samples": 0},
            "reserved": {"connectors": 0, "meter_samples": 0},
        },
        meter_samples=4,
        sampled_sessions=2,
    )


def test_site_timezone_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    job_on(
        conn,
        network,
        title="Torque check",
        scheduled_for="2026-12-15",
        technician="Marta",
        estimated_cost_cents=12_345,
    )
    tzjob_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    tzjob_point = make(conn, "charge_point", site_id=rid(tzjob_site), vendor="Siemens")
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(tzjob_point),
        title="Fan swap",
        scheduled_for="2026-12-16",
        status="completed",
        technician="Jonas",
        estimated_cost_cents=20_000,
    )
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(tzjob_point),
        title="Cable test",
        scheduled_for="2026-12-17",
        status="in_progress",
        technician="Jonas",
        estimated_cost_cents=7_500,
    )
    tzjob_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(tzjob_paris), vendor="ABB")
    report = cross_hardware.site_timezone_maintenance(conn, *DEC)
    expect_rows(
        report,
        "timezones",
        "timezone",
        {
            "UTC": {
                "sites": 1,
                "jobs": 1,
                "scheduled_jobs": 1,
                "estimated_cents": 12_345,
                "technicians": 1,
                "completed_permille": 0,
            },
            "Europe/Berlin": {
                "jobs": 2,
                "completed_jobs": 1,
                "in_progress_jobs": 1,
                "estimated_cents": 27_500,
                "technicians": 1,
                "completed_permille": 500,
                "average_estimate_milli_cents": 13_750_000,
            },
            "Europe/Paris": {"sites": 1, "jobs": 0},
        },
        jobs=3,
        estimated_cents=39_845,
    )


def test_charge_point_install_year_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session_on(conn, network, day=10, idle_minutes=6)
    cohort_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="ABB",
        installed_on="2023-05-17",
        max_power_kw=50,
    )
    cohort_plug = make(
        conn,
        "connector",
        charge_point_id=rid(cohort_point),
        label="Y1",
        standard="ccs",
        max_power_kw=50,
    )
    session_on(
        conn, network, day=11, end_meter=16_000_000, idle_minutes=9, connector_id=rid(cohort_plug)
    )
    cohort_new = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Wallbox",
        installed_on="2025-02-03",
        max_power_kw=22,
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(cohort_new),
        label="Y2",
        standard="type2",
        max_power_kw=22,
    )
    report = cross_hardware.charge_point_install_year_sessions(conn, *DEC)
    expect_rows(
        report,
        "install_years",
        "install_year",
        {
            "unknown_year": {
                "charge_points": 1,
                "sessions": 1,
                "amount_cents": 500,
                "idle_minutes": 6,
                "session_share_permille": 500,
            },
            "2023": {
                "sessions": 1,
                "energy_mwh": 15000000,
                "amount_cents": 725,
                "idle_per_session_milli_minutes": 9000,
                "vendors": 1,
            },
            "2025": {"charge_points": 1, "sessions": 0},
        },
        sessions=2,
        amount_cents=1225,
    )


def test_connector_power_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(
        conn,
        network,
        code="E-PW150",
        severity="high",
        status="open",
        reported_at="2026-12-10T09:00:00Z",
    )
    pw_mid = connector_on(conn, network, label="P50", standard="ccs", max_power_kw=50)
    fault_on(
        conn,
        network,
        connector_id=rid(pw_mid),
        code="E-PW50",
        severity="medium",
        status="resolved",
        reported_at="2026-12-11T09:00:00Z",
    )
    pw_slow = connector_on(conn, network, label="P22", standard="type2", max_power_kw=22)
    fault_on(
        conn,
        network,
        connector_id=rid(pw_slow),
        code="E-PW22",
        severity="low",
        status="open",
        reported_at="2026-12-12T09:00:00Z",
    )
    connector_on(conn, network, label="P7", standard="type2", max_power_kw=7)
    report = cross_hardware.connector_power_band_faults(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "connectors": 1,
                "faults": 1,
                "severe": 1,
                "open_faults": 1,
                "severe_permille": 1000,
            },
            "50_to_149kw": {
                "connectors": 1,
                "faults": 1,
                "severe": 0,
                "resolved_faults": 1,
                "open_permille": 0,
            },
            "22_to_49kw": {"connectors": 1, "faults": 1, "fault_codes": 1},
            "under_22kw": {"connectors": 1, "faults": 0},
        },
        faults=3,
        severe=1,
    )
