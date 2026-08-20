"""Cross-grid reports: estate attributes against demand. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    DEC,
    at,
    expect_rows,
    fault_on,
    load_event_on,
    make,
    reservation_on,
    seeded_fault,
    session_on,
    type2_plug,
)
from voltline.domain import cross_grid
from voltline.store import Record, rid


def test_site_city_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    cityss_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    cityss_point = make(conn, "charge_point", site_id=rid(cityss_site), vendor="Siemens")
    cityss_plug = make(
        conn,
        "connector",
        charge_point_id=rid(cityss_point),
        label="B1",
        standard="type2",
        max_power_kw=22,
    )
    session_on(conn, network, day=12, connector_id=rid(cityss_plug))
    report = cross_grid.site_city_sessions(conn, *DEC)
    expect_rows(
        report,
        "cities",
        "city",
        {
            "unknown_city": {"sites": 1, "sessions": 1},
            "Berlin": {"sites": 1, "sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
        },
        sessions=2,
        sites=2,
    )


def test_connector_standard_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(
        conn,
        network,
        code="E-CCS",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    stdflt_plug = type2_plug(conn, network)
    fault_on(
        conn,
        network,
        connector_id=rid(stdflt_plug),
        code="E-T2",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-11T09:00:00Z",
    )
    seeded_fault(conn, rid(network["charge_point"]), "E-CP", "critical", at(12, 9))
    report = cross_grid.connector_standard_faults(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {"connectors": 1, "faults": 1, "severe": 1, "open_faults": 1},
            "type2": {"connectors": 1, "faults": 1, "severe": 0},
            "chademo": {"connectors": 0},
        },
        faults=2,
        connectors=2,
    )


def test_charge_point_model_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    modss2_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens", model="Sicharge D"
    )
    modss2_plug = make(
        conn,
        "connector",
        charge_point_id=rid(modss2_point),
        label="D1",
        standard="ccs",
        max_power_kw=150,
    )
    session_on(conn, network, day=13, end_meter=21_000_000, connector_id=rid(modss2_plug))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_grid.charge_point_model_sessions(conn, *DEC)
    expect_rows(
        report,
        "models",
        "model",
        {
            "unknown_model": {"charge_points": 1, "sessions": 1},
            "Sicharge D": {"charge_points": 1, "sessions": 1, "amount_cents": 950},
            "Terra 360": {"charge_points": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_site_status_reservations(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    completed_booking: Record,
) -> None:
    sitres_site = make(conn, "site", status="maintenance", grid_capacity_kw=250)
    sitres_point = make(conn, "charge_point", site_id=rid(sitres_site), vendor="ABB")
    sitres_plug = make(
        conn, "connector", charge_point_id=rid(sitres_point), label="M1", standard="ccs"
    )
    reservation_on(conn, network, day=12, connector=sitres_plug, status="no_show", hold_fee=300)
    report = cross_grid.site_status_reservations(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
            "active": {"sites": 1, "reservations": 1, "completed": 1, "hold_fees_cents": 500},
            "maintenance": {"sites": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
            "planned": {"sites": 0},
        },
        reservations=2,
    )


def test_load_event_cap_band_sites(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    peak_event: Record,
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=80,
        reason="emergency",
        status="active",
    )
    capband_site = make(conn, "site", status="maintenance", grid_capacity_kw=600)
    make(
        conn,
        "load_event",
        site_id=rid(capband_site),
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T20:00:00Z",
        cap_kw=450,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_grid.load_event_cap_band_sites(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cap_band",
        {
            "200_to_399kw": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
            "under_100kw": {"events": 1, "active_events": 1},
            "400_plus_kw": {"events": 1, "active_site_events": 0},
            "100_to_199kw": {"events": 0},
        },
        events=3,
        cap_kw_total=730,
    )


def test_connector_power_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    pwres_plug = type2_plug(conn, network)
    reservation_on(
        conn, network, day=12, hours=2, connector=pwres_plug, status="no_show", hold_fee=200
    )
    report = cross_grid.connector_power_band_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {"connectors": 1, "reservations": 1, "completed": 1},
            "22_to_49kw": {
                "connectors": 1,
                "reservations": 1,
                "no_show": 1,
                "no_show_permille": 1000,
            },
            "under_22kw": {"connectors": 0},
        },
        reservations=2,
        hold_fees_cents=700,
    )


def test_grid_constraint_kind_curtailments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    kindcap = make(
        conn, "grid_constraint", site_id=rid(network["site"]), limit_kw=200, status="active"
    )
    make(
        conn,
        "curtailment_event",
        grid_constraint_id=rid(kindcap),
        target_kw=150,
        status="completed",
    )
    make(
        conn,
        "curtailment_event",
        grid_constraint_id=rid(kindcap),
        target_kw=50,
        status="failed",
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T19:00:00Z",
    )
    kindsite = make(conn, "site", status="maintenance")
    make(
        conn,
        "grid_constraint",
        site_id=rid(kindsite),
        kind="export_cap",
        limit_kw=300,
        source="aggregator",
    )
    report = cross_grid.grid_constraint_kind_curtailments(conn, *DEC)
    expect_rows(
        report,
        "kinds",
        "kind",
        {
            "import_cap": {
                "constraints": 1,
                "sites": 1,
                "max_limit_kw": 200,
                "events": 2,
                "completed": 1,
                "failed": 1,
                "target_kw_total": 200,
                "events_per_constraint_milli": 2000,
                "curtailment_completion_permille": 500,
                "target_per_event_milli_kw": 100000,
            },
            "export_cap": {"constraints": 1, "events": 0, "max_limit_kw": 300},
            "voltage_support": {"constraints": 0},
        },
        constraints=2,
        events=2,
        target_kw_total=200,
    )


def test_grid_constraint_source_offers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    srccap = make(conn, "grid_constraint", site_id=rid(network["site"]))
    make(
        conn,
        "flexibility_offer",
        site_id=rid(network["site"]),
        grid_constraint_id=rid(srccap),
        offered_kw=120,
        price_cents_per_kw=35,
        status="settled",
    )
    make(
        conn,
        "flexibility_offer",
        site_id=rid(network["site"]),
        grid_constraint_id=rid(srccap),
        offered_kw=80,
        price_cents_per_kw=25,
        status="rejected",
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T20:00:00Z",
    )
    srcsite = make(conn, "site", status="maintenance")
    aggcap = make(
        conn,
        "grid_constraint",
        site_id=rid(srcsite),
        kind="export_cap",
        source="aggregator",
        limit_kw=300,
    )
    make(
        conn,
        "flexibility_offer",
        site_id=rid(srcsite),
        grid_constraint_id=rid(aggcap),
        direction="increase",
        offered_kw=60,
        price_cents_per_kw=40,
        status="accepted",
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T20:00:00Z",
    )
    report = cross_grid.grid_constraint_source_offers(conn, *DEC)
    expect_rows(
        report,
        "sources",
        "source",
        {
            "dso": {
                "constraints": 1,
                "offers": 2,
                "offered_kw_total": 200,
                "offered_value_cents": 6200,
                "accepted_or_beyond": 1,
                "rejected": 1,
                "offers_per_constraint_milli": 2000,
                "offer_acceptance_permille": 500,
                "offered_per_offer_milli_kw": 100000,
            },
            "aggregator": {
                "constraints": 1,
                "offers": 1,
                "offered_kw_total": 60,
                "offered_value_cents": 2400,
                "offer_acceptance_permille": 1000,
            },
            "site_operator": {"constraints": 0},
        },
        constraints=2,
        offers=3,
        offered_kw_total=260,
    )


def test_flexibility_direction_site_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    dircap = make(conn, "grid_constraint", site_id=rid(network["site"]))
    make(
        conn,
        "flexibility_offer",
        site_id=rid(network["site"]),
        grid_constraint_id=rid(dircap),
        offered_kw=120,
        price_cents_per_kw=35,
        status="settled",
    )
    dirsite = make(conn, "site", status="maintenance")
    make(
        conn,
        "flexibility_offer",
        site_id=rid(dirsite),
        offered_kw=80,
        price_cents_per_kw=25,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T20:00:00Z",
    )
    make(
        conn,
        "flexibility_offer",
        site_id=rid(network["site"]),
        direction="increase",
        offered_kw=60,
        price_cents_per_kw=40,
        status="accepted",
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T20:00:00Z",
    )
    report = cross_grid.flexibility_direction_site_status(conn, *DEC)
    expect_rows(
        report,
        "directions",
        "direction",
        {
            "reduce": {
                "offers": 2,
                "sites": 2,
                "constrained_offers": 1,
                "offered_kw_total": 200,
                "max_price_cents_per_kw": 35,
                "settled": 1,
                "active_site_offers": 1,
                "maintenance_site_offers": 1,
                "constrained_offer_permille": 500,
                "offered_kw_per_offer_milli": 100000,
                "active_site_offer_permille": 500,
            },
            "increase": {
                "offers": 1,
                "sites": 1,
                "constrained_offers": 0,
                "offered_kw_total": 60,
                "active_site_offer_permille": 1000,
            },
        },
        offers=3,
        offered_kw_total=260,
        constrained_offers=1,
    )


def test_curtailment_target_band_constraints(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    bandcap = make(conn, "grid_constraint", site_id=rid(network["site"]))
    make(
        conn, "curtailment_event", grid_constraint_id=rid(bandcap), target_kw=30, status="completed"
    )
    make(
        conn,
        "curtailment_event",
        grid_constraint_id=rid(bandcap),
        target_kw=70,
        status="failed",
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T19:00:00Z",
    )
    bandsite = make(conn, "site", status="maintenance")
    bigcap = make(
        conn,
        "grid_constraint",
        site_id=rid(bandsite),
        kind="export_cap",
        limit_kw=300,
        source="aggregator",
    )
    make(
        conn,
        "curtailment_event",
        grid_constraint_id=rid(bigcap),
        target_kw=180,
        status="completed",
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T20:00:00Z",
    )
    report = cross_grid.curtailment_target_band_constraints(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "target_band",
        {
            "under_40kw": {
                "events": 1,
                "constraints": 1,
                "sites": 1,
                "completed": 1,
                "target_kw_total": 30,
                "import_cap_events": 1,
                "target_band_completion_permille": 1000,
                "average_target_milli_kw": 30000,
            },
            "40_to_89kw": {
                "events": 1,
                "failed": 1,
                "target_kw_total": 70,
                "target_band_failure_permille": 1000,
            },
            "160_plus_kw": {
                "events": 1,
                "completed": 1,
                "target_kw_total": 180,
                "import_cap_events": 0,
            },
            "90_to_159kw": {"events": 0},
        },
        events=3,
        target_kw_total=280,
    )


def test_storage_chemistry_dispatches(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lfpunit = make(conn, "storage_unit", site_id=rid(network["site"]), capacity_kwh=500)
    make(
        conn,
        "storage_dispatch",
        storage_unit_id=rid(lfpunit),
        status="completed",
        planned_energy_mwh=400_000_000,
    )
    make(
        conn,
        "storage_dispatch",
        storage_unit_id=rid(lfpunit),
        direction="charge",
        reason="arbitrage",
        status="failed",
        planned_energy_mwh=100_000_000,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T19:00:00Z",
    )
    chemsite = make(conn, "site", status="maintenance")
    nmcunit = make(
        conn,
        "storage_unit",
        site_id=rid(chemsite),
        chemistry="nmc",
        capacity_kwh=800,
        max_discharge_kw=300,
    )
    make(
        conn,
        "storage_dispatch",
        storage_unit_id=rid(nmcunit),
        reason="grid_support",
        planned_energy_mwh=240_000_000,
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T19:00:00Z",
    )
    report = cross_grid.storage_chemistry_dispatches(conn, *DEC)
    expect_rows(
        report,
        "chemistries",
        "chemistry",
        {
            "lfp": {
                "units": 1,
                "sites": 1,
                "max_capacity_kwh": 500,
                "dispatches": 2,
                "completed": 1,
                "failed": 1,
                "planned_energy_mwh": 500_000_000,
                "discharge_dispatches": 1,
                "grid_support_dispatches": 0,
                "dispatches_per_unit_milli": 2000,
                "dispatch_completion_permille": 500,
                "planned_energy_per_dispatch_milli_mwh": 250_000_000_000,
            },
            "nmc": {
                "units": 1,
                "dispatches": 1,
                "planned_energy_mwh": 240_000_000,
                "grid_support_dispatches": 1,
            },
            "lead_acid": {"units": 0},
        },
        units=2,
        dispatches=3,
        planned_energy_mwh=740_000_000,
    )


def test_certificate_source_site_coverage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(
        conn,
        "renewable_certificate",
        site_id=rid(network["site"]),
        registry="RegA",
        energy_mwh=12_000_000_000,
    )
    certsite = make(conn, "site", status="maintenance")
    make(
        conn,
        "renewable_certificate",
        site_id=rid(certsite),
        registry="RegA",
        energy_mwh=8_000_000_000,
        status="retired",
    )
    make(
        conn,
        "renewable_certificate",
        site_id=rid(network["site"]),
        source="wind",
        registry="RegB",
        energy_mwh=5_000_000_000,
        status="transferred",
    )
    report = cross_grid.certificate_source_site_coverage(conn, date(2026, 12, 15))
    expect_rows(
        report,
        "sources",
        "source",
        {
            "solar": {
                "certificates": 2,
                "sites": 2,
                "energy_mwh": 20_000_000_000,
                "issued": 1,
                "retired": 1,
                "active_site_certificates": 1,
                "registries": 1,
                "certificate_retirement_permille": 500,
                "energy_per_certificate_milli_mwh": 10_000_000_000_000,
                "active_site_certificate_permille": 500,
            },
            "wind": {
                "certificates": 1,
                "energy_mwh": 5_000_000_000,
                "transferred": 1,
                "active_site_certificate_permille": 1000,
            },
            "hydro": {"certificates": 0},
        },
        certificates=3,
        energy_mwh=25_000_000_000,
    )
