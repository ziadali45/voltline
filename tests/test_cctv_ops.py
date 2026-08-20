"""CCTV: footage expiry and disclosure."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_register
from voltline.domain import cctv_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_cctv_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    camera = cctv_ops.register_camera(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Forecourt",
        retention_days=30,
        installed_on=date(2024, 1, 10),
    )
    fresh = cctv_ops.request_footage(
        conn,
        rid(camera),
        actor=ACTOR,
        requester="police",
        incident_on=date(2026, 12, 1),
        requested_on=date(2026, 12, 10),
    )
    assert fresh["status"] == "requested"
    stale = cctv_ops.request_footage(
        conn,
        rid(camera),
        actor=ACTOR,
        requester="insurer",
        incident_on=date(2026, 10, 1),
        requested_on=date(2026, 12, 10),
    )
    assert stale["status"] == "expired"
    report = cctv_ops.cctv_report(conn, *DECEMBER)
    assert report["expired_count"] == 1


def test_cctv_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    camera = site_register(
        db_path, cli_network, "cctv-camera", "--label", "Gate", "--retention-days", "30"
    )
    assert camera["status"] == "recording"
    assert camera["retention_days"] == 30
    assert camera["installed_on"] == "2024-01-10"


def test_cctv_trend_empty_estate(conn: sqlite3.Connection) -> None:
    cctv_trend = cctv_ops.cctv_trend(conn, *DECEMBER)
    assert cctv_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert cctv_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cctv_trend["period_days"] == 31
    assert cctv_trend["camera_count_current"] == 0
    assert cctv_trend["camera_count_delta"] == 0
    assert cctv_trend["recording_permille_current"] == 0
    assert cctv_trend["recording_permille_delta"] == 0
    assert cctv_trend["request_count_current"] == 0
    assert cctv_trend["request_count_delta"] == 0
    assert cctv_trend["metrics_up"] == 0
    assert cctv_trend["metrics_down"] == 0
    assert cctv_trend["metrics_flat"] == 4


def test_cctv_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as cctv_trend_refusal:
        cctv_ops.cctv_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert cctv_trend_refusal.value.code == "bad_period"


def test_cctv_trend_cli(db_path: Path) -> None:
    cctv_trend_code, cctv_trend_payload, cctv_trend_err = run_json(
        db_path, "cctv-camera", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert cctv_trend_code == 0, cctv_trend_err
    assert isinstance(cctv_trend_payload, dict)
    assert cctv_trend_payload["period_days"] == 31
    assert cctv_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cctv_trend_payload["metrics_flat"] == 4
