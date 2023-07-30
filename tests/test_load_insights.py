"""Load insights: headroom, curtailment impact, demand, compliance."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, load_audit, load_insights, loadmgmt
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _event(conn: sqlite3.Connection, network: dict[str, Record],
           starts: datetime, ends: datetime, cap_kw: int) -> Record:
    return loadmgmt.create_load_event(
        conn, actor=ACTOR, site_id=rid(network["site"]), starts_at=starts,
        ends_at=ends, cap_kw=cap_kw, reason="peak_shaving")


def _second_plug(conn: sqlite3.Connection, network: dict[str, Record],
                 label: str) -> Record:
    return make(conn, "connector",
                charge_point_id=rid(network["charge_point"]), label=label)


def test_headroom_timeline(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    start_session(conn, network, started_at=datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    cap_end = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
    timeline_cap = _event(conn, network, datetime(2026, 12, 26, 12, 0, tzinfo=UTC),
                          cap_end, 100)
    assert timeline_cap["cap_kw"] == 100
    _event(conn, network, datetime(2026, 12, 26, 18, 0, tzinfo=UTC),
           datetime(2026, 12, 27, 6, 0, tzinfo=UTC), 200)
    timeline = load_insights.headroom_timeline(
        conn, rid(network["site"]), datetime(2026, 12, 26, 10, 0, tzinfo=UTC))
    assert timeline["current_load_kw"] == 150
    assert [row["cap_kw"] for row in timeline["segments"]] == [400, 100, 200, 400]
    assert [row["headroom_kw"] for row in timeline["segments"]] == [
        250, -50, 50, 250]
    assert [row["minutes"] for row in timeline["segments"]] == [120, 360, 720, 240]
    assert timeline["min_cap_kw"] == 100
    assert timeline["over_cap_segments"] == 1
    assert timeline["segments"][1]["over_cap"] is True
    assert len(timeline["segments"][1]["limiting_event_ids"]) == 1
    with pytest.raises(ValidationError):
        load_insights.headroom_timeline(
            conn, rid(network["site"]),
            datetime(2026, 12, 26, 10, 0, tzinfo=UTC), hours=0)


def test_curtailment_impact(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    curtailment_second = _second_plug(conn, network, "B")
    start_session(conn, network,
                  started_at=datetime(2026, 12, 26, 11, 0, tzinfo=UTC))
    start_session(conn, network, connector_id=rid(curtailment_second),
                  started_at=datetime(2026, 12, 26, 11, 5, tzinfo=UTC))
    _event(conn, network, datetime(2026, 12, 26, 10, 0, tzinfo=UTC),
           datetime(2026, 12, 26, 14, 0, tzinfo=UTC), 200)
    impact = load_insights.curtailment_impact(
        conn, rid(network["site"]), datetime(2026, 12, 26, 12, 0, tzinfo=UTC))
    assert impact["curtailment_needed"] is True
    assert (impact["effective_cap_kw"], impact["load_kw"]) == (200, 300)
    assert [row["cap_kw"] for row in impact["allocations"]] == [100, 100]
    assert [row["reduction_kw"] for row in impact["allocations"]] == [50, 50]
    assert impact["allocations"][0]["reduction_permille"] == 333
    assert impact["allocations"][0]["hourly_revenue_impact_cents"] == 2250
    assert impact["sessions_affected"] == 2
    assert impact["total_reduction_kw"] == 100
    assert impact["hourly_revenue_impact_cents"] == 4500
    calm = load_insights.curtailment_impact(
        conn, rid(network["site"]), datetime(2026, 12, 26, 15, 0, tzinfo=UTC))
    assert calm["curtailment_needed"] is False
    assert calm["total_reduction_kw"] == 0


def test_demand_charge_estimate(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    demand_first = completed_session(conn, network, day=10)
    assert demand_first["status"] == "completed"
    demand_second = _second_plug(conn, network, "B")
    overlap = start_session(
        conn, network, connector_id=rid(demand_second),
        started_at=datetime(2026, 12, 10, 10, 30, tzinfo=UTC))
    charging.stop_session(
        conn, rid(overlap), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 10, 11, 30, tzinfo=UTC))
    estimate = load_insights.demand_charge_estimate(
        conn, rid(network["site"]), *DEC, 500)
    assert estimate["peak_kw"] == 300
    assert estimate["peak_at"] == "2026-12-10T10:30:00Z"
    assert estimate["demand_charge_cents"] == 150_000
    assert estimate["sessions_considered"] == 2
    assert estimate["draw_minutes"] == 18_000
    assert estimate["average_load_milli_kw"] == 403
    assert estimate["load_factor_permille"] == 1
    assert estimate["completed_energy_mwh"] == 40_000_000
    assert estimate["completed_revenue_cents"] == 1900
    with pytest.raises(ValidationError):
        load_insights.demand_charge_estimate(conn, rid(network["site"]), *DEC, -1)


def test_load_event_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit_cap = _event(conn, network, datetime(2026, 12, 26, 12, 0, tzinfo=UTC),
                       datetime(2026, 12, 26, 18, 0, tzinfo=UTC), 100)
    assert audit_cap["cap_kw"] == 100
    _event(conn, network, datetime(2026, 12, 26, 17, 0, tzinfo=UTC),
           datetime(2026, 12, 26, 20, 0, tzinfo=UTC), 200)
    _event(conn, network, datetime(2026, 12, 28, 12, 0, tzinfo=UTC),
           datetime(2026, 12, 28, 13, 0, tzinfo=UTC), 300)
    audit = load_audit.load_event_audit(conn, rid(network["site"]), *DEC)
    assert audit["event_count"] == 3
    assert audit["union_capped_minutes"] == 540
    assert audit["period_minutes"] == 44_640
    assert audit["capped_permille"] == 12
    assert audit["min_cap_kw"] == 100
    assert len(audit["overlapping_pairs"]) == 1
    assert audit["overlapping_pairs"][0]["overlap_minutes"] == 60
    assert audit["overlapping_pairs"][0]["strictest_cap_kw"] == 100
    assert [row["clipped_minutes"] for row in audit["events"]] == [360, 180, 60]
    quiet_site = make(conn, "site", name="Quiet", code="QUIET")
    quiet = load_audit.load_event_audit(conn, rid(quiet_site), *DEC)
    assert quiet["event_count"] == 0
    assert quiet["min_cap_kw"] is None
    assert quiet["union_capped_minutes"] == 0


def test_peak_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    peak_first = completed_session(conn, network, day=10)
    assert peak_first["amount_cents"] == 950
    peak_second = completed_session(conn, network, day=11)
    assert peak_second["energy_mwh"] == 20_000_000
    evening = start_session(
        conn, network, started_at=datetime(2026, 12, 12, 18, 0, tzinfo=UTC))
    charging.stop_session(
        conn, rid(evening), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 12, 19, 0, tzinfo=UTC))
    profile = load_audit.peak_profile(conn, rid(network["site"]), *DEC)
    assert profile["sessions"] == 3
    assert profile["energy_mwh"] == 60_000_000
    assert profile["revenue_cents"] == 2850
    assert profile["peak_hour"] == 10
    assert profile["peak_hour_energy_mwh"] == 40_000_000
    assert len(profile["hours"]) == 24
    assert profile["hours"][10]["sessions"] == 2
    assert profile["hours"][10]["energy_share_permille"] == 667
    assert profile["hours"][10]["average_amount_milli_cents"] == 950_000
    assert profile["hours"][18]["sessions"] == 1
    assert profile["hours"][3]["sessions"] == 0


def test_cap_compliance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    breached = completed_session(conn, network, day=10)
    compliant = completed_session(conn, network, day=11)
    assert compliant["status"] == "completed"
    _event(conn, network, datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
           datetime(2026, 12, 10, 12, 0, tzinfo=UTC), 100)
    compliance = load_audit.cap_compliance(conn, rid(network["site"]), *DEC)
    assert compliance["checked_sessions"] == 2
    assert compliance["compliant_sessions"] == 1
    assert compliance["violation_count"] == 1
    assert compliance["max_excess_kw"] == 50
    violation = compliance["violations"][0]
    assert violation["session_id"] == rid(breached)
    assert (violation["load_kw"], violation["cap_kw"]) == (150, 100)
    assert violation["excess_kw"] == 50
    assert violation["started_at"] == "2026-12-10T10:00:00Z"
    january = load_audit.cap_compliance(
        conn, rid(network["site"]), DEC[1], DEC[1])
    assert january["checked_sessions"] == 0
    assert january["violations"] == []
