"""Data imports: outcome derives from row counts."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import dataimport_ops
from voltline.errors import VoltlineError
from voltline.store import rid


def test_partial_import(conn: sqlite3.Connection) -> None:
    job = dataimport_ops.queue_import(
        conn, actor=ACTOR, source="partner", filename="sites.csv", received_on=date(2026, 12, 2)
    )
    dataimport_ops.start_import(conn, rid(job), actor=ACTOR, total_rows=100)
    error = dataimport_ops.record_row_error(
        conn, rid(job), actor=ACTOR, row_number=7, message="bad postcode"
    )
    finished = dataimport_ops.finish_import(conn, rid(job), actor=ACTOR, imported_rows=99)
    assert finished["status"] == "partial"
    resolved = dataimport_ops.resolve_error(conn, rid(error), actor=ACTOR)
    assert resolved["status"] == "fixed"
    report = dataimport_ops.import_report(conn, *DECEMBER)
    assert report["success_permille"] == 990
    assert (report["job_count"], report["error_rows"]) == (1, 1)
    assert report["jobs_by_status"] == {"partial": 1}
    assert (
        refusal_code(
            lambda: dataimport_ops.finish_import(conn, rid(job), actor=ACTOR, imported_rows=100)
        )
        == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: dataimport_ops.queue_import(
                conn,
                actor=ACTOR,
                source="carrier-pigeon",
                filename="x.csv",
                received_on=date(2026, 12, 3),
            )
        )
        == "bad_import_source"
    )


def test_dataimport_cli(db_path: Path) -> None:
    job = cli_json(
        db_path,
        "import-job",
        "queue",
        "--source",
        "partner",
        "--filename",
        "sites.csv",
        "--received-on",
        "2026-12-02",
    )
    assert job["status"] == "queued"


def test_import_trend_empty_estate(conn: sqlite3.Connection) -> None:
    import_trend = dataimport_ops.import_trend(conn, *DECEMBER)
    assert import_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert import_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert import_trend["period_days"] == 31
    assert import_trend["job_count_current"] == 0
    assert import_trend["job_count_delta"] == 0
    assert import_trend["total_rows_current"] == 0
    assert import_trend["total_rows_delta"] == 0
    assert import_trend["imported_rows_current"] == 0
    assert import_trend["imported_rows_delta"] == 0
    assert import_trend["metrics_up"] == 0
    assert import_trend["metrics_down"] == 0
    assert import_trend["metrics_flat"] == 5


def test_import_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as import_trend_refusal:
        dataimport_ops.import_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert import_trend_refusal.value.code == "bad_period"


def test_import_trend_cli(db_path: Path) -> None:
    import_trend_code, import_trend_payload, import_trend_err = run_json(
        db_path, "import-job", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert import_trend_code == 0, import_trend_err
    assert isinstance(import_trend_payload, dict)
    assert import_trend_payload["period_days"] == 31
    assert import_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert import_trend_payload["metrics_flat"] == 5
