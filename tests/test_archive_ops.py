"""Archive: retrieval cycle and retention destruction."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import archive_ops
from voltline.store import rid


def test_archive_cycle(conn: sqlite3.Connection) -> None:
    box = archive_ops.store_box(
        conn, actor=ACTOR, box_code="B1", contents="Invoices 2019",
        location="Vault A", stored_on=date(2026, 12, 1),
        destroy_after=date(2027, 1, 1))
    retrieval = archive_ops.retrieve_box(
        conn, rid(box), actor=ACTOR, requester="Ana",
        requested_on=date(2026, 12, 10))
    archive_ops.return_box(conn, rid(retrieval), actor=ACTOR,
                           returned_on=date(2026, 12, 15))
    report = archive_ops.archive_report(conn, *DECEMBER)
    assert report["returned_permille"] == 1000
    destroyed = archive_ops.destroy_due(
        conn, date(2027, 1, 2), actor=ACTOR)
    assert destroyed["destroyed"] == 1


def test_archive_cli(db_path: Path) -> None:
    box = cli_json(db_path, "archive-box", "store",
                   "--box-code", "B1", "--contents", "Invoices",
                   "--location", "Vault A",
                   "--stored-on", "2026-12-01",
                   "--destroy-after", "2030-01-01")
    assert box["status"] == "stored"
