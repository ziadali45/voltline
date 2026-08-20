"""Charging and roaming quality reports over seeded sessions."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from conftest import ACTOR, DEC, completed_session, make, second_connector, vehicle_session
from voltline.domain import charging, charging_economics, charging_quality, roaming, roaming_quality
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _partner_session(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    partner: Record,
    month: int,
    day: int,
    external: str,
) -> Record:
    partner_started = datetime(2026, month, day, 10, 0, tzinfo=UTC)
    partner_session = roaming.authorize_roaming_session(
        conn,
        actor=ACTOR,
        partner_id=rid(partner),
        connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]),
        start_meter_mwh=1_000_000,
        external_id=external,
        started_at=partner_started,
    )
    return charging.stop_session(
        conn,
        rid(partner_session),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=partner_started + timedelta(hours=1),
    )


def _idle_session(
    conn: sqlite3.Connection, network: dict[str, Record], tariff: Record, day: int, idle: int
) -> Record:
    idle_started = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    idle_session = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(network["connector"]),
        tariff_id=rid(tariff),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=idle_started,
    )
    return charging.stop_session(
        conn,
        rid(idle_session),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        idle_minutes=idle,
        ended_at=idle_started + timedelta(hours=2),
    )


def _orphan_partner_session(conn: sqlite3.Connection, session: Record, partner: Record) -> None:
    """Partner attribution without external id, around the domain."""
    conn.execute(
        "UPDATE sessions SET roaming_partner_id = ?, external_id = NULL WHERE id = ?",
        (rid(partner), rid(session)),
    )


def _start_on(
    conn: sqlite3.Connection, network: dict[str, Record], plug: Record, funnel_day: int
) -> Record:
    return charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, funnel_day, 10, 0, tzinfo=UTC),
    )


def test_completion_funnel(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    funnel_first = completed_session(conn, network, day=10)
    assert funnel_first["amount_cents"] == 950
    funnel_partner = make(conn, "roaming_partner")
    _partner_session(conn, network, funnel_partner, 12, 11, "FUNNEL-EXT")
    vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]))
    vehicle_session(conn, network, vehicle, 12, 21_000_000)
    _start_on(conn, network, second_connector(conn, network, label="ACT"), 13)
    cancelled = _start_on(conn, network, second_connector(conn, network, label="CAN"), 14)
    charging.cancel_session(conn, rid(cancelled), actor=ACTOR)
    faulted = _start_on(conn, network, second_connector(conn, network, label="FLT"), 15)
    charging.fault_session(conn, rid(faulted), actor=ACTOR)
    funnel = charging_quality.completion_funnel(conn, *DEC)
    assert funnel["started"] == 6 and funnel["still_active"] == 1
    assert funnel["status_counts"] == {"active": 1, "completed": 3, "cancelled": 1, "faulted": 1}
    assert funnel["completion_permille"] == 500
    assert funnel["faulted_permille"] == 167
    assert funnel["completed_energy_mwh"] == 60_000_000
    assert funnel["completed_revenue_cents"] == 2850
    assert funnel["average_completed_duration_milli_minutes"] == 60_000
    assert funnel["linkage"]["with_vehicle"] == 1
    assert funnel["linkage"]["with_roaming_partner"] == 1
    assert funnel["linkage"]["with_external_id"] == 1
    assert funnel["linkage"]["with_customer"] == 5
    assert funnel["linkage_permille"]["with_customer"] == 833


def test_external_id_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit_partner = make(conn, "roaming_partner")
    _partner_session(conn, network, audit_partner, 12, 10, "EXT-1")
    _partner_session(conn, network, audit_partner, 12, 11, "ext-1")
    missing = completed_session(conn, network, day=12)
    # Partner attribution without an external id cannot be authorised
    # through the domain; written around it to exercise the audit.
    _orphan_partner_session(conn, missing, audit_partner)
    short_id = completed_session(conn, network, day=13)
    conn.execute("UPDATE sessions SET external_id = 'ABC' WHERE id = ?", (rid(short_id),))
    plain_session = completed_session(conn, network, day=14)
    assert plain_session["external_id"] is None
    audit = charging_quality.external_id_audit(conn, *DEC)
    assert audit["completed_sessions"] == 5 and audit["with_external_id"] == 3
    assert audit["missing_external_id"] == 2
    assert audit["external_coverage_permille"] == 600
    assert audit["partner_sessions"] == 3
    assert audit["partner_missing_external_id"] == 1
    assert audit["partner_missing_session_ids"] == [rid(missing)]
    assert audit["case_duplicate_group_count"] == 1
    assert audit["case_duplicate_groups"][0]["folded_external_id"] == "ext-1"
    assert audit["case_duplicate_groups"][0]["sessions"] == 2
    assert audit["length_buckets"] == {"short": 1, "medium": 2, "long": 0}
    assert audit["clean"] is False and audit["truncated"] is False


def test_energy_by_site(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    site_first = completed_session(conn, network, day=10)
    site_second = completed_session(conn, network, day=11)
    assert site_first["energy_mwh"] == site_second["energy_mwh"]
    other_site = make(conn, "site", city="Giza", status="active")
    other_point = make(conn, "charge_point", site_id=rid(other_site), status="online")
    other_plug = make(
        conn,
        "connector",
        charge_point_id=rid(other_point),
        label="O1",
        standard="ccs",
        max_power_kw=50,
    )
    other_started = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    other_session = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(other_plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=other_started,
    )
    charging.stop_session(
        conn,
        rid(other_session),
        actor=ACTOR,
        end_meter_mwh=11_000_000,
        ended_at=other_started + timedelta(hours=1),
    )
    make(conn, "site", city="Luxor", status="planned")
    report = charging_economics.energy_by_site(conn, *DEC)
    assert report["site_count"] == 3 and report["sites_with_sessions"] == 2
    assert report["sessions"] == 3 and report["energy_mwh"] == 50_000_000
    by_site = {row["site_id"]: row for row in report["sites"]}
    seeded = by_site[rid(network["site"])]
    assert seeded["sessions"] == 2
    assert seeded["energy_mwh"] == 40_000_000
    assert seeded["energy_share_permille"] == 800
    assert seeded["duration_minutes"] == 120
    assert seeded["revenue_per_session_cents"] == 950
    other = by_site[rid(other_site)]
    assert other["energy_share_permille"] == 200
    assert other["energy_per_connector_mwh"] == 10_000_000
    assert report["sites"][0]["site_id"] == rid(network["site"])
    assert report["sites"][-1]["sessions"] == 0


def test_idle_fee_simulation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    idle_tariff = make(conn, "tariff", idle_fee_cents_per_min=10, idle_grace_min=5)
    _idle_session(conn, network, idle_tariff, 10, 20)
    _idle_session(conn, network, idle_tariff, 11, 3)
    _idle_session(conn, network, network["tariff"], 12, 30)
    no_idle = completed_session(conn, network, day=13)
    assert no_idle["idle_minutes"] == 0
    simulation = charging_economics.idle_fee_simulation(
        conn, *DEC, fee_cents_per_minute=20, grace_minutes=10
    )
    assert simulation["sessions"] == 4 and simulation["idle_minutes"] == 53
    assert simulation["max_idle_minutes"] == 30
    assert simulation["buckets"] == {"no_idle": 1, "within_grace": 1, "billable": 2}
    assert simulation["affected_sessions"] == 2
    assert simulation["current_idle_fee_cents"] == 150
    assert simulation["scenario_idle_fee_cents"] == 600
    assert simulation["delta_cents"] == 450
    by_tariff = {row["tariff_id"]: row for row in simulation["by_tariff"]}
    assert by_tariff[rid(idle_tariff)]["current_fee_cents"] == 150
    assert by_tariff[rid(idle_tariff)]["scenario_fee_cents"] == 200
    with pytest.raises(ValidationError):
        charging_economics.idle_fee_simulation(conn, *DEC, fee_cents_per_minute=-1)
    with pytest.raises(ValidationError):
        charging_economics.idle_fee_simulation(conn, *DEC, grace_minutes=1441)


def test_settlement_readiness(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ready_partner = make(conn, "roaming_partner", commission_bps=1000)
    _partner_session(conn, network, ready_partner, 12, 10, "READY-1")
    _partner_session(conn, network, ready_partner, 12, 11, "READY-2")
    readiness = roaming_quality.settlement_readiness(conn, rid(ready_partner), *DEC)
    assert readiness["ready"] is True and readiness["blockers"] == []
    assert readiness["sessions"] == 2
    assert readiness["gross_cents"] == 1900
    assert readiness["commission_cents"] == 190
    assert readiness["net_cents"] == 1710
    assert readiness["energy_mwh"] == 40_000_000
    roaming.generate_settlement(
        conn,
        actor=ACTOR,
        partner_id=rid(ready_partner),
        period_start=DEC[0],
        period_end=DEC[1],
        due_days=30,
    )
    blocked = roaming_quality.settlement_readiness(conn, rid(ready_partner), *DEC)
    assert blocked["ready"] is False
    assert blocked["blockers"] == ["existing_settlement"]
    assert blocked["existing_settlements"][0]["status"] == "draft"
    suspended = make(conn, "roaming_partner", status="suspended")
    orphan = completed_session(conn, network, day=12)
    _orphan_partner_session(conn, orphan, suspended)
    suspended_ready = roaming_quality.settlement_readiness(conn, rid(suspended), *DEC)
    assert suspended_ready["ready"] is False
    assert suspended_ready["blockers"] == ["partner_not_active", "missing_external_ids"]
    empty = make(conn, "roaming_partner", settlement_currency="CHF")
    empty_ready = roaming_quality.settlement_readiness(conn, rid(empty), *DEC)
    assert empty_ready["blockers"] == ["no_completed_sessions"]
    assert empty_ready["gross_cents"] == 0


def test_partner_growth(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    growing = make(conn, "roaming_partner")
    _partner_session(conn, network, growing, 11, 15, "GROW-NOV")
    _partner_session(conn, network, growing, 12, 10, "GROW-DEC-1")
    _partner_session(conn, network, growing, 12, 11, "GROW-DEC-2")
    dormant = make(conn, "roaming_partner", settlement_currency="EUR")
    _partner_session(conn, network, dormant, 11, 16, "DORMANT-NOV")
    new_partner = make(conn, "roaming_partner")
    _partner_session(conn, network, new_partner, 12, 12, "NEW-DEC")
    inactive_partner = make(conn, "roaming_partner", settlement_currency="GBP")
    assert inactive_partner["status"] == "active"
    growth = roaming_quality.partner_growth(conn, *DEC)
    assert growth["period_days"] == 31
    assert growth["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert growth["current_gross_cents"] == 2850
    assert growth["previous_gross_cents"] == 1900 and growth["partner_count"] == 4
    by_partner = {row["roaming_partner_id"]: row for row in growth["partners"]}
    assert by_partner[rid(growing)]["classification"] == "growing"
    assert by_partner[rid(growing)]["growth_permille"] == 1000
    assert by_partner[rid(growing)]["current_sessions"] == 2
    assert by_partner[rid(growing)]["previous_sessions"] == 1
    assert by_partner[rid(dormant)]["classification"] == "dormant"
    assert by_partner[rid(dormant)]["growth_permille"] == -1000
    assert by_partner[rid(new_partner)]["classification"] == "new"
    assert by_partner[rid(new_partner)]["growth_permille"] is None
    assert growth["classification_counts"] == {
        "new": 1,
        "growing": 1,
        "flat": 0,
        "shrinking": 0,
        "dormant": 1,
        "inactive": 1,
    }
    assert growth["partners"][0]["roaming_partner_id"] == rid(growing)
