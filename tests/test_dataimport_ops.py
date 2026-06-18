"""Data imports: outcome derives from row counts."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import dataimport_ops
from voltline.store import rid


def test_partial_import(conn: sqlite3.Connection) -> None:
    job = dataimport_ops.queue_import(
        conn, actor=ACTOR, source="partner", filename="sites.csv",
        received_on=date(2026, 12, 2))
    dataimport_ops.start_import(
        conn, rid(job), actor=ACTOR, total_rows=100)
    error = dataimport_ops.record_row_error(
        conn, rid(job), actor=ACTOR, row_number=7,
        message="bad postcode")
    finished = dataimport_ops.finish_import(
        conn, rid(job), actor=ACTOR, imported_rows=99)
    assert finished["status"] == "partial"
    resolved = dataimport_ops.resolve_error(
        conn, rid(error), actor=ACTOR)
    assert resolved["status"] == "fixed"
    report = dataimport_ops.import_report(conn, *DECEMBER)
    assert report["success_permille"] == 990
    assert (report["job_count"], report["error_rows"]) == (1, 1)
    assert report["jobs_by_status"] == {"partial": 1}
    assert refusal_code(lambda: dataimport_ops.finish_import(
        conn, rid(job), actor=ACTOR, imported_rows=100)) == "invalid_state"
    assert refusal_code(lambda: dataimport_ops.queue_import(
        conn, actor=ACTOR, source="carrier-pigeon", filename="x.csv",
        received_on=date(2026, 12, 3))) == "bad_import_source"


def test_dataimport_cli(db_path: Path) -> None:
    job = cli_json(
        db_path, "import-job", "queue", "--source", "partner",
        "--filename", "sites.csv", "--received-on", "2026-12-02")
    assert job["status"] == "queued"
