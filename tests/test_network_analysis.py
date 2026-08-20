"""Network analysis reports against seeded sites and points."""

from __future__ import annotations

import sqlite3

from conftest import make
from voltline.domain import network_analysis, network_footprint
from voltline.store import Record, rid


def test_site_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    planned_site = make(
        conn,
        "site",
        name="Planned Mix",
        code="MIX-PLANNED",
        status="planned",
        grid_capacity_kw=200,
        country_code="EG",
    )
    planned_point = make(
        conn, "charge_point", site_id=rid(planned_site), serial="MIX-CP-PLANNED", status="offline"
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(planned_point),
        label="P1",
        standard="type2",
        max_power_kw=22,
        status="faulted",
    )
    make(
        conn,
        "site",
        name="Maintenance Mix",
        code="MIX-MAINT",
        status="maintenance",
        grid_capacity_kw=100,
    )
    status_report = network_analysis.site_status_mix(conn)
    status_by_label = {row["site_status"]: row for row in status_report["statuses"]}
    assert status_by_label["active"]["sites"] == 1
    assert status_by_label["active"]["grid_capacity_kw"] == 400
    assert status_by_label["active"]["online_permille"] == 1000
    assert status_by_label["planned"]["connectors"] == 1
    assert status_by_label["planned"]["connector_power_kw"] == 22
    assert status_by_label["maintenance"]["charge_points"] == 0
    assert status_report["sites"] == 3 and status_report["connectors"] == 2
    assert status_report["grid_capacity_kw"] == 700


def test_country_footprint(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    egypt_site = make(
        conn,
        "site",
        name="Cairo Footprint",
        code="EG-FOOT",
        status="active",
        grid_capacity_kw=300,
        country_code="EG",
        timezone="Africa/Cairo",
    )
    egypt_point = make(
        conn, "charge_point", site_id=rid(egypt_site), serial="EG-CP-1", status="online"
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(egypt_point),
        label="E1",
        max_power_kw=150,
        standard="ccs",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(egypt_point),
        label="E2",
        standard="type2",
        max_power_kw=22,
    )
    country_report = network_analysis.country_footprint(conn)
    country_by_code = {row["country_code"]: row for row in country_report["countries"]}
    assert country_by_code["EG"]["sites"] == 1
    assert country_by_code["EG"]["connectors"] == 2
    assert country_by_code["EG"]["connector_power_kw"] == 172
    assert country_by_code["EG"]["max_site_standards"] == 2
    assert country_by_code["EG"]["online_permille"] == 1000
    assert country_by_code["unknown"]["sites"] == 1
    assert country_report["unknown_country_sites"] == 1
    assert country_report["sites"] == 2


def test_charge_point_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    faulted_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="MIX-CP-FAULTED",
        status="faulted",
        vendor="Acme",
        firmware_version="1.1.0",
        last_heartbeat_at="2026-12-30T10:00:00Z",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(faulted_point),
        label="F1",
        standard="ccs",
        max_power_kw=100,
        status="faulted",
    )
    make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="MIX-CP-OFF",
        status="offline",
        vendor="Beta",
        firmware_version="1.0.0",
    )
    point_report = network_analysis.charge_point_status_mix(conn)
    point_by_status = {row["point_status"]: row for row in point_report["statuses"]}
    assert point_by_status["online"]["charge_points"] == 1
    assert point_by_status["online"]["heartbeat_permille"] == 0
    assert point_by_status["faulted"]["connectors"] == 1
    assert point_by_status["faulted"]["heartbeat_permille"] == 1000
    assert point_by_status["offline"]["vendors"] == 1
    assert point_by_status["maintenance"]["charge_points"] == 0
    assert point_report["charge_points"] == 3
    assert point_report["heartbeat_seen"] == 1


def test_vendor_footprint(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    acme_online = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="FOOT-ACME-1",
        vendor="Acme",
        model="VoltBox",
        status="online",
        firmware_version="2.0.0",
    )
    acme_faulted = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="FOOT-ACME-2",
        vendor="Acme",
        model="VoltBox",
        status="faulted",
        firmware_version="1.0.0",
    )
    acme_online_id = rid(acme_online)
    make(
        conn,
        "connector",
        charge_point_id=acme_online_id,
        label="A1",
        standard="ccs",
        max_power_kw=150,
        cable_length_m=5,
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(acme_faulted),
        label="A2",
        max_power_kw=22,
        standard="type2",
    )
    footprint_report = network_footprint.vendor_footprint(conn)
    footprint_by_vendor = {row["vendor"]: row for row in footprint_report["vendor_models"]}
    assert footprint_by_vendor["Acme"]["charge_points"] == 2
    assert footprint_by_vendor["Acme"]["online_permille"] == 500
    assert footprint_by_vendor["Acme"]["faulted_permille"] == 500
    assert footprint_by_vendor["Acme"]["firmware_versions"] == 2
    assert footprint_by_vendor["Acme"]["power_per_connector_milli_kw"] == 86_000
    assert footprint_by_vendor["unknown"]["charge_points"] == 1
    assert footprint_report["unknown_groups"] == 1


def test_installed_cohorts(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cohort_old = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="COHORT-2021",
        status="faulted",
        installed_on="2021-03-01",
        vendor="Acme",
    )
    cohort_new = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="COHORT-2025",
        status="online",
        installed_on="2025-06-15",
        vendor="Beta",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(cohort_old),
        label="OLD1",
        standard="type2",
        max_power_kw=22,
        cable_length_m=6,
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(cohort_new),
        label="NEW1",
        standard="ccs",
        max_power_kw=150,
        cable_length_m=4,
    )
    cohort_report = network_footprint.installed_cohorts(conn)
    cohort_by_year = {row["cohort_year"]: row for row in cohort_report["cohorts"]}
    assert cohort_by_year["2021"]["faulted_permille"] == 1000
    assert cohort_by_year["2025"]["online_permille"] == 1000
    assert cohort_by_year["2025"]["connector_power_kw"] == 150
    assert cohort_by_year["unknown"]["charge_points"] == 1
    assert cohort_report["oldest_cohort"] == "2021"
    assert cohort_report["unknown_cohort_points"] == 1
    assert cohort_report["charge_points"] == 3


def test_charge_point_firmware_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    firmware_site_id = rid(network["site"])
    make(
        conn,
        "charge_point",
        site_id=firmware_site_id,
        serial="FW-NEW-1",
        firmware_version="2.0.0",
        status="online",
        max_power_kw=200,
    )
    make(
        conn,
        "charge_point",
        site_id=firmware_site_id,
        serial="FW-NEW-2",
        firmware_version="2.0.0",
        status="faulted",
        max_power_kw=200,
    )
    make(
        conn,
        "charge_point",
        site_id=firmware_site_id,
        serial="FW-OLD-1",
        firmware_version="1.0.0",
        status="offline",
        max_power_kw=50,
    )
    firmware_report = network_analysis.firmware_mix(conn)
    firmware_by_version = {row["firmware_version"]: row for row in firmware_report["versions"]}
    assert firmware_by_version["2.0.0"]["charge_points"] == 2
    assert firmware_by_version["2.0.0"]["online_permille"] == 500
    assert firmware_by_version["2.0.0"]["faulted"] == 1
    assert firmware_by_version["1.0.0"]["charge_points"] == 2
    assert firmware_by_version["1.0.0"]["offline"] == 1
    assert firmware_by_version["1.0.0"]["connectors"] == 1
    assert firmware_report["charge_points"] == 4
    assert firmware_report["version_count"] == 2
