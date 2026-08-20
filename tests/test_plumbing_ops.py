"""Plumbing: jobs and meter readings."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import plumbing_ops
from voltline.errors import ValidationError
from voltline.store import Record, rid


def test_plumbing_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    job = plumbing_ops.raise_job(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="leak",
        priority="emergency",
        raised_on=date(2026, 12, 10),
    )
    plumbing_ops.complete_job(conn, rid(job), actor=ACTOR, cost_cents=25_000)
    meter = plumbing_ops.register_meter(
        conn, actor=ACTOR, site_id=rid(network["site"]), serial="WM-1"
    )
    reading = plumbing_ops.read_meter(
        conn, rid(meter), actor=ACTOR, reading_litres=1_500, read_on=date(2026, 12, 10)
    )
    assert reading["used_litres"] == 1_500
    with pytest.raises(ValidationError):
        plumbing_ops.read_meter(
            conn, rid(meter), actor=ACTOR, reading_litres=1_000, read_on=date(2026, 12, 11)
        )
    report = plumbing_ops.plumbing_report(conn, *DECEMBER)
    assert report["emergency_count"] == 1


def test_plumbing_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    job = cli_json(
        db_path,
        "plumbing-job",
        "raise",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "blockage",
        "--priority",
        "routine",
        "--raised-on",
        "2026-12-10",
    )
    assert job["status"] == "raised"
