"""CCTV: footage expiry and disclosure."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_register
from voltline.domain import cctv_ops
from voltline.store import Record, rid


def test_cctv_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    camera = cctv_ops.register_camera(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="Forecourt", retention_days=30,
        installed_on=date(2024, 1, 10))
    fresh = cctv_ops.request_footage(
        conn, rid(camera), actor=ACTOR, requester="police",
        incident_on=date(2026, 12, 1),
        requested_on=date(2026, 12, 10))
    assert fresh["status"] == "requested"
    stale = cctv_ops.request_footage(
        conn, rid(camera), actor=ACTOR, requester="insurer",
        incident_on=date(2026, 10, 1),
        requested_on=date(2026, 12, 10))
    assert stale["status"] == "expired"
    report = cctv_ops.cctv_report(conn, *DECEMBER)
    assert report["expired_count"] == 1


def test_cctv_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    camera = site_register(db_path, cli_network, "cctv-camera",
                           "--label", "Gate", "--retention-days", "30")
    assert camera["status"] == "recording"
    assert camera["retention_days"] == 30
    assert camera["installed_on"] == "2024-01-10"
