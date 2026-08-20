"""Cross-site reports: estate attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    at,
    connector_on,
    expect_rows,
    make,
    reservation_on,
    seeded_fault,
    seeded_job,
    start_session,
)
from voltline.domain import charging, cross_sites, faults, loadmgmt
from voltline.store import Record, rid


def test_site_timezone_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    sitzone_site = make(conn, "site", timezone="Europe/Berlin")
    sitzone_point = make(conn, "charge_point", site_id=rid(sitzone_site))
    sitzone_plug = make(
        conn, "connector", charge_point_id=rid(sitzone_point), label="B1", standard="type2"
    )
    sitzone_session = start_session(
        conn, network, connector_id=rid(sitzone_plug), started_at=at(12, 10)
    )
    charging.stop_session(
        conn, rid(sitzone_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(12, 11)
    )
    report = cross_sites.site_timezone_sessions(conn, *DEC)
    expect_rows(
        report,
        "timezones",
        "timezone",
        {
            "UTC": {"sites": 1, "sessions": 1},
            "Europe/Berlin": {
                "sites": 1,
                "sessions": 1,
                "amount_cents": 950,
                "session_share_permille": 500,
            },
        },
        sessions=2,
        sites=2,
    )


def test_charge_point_vendor_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    vendss_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens", model="Sicharge"
    )
    vendss_plug = make(
        conn, "connector", charge_point_id=rid(vendss_point), label="S1", standard="ccs"
    )
    vendss_session = start_session(
        conn, network, connector_id=rid(vendss_plug), started_at=at(13, 10)
    )
    charging.stop_session(
        conn, rid(vendss_session), actor=ACTOR, end_meter_mwh=11_000_000, ended_at=at(13, 11)
    )
    report = cross_sites.charge_point_vendor_sessions(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "unknown_vendor": {"sessions": 1, "amount_cents": 950},
            "Siemens": {
                "charge_points": 1,
                "sessions": 1,
                "energy_mwh": 10000000,
                "amount_cents": 500,
            },
        },
        sessions=2,
        amount_cents=1450,
    )


def test_connector_cable_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    cabss_long = connector_on(conn, network, label="L12", standard="ccs", cable_length_m=12)
    cabss_session = start_session(
        conn, network, connector_id=rid(cabss_long), started_at=at(14, 10)
    )
    charging.stop_session(
        conn, rid(cabss_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(14, 11)
    )
    connector_on(conn, network, label="S3", standard="type2", cable_length_m=3)
    report = cross_sites.connector_cable_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cable_band",
        {
            "unknown": {"connectors": 1, "sessions": 1},
            "10_plus_m": {"connectors": 1, "sessions": 1},
            "under_5m": {"connectors": 1, "sessions": 0},
            "5_to_9m": {"connectors": 0},
        },
        sessions=2,
        connectors=3,
    )


def test_site_grid_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-GRID", "high", at(10, 9))
    gridflt_site = make(conn, "site", grid_capacity_kw=1200)
    gridflt_point = make(conn, "charge_point", site_id=rid(gridflt_site))
    gridflt_fault = seeded_fault(conn, rid(gridflt_point), "E-BIG", "critical", at(11, 9))
    faults.resolve_fault(conn, rid(gridflt_fault), actor=ACTOR, moment=at(12, 9))
    report = cross_sites.site_grid_band_faults(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_band",
        {
            "200_to_499kw": {"sites": 1, "faults": 1, "severe": 1, "open_faults": 1},
            "1000_plus_kw": {"sites": 1, "faults": 1, "critical": 1, "resolved_faults": 1},
            "under_200kw": {"sites": 0},
        },
        faults=2,
    )


def test_charge_point_firmware_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-FW1", "high", at(10, 8))
    fwflt_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Siemens",
        firmware_version="2.1.0",
    )
    seeded_fault(conn, rid(fwflt_point), "E-FW2", "low", at(11, 8))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", firmware_version="2.1.0")
    report = cross_sites.charge_point_firmware_faults(conn, *DEC)
    expect_rows(
        report,
        "versions",
        "firmware_version",
        {
            "1.0.0": {"charge_points": 1, "faults": 1, "severe": 1, "faults_per_point_milli": 1000},
            "2.1.0": {"charge_points": 2, "faults": 1, "severe": 0, "faults_per_point_milli": 500},
        },
        faults=2,
        charge_points=3,
    )


def test_connector_status_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    cnres_faulted = make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="F1",
        standard="ccs",
        status="faulted",
    )
    reservation_on(
        conn,
        network,
        day=12,
        hours=0,
        minutes=30,
        connector=cnres_faulted,
        status="no_show",
        hold_fee=300,
    )
    report = cross_sites.connector_status_reservations(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "connector_status",
        {
            "available": {
                "connectors": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fees_cents": 500,
            },
            "faulted": {"connectors": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
            "charging": {"connectors": 0},
        },
        reservations=2,
        hold_fees_cents=800,
    )


def test_site_city_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reservation_on(conn, network, day=9, status="completed", hold_fee=410)
    ctyres_site = make(conn, "site", city="Gdansk", country_code="PL")
    ctyres_point = make(conn, "charge_point", site_id=rid(ctyres_site))
    ctyres_plug = make(
        conn, "connector", charge_point_id=rid(ctyres_point), label="G7", standard="nacs"
    )
    ctyres_guest = make(conn, "customer", name="Ola Krajewska", email="ola.krajewska@example.com")
    reservation_on(conn, network, day=16, connector=ctyres_plug, status="no_show", hold_fee=275)
    reservation_on(
        conn,
        network,
        day=17,
        customer=ctyres_guest,
        connector=ctyres_plug,
        status="booked",
        hold_fee=125,
    )
    report = cross_sites.site_city_reservations(conn, *DEC)
    expect_rows(
        report,
        "cities",
        "city",
        {
            "Gdansk": {
                "sites": 1,
                "charge_points": 1,
                "connectors": 1,
                "reservations": 2,
                "booked": 1,
                "no_show": 1,
                "completed": 0,
                "hold_fees_cents": 400,
                "customers": 2,
                "no_show_permille": 500,
                "completion_permille": 0,
                "city_reservations_per_site_milli": 2000,
            },
            "unknown_city": {
                "sites": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fees_cents": 410,
                "completion_permille": 1000,
            },
        },
        sites=2,
        reservations=3,
        hold_fees_cents=810,
    )


def test_charge_point_vendor_maintenance(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    vmnjob_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Heliox", model="HX-180"
    )
    vmnjob_done = seeded_job(
        conn, rid(vmnjob_point), "Swap HX contactor", date(2026, 12, 8), "Marta Voss", 9_000
    )
    faults.complete_maintenance(
        conn, rid(vmnjob_done), actor=ACTOR, actual_cost_cents=10_800, moment=at(9, 15)
    )
    seeded_job(conn, rid(vmnjob_point), "HX fan inspection", date(2026, 12, 18), "Ilya Ren", 3_000)
    vmnjob_dropped = seeded_job(
        conn,
        rid(network["charge_point"]),
        "Unbranded latch check",
        date(2026, 12, 6),
        "Noor Haddad",
        5_000,
    )
    faults.cancel_maintenance(conn, rid(vmnjob_dropped), actor=ACTOR)
    report = cross_sites.charge_point_vendor_maintenance(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "Heliox": {
                "charge_points": 1,
                "sites": 1,
                "models": 1,
                "jobs": 2,
                "completed_jobs": 1,
                "scheduled_jobs": 1,
                "cancelled_jobs": 0,
                "estimated_cents": 12_000,
                "actual_cents": 10_800,
                "technicians": 2,
                "vendor_jobs_per_point_milli": 2000,
                "vendor_job_completion_permille": 500,
                "vendor_actual_of_estimate_permille": 900,
            },
            "unknown_vendor": {
                "charge_points": 1,
                "models": 0,
                "jobs": 1,
                "cancelled_jobs": 1,
                "estimated_cents": 5_000,
                "actual_cents": 0,
                "technicians": 1,
            },
        },
        charge_points=2,
        jobs=3,
        estimated_cents=17_000,
        actual_cents=10_800,
    )


def test_connector_cable_band_reservations(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    reservation_on(conn, network, day=9, status="completed", hold_fee=330)
    cbrres_long = connector_on(conn, network, label="L14", standard="ccs", cable_length_m=14)
    reservation_on(conn, network, day=15, connector=cbrres_long, status="no_show", hold_fee=220)
    cbrres_mid = connector_on(conn, network, label="M7", standard="type2", cable_length_m=7)
    reservation_on(conn, network, day=19, connector=cbrres_mid, status="booked", hold_fee=110)
    connector_on(conn, network, label="S4", standard="chademo", cable_length_m=4)
    report = cross_sites.connector_cable_band_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cable_band",
        {
            "unknown": {
                "connectors": 1,
                "charge_points": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fees_cents": 330,
                "completion_permille": 1000,
            },
            "10_plus_m": {
                "connectors": 1,
                "reservations": 1,
                "no_show": 1,
                "hold_fees_cents": 220,
                "no_show_permille": 1000,
                "cable_reservations_per_connector_milli": 1000,
            },
            "5_to_9m": {"connectors": 1, "reservations": 1, "booked": 1, "hold_fees_cents": 110},
            "under_5m": {"connectors": 1, "reservations": 0, "hold_fees_cents": 0},
        },
        connectors=4,
        reservations=3,
        hold_fees_cents=660,
    )


def test_site_timezone_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tzlcap_event = loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        starts_at=at(10, 17),
        ends_at=at(10, 19, 30),
        cap_kw=180,
        reason="emergency",
    )
    loadmgmt.set_load_event_status(conn, rid(tzlcap_event), "completed", actor=ACTOR)
    tzlcap_site = make(conn, "site", timezone="Europe/Warsaw", grid_capacity_kw=900)
    loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(tzlcap_site),
        starts_at=at(12, 18),
        ends_at=at(12, 20),
        cap_kw=450,
        reason="peak_shaving",
    )
    tzlcap_live = loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(tzlcap_site),
        starts_at=at(13, 7),
        ends_at=at(13, 8),
        cap_kw=300,
        reason="grid_signal",
    )
    loadmgmt.set_load_event_status(conn, rid(tzlcap_live), "active", actor=ACTOR)
    report = cross_sites.site_timezone_load_events(conn, *DEC)
    expect_rows(
        report,
        "timezones",
        "timezone",
        {
            "Europe/Warsaw": {
                "sites": 1,
                "load_events": 2,
                "capped_minutes": 180,
                "emergency_events": 0,
                "scheduled_events": 1,
                "active_events": 1,
                "completed_events": 0,
                "reasons": 2,
                "timezone_events_per_site_milli": 2000,
                "timezone_average_cap_milli_kw": 375_000,
                "capped_minutes_per_event_milli": 90_000,
            },
            "UTC": {
                "sites": 1,
                "load_events": 1,
                "capped_minutes": 150,
                "emergency_events": 1,
                "completed_events": 1,
                "reasons": 1,
                "timezone_emergency_permille": 1000,
                "timezone_average_cap_milli_kw": 180_000,
            },
        },
        sites=2,
        load_events=3,
        capped_minutes=330,
        emergency_events=1,
    )


def test_charge_point_model_meter_readings(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    mmrmet_session = start_session(conn, network, started_at=at(11, 9))
    charging.record_meter_reading(
        conn,
        rid(mmrmet_session),
        actor=ACTOR,
        meter_mwh=6_000_000,
        power_kw_milli=50_000,
        recorded_at=at(11, 9, 20),
    )
    charging.record_meter_reading(
        conn,
        rid(mmrmet_session),
        actor=ACTOR,
        meter_mwh=11_000_000,
        power_kw_milli=75_000,
        recorded_at=at(11, 9, 40),
    )
    charging.stop_session(
        conn, rid(mmrmet_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(11, 10)
    )
    mmrmet_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Tritium", model="Tritium RTM75"
    )
    mmrmet_plug = make(
        conn, "connector", charge_point_id=rid(mmrmet_point), label="T9", standard="ccs"
    )
    mmrmet_rapid = start_session(
        conn, network, connector_id=rid(mmrmet_plug), started_at=at(12, 14)
    )
    charging.record_meter_reading(
        conn, rid(mmrmet_rapid), actor=ACTOR, meter_mwh=4_000_000, recorded_at=at(12, 14, 15)
    )
    charging.record_meter_reading(
        conn,
        rid(mmrmet_rapid),
        actor=ACTOR,
        meter_mwh=7_500_000,
        power_kw_milli=120_000,
        recorded_at=at(12, 14, 30),
    )
    charging.stop_session(
        conn, rid(mmrmet_rapid), actor=ACTOR, end_meter_mwh=9_000_000, ended_at=at(12, 15)
    )
    report = cross_sites.charge_point_model_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "models",
        "model",
        {
            "Tritium RTM75": {
                "charge_points": 1,
                "connectors": 1,
                "sites": 1,
                "sessions_with_readings": 1,
                "readings": 2,
                "readings_with_power": 1,
                "max_power_kw_milli": 120_000,
                "model_readings_per_session_milli": 2000,
                "model_powered_reading_permille": 500,
                "model_average_power_kw_milli": 120_000,
                "model_reading_share_permille": 500,
            },
            "unknown_model": {
                "charge_points": 1,
                "sessions_with_readings": 1,
                "readings": 2,
                "readings_with_power": 2,
                "max_power_kw_milli": 75_000,
                "model_average_power_kw_milli": 62_500,
                "model_powered_reading_permille": 1000,
            },
        },
        charge_points=2,
        sessions_with_readings=2,
        readings=4,
    )


def test_site_country_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ctmjob_done = seeded_job(
        conn,
        rid(network["charge_point"]),
        "Countryless seal renewal",
        date(2026, 12, 7),
        "Petra Lind",
        6_400,
    )
    faults.complete_maintenance(
        conn, rid(ctmjob_done), actor=ACTOR, actual_cost_cents=5_760, moment=at(8, 12)
    )
    ctmjob_site = make(conn, "site", city="Poznan", country_code="PL")
    ctmjob_point = make(conn, "charge_point", site_id=rid(ctmjob_site))
    seeded_job(
        conn, rid(ctmjob_point), "Poznan coolant flush", date(2026, 12, 20), "Tomasz Ziel", 8_200
    )
    ctmjob_dropped = seeded_job(
        conn, rid(ctmjob_point), "Poznan paint touch-up", date(2026, 12, 21), "Tomasz Ziel", 2_100
    )
    faults.cancel_maintenance(conn, rid(ctmjob_dropped), actor=ACTOR)
    report = cross_sites.site_country_maintenance(conn, *DEC)
    expect_rows(
        report,
        "countries",
        "country_code",
        {
            "PL": {
                "sites": 1,
                "charge_points": 1,
                "jobs": 2,
                "completed_jobs": 0,
                "scheduled_jobs": 1,
                "cancelled_jobs": 1,
                "estimated_cents": 10_300,
                "actual_cents": 0,
                "technicians": 1,
                "country_jobs_per_site_milli": 2000,
                "country_job_completion_permille": 0,
            },
            "unknown_country": {
                "sites": 1,
                "charge_points": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "estimated_cents": 6_400,
                "actual_cents": 5_760,
                "technicians": 1,
                "country_job_completion_permille": 1000,
                "country_actual_of_estimate_permille": 900,
            },
        },
        sites=2,
        jobs=3,
        estimated_cents=16_700,
        actual_cents=5_760,
    )
