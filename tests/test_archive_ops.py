"""Archive: retrieval cycle and retention destruction."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import archive_ops
from voltline.errors import VoltlineError
from voltline.store import rid


def test_archive_cycle(conn: sqlite3.Connection) -> None:
    box = archive_ops.store_box(
        conn,
        actor=ACTOR,
        box_code="B1",
        contents="Invoices 2019",
        location="Vault A",
        stored_on=date(2026, 12, 1),
        destroy_after=date(2027, 1, 1),
    )
    retrieval = archive_ops.retrieve_box(
        conn, rid(box), actor=ACTOR, requester="Ana", requested_on=date(2026, 12, 10)
    )
    archive_ops.return_box(conn, rid(retrieval), actor=ACTOR, returned_on=date(2026, 12, 15))
    report = archive_ops.archive_report(conn, *DECEMBER)
    assert report["returned_permille"] == 1000
    destroyed = archive_ops.destroy_due(conn, date(2027, 1, 2), actor=ACTOR)
    assert destroyed["destroyed"] == 1


def test_archive_cli(db_path: Path) -> None:
    box = cli_json(
        db_path,
        "archive-box",
        "store",
        "--box-code",
        "B1",
        "--contents",
        "Invoices",
        "--location",
        "Vault A",
        "--stored-on",
        "2026-12-01",
        "--destroy-after",
        "2030-01-01",
    )
    assert box["status"] == "stored"


def test_archive_trend_empty_estate(conn: sqlite3.Connection) -> None:
    archive_trend = archive_ops.archive_trend(conn, *DECEMBER)
    assert archive_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert archive_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert archive_trend["period_days"] == 31
    assert archive_trend["box_count_current"] == 0
    assert archive_trend["box_count_delta"] == 0
    assert archive_trend["retrieval_count_current"] == 0
    assert archive_trend["retrieval_count_delta"] == 0
    assert archive_trend["returned_permille_current"] == 0
    assert archive_trend["returned_permille_delta"] == 0
    assert archive_trend["metrics_up"] == 0
    assert archive_trend["metrics_down"] == 0
    assert archive_trend["metrics_flat"] == 3


def test_archive_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as archive_trend_refusal:
        archive_ops.archive_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert archive_trend_refusal.value.code == "bad_period"


def test_archive_trend_cli(db_path: Path) -> None:
    archive_trend_code, archive_trend_payload, archive_trend_err = run_json(
        db_path, "archive-box", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert archive_trend_code == 0, archive_trend_err
    assert isinstance(archive_trend_payload, dict)
    assert archive_trend_payload["period_days"] == 31
    assert archive_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert archive_trend_payload["metrics_flat"] == 3
