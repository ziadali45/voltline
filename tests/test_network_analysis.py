"""Network analysis reports against seeded sites and points."""

from __future__ import annotations

import sqlite3

from conftest import make
from voltline.domain import network_analysis
from voltline.store import Record, rid


def test_site_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    planned_site = make(conn, "site", name="Planned Mix", code="MIX-PLANNED",
                        status="planned", grid_capacity_kw=200, country_code="EG")
    planned_point = make(conn, "charge_point", site_id=rid(planned_site),
                         serial="MIX-CP-PLANNED", status="offline")
    make(conn, "connector", charge_point_id=rid(planned_point), label="P1",
         standard="type2", max_power_kw=22, status="faulted")
    make(conn, "site", name="Maintenance Mix", code="MIX-MAINT",
         status="maintenance", grid_capacity_kw=100)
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
    egypt_site = make(conn, "site", name="Cairo Footprint", code="EG-FOOT",
                      status="active", grid_capacity_kw=300, country_code="EG",
                      timezone="Africa/Cairo")
    egypt_point = make(conn, "charge_point", site_id=rid(egypt_site),
                       serial="EG-CP-1", status="online")
    make(conn, "connector", charge_point_id=rid(egypt_point), label="E1",
         max_power_kw=150, standard="ccs")
    make(conn, "connector", charge_point_id=rid(egypt_point), label="E2",
         standard="type2", max_power_kw=22)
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
