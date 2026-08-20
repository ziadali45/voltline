"""Fences: breach and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import fences_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_fences_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    section = fences_ops.register_section(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="North boundary",
        kind="palisade",
        length_m=60,
    )
    fences_ops.report_breach(conn, rid(section), actor=ACTOR)
    fences_ops.repair_section(
        conn,
        rid(section),
        actor=ACTOR,
        kind="patch",
        repaired_on=date(2026, 12, 10),
        cost_cents=12_000,
    )
    report = fences_ops.fences_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 12_000


def test_fences_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    section = cli_json(
        db_path,
        "fence-section",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--location",
        "South",
        "--kind",
        "mesh",
        "--length-m",
        "40",
    )
    assert section["status"] == "sound"


def test_fences_trend_empty_estate(conn: sqlite3.Connection) -> None:
    fences_trend = fences_ops.fences_trend(conn, *DECEMBER)
    assert fences_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert fences_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fences_trend["period_days"] == 31
    assert fences_trend["section_count_current"] == 0
    assert fences_trend["section_count_delta"] == 0
    assert fences_trend["sound_permille_current"] == 0
    assert fences_trend["sound_permille_delta"] == 0
    assert fences_trend["length_m_current"] == 0
    assert fences_trend["length_m_delta"] == 0
    assert fences_trend["metrics_up"] == 0
    assert fences_trend["metrics_down"] == 0
    assert fences_trend["metrics_flat"] == 4


def test_fences_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as fences_trend_refusal:
        fences_ops.fences_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert fences_trend_refusal.value.code == "bad_period"


def test_fences_trend_cli(db_path: Path) -> None:
    fences_trend_code, fences_trend_payload, fences_trend_err = run_json(
        db_path, "fence-section", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert fences_trend_code == 0, fences_trend_err
    assert isinstance(fences_trend_payload, dict)
    assert fences_trend_payload["period_days"] == 31
    assert fences_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fences_trend_payload["metrics_flat"] == 4
