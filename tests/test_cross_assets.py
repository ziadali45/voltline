"""Cross-asset reports: estate and fleet joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    expect_rows,
    fault_on,
    generated_invoice,
    make,
    nissan_leaf,
    reservation_on,
    scheduled_job,
    seeded_fault,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_assets, faults
from voltline.store import Record, rid


def test_site_grid_capacity_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    gridss_big = make(conn, "site", grid_capacity_kw=1200, city="Manchester", country_code="GB")
    gridss_point = make(
        conn, "charge_point", site_id=rid(gridss_big), vendor="ABB", max_power_kw=350
    )
    gridss_plug = make(
        conn,
        "connector",
        charge_point_id=rid(gridss_point),
        label="H1",
        standard="ccs",
        max_power_kw=350,
    )
    session_on(conn, network, day=14, end_meter=21_000_000, connector_id=rid(gridss_plug))
    gridss_small = make(conn, "site", grid_capacity_kw=150, city="York", country_code="GB")
    gridss_small_point = make(conn, "charge_point", site_id=rid(gridss_small), max_power_kw=22)
    make(
        conn,
        "connector",
        charge_point_id=rid(gridss_small_point),
        label="Y1",
        standard="type2",
        max_power_kw=22,
    )
    report = cross_assets.site_grid_capacity_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_band",
        {
            "200_to_499kw": {"sites": 1, "sessions": 1},
            "1000_plus_kw": {"sites": 1, "sessions": 1, "amount_cents": 950},
            "under_200kw": {"sites": 1, "sessions": 0},
            "500_to_999kw": {"sites": 0},
        },
        sessions=2,
        sites=3,
    )


def test_charge_point_power_band_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-PW1", "high", at(10, 9))
    pwflt_slow = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox", max_power_kw=22
    )
    seeded_fault(conn, rid(pwflt_slow), "E-PW2", "low", at(11, 9))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", max_power_kw=350)
    report = cross_assets.charge_point_power_band_faults(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "charge_points": 2,
                "faults": 1,
                "severe": 1,
                "faults_per_point_milli": 500,
            },
            "22_to_49kw": {"charge_points": 1, "faults": 1, "severe": 0},
            "under_22kw": {"charge_points": 0},
        },
        faults=2,
    )


def test_connector_standard_maintenance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    stdjob_fault = fault_on(
        conn,
        network,
        code="E-STD",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    stdjob_job = scheduled_job(
        conn, network, "Replace plug", estimated=6_000, technician="Ada", fault=stdjob_fault
    )
    faults.complete_maintenance(
        conn, rid(stdjob_job), actor=ACTOR, actual_cost_cents=7_500, moment=at(11, 13)
    )
    stdjob_plug = type2_plug(conn, network)
    fault_on(
        conn,
        network,
        connector_id=rid(stdjob_plug),
        code="E-T2J",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-12T09:00:00Z",
    )
    report = cross_assets.connector_standard_maintenance(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {
                "connectors": 1,
                "faults": 1,
                "severe_faults": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "actual_cents": 7500,
                "actual_vs_estimate_permille": 1250,
            },
            "type2": {"faults": 1, "jobs": 0},
            "chademo": {"connectors": 0},
        },
        jobs=1,
    )


def test_vehicle_make_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    tesla: Record,
) -> None:
    vehicle_for(
        conn,
        network,
        make="Tesla",
        model="Model Y",
        battery_capacity_kwh=75,
        max_charge_kw=170,
        connector_standard="ccs",
    )
    makecust_suspended = make(conn, "customer", status="suspended", email="leaf8@example.com")
    nissan_leaf(conn, makecust_suspended)
    report = cross_assets.vehicle_make_customers(conn)
    expect_rows(
        report,
        "makes",
        "make",
        {
            "Tesla": {
                "vehicles": 2,
                "customers": 1,
                "models": 2,
                "battery_kwh_total": 157,
                "active_customers": 1,
            },
            "Nissan": {"vehicles": 1, "suspended_customers": 1},
        },
        vehicles=3,
        battery_kwh_total=187,
    )


def test_customer_status_vehicles(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    tesla: Record,
) -> None:
    vehicle_for(
        conn,
        network,
        make="VW",
        model="ID.4",
        battery_capacity_kwh=55,
        max_charge_kw=110,
        connector_standard="ccs",
    )
    custveh_suspended = make(conn, "customer", status="suspended", email="held8@example.com")
    nissan_leaf(conn, custveh_suspended)
    make(conn, "customer", status="closed", email="gone8@example.com")
    report = cross_assets.customer_status_vehicles(conn)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"customers": 1, "vehicles": 2, "battery_kwh_total": 137, "makes": 2},
            "suspended": {"customers": 1, "vehicles": 1},
            "closed": {"customers": 1, "vehicles": 0},
        },
        vehicles=3,
        customers=3,
    )


def test_site_country_reservations(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    completed_booking: Record,
) -> None:
    ctryres_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    ctryres_point = make(conn, "charge_point", site_id=rid(ctryres_site), vendor="Siemens")
    ctryres_plug = make(
        conn,
        "connector",
        charge_point_id=rid(ctryres_point),
        label="B1",
        standard="type2",
        max_power_kw=22,
    )
    reservation_on(
        conn, network, day=12, hours=2, connector=ctryres_plug, status="no_show", hold_fee=300
    )
    report = cross_assets.site_country_reservations(conn, *DEC)
    expect_rows(
        report,
        "countries",
        "country_code",
        {
            "unknown": {"sites": 1, "reservations": 1, "completed": 1},
            "DE": {"sites": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
        },
        reservations=2,
        hold_fees_cents=800,
    )


def test_connector_standard_vehicle_supply(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vehicle_for(
        conn,
        network,
        make="Kia",
        model="EV6",
        battery_capacity_kwh=64,
        max_charge_kw=110,
        connector_standard="ccs",
    )
    svq_nacs_owner = make(conn, "customer", email="nacs9@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(svq_nacs_owner),
        make="Ford",
        model="Mach-E",
        battery_capacity_kwh=91,
        max_charge_kw=115,
        connector_standard="nacs",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="T9",
        standard="type2",
        max_power_kw=22,
        status="faulted",
    )
    report = cross_assets.connector_standard_vehicle_supply(conn)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {
                "connectors": 1,
                "sites": 1,
                "connector_kw": 150,
                "vehicles": 1,
                "owners": 1,
                "battery_kwh_total": 64,
                "vehicles_per_connector_milli": 1000,
                "available_permille": 1000,
                "connector_kw_per_vehicle_milli": 150_000,
            },
            "type2": {"connectors": 1, "vehicles": 0, "available_connectors": 0},
            "nacs": {
                "connectors": 0,
                "vehicles": 1,
                "battery_kwh_total": 91,
                "vehicle_charge_kw": 115,
            },
            "gbt": {"connectors": 0, "vehicles": 0},
        },
        connectors=2,
        vehicles=2,
        connector_kw=172,
    )


def test_charge_point_power_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    reservation_on(conn, network, day=13, hours=2, status="completed", hold_fee=450)
    pwr_slow = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Zaptec", max_power_kw=22
    )
    pwr_slow_plug = make(
        conn,
        "connector",
        charge_point_id=rid(pwr_slow),
        label="Z9",
        standard="type2",
        max_power_kw=22,
    )
    reservation_on(conn, network, day=14, connector=pwr_slow_plug, status="no_show", hold_fee=275)
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="Alpitronic", max_power_kw=350)
    report = cross_assets.charge_point_power_band_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "charge_points": 2,
                "connectors": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fees_cents": 450,
                "reservations_per_point_milli": 500,
                "completion_permille": 1000,
            },
            "22_to_49kw": {
                "charge_points": 1,
                "reservations": 1,
                "no_show": 1,
                "no_show_permille": 1000,
                "hold_fees_cents": 275,
            },
            "under_22kw": {"charge_points": 0, "reservations": 0},
        },
        charge_points=3,
        reservations=2,
        hold_fees_cents=725,
    )


def test_site_grid_band_maintenance_costs(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    gmt_job = scheduled_job(
        conn, network, "Swap contactor", day=12, estimated=6_300, technician="Ada"
    )
    faults.complete_maintenance(
        conn, rid(gmt_job), actor=ACTOR, actual_cost_cents=5_985, moment=at(13, 15)
    )
    gmt_big = make(conn, "site", grid_capacity_kw=1400, city="Leeds", country_code="GB")
    gmt_big_point = make(conn, "charge_point", site_id=rid(gmt_big), vendor="ABB", max_power_kw=350)
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(gmt_big_point),
        title="Inspect switchgear",
        scheduled_for="2026-12-18",
        technician="Marta",
        estimated_cost_cents=9_100,
    )
    report = cross_assets.site_grid_band_maintenance_costs(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_band",
        {
            "200_to_499kw": {
                "sites": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "estimated_cents": 6300,
                "actual_cents": 5985,
                "actual_vs_estimate_permille": 950,
                "technicians": 1,
            },
            "1000_plus_kw": {
                "sites": 1,
                "jobs": 1,
                "completed_jobs": 0,
                "estimated_cents": 9100,
                "actual_cents": 0,
                "fault_linked_jobs": 0,
            },
            "under_200kw": {"sites": 0, "jobs": 0},
        },
        sites=2,
        jobs=2,
        actual_cents=5985,
    )


def test_connector_status_fault_load(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(
        conn,
        network,
        code="E-CSF9",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-09T08:00:00Z",
    )
    csf_faulted = make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="F9",
        standard="type2",
        max_power_kw=22,
        status="faulted",
    )
    fault_on(
        conn,
        network,
        connector_id=rid(csf_faulted),
        code="E-CSF8",
        severity="low",
        status="resolved",
        source="inspection",
        reported_at="2026-12-15T08:00:00Z",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="O9",
        standard="chademo",
        max_power_kw=50,
        status="offline",
    )
    report = cross_assets.connector_status_fault_load(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "connector_status",
        {
            "available": {
                "connectors": 1,
                "faults": 1,
                "severe": 1,
                "open_faults": 1,
                "severe_permille": 1000,
                "faults_per_connector_milli": 1000,
            },
            "faulted": {
                "connectors": 1,
                "faults": 1,
                "severe": 0,
                "resolved_faults": 1,
                "open_permille": 0,
            },
            "offline": {"connectors": 1, "faults": 0},
            "charging": {"connectors": 0, "faults": 0},
        },
        connectors=3,
        faults=2,
        severe=1,
    )


def test_charge_point_power_band_invoiced_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    generated_invoice(conn, network)
    pin_slow = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox", max_power_kw=22
    )
    pin_slow_plug = make(
        conn,
        "connector",
        charge_point_id=rid(pin_slow),
        label="W9",
        standard="type2",
        max_power_kw=22,
    )
    session_on(conn, network, day=16, end_meter=6_000_000, connector_id=rid(pin_slow_plug))
    report = cross_assets.charge_point_power_band_invoiced_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "charge_points": 1,
                "sessions": 1,
                "invoiced_sessions": 1,
                "uninvoiced_sessions": 0,
                "invoices": 1,
                "amount_cents": 950,
                "invoiced_permille": 1000,
            },
            "22_to_49kw": {
                "charge_points": 1,
                "sessions": 1,
                "invoiced_sessions": 0,
                "uninvoiced_sessions": 1,
                "amount_cents": 275,
                "energy_mwh": 5_000_000,
            },
            "50_to_149kw": {"charge_points": 0, "sessions": 0},
        },
        sessions=2,
        invoiced_sessions=1,
        amount_cents=1225,
    )


def test_connector_cable_band_maintenance_costs(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cbm_long = make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="L12",
        standard="ccs",
        max_power_kw=150,
        cable_length_m=12,
    )
    cbm_fault = fault_on(
        conn,
        network,
        connector_id=rid(cbm_long),
        code="E-CBM9",
        severity="critical",
        status="open",
        source="operator",
        reported_at="2026-12-11T07:00:00Z",
    )
    cbm_job = scheduled_job(
        conn,
        network,
        "Replace long cable",
        day=12,
        estimated=8_400,
        technician="Iris",
        fault=cbm_fault,
    )
    faults.complete_maintenance(
        conn, rid(cbm_job), actor=ACTOR, actual_cost_cents=9_660, moment=at(12, 16)
    )
    scheduled_job(
        conn, network, "Retest cable", day=13, estimated=1_200, technician="Iris", fault=cbm_fault
    )
    cbm_short = make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="S3",
        standard="type2",
        max_power_kw=22,
        cable_length_m=3,
    )
    fault_on(
        conn,
        network,
        connector_id=rid(cbm_short),
        code="E-CBM8",
        severity="medium",
        status="open",
        source="customer",
        reported_at="2026-12-17T07:00:00Z",
    )
    report = cross_assets.connector_cable_band_maintenance_costs(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cable_band",
        {
            "10_plus_m": {
                "connectors": 1,
                "faults": 1,
                "severe_faults": 1,
                "jobs": 2,
                "completed_jobs": 1,
                "estimated_cents": 9600,
                "actual_cents": 9660,
                "jobs_per_fault_milli": 2000,
                "job_completion_permille": 500,
                "actual_vs_estimate_permille": 1006,
            },
            "under_5m": {"connectors": 1, "faults": 1, "jobs": 0, "actual_cents": 0},
            "unknown": {"connectors": 1, "faults": 0},
            "5_to_9m": {"connectors": 0, "faults": 0},
        },
        connectors=3,
        faults=2,
        jobs=2,
        actual_cents=9660,
    )
