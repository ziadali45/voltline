"""Connector analysis reports against seeded plugs and sessions."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import charging, connector_analysis, connector_outcomes
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_connector_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plug_point = rid(network["charge_point"])
    make(
        conn,
        "connector",
        charge_point_id=plug_point,
        label="B",
        standard="type2",
        max_power_kw=22,
        status="available",
        cable_length_m=5,
    )
    make(
        conn,
        "connector",
        charge_point_id=plug_point,
        label="C",
        standard="ccs",
        max_power_kw=100,
        status="faulted",
        cable_length_m=3,
    )
    make(
        conn,
        "connector",
        charge_point_id=plug_point,
        label="D",
        standard="nacs",
        max_power_kw=50,
        status="charging",
    )
    plug_report = connector_analysis.status_mix(conn)
    plug_by_status = {row["plug_status"]: row for row in plug_report["statuses"]}
    assert plug_by_status["available"]["connectors"] == 2
    assert plug_by_status["available"]["connector_power_kw"] == 172
    assert plug_by_status["available"]["average_cable_milli_m"] == 5000
    assert plug_by_status["faulted"]["average_power_milli_kw"] == 100_000
    assert plug_by_status["charging"]["cable_known_permille"] == 0
    assert plug_by_status["reserved"]["connectors"] == 0
    assert plug_report["connectors"] == 4
    assert plug_report["cable_known"] == 2


def test_connector_power_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=15, end_meter=21_000_000)
    band_point = rid(network["charge_point"])
    make(
        conn,
        "connector",
        charge_point_id=band_point,
        label="AC1",
        max_power_kw=22,
        standard="type2",
        cable_length_m=5,
    )
    make(
        conn,
        "connector",
        charge_point_id=band_point,
        label="DC1",
        standard="ccs",
        max_power_kw=50,
        cable_length_m=4,
    )
    band_report = connector_analysis.power_bands(conn, *DEC)
    band_by_label = {row["power_band"]: row for row in band_report["bands"]}
    assert band_by_label["150_plus_kw"]["connectors"] == 1
    assert band_by_label["150_plus_kw"]["completed_sessions"] == 1
    assert band_by_label["150_plus_kw"]["energy_mwh"] == 20_000_000
    assert band_by_label["150_plus_kw"]["session_share_permille"] == 1000
    assert band_by_label["22_to_49kw"]["completed_sessions"] == 0
    assert band_by_label["50_to_149kw"]["connector_power_kw"] == 50
    assert band_by_label["under_22kw"]["connectors"] == 0
    assert band_report["revenue_cents"] == 950


def test_connector_cable_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cable_point = rid(network["charge_point"])
    make(
        conn,
        "connector",
        charge_point_id=cable_point,
        label="CB1",
        standard="ccs",
        max_power_kw=150,
        cable_length_m=3,
    )
    make(
        conn,
        "connector",
        charge_point_id=cable_point,
        label="CB2",
        standard="ccs",
        max_power_kw=100,
        cable_length_m=7,
        status="faulted",
    )
    make(
        conn,
        "connector",
        charge_point_id=cable_point,
        label="CB3",
        standard="type2",
        max_power_kw=22,
        status="offline",
    )
    cable_report = connector_analysis.cable_profile(conn)
    cable_by_standard = {row["standard"]: row for row in cable_report["standards"]}
    assert cable_by_standard["ccs"]["connectors"] == 3
    assert cable_by_standard["ccs"]["cable_known"] == 2
    assert cable_by_standard["ccs"]["average_cable_milli_m"] == 5000
    assert cable_by_standard["ccs"]["shortest_cable_m"] == 3
    assert cable_by_standard["ccs"]["longest_cable_m"] == 7
    assert cable_by_standard["type2"]["cable_missing"] == 1
    assert cable_report["cable_missing"] == 2
    assert cable_report["connectors"] == 4


def test_site_connector_balance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    balance_point = rid(network["charge_point"])
    make(
        conn,
        "connector",
        charge_point_id=balance_point,
        label="BAL1",
        standard="type2",
        max_power_kw=22,
        cable_length_m=5,
    )
    make(
        conn,
        "connector",
        charge_point_id=balance_point,
        label="BAL2",
        standard="chademo",
        max_power_kw=50,
        status="faulted",
    )
    make(
        conn, "site", name="Empty Balance", code="BAL-EMPTY", status="planned", grid_capacity_kw=100
    )
    balance_report = connector_analysis.site_balance(conn)
    balance_by_code = {row["site_code"]: row for row in balance_report["sites"]}
    seeded_balance = balance_by_code[network["site"]["code"]]
    assert seeded_balance["connectors"] == 3 and seeded_balance["standards"] == 3
    assert seeded_balance["ccs_connectors"] == 1
    assert seeded_balance["dominant_share_permille"] == 333
    assert seeded_balance["connector_power_kw"] == 222
    assert seeded_balance["plug_power_vs_grid_permille"] == 555
    assert balance_by_code["BAL-EMPTY"]["connectors"] == 0
    assert balance_report["empty_sites"] == 1
    assert balance_report["single_standard_sites"] == 0


def test_connector_outcome_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=20, end_meter=16_000_000)
    outcome_point = rid(network["charge_point"])
    idle_plug = make(
        conn,
        "connector",
        charge_point_id=outcome_point,
        label="IDLE1",
        standard="type2",
        max_power_kw=22,
        cable_length_m=8,
    )
    active_started = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(idle_plug),
        customer_id=rid(network["customer"]),
        tariff_id=rid(network["tariff"]),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
    )
    charging.cancel_session(conn, rid(active_started), actor=ACTOR)
    outcome_report = connector_outcomes.outcome_mix(conn, *DEC)
    outcome_by_label = {row["label"]: row for row in outcome_report["connectors"]}
    assert outcome_by_label["A"]["completed_sessions"] == 1
    assert outcome_by_label["A"]["completion_permille"] == 1000
    assert outcome_by_label["A"]["average_energy_milli_mwh"] == 15_000_000_000
    assert outcome_by_label["IDLE1"]["cancelled_sessions"] == 1
    assert outcome_by_label["IDLE1"]["completion_permille"] == 0
    assert outcome_report["sessions"] == 2
    assert outcome_report["idle_connectors"] == 0


def test_connector_power_matrix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    matrix_point = rid(network["charge_point"])
    make(
        conn,
        "connector",
        charge_point_id=matrix_point,
        label="M2",
        standard="type2",
        max_power_kw=22,
        status="available",
    )
    make(
        conn,
        "connector",
        charge_point_id=matrix_point,
        label="M3",
        standard="ccs",
        max_power_kw=50,
        status="faulted",
    )
    make(
        conn,
        "connector",
        charge_point_id=matrix_point,
        label="M4",
        standard="nacs",
        max_power_kw=250,
        status="available",
    )
    matrix_report = connector_analysis.standard_power_matrix(conn)
    matrix_by_std = {row["standard"]: row for row in matrix_report["standards"]}
    assert matrix_by_std["ccs"]["connectors"] == 2
    assert matrix_by_std["ccs"]["fast"] == 1
    assert matrix_by_std["ccs"]["rapid"] == 1
    assert matrix_by_std["ccs"]["capacity_kw"] == 200
    assert matrix_by_std["ccs"]["average_power_milli_kw"] == 100_000
    assert matrix_by_std["type2"]["slow"] == 1
    assert matrix_by_std["nacs"]["ultra"] == 1
    assert matrix_by_std["gbt"]["connectors"] == 0
    assert matrix_report["largest_standard"] == "ccs"
    assert matrix_report["connectors"] == 4
    assert matrix_report["available"] == 3
