"""Extinguishers: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import extinguisher_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_extinguisher_condemned(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = extinguisher_ops.register_extinguisher(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Workshop",
        agent="powder",
        size_kg=6,
        next_service_on=date(2026, 12, 10),
    )
    extinguisher_ops.service_extinguisher(
        conn,
        rid(unit),
        actor=ACTOR,
        result="condemned",
        engineer="Ana",
        serviced_on=date(2026, 12, 10),
    )
    report = extinguisher_ops.extinguisher_report(conn, *DECEMBER)
    assert report["ready_permille"] == 0
    assert report["service_count"] == 1


def test_extinguisher_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    unit = cli_json(
        db_path,
        "extinguisher",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--location",
        "Office",
        "--agent",
        "co2",
        "--size-kg",
        "2",
        "--next-service-on",
        "2026-12-10",
    )
    assert unit["status"] == "ready"


def test_extinguisher_trend_empty_estate(conn: sqlite3.Connection) -> None:
    extinguisher_trend = extinguisher_ops.extinguisher_trend(conn, *DECEMBER)
    assert extinguisher_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert extinguisher_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert extinguisher_trend["period_days"] == 31
    assert extinguisher_trend["unit_count_current"] == 0
    assert extinguisher_trend["unit_count_delta"] == 0
    assert extinguisher_trend["ready_permille_current"] == 0
    assert extinguisher_trend["ready_permille_delta"] == 0
    assert extinguisher_trend["service_count_current"] == 0
    assert extinguisher_trend["service_count_delta"] == 0
    assert extinguisher_trend["metrics_up"] == 0
    assert extinguisher_trend["metrics_down"] == 0
    assert extinguisher_trend["metrics_flat"] == 3


def test_extinguisher_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as extinguisher_trend_refusal:
        extinguisher_ops.extinguisher_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert extinguisher_trend_refusal.value.code == "bad_period"


def test_extinguisher_trend_cli(db_path: Path) -> None:
    extinguisher_trend_code, extinguisher_trend_payload, extinguisher_trend_err = run_json(
        db_path, "extinguisher", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert extinguisher_trend_code == 0, extinguisher_trend_err
    assert isinstance(extinguisher_trend_payload, dict)
    assert extinguisher_trend_payload["period_days"] == 31
    assert extinguisher_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert extinguisher_trend_payload["metrics_flat"] == 3
