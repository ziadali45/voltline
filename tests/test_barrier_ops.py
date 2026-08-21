"""Barriers: denied events and fault handling."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_register
from voltline.domain import barrier_ops
from voltline.errors import ValidationError, VoltlineError
from voltline.store import Record, rid


def test_barrier_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    barrier = barrier_ops.register_barrier(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="Main gate", kind="arm",
        installed_on=date(2024, 1, 10))
    barrier_ops.log_event(conn, rid(barrier), actor=ACTOR, kind="entry", plate="AB12CDE",
                          event_on=date(2026, 12, 10))
    barrier_ops.log_event(conn, rid(barrier), actor=ACTOR, kind="denied", plate=None,
                          event_on=date(2026, 12, 10))
    report = barrier_ops.barrier_report(conn, *DECEMBER)
    assert report["denied_permille"] == 500
    barrier_ops.set_barrier_status(conn, rid(barrier),
                                   actor=ACTOR, status="fault")
    with pytest.raises(ValidationError):
        barrier_ops.log_event(conn, rid(barrier), actor=ACTOR, kind="entry", plate=None,
                              event_on=date(2026, 12, 11))


def test_barrier_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    barrier = site_register(db_path, cli_network, "entry-barrier",
                            "--label", "Gate", "--kind", "gate")
    assert barrier["status"] == "working"
    assert barrier["label"] == "Gate"
    assert barrier["installed_on"] == "2024-01-10"


def test_barrier_trend_empty_estate(conn: sqlite3.Connection) -> None:
    barrier_trend = barrier_ops.barrier_trend(conn, *DECEMBER)
    assert barrier_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert barrier_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert barrier_trend["period_days"] == 31
    assert barrier_trend["barrier_count_current"] == 0
    assert barrier_trend["barrier_count_delta"] == 0
    assert barrier_trend["event_count_current"] == 0
    assert barrier_trend["event_count_delta"] == 0
    assert barrier_trend["denied_permille_current"] == 0
    assert barrier_trend["denied_permille_delta"] == 0
    assert barrier_trend["metrics_up"] == 0
    assert barrier_trend["metrics_down"] == 0
    assert barrier_trend["metrics_flat"] == 3


def test_barrier_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as barrier_trend_refusal:
        barrier_ops.barrier_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert barrier_trend_refusal.value.code == "bad_period"


def test_barrier_trend_cli(db_path: Path) -> None:
    barrier_trend_code, barrier_trend_payload, barrier_trend_err = run_json(
        db_path, "entry-barrier", "trend", "--from", "2026-12-01", "--to", "2026-12-31")
    assert barrier_trend_code == 0, barrier_trend_err
    assert isinstance(barrier_trend_payload, dict)
    assert barrier_trend_payload["period_days"] == 31
    assert barrier_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert barrier_trend_payload["metrics_flat"] == 3
