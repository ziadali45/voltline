"""Session insights: meter series, reconciliation, sweeps, distributions."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, session_history, session_insights
from voltline.errors import NotFoundError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record
from voltline.timeutil import UTC


def test_meter_series_reports_energy_peak_and_gaps(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = start_session(conn, network)
    sid = rid(session)
    for minute, meter, power in (
        (0, 1_000_000, 40_000),
        (10, 6_000_000, 50_000),
        (60, 21_000_000, 120_000),
    ):
        charging.record_meter_reading(
            conn,
            sid,
            actor=ACTOR,
            meter_mwh=meter,
            power_kw_milli=power,
            recorded_at=datetime(2026, 12, 25, 10, minute, tzinfo=UTC)
            if minute < 60
            else datetime(2026, 12, 25, 11, 0, tzinfo=UTC),
        )
    series = session_insights.meter_series(conn, sid, gap_minutes=30)
    assert series["readings"] == 3
    assert series["energy_mwh"] == 20_000_000
    assert series["span_minutes"] == 60
    assert series["peak_power_kw_milli"] == 120_000
    assert series["avg_power_kw_milli"] == 20_000
    assert series["gaps"] == [
        {"from": "2026-12-25T10:10:00Z", "to": "2026-12-25T11:00:00Z", "minutes": 50}
    ]


def test_meter_series_empty_and_bad_gap(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    idle_connector_session = start_session(conn, network)
    series = session_insights.meter_series(conn, rid(idle_connector_session))
    assert series["readings"] == 0 and series["energy_mwh"] == 0
    assert series["peak_power_kw_milli"] is None and series["gaps"] == []
    with pytest.raises(ValidationError):
        session_insights.meter_series(conn, rid(idle_connector_session), gap_minutes=0)
    with pytest.raises(NotFoundError):
        session_insights.meter_series(conn, 999)


def test_reconcile_clean_then_flags_tampered_amount(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = completed_session(conn, network)
    report = session_insights.reconcile_sessions(conn, *DEC)
    assert report["checked"] == 1 and report["clean"] is True
    # Raw protected write: the state reconciliation exists to catch.
    update_record(
        conn,
        get_entity("session"),
        rid(session),
        {"amount_cents": 999},
        actor=ACTOR,
        allow_protected=True,
    )
    report = session_insights.reconcile_sessions(conn, *DEC)
    assert report["clean"] is False
    assert report["price_mismatches"] == [
        {
            "session_id": rid(session),
            "stored_amount_cents": 999,
            "recomputed_amount_cents": 950,
            "diff_cents": 49,
        }
    ]
    assert report["energy_mismatches"] == []
    with pytest.raises(ValidationError):
        session_insights.reconcile_sessions(conn, DEC[1], DEC[0])


def test_sweep_stuck_faults_only_old_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    stuck = start_session(conn, network)
    other = make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="B")
    fresh = start_session(
        conn, network, connector_id=rid(other), started_at=datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
    )
    report = session_insights.sweep_stuck_sessions(
        conn,
        actor=ACTOR,
        moment=datetime(2026, 12, 27, 10, 0, tzinfo=UTC),
        max_hours=24,
    )
    assert report["faulted"] == [rid(stuck)] and report["count"] == 1
    assert report["cutoff"] == "2026-12-26T10:00:00Z"
    again = session_insights.sweep_stuck_sessions(
        conn, actor=ACTOR, moment=datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
    )
    assert again["faulted"] == []
    assert fresh["status"] == "active"
    with pytest.raises(ValidationError):
        session_insights.sweep_stuck_sessions(conn, actor=ACTOR, max_hours=0)


def test_idle_analysis_counts_share_and_tariff_split(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    idle_session = start_session(
        conn, network, started_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    )
    charging.stop_session(
        conn,
        rid(idle_session),
        actor=ACTOR,
        end_meter_mwh=11_000_000,
        idle_minutes=25,
        ended_at=datetime(2026, 12, 11, 11, 0, tzinfo=UTC),
    )
    report = session_insights.idle_analysis(conn, *DEC)
    assert report["sessions"] == 2 and report["with_idle"] == 1
    assert report["with_idle_permille"] == 500
    assert report["idle_minutes"] == 25 and report["max_idle_minutes"] == 25
    assert report["avg_idle_minutes_milli"] == 12_500
    assert report["by_tariff"][0]["idle_minutes"] == 25
    empty = session_insights.idle_analysis(conn, date(2027, 1, 1), date(2027, 1, 31))
    assert empty["sessions"] == 0 and empty["with_idle_permille"] == 0


def test_duration_distribution_buckets_exactly(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    half_hour = start_session(conn, network, started_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC))
    charging.stop_session(
        conn,
        rid(half_hour),
        actor=ACTOR,
        end_meter_mwh=11_000_000,
        ended_at=datetime(2026, 12, 11, 10, 30, tzinfo=UTC),
    )
    report = session_history.duration_distribution(conn, *DEC, bucket_minutes=30)
    assert report["sessions"] == 2
    assert [(b["bucket_start_minutes"], b["sessions"]) for b in report["buckets"]] == [
        (30, 1),
        (60, 1),
    ]
    assert report["buckets"][1]["energy_mwh"] == 20_000_000
    with pytest.raises(ValidationError):
        session_history.duration_distribution(conn, *DEC, bucket_minutes=1)


def test_connector_history_summary_and_recent(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    start_session(conn, network, started_at=datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    history = session_history.connector_history(conn, rid(network["connector"]), limit=1)
    assert history["total_sessions"] == 2
    assert history["by_status"] == {"completed": 1, "active": 1}
    assert len(history["recent"]) == 1
    assert history["recent"][0]["status"] == "active"
    assert history["label"] == "A"
    with pytest.raises(ValidationError):
        session_history.connector_history(conn, rid(network["connector"]), limit=0)
    with pytest.raises(NotFoundError):
        session_history.connector_history(conn, 999)
