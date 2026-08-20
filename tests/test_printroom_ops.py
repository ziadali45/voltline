"""Print room: chargeback and completion."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import printroom_ops
from voltline.store import rid


def test_print_chargeback(conn: sqlite3.Connection) -> None:
    job = printroom_ops.request_job(
        conn,
        actor=ACTOR,
        department="Ops",
        paper_size="a4",
        pages=100,
        copies=2,
        requested_on=date(2026, 12, 10),
    )
    assert job["charge_cents"] == 1_000
    printroom_ops.complete_job(conn, rid(job), actor=ACTOR)
    report = printroom_ops.printroom_report(conn, *DECEMBER)
    assert report["pages_printed"] == 200
    assert report["chargeback_cents"] == 1_000


def test_printroom_cli(db_path: Path) -> None:
    job = cli_json(
        db_path,
        "print-job",
        "request",
        "--department",
        "Ops",
        "--paper-size",
        "a3",
        "--pages",
        "10",
        "--requested-on",
        "2026-12-10",
    )
    assert job["status"] == "queued"
